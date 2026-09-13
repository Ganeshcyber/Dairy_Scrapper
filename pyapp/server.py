"""
pyapp/server.py
---------------
Price-comparison web app across Zepto, Blinkit, BigBasket and Instamart.
  GET /api/compare?query=...   → JSON with per-store product lists
  /                            → comparison frontend (reuses ../public)

Results are cached in-memory per query (10 min) and concurrent requests for
the same query share a single scrape.

Python port of server.js.  Run:  uvicorn pyapp.server:app --port 3100
                           or:   python -m pyapp.server
"""
from __future__ import annotations

import asyncio
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from .aggregator import close_browser, compare_all
from .geocode import search as geocode_search
from .location import PRESETS, Location, resolve

PORT = int(os.environ.get("PORT", 3100))
CACHE_TTL_S = 10 * 60

PUBLIC_DIR = Path(__file__).resolve().parent.parent / "public"

_cache: dict[str, tuple[float, dict]] = {}
# Concurrent requests for the same query share one scrape instead of each
# launching their own browser contexts.
_inflight: dict[str, asyncio.Task] = {}


async def get_comparison(
    query: str, loc_key: str = "", label: str = "", pincode: str = ""
) -> dict:
    loc = resolve(loc_key)
    if label and "," in (loc_key or ""):
        # Free-text place or PIN code from the geocoder: keep its human name so
        # the UI and the saved profile slug read "500032 · Hyderabad" rather
        # than "17.44,78.35", and carry the PIN for stores that use it.
        loc = Location(label, loc.latitude, loc.longitude, pincode or loc.pincode)
    # The location is part of the cache key. Without it a Hyderabad request
    # would be served Bengaluru's cached rows.
    key = f"{query.strip().lower()}|{loc.slug}"

    hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return {**hit[1], "cached": True}

    task = _inflight.get(key)
    if task is None:
        async def run() -> dict:
            data = await compare_all(query, location=loc)
            _cache[key] = (time.time() + CACHE_TTL_S, data)
            return data

        task = asyncio.create_task(run())
        _inflight[key] = task
        try:
            data = await task
        finally:
            _inflight.pop(key, None)
        return {**data, "cached": False}

    # Someone else is already scraping this query — await their result.
    return {**(await task), "cached": False}


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await close_browser()


app = FastAPI(title="PriceCompare", lifespan=lifespan)


@app.get("/api/locations")
async def api_locations():
    """Preset cities for the header dropdown."""
    return {
        "locations": [
            {"key": k, "label": v.label, "pincode": v.pincode}
            for k, v in PRESETS.items()
        ]
    }


@app.get("/api/geocode")
async def api_geocode(q: str = Query("", description="Free-text place search")):
    """Global place search via OpenStreetMap Nominatim (free, no API key)."""
    return {"results": await geocode_search(q)}


@app.get("/api/compare")
async def api_compare(
    query: str = Query("", description="Product to compare"),
    loc: str = Query("", description="Preset city key, or 'lat,lng'"),
    label: str = Query("", description="Human name for a 'lat,lng' location"),
    pin: str = Query("", description="6-digit PIN code, when the location came from one"),
):
    q = (query or "").strip()
    if not q:
        return JSONResponse({"error": 'Missing "query" parameter'}, status_code=400)
    try:
        return await get_comparison(q, loc, label, pin)
    except Exception as err:
        print(f"[api/compare] failed: {err!r}")
        return JSONResponse(
            {"error": "Comparison failed", "detail": str(err)}, status_code=502
        )


class NoCacheStatic(StaticFiles):
    """Serve public/ with caching off.

    The frontend is edited in place and the browser will otherwise keep running
    a stale app.js against a freshly restarted server — which looks exactly like
    a broken feature (the location picker silently stayed empty until this was
    added). Cheap to disable for a local tool.
    """

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
        return resp


if PUBLIC_DIR.is_dir():
    app.mount("/", NoCacheStatic(directory=str(PUBLIC_DIR), html=True), name="static")


def main() -> None:
    import uvicorn

    print(f"\n  Price comparison app running at  http://localhost:{PORT}\n")
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="info")


if __name__ == "__main__":
    main()
