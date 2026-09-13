"""
Zepto — https://www.zepto.com/search?query=...
Data source: internal API  GET bff-gateway.zepto.com/user-search-service/api/v3/search

DIVERGES FROM THE NODE ORIGINAL. scrapers/zepto.js scraped the rendered DOM via
`a[href*="/pn/"] [data-slot-id="ProductName"]`; that hook no longer exists and
the Node scraper times out on every query. Zepto's BFF search API returns the
same catalogue with real numeric fields, so this port intercepts the JSON.

Schema (observed 2025):
    ...productResponse
        product.name / product.brand
        productVariant.mrp                  — PAISE (₹85 = 8500)
        productVariant.formattedPacksize    — "1 pack (1 L)"
        discountedSellingPrice              — PAISE
        outOfStock                          — bool
        productVariant.id                   — variant UUID
All money fields are in paise — divide by 100.
"""
from __future__ import annotations

import re
from urllib.parse import quote

from playwright.async_api import Page, Response

from ..browser import with_page
from ..location import Location

BASE_URL = "https://www.zepto.com"
SEARCH_URL = lambda q: f"{BASE_URL}/search?query={quote(q)}"  # noqa: E731


def _is_search_api(url: str) -> bool:
    return "bff-gateway.zepto.com" in url or "user-search-service" in url


def _paise_to_rupees(v):
    """Zepto quotes money in paise. Values already in rupees are left alone."""
    if v is None:
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return round(n / 100.0, 2) if n >= 100 else n


def walk_dicts(obj):
    """Yield every dict in a nested JSON body, wrapper-shape agnostic."""
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk_dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_dicts(v)


def parse(json_body, out: dict) -> None:
    for d in walk_dicts(json_body):
        prod = d.get("product")
        var = d.get("productVariant")
        if not (isinstance(prod, dict) and isinstance(var, dict)):
            continue

        name = str(prod.get("name") or "").strip()
        if not name:
            continue

        mrp = _paise_to_rupees(var.get("mrp"))
        price = _paise_to_rupees(d.get("discountedSellingPrice")) or _paise_to_rupees(
            d.get("sellingPrice")
        )
        if price is None and mrp is not None:
            price = mrp
        if mrp is None and price is not None:
            mrp = price
        if mrp is None and price is None:
            continue

        pid = str(var.get("id") or d.get("id") or "").strip()
        if not pid or pid in out:
            continue

        slug = (
            d.get("urlSlug") or d.get("slug")
            or prod.get("urlSlug") or prod.get("slug") or prod.get("urlKey") or ""
        )
        if not slug:
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")

        images = prod.get("images") or var.get("images") or []
        image = None
        if isinstance(images, list) and images:
            first = images[0]
            image = first.get("path") if isinstance(first, dict) else first
            if image and not str(image).startswith("http"):
                image = "https://cdn.zeptonow.com/production/" + str(image).lstrip("/")

        out_of_stock = d.get("outOfStock")
        out[pid] = {
            "store": "Zepto",
            "id": pid,
            "name": name,
            "brand": (str(prod.get("brand")).strip() or None) if prod.get("brand") else None,
            "packSize": str(var.get("formattedPacksize") or "").strip() or None,
            "price": price,
            "priceText": f"₹{price:g}" if price is not None else None,
            "mrp": mrp if (mrp and mrp != price) else None,
            "mrpText": f"₹{mrp:g}" if (mrp and mrp != price) else None,
            "rating": None,
            "ratingCount": None,
            "image": image,
            "url": f"{BASE_URL}/pn/{str(slug).lstrip('/')}/pvid/{pid}",
            "inStock": (not out_of_stock) if isinstance(out_of_stock, bool) else True,
        }


async def ensure_location(page: Page, loc: Location) -> bool:
    """Pick a delivery address in Zepto's own modal.

    Zepto keys its catalogue off a server-resolved `store_id`; the geolocation
    permission does not move it (the UUID was byte-identical across cities).
    Driving the address picker does: Bengaluru and Hyderabad resolve to
    different store_ids and 7 of 14 shared products change price.
    """
    # A PIN code is the most precise thing Zepto's address box accepts; the
    # label ("500032 · Hyderabad, Telangana, India") confuses its matcher.
    area = loc.pincode or loc.label.split("·")[-1].strip()
    try:
        await page.goto(BASE_URL + "/", wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(4000)
        await page.get_by_text("Select Location", exact=False).first.click(timeout=15000)
        await page.wait_for_timeout(2000)
        box = page.locator("input[placeholder*='Search a new address' i]").first
        await box.click()
        await box.type(area, delay=80)
        await page.wait_for_timeout(3500)
        # data-testid is the only stable hook — class names are hashed.
        items = page.locator("[data-testid='address-search-item']")
        if not await items.count():
            return False
        await items.first.click(timeout=15000)
        await page.wait_for_timeout(3000)
        for label in ("Confirm & Continue", "Confirm Location", "Confirm", "Continue"):
            try:
                b = page.get_by_text(label, exact=False).first
                if await b.count() and await b.is_visible():
                    await b.click(timeout=5000)
                    await page.wait_for_timeout(2500)
                    break
            except Exception:
                pass
        return True
    except Exception:
        return False


async def scrape(
    query: str, timeout_ms: int = 30000, location: Location | None = None
) -> list[dict]:
    async def run(page: Page) -> list[dict]:
        out: dict[str, dict] = {}

        async def on_response(resp: Response) -> None:
            if not _is_search_api(resp.url):
                return
            try:
                parse(await resp.json(), out)
            except Exception:
                pass

        page.on("response", on_response)

        await page.goto(SEARCH_URL(query), wait_until="domcontentloaded", timeout=timeout_ms)
        try:
            await page.wait_for_event(
                "response", predicate=lambda r: _is_search_api(r.url), timeout=12000
            )
        except Exception:
            pass
        await page.wait_for_timeout(1500)
        for _ in range(2):
            await page.mouse.wheel(0, 4000)
            await page.wait_for_timeout(1000)

        return list(out.values())

    return await with_page(
        run, location=location, store_key="zepto", ensure=ensure_location
    )
