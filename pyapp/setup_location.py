"""
Delivery-address setup, per store, per city.

Most of this is now automatic. Measured, per store:

  Blinkit    steered from code every scrape (lat/lon headers) — no setup needed.
  Zepto      its address picker is driven programmatically; different cities
             resolve to different store_ids and 7/14 shared products reprice.
  Instamart  its own "use my GPS" button resolves our reported position;
             13 price differences between Bengaluru and Hyderabad.
  BigBasket  NOT automatable anonymously. City cookies (_bb_cid 1-7),
             _bb_pin_code and /cl/<city>/ URLs all return a byte-identical
             29-product catalogue. It needs a signed-in account with a saved
             address, so this tool opens a window and lets you do it.

Usage:
    python -m pyapp.setup_location                      # status
    python -m pyapp.setup_location auto hyderabad       # zepto + instamart, headless
    python -m pyapp.setup_location bigbasket hyderabad  # opens a window for you
    python -m pyapp.setup_location all hyderabad        # auto ones, then bigbasket
"""
from __future__ import annotations

import asyncio
import sys

from .browser import close_browser, has_profile, profile_dir, store_context
from .location import PRESETS, PROGRAMMATIC_STORES, resolve
from .stores import instamart, zepto

HOME = {
    "zepto": "https://www.zepto.com/",
    "blinkit": "https://blinkit.com/",
    "bigbasket": "https://www.bigbasket.com/",
    "instamart": "https://instamart.in/",
}
AUTO = {"zepto": zepto, "instamart": instamart}   # have ensure_location()
MANUAL = ["bigbasket"]                            # needs a human + login
ALL = list(HOME)


def print_status() -> None:
    print("\nDelivery-location status\n" + "=" * 64)
    for city in PRESETS:
        loc = resolve(city)
        marks = []
        for s in ALL:
            if has_profile(s, loc):
                marks.append(f"{s}=profile")
            elif s in PROGRAMMATIC_STORES:
                marks.append(f"{s}=forced")
            else:
                marks.append(f"{s}=DEFAULT")
        if any("profile" in m for m in marks) or city == "bengaluru":
            print(f"  {loc.label:<12} {'  '.join(marks)}")
    print("\n  forced  = steered from code on every scrape")
    print("  profile = saved address, real prices for that city")
    print("  DEFAULT = store's own default — prices NOT for the city you asked for")
    print("\n  Automatic:  python -m pyapp.setup_location auto <city>")
    print("  BigBasket:  python -m pyapp.setup_location bigbasket <city>  (opens a window)\n")


async def setup_auto(store: str, city: str) -> bool:
    """Drive the store's own location UI inside a persistent profile."""
    loc = resolve(city)
    pdir = profile_dir(store, loc)
    pdir.mkdir(parents=True, exist_ok=True)  # makes store_context pick the profile
    mod = AUTO[store]
    print(f"  {store} @ {loc.label} ... ", end="", flush=True)
    async with store_context(store, loc, headless=True, force_profile=True) as (ctx, _):
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        ok = await mod.ensure_location(page, loc)
    print("OK" if ok else "FAILED (left as default)")
    return ok


async def setup_manual(store: str, city: str) -> None:
    loc = resolve(city)
    pdir = profile_dir(store, loc)
    pdir.mkdir(parents=True, exist_ok=True)
    print(f"\n=== {store} @ {loc.label} (manual) ===")
    print(f"  profile: {pdir}")
    print("  BigBasket only honours an address saved on a signed-in account —")
    print("  cookies and city URLs were measured to have no effect.")
    print("  A window will open: sign in, set the delivery address, wait for")
    print("  products to load, then CLOSE THE WINDOW to save.\n")
    async with store_context(store, loc, headless=False, force_profile=True) as (ctx, _):
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(HOME[store], wait_until="domcontentloaded", timeout=60000)
        try:
            await page.wait_for_event("close", timeout=600_000)
        except Exception:
            pass
    print(f"  saved -> {pdir}")


async def main() -> None:
    args = sys.argv[1:]
    if not args:
        print_status()
        return
    target = args[0].lower()
    city = (args[1] if len(args) > 1 else "bengaluru").lower()
    if city not in PRESETS:
        print(f"Unknown city {city!r}. Known: {', '.join(PRESETS)}")
        return

    try:
        if target in ("auto", "all"):
            print(f"\nSetting up automatable stores for {resolve(city).label}:")
            for s in AUTO:
                await setup_auto(s, city)
            if target == "all":
                for s in MANUAL:
                    await setup_manual(s, city)
        elif target in AUTO:
            await setup_auto(target, city)
        elif target in MANUAL:
            await setup_manual(target, city)
        elif target in PROGRAMMATIC_STORES:
            print(f"{target} needs no setup — it is forced from code on every scrape.")
        else:
            print(f"Unknown store {target!r}. Known: {', '.join(ALL)}, auto, all")
    finally:
        await close_browser()
    print()
    print_status()


if __name__ == "__main__":
    asyncio.run(main())
