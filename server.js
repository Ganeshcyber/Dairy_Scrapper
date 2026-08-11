/**
 * server.js
 * ----------
 * Price-comparison web app across Zepto, Blinkit, BigBasket and Instamart.
 *   GET /api/compare?query=...   → JSON with per-store product lists
 *   /                            → comparison frontend
 *
 * Results are cached in-memory per query (10 min) and concurrent requests for
 * the same query share a single scrape.
 */
import express from 'express';
import path from 'path';
import { fileURLToPath } from 'url';
import { compareAll, closeBrowser } from './scrapers/index.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// Scraping with a shared browser can produce late, harmless promise rejections
// (e.g. a stealth CDP call landing after its context closed). Never let one
// kill the long-running server — log and carry on.
process.on('unhandledRejection', (err) => {
  console.warn('[unhandledRejection]', err?.message || err);
});

const app = express();
const PORT = process.env.PORT || 3100;
const CACHE_TTL_MS = 10 * 60 * 1000;

const cache = new Map();
const inflight = new Map();

async function getComparison(query) {
  const key = query.trim().toLowerCase();
  const cached = cache.get(key);
  if (cached && cached.expires > Date.now()) return { ...cached.data, cached: true };
  if (inflight.has(key)) return inflight.get(key);

  const promise = (async () => {
    const data = await compareAll(query);
    cache.set(key, { data, expires: Date.now() + CACHE_TTL_MS });
    return { ...data, cached: false };
  })();
  inflight.set(key, promise);
  try { return await promise; } finally { inflight.delete(key); }
}

app.get('/api/compare', async (req, res) => {
  const query = (req.query.query || '').toString().trim();
  if (!query) return res.status(400).json({ error: 'Missing "query" parameter' });
  try {
    res.json(await getComparison(query));
  } catch (err) {
    console.error('[api/compare] failed:', err);
    res.status(502).json({ error: 'Comparison failed', detail: String(err.message || err) });
  }
});

app.use(express.static(path.join(__dirname, 'public')));

const server = app.listen(PORT, () => {
  console.log(`\n  Price comparison app running at  http://localhost:${PORT}\n`);
});

async function shutdown() {
  console.log('\nShutting down...');
  server.close();
  await closeBrowser();
  process.exit(0);
}
process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
