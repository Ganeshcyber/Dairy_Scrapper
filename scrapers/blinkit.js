/**
 * Blinkit — https://blinkit.com/s/?q=...
 * Data source: internal API  POST /v1/layout/search  (a "widgetised" layout).
 * We load the page in a browser (so location cookies + bot checks are handled)
 * and capture the JSON responses instead of parsing the obfuscated DOM.
 *
 * Each product snippet carries a clean numeric payload under
 *   snippet.data.atc_action.add_to_cart.cart_item  { product_name, price, mrp, unit, image_url, brand, product_id }
 */
import { withPage } from './browser.js';

const SEARCH_URL = (q) => `https://blinkit.com/s/?q=${encodeURIComponent(q)}`;

function parseSnippets(json, out) {
  const snippets = json?.response?.snippets;
  if (!Array.isArray(snippets)) return;
  for (const s of snippets) {
    const d = s?.data;
    const item = d?.atc_action?.add_to_cart?.cart_item || d?.rfc_action?.remove_from_cart?.cart_item;
    if (!item || !item.product_name) continue;
    const id = String(item.product_id);
    if (out.has(id)) continue;
    const price = typeof item.price === 'number' ? item.price : null;
    const mrp = typeof item.mrp === 'number' ? item.mrp : null;
    out.set(id, {
      store: 'Blinkit',
      id,
      name: item.product_name,
      brand: item.brand || d?.brand_name?.text || null,
      packSize: item.unit || d?.variant?.text || null,
      price,
      priceText: price != null ? `₹${price}` : d?.normal_price?.text || null,
      mrp: mrp && mrp !== price ? mrp : null,
      mrpText: mrp && mrp !== price ? `₹${mrp}` : null,
      rating: null,
      ratingCount: null,
      image: item.image_url || d?.image?.url || null,
      url: `https://blinkit.com/prn/x/prid/${id}`,
      inStock: item.inventory == null ? true : item.inventory > 0,
    });
  }
}

export async function scrape(query, { timeoutMs = 30000 } = {}) {
  return withPage(async (page) => {
    const out = new Map();
    page.on('response', async (resp) => {
      if (!resp.url().includes('/v1/layout/search')) return;
      try { parseSnippets(await resp.json(), out); } catch { /* non-JSON / partial */ }
    });

    await page.goto(SEARCH_URL(query), { waitUntil: 'domcontentloaded', timeout: timeoutMs });
    try {
      await page.waitForResponse((r) => r.url().includes('/v1/layout/search'), { timeout: 12000 });
    } catch { /* fall through */ }
    await page.waitForTimeout(1500);
    await page.mouse.wheel(0, 5000); // trigger next page
    await page.waitForTimeout(2500);

    return Array.from(out.values());
  });
}
