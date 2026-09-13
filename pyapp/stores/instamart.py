"""
Instamart — https://instamart.in/search?query=...
Data source: internal API  POST /api/instamart/search/v2
NOTE: Instamart's *UI* refuses to render without a chosen address ("Something
went wrong"), but its search API still returns products, so we intercept the
JSON directly.

Response shape (Swiggy "gandalf" widgets):
  data.cards[].card.card.gridElements.infoWithStyle.items[]
  item { displayName, brand, variations[] { quantityDescription, price{...}, images[] } }

Python port of scrapers/instamart.js.
"""
from __future__ import annotations

import re
from urllib.parse import quote

from playwright.async_api import Page, Response

from ..browser import with_page
from ..location import Location, resolve

SEARCH_URL = lambda q: f"https://instamart.in/search?custom_back=true&query={quote(q)}"  # noqa: E731
IMG_BASE = "https://media-assets.swiggy.com/swiggy/image/upload/fl_lossy,f_auto,q_auto,h_300/"


def collect_items(node, acc: list) -> None:
    """Recursively collect every object that looks like a product item."""
    if node is None or not isinstance(node, (dict, list)):
        return
    if isinstance(node, list):
        for n in node:
            collect_items(n, acc)
        return
    items = node.get("items")
    if isinstance(items, list):
        for it in items:
            if it and (it.get("displayName") or it.get("brand")) and it.get("variations"):
                acc.append(it)
    for k, v in node.items():
        if k == "items":
            continue
        if isinstance(v, (dict, list)):
            collect_items(v, acc)


def _num_or_none(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def money_to_number(m):
    """Swiggy prices are nested money objects: { currencyCode, units: "96", nanos }."""
    if m is None:
        return None
    if isinstance(m, (int, float, str)):
        return _num_or_none(m)
    if isinstance(m, dict) and "units" in m:
        base = _num_or_none(m.get("units"))
        if base is None:
            return None
        return base + ((m.get("nanos") or 0) / 1e9)
    return None


def price_from_variation(v: dict) -> tuple:
    p = (v or {}).get("price") or {}
    offer = p.get("offerPrice") if p.get("offerPrice") is not None else p.get("storePrice")
    return money_to_number(offer), money_to_number(p.get("mrp"))


def image_from_variation(v: dict):
    ids = (v or {}).get("imageIds")
    img_id = ids[0] if isinstance(ids, list) and ids else None
    if not img_id:
        imgs = (v or {}).get("images")
        img_id = imgs[0] if isinstance(imgs, list) and imgs else None
    if not img_id:
        return None
    return img_id if re.match(r"^https?://", str(img_id)) else IMG_BASE + str(img_id)


def rating_from_variation(v: dict) -> tuple:
    r = (v or {}).get("rating")
    if not r:
        return None, None
    return (
        r.get("value") if r.get("value") is not None else r.get("rating"),
        r.get("totalRatings") if r.get("totalRatings") is not None else r.get("count"),
    )


def parse(json_body, out: dict) -> None:
    acc: list = []
    payload = (json_body or {}).get("data") if isinstance(json_body, dict) else None
    collect_items(payload if payload is not None else json_body, acc)
    for it in acc:
        variations = it.get("variations")
        v = variations[0] if isinstance(variations, list) and variations else None
        if not v:
            continue
        pid = str(v.get("skuId") or v.get("spinId") or it.get("productId") or it.get("displayName"))
        if pid in out:
            continue
        price, mrp = price_from_variation(v)
        rating, rating_count = rating_from_variation(v)
        name = it.get("displayName") or v.get("displayName")
        out[pid] = {
            "store": "Instamart",
            "id": pid,
            "name": name,
            "brand": it.get("brand") or v.get("brandName"),
            "packSize": v.get("quantityDescription") or v.get("quantity"),
            "price": price,
            "priceText": f"₹{price:g}" if price is not None else None,
            "mrp": mrp if (mrp and mrp != price) else None,
            "mrpText": f"₹{mrp:g}" if (mrp and mrp != price) else None,
            "rating": str(rating) if rating is not None else None,
            "ratingCount": str(rating_count) if rating_count is not None else None,
            "image": image_from_variation(v),
            "url": (
                f"https://instamart.in/item/{v['spinId']}" if v.get("spinId")
                else "https://instamart.in/search?query=" + quote(name or "")
            ),
            "inStock": it.get("inStock") is not False,
        }


async def ensure_location(page: Page, loc: Location) -> bool:
    """Set Instamart's delivery location via its own "use my GPS" button.

    The browser context already reports `loc` as the device position, so the
    store resolves its own serviceable address from it. Verified to work:
    Bengaluru vs Hyderabad gave 13 price differences and ~11 products unique
    to each city.
    """
    try:
        await page.goto("https://instamart.in/", wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(6000)
        btn = page.locator("[data-testid='set-gps-button']").first
        if not await btn.count():
            return False
        await btn.click(timeout=15000)
        await page.wait_for_timeout(4500)
        return True
    except Exception:
        return False


async def scrape(
    query: str, timeout_ms: int = 30000, location: Location | None = None
) -> list[dict]:
    async def run(page: Page) -> list[dict]:
        out: dict[str, dict] = {}

        async def on_response(resp: Response) -> None:
            if "/api/instamart/search" not in resp.url:
                return
            try:
                parse(await resp.json(), out)
            except Exception:
                pass

        page.on("response", on_response)

        # Two attempts. Instamart resolves its store from the location step,
        # and under parallel load (all four stores scraping at once) that can
        # land after the search fires — yielding an empty result even though
        # the same query works fine standalone. Re-driving the location step
        # and searching again clears it.
        for attempt in range(2):
            await page.goto(SEARCH_URL(query), wait_until="domcontentloaded",
                            timeout=timeout_ms)
            try:
                await page.wait_for_event(
                    "response",
                    predicate=lambda r: "/api/instamart/search" in r.url,
                    timeout=12000,
                )
            except Exception:
                pass
            await page.wait_for_timeout(2000)
            if out or attempt == 1:
                break
            await ensure_location(page, location or resolve(None))

        return list(out.values())

    return await with_page(
        run, location=location, store_key="instamart", ensure=ensure_location
    )
