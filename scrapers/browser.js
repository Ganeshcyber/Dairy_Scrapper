/**
 * scrapers/browser.js
 * -------------------
 * A single shared headless-Chromium instance reused by every store scraper.
 * Grocery sites are behind bot protection and render client-side, so a real
 * browser is required. Each scrape gets its own browser context (isolated
 * cookies) with a geolocation set, since these sites are location-based.
 */

import { chromium } from 'playwright-extra';
import StealthPlugin from 'puppeteer-extra-plugin-stealth';

// Stealth patches the tell-tale signs of headless Chromium (navigator.webdriver,
// missing WebGL vendor, etc.) that bot-managers like Akamai use to serve
// "Access Denied". Required for BigBasket in particular.
chromium.use(StealthPlugin());

// Default delivery location used for all stores so prices are comparable.
// (Bengaluru city centre — change if you want a different market.)
export const DEFAULT_LOCATION = { latitude: 12.9716, longitude: 77.5946 };

const USER_AGENT =
  'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 ' +
  '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36';

let browserPromise = null;

function launch() {
  return chromium.launch({
    headless: true,
    args: ['--no-sandbox', '--disable-blink-features=AutomationControlled'],
  });
}

export async function getBrowser() {
  if (!browserPromise) browserPromise = launch();
  return browserPromise;
}

/**
 * Create an isolated browser context + page.
 * Caller is responsible for calling `context.close()` (use withPage instead).
 */
export async function newContext(location = DEFAULT_LOCATION) {
  const browser = await getBrowser();
  return browser.newContext({
    userAgent: USER_AGENT,
    viewport: { width: 1366, height: 900 },
    locale: 'en-IN',
    geolocation: location,
    permissions: ['geolocation'],
  });
}

/**
 * Run `fn(page)` inside a fresh context that is always cleaned up.
 */
export async function withPage(fn, location = DEFAULT_LOCATION) {
  const context = await newContext(location);
  const page = await context.newPage();
  try {
    return await fn(page);
  } finally {
    // Detach any response/request listeners first so their async callbacks
    // don't fire against a closing context, then close defensively.
    try { page.removeAllListeners(); } catch { /* noop */ }
    await context.close().catch(() => {});
  }
}

export async function closeBrowser() {
  if (browserPromise) {
    const b = await browserPromise;
    await b.close();
    browserPromise = null;
  }
}
