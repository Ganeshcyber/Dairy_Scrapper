# Grocery Price Comparison

A Node.js web app that searches a product across four Indian quick-commerce
stores and compares prices side by side:

- **Zepto** — `zepto.com/search`
- **Blinkit** — `blinkit.com/s`
- **BigBasket** — `bigbasket.com/ps`
- **Instamart** — `instamart.in/search`

## What you get per product
`store, id, name, brand, packSize, price, priceText, mrp, mrpText,
discountPercent, rating, ratingCount, image, url, inStock`.

## How it works

Every store is behind bot protection and renders client-side, so scraping uses
**Playwright** (headless Chromium) with the **stealth** plugin to avoid
"Access Denied" (Akamai) responses — BigBasket blocks plain headless Chromium.

Data is obtained per store in the most reliable way for that site:

| Store | Source | Notes |
|-------|--------|-------|
| Zepto | Rendered DOM | Anchored on stable `data-slot-id` hooks + `/pn/.../pvid/` links (class names are hashed and unstable). |
| Blinkit | API `POST /v1/layout/search` | Clean numeric payload read from each snippet's `cart_item`. |
| BigBasket | API `GET /listing-svc/v2/products` | Reloads once if the first request hits an Akamai block. |
| Instamart | API `POST /api/instamart/search/v2` | Its UI needs a saved address, but the search API returns products anyway. |

Each scraper is intercepted/parsed independently and normalized to one shape.
`scrapers/index.js` runs all four **in parallel** with `Promise.allSettled`, so
one store failing (timeout, layout change, block) never breaks the others — that
store just comes back `ok:false` and the UI shows an error in its column.

Prices are location-dependent; all stores use one delivery location
(`DEFAULT_LOCATION` in `scrapers/browser.js`, currently Bengaluru) so results are
comparable. Change it to target another market.

### Structure
```
server.js                 Express app: /api/compare + serves the frontend (10-min cache)
scrapers/
  browser.js              Shared stealth headless-Chromium singleton + geolocation
  index.js                Parallel aggregator + normalization
  zepto.js                DOM scraper
  blinkit.js              API interceptor
  bigbasket.js            API interceptor (+ Akamai retry)
  instamart.js            API interceptor
public/                   Comparison frontend (index.html, style.css, app.js)
test-scrape.js            CLI: node test-scrape.js "Milk"
```

## Setup
```bash
npm install        # also downloads the Chromium build Playwright needs
```

## Run
```bash
npm start          # open http://localhost:3000
```
`PORT=8080 npm start` to change the port.

## CLI (all stores, JSON summary)
```bash
node test-scrape.js "Milk"
```

## API
`GET /api/compare?query=Milk`
```json
{
  "query": "Milk",
  "scrapedAt": "2026-08-06T07:36:00.000Z",
  "cached": false,
  "stores": [
    { "key": "zepto", "label": "Zepto", "ok": true, "count": 26, "products": [ /* … */ ] },
    { "key": "blinkit", "label": "Blinkit", "ok": true, "count": 36, "products": [ /* … */ ] },
    { "key": "bigbasket", "label": "BigBasket", "ok": true, "count": 40, "products": [ /* … */ ] },
    { "key": "instamart", "label": "Instamart", "ok": true, "count": 32, "products": [ /* … */ ] }
  ]
}
```

## Notes & caveats
- **Selectors / API shapes can break.** These are private endpoints the stores
  can change at any time. If a column starts failing, update that store's module.
- **Location matters.** Catalogue and pricing depend on the delivery location.
- **BigBasket images** are hotlink-protected (`bbassets.com`), so their thumbnails
  may not render in the browser though the data is correct.
- **Matching is by search, not by identical SKU.** Each store returns its own
  ranked results for the query; the app compares the lists, it does not (yet) match
  the *same* product across stores. That would need SKU/EAN/brand+size matching.
- **Be respectful & compliant.** Caching limits load. Automated scraping may be
  restricted by each site's Terms of Service — confirm you have the right to
  extract and use this data for your purpose.
```
