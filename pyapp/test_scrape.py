"""CLI: python -m pyapp.test_scrape "Milk"   (port of test-scrape.js)"""
from __future__ import annotations

import asyncio
import sys

from .aggregator import close_browser, compare_all


async def main() -> None:
    query = " ".join(sys.argv[1:]) or "Milk"
    res = await compare_all(query)
    for s in res["stores"]:
        err = f" ERROR: {s['error']}" if s.get("error") else ""
        print(f"\n=== {s['label']} === ok={s['ok']} count={s['count']}{err}")
        for p in s["products"][:4]:
            price = p["price"] if p.get("price") is not None else "?"
            mrp = f" (mrp ₹{p['mrp']:g})" if p.get("mrp") else ""
            img = "y" if p.get("image") else "n"
            print(f"  ₹{price}{mrp}  {p['name']}  [{p.get('packSize') or ''}]  img:{img}")
    await close_browser()


if __name__ == "__main__":
    asyncio.run(main())
