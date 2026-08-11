/**
 * Instamart — https://instamart.in/search?query=...
 * Data source: internal API  POST /api/instamart/search/v2
 * NOTE: Instamart's *UI* refuses to render without a chosen address ("Something
 * went wrong"), but its search API still returns products, so we intercept the
 * JSON directly.
 *
 * Response shape (Swiggy "gandalf" widgets):
 *   data.cards[].card.card.gridElements.infoWithStyle.items[]
 *   item { displayName, brand, variations[] { quantityDescription, price{...}, images[] } }
 */
import { withPage } from './browser.js';

const SEARCH_URL = (q) => `https://instamart.in/search?custom_back=true&query=${encodeURIComponent(q)}`;
const IMG_BASE = 'https://media-assets.swiggy.com/swiggy/image/upload/fl_lossy,f_auto,q_auto,h_300/';

// Recursively collect every object that looks like a product item.
function collectItems(node, acc) {
  if (!node || typeof node !== 'object') return;
  if (Array.isArray(node)) { for (const n of node) collectItems(n, acc); return; }
  if (Array.isArray(node.items)) {
    for (const it of node.items) if (it && (it.displayName || it.brand) && it.variations) acc.push(it);
  }
  for (const k of Object.keys(node)) {
    if (k === 'items') continue;
    const v = node[k];
    if (v && typeof v === 'object') collectItems(v, acc);
  }
}

const numOrNull = (v) => (v == null || v === '' ? null : Number(v));

// Swiggy prices are nested money objects: { currencyCode, units: "96", nanos }
function moneyToNumber(m) {
  if (m == null) return null;
  if (typeof m === 'number' || typeof m === 'string') return numOrNull(m);
  if (typeof m.units !== 'undefined') return numOrNull(m.units) + (m.nanos ? m.nanos / 1e9 : 0);
  return null;
}

function priceFromVariation(v) {
  const p = v?.price || {};
  return { price: moneyToNumber(p.offerPrice ?? p.storePrice), mrp: moneyToNumber(p.mrp) };
}

function imageFromVariation(v) {
  const id = (Array.isArray(v?.imageIds) && v.imageIds[0]) || (Array.isArray(v?.images) && v.images[0]) || null;
  if (!id) return null;
  return /^https?:\/\//.test(id) ? id : IMG_BASE + id;
}

function ratingFromVariation(v) {
  const r = v?.rating;
  if (!r) return { rating: null, ratingCount: null };
  return { rating: r.value ?? r.rating ?? null, ratingCount: r.totalRatings ?? r.count ?? null };
}

function parse(json, out) {
  const acc = [];
  collectItems(json?.data ?? json, acc);
  for (const it of acc) {
    const v = Array.isArray(it.variations) ? it.variations[0] : null;
    if (!v) continue;
    const id = String(v.skuId || v.spinId || it.productId || it.displayName);
    if (out.has(id)) continue;
    const { price, mrp } = priceFromVariation(v);
    const { rating, ratingCount } = ratingFromVariation(v);
    out.set(id, {
      store: 'Instamart',
      id,
      name: it.displayName || v.displayName || null,
      brand: it.brand || v.brandName || null,
      packSize: v.quantityDescription || v.quantity || null,
      price,
      priceText: price != null ? `₹${price}` : null,
      mrp: mrp && mrp !== price ? mrp : null,
      mrpText: mrp && mrp !== price ? `₹${mrp}` : null,
      rating: rating != null ? String(rating) : null,
      ratingCount: ratingCount != null ? String(ratingCount) : null,
      image: imageFromVariation(v),
      url: v.spinId ? `https://instamart.in/item/${v.spinId}` : 'https://instamart.in/search?query=' + encodeURIComponent(it.displayName || ''),
      inStock: it.inStock !== false,
    });
  }
}

export async function scrape(query, { timeoutMs = 30000 } = {}) {
  return withPage(async (page) => {
    const out = new Map();
    page.on('response', async (resp) => {
      if (!resp.url().includes('/api/instamart/search')) return;
      try { parse(await resp.json(), out); } catch { /* ignore */ }
    });

    await page.goto(SEARCH_URL(query), { waitUntil: 'domcontentloaded', timeout: timeoutMs });
    try {
      await page.waitForResponse((r) => r.url().includes('/api/instamart/search'), { timeout: 12000 });
    } catch { /* fall through */ }
    await page.waitForTimeout(2000);

    return Array.from(out.values());
  });
}
