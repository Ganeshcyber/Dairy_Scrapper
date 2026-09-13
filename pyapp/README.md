# Python port of the Grocery Price Comparison app

A line-for-line port of the Node app in the repo root. Same four stores, same
normalized product shape, same `/api/compare` contract — so it serves the
**existing `public/` frontend unchanged**.

## Run

```bash
python -m venv .venv
.venv/Scripts/activate          # Windows;  source .venv/bin/activate on Unix
pip install -r pyapp/requirements.txt
python -m playwright install chromium
python -m pyapp.server          # http://localhost:3100
```

CLI, same as `node test-scrape.js`:

```bash
python -m pyapp.test_scrape "Milk"
```

`PORT=8080 python -m pyapp.server` to change the port.

## File map

| Node | Python |
|------|--------|
| `server.js` | `pyapp/server.py` (FastAPI + uvicorn) |
| `scrapers/index.js` | `pyapp/aggregator.py` |
| `scrapers/browser.js` | `pyapp/browser.py` |
| `scrapers/{zepto,blinkit,bigbasket,instamart}.js` | `pyapp/stores/*.py` |
| `test-scrape.js` | `pyapp/test_scrape.py` |
| `public/` | *(shared — not duplicated)* |

`Promise.allSettled` → `asyncio.gather(..., return_exceptions=True)`;
`page.on('response')` → the same, with async handlers; the in-memory 10-minute
cache and single-flight dedupe carry over as a dict + `asyncio.Task` map.

## Two deliberate divergences from the Node original

**1. `channel="chromium"` at launch (`browser.py`).** Not cosmetic — it is what
makes BigBasket work. Since Playwright ~1.49 a bare `headless=True` launch runs
the *headless shell* build, which Akamai fingerprints and answers with
`Access Denied`; every BigBasket request comes back 403. Measured directly:

```
channel=default (headless shell)   title='Access Denied'   listing-svc hits=[]
channel="chromium"                 title=''                listing-svc hits=[200]
```

The Node app never hit this because its `playwright@1.47` predates the switch.
The port falls back to a plain launch if the channel isn't installed.

**2. Zepto reads the API, not the DOM (`stores/zepto.py`).** `scrapers/zepto.js`
waits on `a[href*="/pn/"] [data-slot-id="ProductName"]`, which is unreliable —
it timed out on a verification run here. This port intercepts Zepto's BFF search
API (`bff-gateway.zepto.com/user-search-service`) instead and converts the paise
money fields to rupees.

## Delivery location

The header box accepts an **Indian 6-digit PIN code** (`500032`) or **any place
name worldwide** (`Gachibowli Hyderabad`, `Brooklyn`, `Shibuya Tokyo`), with the
8 preset cities kept as quick picks.

| Endpoint | Purpose |
|----------|---------|
| `GET /api/geocode?q=500032` | place / PIN lookup |
| `GET /api/compare?query=Milk&loc=17.44,78.35&label=...&pin=500032` | compare at that location |
| `GET /api/locations` | the preset quick picks |

Geocoding is **OpenStreetMap Nominatim** — free, open, no API key, no account.
Its usage policy is respected in code, not just assumed: an identifying
User-Agent, a 1.1s rate limiter shared across callers, an in-memory cache, and
a 450 ms debounce in the UI. A bare 6-digit query is sent as `postalcode=` with
`countrycodes=in`, which resolves exactly — verified for 500032, 560001,
400001, 110001, 600001 and 411001.

The location is part of the cache key, so Hyderabad is never served
Bengaluru's cached rows.

**Any location works with no setup.** The first search at a new PIN drives the
store's own location flow inside a fresh profile automatically; later searches
reuse it. Cold start is ~15-25 s, warm ~14 s.

Measured, PIN 560001 (Bengaluru) vs 500032 (Hyderabad), from a wiped
`profiles/`:

```
  zepto       differs  12/31   Godrej Jersey Full Cream   ₹35 -> ₹43
  blinkit     differs   9/22   Nandini Goodlife Toned     ₹36 -> ₹70
  instamart   differs  11/19   Arokya Full Cream Milk     ₹36 -> ₹43
  bigbasket   differs   0/29   (needs a signed-in account)
```

**Not every store can be steered, and the app says which.** Each store in the
response carries a `location` block with `mode`:

| mode | meaning |
|------|---------|
| `forced` | steered from code via request headers — verified to change prices |
| `profile` | a saved delivery address from `setup_location` |
| `default` | **the store ignored the requested city; these prices are not local** |

Measured, per store — **3 of 4 now return genuinely local prices**:

| Store | How | BLR vs HYD |
|-------|-----|-----------|
| **Blinkit** | `forced` — `lat`/`lon` request headers + `gr_1_*` cookies, every scrape | 10 of 25 shared products reprice |
| **Zepto** | `profile` — its address picker driven automatically, saved to a profile | 13 of 27 reprice; different `store_id` per city |
| **Instamart** | `profile` — its own "use my GPS" button, saved to a profile | 11 of 18 reprice |
| BigBasket | `default` — **not automatable anonymously** | 0 of 29 — identical catalogue |

Blinkit was also found to *ignore* the geolocation permission and default to
Gurugram (`lat: 28.413333`), which is why the Node app's `DEFAULT_LOCATION`
never had any effect on it.

### Why BigBasket is still `default`

Every anonymous lever was tried and measured; all returned the same 29-product
catalogue with zero price differences:

* `_bb_pin_code` + `_bb_locSrc` cookies
* `_bb_cid` (city id) swept 1-7
* the `/cl/<city>/` footer city URLs — `_bb_cid` stayed `1` regardless

BigBasket only honours an address saved on a **signed-in account**, so it needs
a human. Creating accounts is not something this tool does.

### Setup

```bash
python -m pyapp.setup_location                      # status table
python -m pyapp.setup_location auto hyderabad       # zepto + instamart, headless, ~40s
python -m pyapp.setup_location bigbasket hyderabad  # opens a window: sign in, set address, close
python -m pyapp.setup_location all hyderabad        # auto ones, then bigbasket
```

The automatic ones need no interaction. Profiles land in
`profiles/<store>/<city>/` and every later scrape for that city reuses them.

Until a store is set up it shows an amber badge saying its prices are not for
the selected city. That is deliberate: a location picker that silently returned
the wrong city's prices would be worse than none.

## Verified parity

`python -m pyapp.test_scrape "Milk"` vs `node test-scrape.js "Milk"`, same run:

| Store | Node | Python |
|-------|------|--------|
| Zepto | 48 | 48 |
| Blinkit | 36 | 36 |
| BigBasket | 40 | 40 |
| Instamart | 33 | 33 |

Same products, same prices. The web UI renders 157 products across 4/4 stores
with the lowest-price banner and per-column best-price ribbons intact.
