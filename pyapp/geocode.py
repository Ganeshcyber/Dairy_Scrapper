"""
pyapp/geocode.py
----------------
Free, key-less place search so the location box isn't limited to a handful of
hardcoded cities.

Source: OpenStreetMap **Nominatim** (https://nominatim.openstreetmap.org).
Free and open, no API key, no account. Its usage policy asks for:
  * an honest identifying User-Agent  -> sent below
  * at most 1 request/second          -> enforced by _RateLimiter
  * caching of repeated queries       -> _CACHE
Breaking those gets the IP blocked, so all three are implemented rather than
assumed.

Only the stdlib is used (urllib in a worker thread), so this adds no dependency.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import urllib.parse
import urllib.request

NOMINATIM = "https://nominatim.openstreetmap.org/search"

# Nominatim rejects requests with a generic/absent UA. Identify the app.
USER_AGENT = "PriceCompare-local/1.0 (grocery price comparison; local use)"

_CACHE: dict[str, list[dict]] = {}
_CACHE_MAX = 512


class _RateLimiter:
    """At most one call per `interval` seconds, across all callers."""

    def __init__(self, interval: float = 1.1) -> None:
        self.interval = interval
        self._last = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            gap = time.monotonic() - self._last
            if gap < self.interval:
                await asyncio.sleep(self.interval - gap)
            self._last = time.monotonic()


_limiter = _RateLimiter()


# A bare 6-digit number in India is a PIN code, which is how these grocery
# stores actually key delivery areas. Nominatim resolves them exactly when
# asked via `postalcode=` rather than free text.
PINCODE_RE = re.compile(r"^\s*(\d{6})\s*$")


def _fetch(query: str, limit: int) -> list[dict]:
    """Blocking call — always run via asyncio.to_thread."""
    pin = PINCODE_RE.match(query)
    if pin:
        params = {
            "postalcode": pin.group(1), "countrycodes": "in",
            "format": "jsonv2", "limit": str(limit), "addressdetails": "1",
        }
    else:
        params = {
            "q": query, "format": "jsonv2", "limit": str(limit), "addressdetails": "1",
        }
    qs = urllib.parse.urlencode(params)
    req = urllib.request.Request(
        f"{NOMINATIM}?{qs}",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json",
                 "Accept-Language": "en"},
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _short_label(raw: dict) -> str:
    """'Koramangala, Bengaluru, Karnataka, India' from a long display_name."""
    name = (raw.get("name") or "").strip()
    addr = raw.get("address") or {}
    city = (addr.get("city") or addr.get("town") or addr.get("village")
            or addr.get("state_district") or addr.get("county") or "")
    state = addr.get("state") or ""
    country = addr.get("country") or ""
    parts = [p for p in (name, city, state, country) if p]
    # drop consecutive duplicates ("Delhi, Delhi, India")
    out: list[str] = []
    for p in parts:
        if not out or out[-1].lower() != p.lower():
            out.append(p)
    return ", ".join(out[:4]) or (raw.get("display_name") or "")[:80]


async def search(query: str, limit: int = 6) -> list[dict]:
    """Return [{label, latitude, longitude, pincode, kind}] for a place query.

    Accepts a free-text place ("Gachibowli Hyderabad", "Brooklyn") or an Indian
    6-digit PIN code ("500032"), which is resolved via Nominatim's postalcode
    lookup — verified exact for 500032, 560001, 400001, 110001, 600001, 411001.
    """
    q = (query or "").strip()
    if len(q) < 3:
        return []
    key = f"{q.lower()}|{limit}"
    if key in _CACHE:
        return _CACHE[key]

    await _limiter.wait()
    try:
        raw = await asyncio.to_thread(_fetch, q, limit)
    except Exception as e:
        print(f"[geocode] {type(e).__name__}: {e}")
        return []

    pin_q = PINCODE_RE.match(q)
    out = []
    for r in raw:
        if not (r.get("lat") and r.get("lon")):
            continue
        pincode = (r.get("address") or {}).get("postcode") or (
            pin_q.group(1) if pin_q else ""
        )
        label = _short_label(r)
        if pin_q:
            pin = pin_q.group(1)
            # Nominatim names the area after the PIN itself, so strip that
            # before prefixing or the label reads "500032 · 500032, Hyderabad".
            parts = [x.strip() for x in label.split(",") if x.strip() != pin]
            label = f"{pin} · {', '.join(parts)}" if parts else pin
        out.append({
            "label": label,
            "latitude": float(r["lat"]),
            "longitude": float(r["lon"]),
            "pincode": pincode,
            "kind": "pincode" if pin_q else (r.get("addresstype") or r.get("type") or ""),
        })
    if len(_CACHE) >= _CACHE_MAX:
        _CACHE.clear()
    _CACHE[key] = out
    return out
