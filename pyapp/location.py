"""
pyapp/location.py
-----------------
Delivery location: presets, and the per-store knobs that actually change what
a store returns.

Measured behaviour (probe results, not guesswork):

  Blinkit    Sends `lat`/`lon` REQUEST HEADERS and keeps `gr_1_lat`/`gr_1_lon`
             cookies. Overriding both genuinely changes the catalogue —
             Bengaluru vs Hyderabad gave 11 price differences and 12 products
             unique to each city. Fully programmatic. ✅
  BigBasket  Setting `_bb_pin_code` / `_bb_locSrc` cookies changes NOTHING
             (29 products both cities, 0 price differences). Needs a real
             address chosen in the UI, persisted in a browser profile.
  Zepto      Keys off a `store_id` header resolved server-side. The geolocation
             permission does not move it — the UUID was byte-identical for
             Bengaluru and Hyderabad. Needs a real address. 
  Instamart  Resolves a store server-side too; moving the geolocation returned
             0 products rather than different ones. Needs a real address.

So: Blinkit is steered by code, the other three by a one-time
`python -m pyapp.setup_location <store> <city>` that saves a browser profile.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Location:
    label: str
    latitude: float
    longitude: float
    pincode: str = ""

    @property
    def slug(self) -> str:
        """Filesystem-safe key — one saved browser profile per store+location."""
        return re.sub(r"[^a-z0-9]+", "-", self.label.lower()).strip("-")

    def as_geolocation(self) -> dict:
        return {"latitude": self.latitude, "longitude": self.longitude}


PRESETS: dict[str, Location] = {
    "bengaluru": Location("Bengaluru", 12.9716, 77.5946, "560001"),
    "hyderabad": Location("Hyderabad", 17.3850, 78.4867, "500032"),
    "mumbai":    Location("Mumbai",    19.0760, 72.8777, "400001"),
    "delhi":     Location("Delhi",     28.6139, 77.2090, "110001"),
    "gurugram":  Location("Gurugram",  28.4595, 77.0266, "122001"),
    "chennai":   Location("Chennai",   13.0827, 80.2707, "600001"),
    "pune":      Location("Pune",      18.5204, 73.8567, "411001"),
    "kolkata":   Location("Kolkata",   22.5726, 88.3639, "700001"),
}

DEFAULT_LOCATION_KEY = "bengaluru"


def resolve(key_or_label: str | None) -> Location:
    """Accept a preset key, a label, or 'lat,lng' — fall back to the default."""
    if not key_or_label:
        return PRESETS[DEFAULT_LOCATION_KEY]
    raw = str(key_or_label).strip()
    low = raw.lower()
    if low in PRESETS:
        return PRESETS[low]
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", raw)
    if m:
        lat, lng = float(m.group(1)), float(m.group(2))
        return Location(f"{lat:.4f},{lng:.4f}", lat, lng)
    for loc in PRESETS.values():
        if loc.label.lower() == low:
            return loc
    return PRESETS[DEFAULT_LOCATION_KEY]


# Stores whose location can be forced from code. Everything else needs a
# saved profile, and says so honestly in the API response.
PROGRAMMATIC_STORES = {"blinkit"}

# Stores whose saved profile does NOT retain the delivery location, so their
# own location flow has to be re-driven on every scrape. Measured for
# Instamart: a cold run (GPS button clicked) returns 32 products, the next run
# reusing the saved profile returns 0 — the profile keeps cookies but not the
# resolved store. Cheap enough (one click) to just redo each time.
ENSURE_EVERY_RUN = {"instamart"}


def cookies_for(store_key: str, loc: Location) -> list[dict]:
    if store_key == "blinkit":
        return [
            {"name": "gr_1_lat", "value": str(loc.latitude), "domain": ".blinkit.com", "path": "/"},
            {"name": "gr_1_lon", "value": str(loc.longitude), "domain": ".blinkit.com", "path": "/"},
        ]
    if store_key == "bigbasket" and loc.pincode:
        # Best-effort only — measured to have no effect on the catalogue, but
        # harmless and correct to send alongside a profile-set address.
        return [
            {"name": "_bb_pin_code", "value": loc.pincode, "domain": ".bigbasket.com", "path": "/"},
            {"name": "_bb_locSrc", "value": "user", "domain": ".bigbasket.com", "path": "/"},
        ]
    return []


def headers_for(store_key: str, loc: Location) -> dict:
    if store_key == "blinkit":
        return {"lat": str(loc.latitude), "lon": str(loc.longitude)}
    return {}
