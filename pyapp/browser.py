"""
pyapp/browser.py
----------------
Shared headless-Chromium plumbing for every store scraper.

Two context modes:

  * **Shared browser + fresh context** (default). Fast, isolated cookies.
  * **Persistent profile**, used when `profiles/<store>/<location-slug>/` exists.
    Grocery sites gate their catalogue on a delivery address held in
    session/cookies — the geolocation permission alone does not move it for
    BigBasket, Zepto or Instamart. A profile created once by
    `python -m pyapp.setup_location <store> <city>` carries that address into
    every later run.

Python port of scrapers/browser.js, plus the location work it never had.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable, TypeVar

from playwright.async_api import Browser, BrowserContext, Page, async_playwright

from .location import ENSURE_EVERY_RUN, Location, cookies_for, headers_for, resolve

try:  # playwright-stealth is optional; the app degrades rather than dies.
    from playwright_stealth import Stealth  # type: ignore

    _STEALTH: Any = Stealth()
except Exception:  # pragma: no cover
    _STEALTH = None

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

PROFILE_ROOT = Path(__file__).resolve().parent.parent / "profiles"

T = TypeVar("T")

_playwright = None
_browser: Browser | None = None
# Guards the lazy singletons: four scrapers start concurrently and would
# otherwise each launch their own Chromium.
_lock = asyncio.Lock()

# channel="chromium" is load-bearing. From Playwright ~1.49 a bare headless
# launch runs the *headless shell* build, which Akamai fingerprints and answers
# with "Access Denied" — BigBasket 403s on every request. Measured:
#   headless shell    -> title='Access Denied', 0 API hits
#   channel=chromium  -> listing-svc 200
_LAUNCH_ARGS = ["--no-sandbox", "--disable-blink-features=AutomationControlled"]


def _context_kwargs(loc: Location) -> dict:
    return dict(
        user_agent=USER_AGENT,
        viewport={"width": 1366, "height": 900},
        locale="en-IN",
        timezone_id="Asia/Kolkata",
        geolocation=loc.as_geolocation(),
        permissions=["geolocation"],
    )


async def get_browser() -> Browser:
    global _playwright, _browser
    async with _lock:
        if _browser is None:
            if _playwright is None:
                _playwright = await async_playwright().start()
            try:
                _browser = await _playwright.chromium.launch(
                    channel="chromium", headless=True, args=_LAUNCH_ARGS
                )
            except Exception:
                _browser = await _playwright.chromium.launch(
                    headless=True, args=_LAUNCH_ARGS
                )
        return _browser


def profile_dir(store_key: str, loc: Location) -> Path:
    return PROFILE_ROOT / store_key / loc.slug


def has_profile(store_key: str, loc: Location) -> bool:
    """True when setup_location has saved an address for this store+location."""
    d = profile_dir(store_key, loc)
    return d.is_dir() and any(d.iterdir())


async def _apply_location(ctx: BrowserContext, store_key: str, loc: Location) -> None:
    """Apply the knobs that actually steer this store (see location.py)."""
    cookies = cookies_for(store_key, loc)
    if cookies:
        try:
            await ctx.add_cookies(cookies)
        except Exception:
            pass
    headers = headers_for(store_key, loc)
    if headers:
        try:
            await ctx.set_extra_http_headers(headers)
        except Exception:
            pass
    if _STEALTH is not None:
        try:
            await _STEALTH.apply_stealth_async(ctx)
        except Exception:
            pass


async def new_context(
    location: Location | dict | str | None = None, store_key: str = ""
) -> BrowserContext:
    """Isolated context for `store_key` at `location`. Caller must close it."""
    loc = location if isinstance(location, Location) else resolve(
        location if not isinstance(location, dict) else
        f"{location.get('latitude')},{location.get('longitude')}"
    )
    browser = await get_browser()
    ctx = await browser.new_context(**_context_kwargs(loc))
    await _apply_location(ctx, store_key, loc)
    return ctx


@asynccontextmanager
async def store_context(
    store_key: str, loc: Location, headless: bool = True, force_profile: bool = False
) -> AsyncIterator[tuple[BrowserContext, bool]]:
    """Yield (context, used_profile). Uses a saved profile when one exists.

    `force_profile` is for setup: the profile directory is empty until Chromium
    writes into it, so has_profile() is still False on the very run that is
    meant to create it. Without this the setup ran in a throwaway context and
    saved nothing.
    """
    global _playwright
    if force_profile or has_profile(store_key, loc):
        async with _lock:
            if _playwright is None:
                _playwright = await async_playwright().start()
        pdir = profile_dir(store_key, loc)
        pdir.mkdir(parents=True, exist_ok=True)
        kwargs = dict(
            user_data_dir=str(pdir), headless=headless,
            args=_LAUNCH_ARGS, **_context_kwargs(loc),
        )
        try:
            ctx = await _playwright.chromium.launch_persistent_context(
                channel="chromium", **kwargs
            )
        except Exception:
            ctx = await _playwright.chromium.launch_persistent_context(**kwargs)
        await _apply_location(ctx, store_key, loc)
        try:
            yield ctx, True
        finally:
            try:
                await ctx.close()
            except Exception:
                pass
    else:
        ctx = await new_context(loc, store_key)
        try:
            yield ctx, False
        finally:
            try:
                await ctx.close()
            except Exception:
                pass


async def with_page(
    fn: Callable[[Page], Awaitable[T]],
    location: Location | None = None,
    store_key: str = "",
    ensure: Callable[[Page, Location], Awaitable[bool]] | None = None,
) -> T:
    """Run fn(page) in a context for this store+location, always cleaned up.

    When `ensure` is given and no profile exists yet for this store+location,
    the store's own address flow is driven once inside a persistent profile,
    so the very first search at a new PIN code already returns local prices
    and every later one reuses the saved profile.
    """
    loc = location if isinstance(location, Location) else resolve(None)
    always = store_key in ENSURE_EVERY_RUN
    first_time = ensure is not None and (always or not has_profile(store_key, loc))
    if first_time:
        profile_dir(store_key, loc).mkdir(parents=True, exist_ok=True)

    async with store_context(
        store_key, loc, force_profile=first_time
    ) as (ctx, _used_profile):
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        if first_time:
            try:
                await ensure(page, loc)
            except Exception:
                pass  # fall through and scrape with whatever the store defaults to
        return await fn(page)


async def close_browser() -> None:
    global _playwright, _browser
    async with _lock:
        if _browser is not None:
            try:
                await _browser.close()
            except Exception:
                pass
            _browser = None
        if _playwright is not None:
            try:
                await _playwright.stop()
            except Exception:
                pass
            _playwright = None
