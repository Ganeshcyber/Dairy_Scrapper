"""
Blinkit — https://blinkit.com/s/?q=...
Data source: internal API  POST /v1/layout/search  (a "widgetised" layout).
We load the page in a browser (so location cookies + bot checks are handled)
and capture the JSON responses instead of parsing the obfuscated DOM.

Each product snippet carries a clean numeric payload under
  snippet.data.atc_action.add_to_cart.cart_item
  { product_name, price, mrp, unit, image_url, brand, product_id }

Python port of scrapers/blinkit.js.
"""
from __future__ import annotations

from urllib.parse import quote

from playwright.async_api import Page, Response

from ..browser import with_page
from ..location import Location

SEARCH_URL = lambda q: f"https://blinkit.com/s/?q={quote(q)}"  # noqa: E731


def parse_snippets(json_body, out: dict) -> None:
    snippets = (json_body or {}).get("response", {}).get("snippets")
    if not isinstance(snippets, list):
        return
    for s in snippets:
        d = (s or {}).get("data") or {}
        item = (
            (d.get("atc_action") or {}).get("add_to_cart", {}).get("cart_item")
            or (d.get("rfc_action") or {}).get("remove_from_cart", {}).get("cart_item")
        )
        if not item or not item.get("product_name"):
            continue
        pid = str(item.get("product_id"))
        if pid in out:
            continue
        price = item.get("price") if isinstance(item.get("price"), (int, float)) else None
        mrp = item.get("mrp") if isinstance(item.get("mrp"), (int, float)) else None
        inventory = item.get("inventory")
        out[pid] = {
            "store": "Blinkit",
            "id": pid,
            "name": item.get("product_name"),
            "brand": item.get("brand") or (d.get("brand_name") or {}).get("text"),
            "packSize": item.get("unit") or (d.get("variant") or {}).get("text"),
            "price": price,
            "priceText": f"₹{price}" if price is not None
                         else (d.get("normal_price") or {}).get("text"),
            "mrp": mrp if (mrp and mrp != price) else None,
            "mrpText": f"₹{mrp}" if (mrp and mrp != price) else None,
            "rating": None,
            "ratingCount": None,
            "image": item.get("image_url") or (d.get("image") or {}).get("url"),
            "url": f"https://blinkit.com/prn/x/prid/{pid}",
            "inStock": True if inventory is None else inventory > 0,
        }


async def scrape(
    query: str, timeout_ms: int = 30000, location: Location | None = None
) -> list[dict]:
    async def run(page: Page) -> list[dict]:
        out: dict[str, dict] = {}

        async def on_response(resp: Response) -> None:
            if "/v1/layout/search" not in resp.url:
                return
            try:
                parse_snippets(await resp.json(), out)
            except Exception:
                pass  # non-JSON / partial

        page.on("response", on_response)

        await page.goto(SEARCH_URL(query), wait_until="domcontentloaded", timeout=timeout_ms)
        try:
            await page.wait_for_event(
                "response",
                predicate=lambda r: "/v1/layout/search" in r.url,
                timeout=12000,
            )
        except Exception:
            pass  # fall through
        await page.wait_for_timeout(1500)
        await page.mouse.wheel(0, 5000)  # trigger next page
        await page.wait_for_timeout(2500)

        return list(out.values())

    return await with_page(run, location=location, store_key="blinkit")
