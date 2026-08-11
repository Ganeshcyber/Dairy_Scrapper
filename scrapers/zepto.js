/**
 * Zepto — https://www.zepto.com/search?query=...
 * Data source: rendered DOM (Zepto renders products server-/client-side; there
 * is no clean public JSON call, but the markup exposes stable data-slot-id hooks
 * and /pn/.../pvid/... product links). Class names are hashed, so we avoid them.
 */
import { withPage } from './browser.js';

const SEARCH_URL = (q) => `https://www.zepto.com/search?query=${encodeURIComponent(q)}`;

function extractInPage() {
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const num = (s) => { const n = (s || '').replace(/[^\d.]/g, ''); return n ? Number(n) : null; };
  const cards = Array.from(document.querySelectorAll('a[href*="/pn/"]'));

  return cards.map((a) => {
    const href = a.getAttribute('href') || '';
    const id = (href.match(/\/pvid\/([0-9a-f-]+)/) || [])[1] || null;
    const q = (sel) => a.querySelector(sel);
    const priceWrap = q('[data-slot-id="EdlpPrice"]');
    const priceSpans = priceWrap
      ? Array.from(priceWrap.querySelectorAll('span')).map((s) => clean(s.textContent))
      : [];
    const img = q('img');
    const ratingTxt = clean((q('[data-slot-id="RatingInformation"]') || {}).textContent);
    return {
      id,
      name: clean((q('[data-slot-id="ProductName"]') || {}).textContent) || null,
      priceText: priceSpans[0] || null,
      price: num(priceSpans[0]),
      mrpText: priceSpans[1] || null,
      mrp: num(priceSpans[1]),
      packSize: clean((q('[data-slot-id="PackSize"]') || {}).textContent) || null,
      rating: (ratingTxt.match(/([\d.]+)/) || [])[1] || null,
      ratingCount: (ratingTxt.match(/\(([\d,]+)\)/) || [])[1]?.replace(/,/g, '') || null,
      image: img ? img.src : null,
      url: href.startsWith('http') ? href : 'https://www.zepto.com' + href,
    };
  }).filter((p, i, arr) => p.id && arr.findIndex((x) => x.id === p.id) === i);
}

export async function scrape(query, { timeoutMs = 30000 } = {}) {
  return withPage(async (page) => {
    await page.goto(SEARCH_URL(query), { waitUntil: 'domcontentloaded', timeout: timeoutMs });
    await page.waitForSelector('a[href*="/pn/"] [data-slot-id="ProductName"]', { timeout: timeoutMs });
    for (let i = 0; i < 2; i++) { await page.mouse.wheel(0, 4000); await page.waitForTimeout(1000); }
    const raw = await page.evaluate(extractInPage);
    return raw.map((p) => ({ store: 'Zepto', brand: null, inStock: true, ...p }));
  });
}
