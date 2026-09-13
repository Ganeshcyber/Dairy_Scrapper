"""
BigBasket — https://www.bigbasket.com/ps/?q=...
Data source: internal API  GET /listing-svc/v2/products?type=ps&slug=<q>
Products live at  tabs[].product_info.products[]  with a clean structure:
  desc, brand.name, w (weight), pricing.discount.{mrp, prim_price.sp},
  images[].l, rating_info.{avg_rating, rating_count}, absolute_url

Python port of scrapers/bigbasket.js.
"""
from __future__ import annotations

from urllib.parse import quote

from playwright.async_api import Page, Response

from ..browser import with_page
from ..location import Location

SEARCH_URL = lambda q: f"https://www.bigbasket.com/ps/?q={quote(q)}&nc=as"  # noqa: E731


def _num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_products(json_body, out: dict) -> None:
    tabs = (json_body or {}).get("tabs")
    if not isinstance(tabs, list):
        return
    for tab in tabs:
        products = ((tab or {}).get("product_info") or {}).get("products")
        if not isinstance(products, list):
            continue
        for p in products:
            pid = str(p.get("id"))
            if pid in out:
                continue
            disc = ((p.get("pricing") or {}).get("discount")) or {}
            price = _num((disc.get("prim_price") or {}).get("sp"))
            mrp = _num(disc.get("mrp"))
            img = (p.get("images") or [{}])[0]
            rating_info = p.get("rating_info") or {}
            rating_count = rating_info.get("rating_count")
            out[pid] = {
                "store": "BigBasket",
                "id": pid,
                "name": p.get("desc"),
                "brand": (p.get("brand") or {}).get("name"),
                "packSize": " - ".join([x for x in (p.get("w"), p.get("pack_desc")) if x]) or None,
                "price": price,
                "priceText": f"₹{price:g}" if price is not None else None,
                "mrp": mrp if (mrp and mrp != price) else None,
                "mrpText": f"₹{mrp:g}" if (mrp and mrp != price) else None,
                "rating": rating_info.get("avg_rating") or None,
                "ratingCount": str(rating_count) if rating_count is not None else None,
                "image": img.get("l") or img.get("m") or img.get("s"),
                "url": ("https://www.bigbasket.com" + p["absolute_url"]) if p.get("absolute_url") else None,
                "inStock": (p.get("availability") or {}).get("avail_status") == "001",
            }


def _is_products_api(url: str) -> bool:
    return "/listing-svc/v2/products" in url


async def scrape(
    query: str, timeout_ms: int = 30000, location: Location | None = None
) -> list[dict]:
    async def run(page: Page) -> list[dict]:
        out: dict[str, dict] = {}

        async def on_response(resp: Response) -> None:
            if not _is_products_api(resp.url) or not resp.ok:
                return
            try:
                parse_products(await resp.json(), out)
            except Exception:
                pass

        page.on("response", on_response)

        # Up to 2 attempts — Akamai occasionally serves "Access Denied" to a fresh
        # headless session; a reload after the JS challenge usually succeeds.
        for attempt in range(2):
            if attempt == 0:
                await page.goto(SEARCH_URL(query), wait_until="domcontentloaded", timeout=timeout_ms)
            else:
                await page.reload(wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                await page.wait_for_event(
                    "response",
                    predicate=lambda r: _is_products_api(r.url) and r.ok,
                    timeout=12000,
                )
            except Exception:
                pass  # fall through to check
            await page.wait_for_timeout(1200)
            await page.mouse.wheel(0, 5000)
            await page.wait_for_timeout(1500)
            if out:
                break

        return list(out.values())

    return await with_page(run, location=location, store_key="bigbasket")
