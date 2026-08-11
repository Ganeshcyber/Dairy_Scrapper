/**
 * BigBasket — https://www.bigbasket.com/ps/?q=...
 * Data source: internal API  GET /listing-svc/v2/products?type=ps&slug=<q>
 * Products live at  tabs[].product_info.products[]  with a clean structure:
 *   desc, brand.name, w (weight), pricing.discount.{mrp, prim_price.sp},
 *   images[].l, rating_info.{avg_rating, rating_count}, absolute_url
 */
import { withPage } from './browser.js';

const SEARCH_URL = (q) => `https://www.bigbasket.com/ps/?q=${encodeURIComponent(q)}&nc=as`;

function parseProducts(json, out) {
  const tabs = json?.tabs;
  if (!Array.isArray(tabs)) return;
  for (const tab of tabs) {
    const products = tab?.product_info?.products;
    if (!Array.isArray(products)) continue;
    for (const p of products) {
      const id = String(p.id);
      if (out.has(id)) continue;
      const disc = p?.pricing?.discount || {};
      const sp = disc?.prim_price?.sp ?? null;
      const mrp = disc?.mrp ?? null;
      const price = sp != null ? Number(sp) : null;
      const mrpNum = mrp != null ? Number(mrp) : null;
      const img = p?.images?.[0] || {};
      out.set(id, {
        store: 'BigBasket',
        id,
        name: p.desc || null,
        brand: p?.brand?.name || null,
        packSize: [p.w, p.pack_desc].filter(Boolean).join(' - ') || null,
        price,
        priceText: price != null ? `₹${price}` : null,
        mrp: mrpNum && mrpNum !== price ? mrpNum : null,
        mrpText: mrpNum && mrpNum !== price ? `₹${mrpNum}` : null,
        rating: p?.rating_info?.avg_rating || null,
        ratingCount: p?.rating_info?.rating_count != null ? String(p.rating_info.rating_count) : null,
        image: img.l || img.m || img.s || null,
        url: p.absolute_url ? 'https://www.bigbasket.com' + p.absolute_url : null,
        inStock: p?.availability?.avail_status === '001',
      });
    }
  }
}

const isProductsApi = (url) => url.includes('/listing-svc/v2/products');

export async function scrape(query, { timeoutMs = 30000 } = {}) {
  return withPage(async (page) => {
    const out = new Map();
    page.on('response', async (resp) => {
      if (!isProductsApi(resp.url()) || !resp.ok()) return;
      try { parseProducts(await resp.json(), out); } catch { /* ignore */ }
    });

    // Up to 2 attempts — Akamai occasionally serves "Access Denied" to a fresh
    // headless session; a reload after the JS challenge usually succeeds.
    for (let attempt = 0; attempt < 2; attempt++) {
      if (attempt === 0) {
        await page.goto(SEARCH_URL(query), { waitUntil: 'domcontentloaded', timeout: timeoutMs });
      } else {
        await page.reload({ waitUntil: 'domcontentloaded', timeout: timeoutMs });
      }
      try {
        await page.waitForResponse((r) => isProductsApi(r.url()) && r.ok(), { timeout: 12000 });
      } catch { /* fall through to check */ }
      await page.waitForTimeout(1200);
      await page.mouse.wheel(0, 5000);
      await page.waitForTimeout(1500);
      if (out.size > 0) break;
    }

    return Array.from(out.values());
  });
}
