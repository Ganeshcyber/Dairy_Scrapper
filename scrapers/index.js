/**
 * scrapers/index.js
 * -----------------
 * Runs every store scraper in parallel and returns a normalized, per-store
 * result set. One store failing (timeout, layout change, blocked) never breaks
 * the others — its entry just carries ok:false + an error message.
 */
import * as zepto from './zepto.js';
import * as blinkit from './blinkit.js';
import * as bigbasket from './bigbasket.js';
import * as instamart from './instamart.js';
import { closeBrowser } from './browser.js';

export { closeBrowser };

const STORES = [
  { key: 'zepto', label: 'Zepto', mod: zepto },
  { key: 'blinkit', label: 'Blinkit', mod: blinkit },
  { key: 'bigbasket', label: 'BigBasket', mod: bigbasket },
  { key: 'instamart', label: 'Instamart', mod: instamart },
];

function finalizeProducts(products) {
  return products
    .filter((p) => p && p.name)
    .map((p) => {
      const discountPercent =
        p.mrp && p.price && p.mrp > p.price ? Math.round(((p.mrp - p.price) / p.mrp) * 100) : null;
      return { ...p, discountPercent };
    })
    // cheapest first (nulls last)
    .sort((a, b) => (a.price ?? Infinity) - (b.price ?? Infinity));
}

/**
 * @param {string} query
 * @returns {Promise<{query, scrapedAt, stores: Array<{key,label,ok,count,products,error?}>}>}
 */
export async function compareAll(query, opts = {}) {
  const settled = await Promise.allSettled(
    STORES.map((s) => s.mod.scrape(query, opts))
  );

  const stores = STORES.map((s, i) => {
    const r = settled[i];
    if (r.status === 'fulfilled') {
      const products = finalizeProducts(r.value);
      return { key: s.key, label: s.label, ok: true, count: products.length, products };
    }
    return {
      key: s.key,
      label: s.label,
      ok: false,
      count: 0,
      products: [],
      error: String(r.reason?.message || r.reason),
    };
  });

  return { query, scrapedAt: new Date().toISOString(), stores };
}
