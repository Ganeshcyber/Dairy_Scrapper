"""
pyapp/aggregator.py
-------------------
Runs every store scraper in parallel and returns a normalized, per-store
result set. One store failing (timeout, layout change, blocked) never breaks
the others — its entry just carries ok:False + an error message.

Each store also reports how its delivery location was actually applied, so the
UI can say "these prices are really from this city" rather than implying it.

Python port of scrapers/index.js, plus location handling.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from .browser import close_browser, has_profile
from .location import ENSURE_EVERY_RUN, PROGRAMMATIC_STORES, Location, resolve
from .stores import bigbasket, blinkit, instamart, zepto

__all__ = ["compare_all", "close_browser"]

STORES = [
    {"key": "zepto", "label": "Zepto", "mod": zepto},
    {"key": "blinkit", "label": "Blinkit", "mod": blinkit},
    {"key": "bigbasket", "label": "BigBasket", "mod": bigbasket},
    {"key": "instamart", "label": "Instamart", "mod": instamart},
]


def location_status(store_key: str, loc: Location) -> dict:
    """How reliable is this store's location, really?

    forced   — steered from code (headers/cookies); verified to change prices.
    profile  — a saved address from `python -m pyapp.setup_location`.
    default  — neither; the store served whatever catalogue it likes, so the
               prices are NOT specific to the requested city.
    """
    if store_key in ENSURE_EVERY_RUN:
        return {"mode": "forced", "applied": True,
                "detail": f"Location set to {loc.label} on this run via the store's own location step."}
    if has_profile(store_key, loc):
        return {"mode": "profile", "applied": True,
                "detail": f"Using the saved {loc.label} address for this store."}
    if store_key in PROGRAMMATIC_STORES:
        return {"mode": "forced", "applied": True,
                "detail": f"Location forced to {loc.label} via request headers."}
    return {
        "mode": "default", "applied": False,
        "detail": (
            f"Not set to {loc.label} — this store ignores geolocation and needs a "
            f"saved address. Run:  python -m pyapp.setup_location {store_key} {loc.slug}"
        ),
    }


def finalize_products(products: list[dict]) -> list[dict]:
    out = []
    for p in products:
        if not p or not p.get("name"):
            continue
        mrp, price = p.get("mrp"), p.get("price")
        p = dict(p)
        p["discountPercent"] = (
            round((mrp - price) / mrp * 100) if (mrp and price and mrp > price) else None
        )
        out.append(p)
    out.sort(key=lambda x: x["price"] if x.get("price") is not None else float("inf"))
    return out


async def compare_all(
    query: str, location: Location | str | None = None, timeout_ms: int = 30000
) -> dict:
    """Returns {query, location, scrapedAt, stores:[{key,label,ok,count,products,location,error?}]}."""
    loc = location if isinstance(location, Location) else resolve(location)

    results = await asyncio.gather(
        *(s["mod"].scrape(query, timeout_ms=timeout_ms, location=loc) for s in STORES),
        return_exceptions=True,
    )

    stores = []
    for s, r in zip(STORES, results):
        status = location_status(s["key"], loc)
        if isinstance(r, BaseException):
            stores.append({
                "key": s["key"], "label": s["label"], "ok": False, "count": 0,
                "products": [], "location": status,
                "error": f"{type(r).__name__}: {r}",
            })
        else:
            products = finalize_products(r)
            stores.append({
                "key": s["key"], "label": s["label"], "ok": True,
                "count": len(products), "products": products, "location": status,
            })

    return {
        "query": query,
        "location": {
            "label": loc.label, "slug": loc.slug,
            "latitude": loc.latitude, "longitude": loc.longitude,
            "pincode": loc.pincode,
            "confirmedStores": [s["key"] for s in stores if s["location"]["applied"]],
            "defaultStores": [s["key"] for s in stores if not s["location"]["applied"]],
        },
        "scrapedAt": datetime.now(timezone.utc)
            .isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "stores": stores,
    }
