const form = document.getElementById('search-form');
const input = document.getElementById('query');
const columns = document.getElementById('columns');
const statusEl = document.getElementById('status');
const bestEl = document.getElementById('best');
const button = form.querySelector('button');
const locInput = document.getElementById('location-input');
const locMenu  = document.getElementById('location-menu');
const locBox   = document.getElementById('loc-box');

// Current delivery location. `key` is a preset name OR "lat,lng" from the
// geocoder; `label` is what the user sees and what the server names the
// saved profile with.
let currentLoc = { key: 'bengaluru', label: 'Bengaluru', pin: '560001' };

const STORES = ['Zepto', 'Blinkit', 'BigBasket', 'Instamart'];
const MONO = { Zepto: 'Z', Blinkit: 'B', BigBasket: 'b', Instamart: 'I' };

const esc = (s) => (s ?? '').toString().replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// key -> product, so the hover popover can pull the full record
const productIndex = new Map();

/* ---------- item ---------- */
function itemHTML(p, isCheapest, key) {
  const thumb = p.image
    ? `<img src="${esc(p.image)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.parentNode.innerHTML='<span class=&quot;ph&quot;>📦</span>'" />`
    : '<span class="ph">📦</span>';
  return `
    <a class="item ${isCheapest ? 'cheapest' : ''}" data-key="${esc(key)}" href="${esc(p.url)}" target="_blank" rel="noopener noreferrer">
      ${isCheapest ? '<span class="ribbon">Best price</span>' : ''}
      <div class="thumb">${thumb}</div>
      <div class="info">
        <div class="name">${esc(p.name)}</div>
        <div class="chips">
          ${p.packSize ? `<span class="pack">${esc(p.packSize)}</span>` : ''}
          ${p.rating ? `<span class="rating">★ ${esc(p.rating)}${p.ratingCount ? ` · ${esc(p.ratingCount)}` : ''}</span>` : ''}
        </div>
        <div class="price-row">
          <span class="price">${esc(p.priceText || (p.price != null ? '₹' + p.price : '—'))}</span>
          ${p.mrpText ? `<span class="mrp">${esc(p.mrpText)}</span>` : ''}
          ${p.discountPercent ? `<span class="off">${p.discountPercent}% OFF</span>` : ''}
        </div>
      </div>
    </a>`;
}

// Honest per-store location badge. A store that ignores the requested city
// says so, instead of letting the header imply the prices are local.
function locBadgeHTML(store) {
  const l = store.location;
  if (!l) return '';
  const cls = l.applied ? 'loc-ok' : 'loc-warn';
  const icon = l.applied ? '📍' : '⚠️';
  return `<div class="col-loc ${cls}" title="${esc(l.detail)}">${icon} ${esc(l.detail)}</div>`;
}

function columnHTML(store) {
  let body;
  if (!store.ok) {
    body = `<div class="col-note err"><span class="big">⚠️</span>Couldn't load this store.<br><small>${esc(store.error || '')}</small></div>`;
  } else if (!store.products.length) {
    body = `<div class="col-note"><span class="big">🔍</span>No matching products.</div>`;
  } else {
    body = store.products.map((p, i) => {
      const key = `${store.label}-${i}`;
      productIndex.set(key, { ...p, store: store.label });
      return itemHTML(p, i === 0 && p.price != null, key);
    }).join('');
  }
  return `
    <div class="col" data-store="${esc(store.label)}">
      <div class="col-head">
        <span class="store-dot">${MONO[store.label] || esc(store.label[0])}</span>
        <span class="nm">${esc(store.label)}</span>
        <span class="cnt">${store.ok ? store.count + ' items' : 'error'}</span>
      </div>
      ${locBadgeHTML(store)}
      <div class="col-body">${body}</div>
    </div>`;
}

/* ---------- skeleton ---------- */
function skeletonColumns() {
  const skItem = `
    <div class="item sk">
      <div class="thumb"><span class="sk-box"></span></div>
      <div class="info">
        <span class="sk-box l1"></span><span class="sk-box l2"></span><span class="sk-box l3"></span>
      </div>
    </div>`;
  return STORES.map((label) => `
    <div class="col" data-store="${label}">
      <div class="col-head">
        <span class="store-dot">${MONO[label]}</span>
        <span class="nm">${label}</span>
        <span class="cnt">…</span>
      </div>
      <div class="col-body sk">${skItem.repeat(5)}</div>
    </div>`).join('');
}

/* ---------- best-deal spotlight ---------- */
function renderBest(data) {
  let best = null;
  for (const s of data.stores) {
    if (!s.ok) continue;
    for (const p of s.products) {
      if (p.price == null) continue;
      if (!best || p.price < best.price) best = { ...p, store: s.label };
    }
  }
  if (!best) { bestEl.hidden = true; return; }
  bestEl.hidden = false;
  bestEl.innerHTML = `
    <div class="bb-thumb">${best.image ? `<img src="${esc(best.image)}" alt="" referrerpolicy="no-referrer" onerror="this.style.display='none'" />` : ''}</div>
    <div>
      <div class="bb-label">💰 Lowest price found</div>
      <div class="bb-name">${esc(best.name)} ${best.packSize ? `<small>· ${esc(best.packSize)}</small>` : ''}</div>
    </div>
    <div class="bb-price">
      <span class="amt">₹${best.price}</span>
      <span class="store">on ${esc(best.store)}</span>
    </div>`;
}

/* ---------- main ---------- */
async function compare(query) {
  hidePopover();
  productIndex.clear();
  bestEl.hidden = true;
  columns.innerHTML = skeletonColumns();
  statusEl.innerHTML = `<span class="dot live"></span>Comparing “${esc(query)}” across ${STORES.length} stores… first run can take ~15s`;
  button.disabled = true; input.disabled = true;

  try {
    const res = await fetch(`/api/compare?query=${encodeURIComponent(query)}`
      + `&loc=${encodeURIComponent(currentLoc.key)}`
      + `&label=${encodeURIComponent(currentLoc.label)}`
      + `&pin=${encodeURIComponent(currentLoc.pin || '')}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Request failed');

    columns.innerHTML = data.stores.map(columnHTML).join('');
    renderBest(data);

    const total = data.stores.reduce((n, s) => n + s.count, 0);
    const ok = data.stores.filter((s) => s.ok).length;
    const when = new Date(data.scrapedAt).toLocaleTimeString();
    const L = data.location || {};
    const conf = (L.confirmedStores || []).length;
    const locTxt = L.label
      ? ` · 📍 ${esc(L.label)} (${conf}/${data.stores.length} stores confirmed)`
      : '';
    statusEl.innerHTML = `<span class="dot"></span>${total} products · ${ok}/${STORES.length} stores · “${esc(data.query)}”${locTxt} · ${data.cached ? 'cached' : 'live'} at ${when}`;
  } catch (err) {
    statusEl.textContent = '';
    columns.innerHTML = `<div class="col-note err"><span class="big">⚠️</span>${esc(err.message)}</div>`;
  } finally {
    button.disabled = false; input.disabled = false;
  }
}

/* ---------- hover detail popover ---------- */
const pop = document.createElement('div');
pop.className = 'popover';
document.body.appendChild(pop);
let activeItem = null;

function popoverHTML(p) {
  const save = p.mrp && p.price && p.mrp > p.price ? p.mrp - p.price : null;
  const img = p.image
    ? `<img src="${esc(p.image)}" alt="" referrerpolicy="no-referrer" onerror="this.parentNode.innerHTML='<span class=&quot;ph&quot;>📦</span>'" />`
    : '<span class="ph">📦</span>';
  const row = (k, v, cls = '') => `<div class="pv-row"><span class="k">${k}</span><span class="v ${cls}">${v}</span></div>`;
  return `
    <div class="pv-top">
      <div class="pv-img">${img}</div>
      <div>
        <span class="pv-store">${esc(p.store)}</span>
        ${p.brand ? `<div class="pv-brand">${esc(p.brand)}</div>` : ''}
        <div class="pv-name">${esc(p.name)}</div>
      </div>
    </div>
    <div class="pv-price">
      <span class="amt">${esc(p.priceText || (p.price != null ? '₹' + p.price : '—'))}</span>
      ${p.mrpText ? `<span class="mrp">${esc(p.mrpText)}</span>` : ''}
      ${save ? `<span class="save">Save ₹${save}${p.discountPercent ? ` · ${p.discountPercent}%` : ''}</span>` : ''}
    </div>
    <div class="pv-rows">
      ${p.packSize ? row('Pack size', esc(p.packSize)) : ''}
      ${p.rating ? row('Rating', `★ ${esc(p.rating)}${p.ratingCount ? ` (${esc(p.ratingCount)} reviews)` : ''}`) : ''}
      ${row('Availability', p.inStock ? 'In stock' : 'Out of stock', p.inStock ? 'ok' : 'no')}
    </div>
    <div class="pv-foot">View on ${esc(p.store)} ↗</div>`;
}

function positionPopover(item) {
  const r = item.getBoundingClientRect();
  const pw = pop.offsetWidth, ph = pop.offsetHeight;
  const gap = 12;
  let left = r.right + gap;
  if (left + pw > window.innerWidth - 8) left = r.left - pw - gap; // flip to the left
  if (left < 8) left = Math.max(8, (window.innerWidth - pw) / 2);
  let top = r.top + r.height / 2 - ph / 2;
  top = Math.min(Math.max(8, top), window.innerHeight - ph - 8);
  pop.style.left = left + 'px';
  pop.style.top = top + 'px';
}

function showPopover(item) {
  const p = productIndex.get(item.dataset.key);
  if (!p) return;
  pop.dataset.store = p.store;
  pop.innerHTML = popoverHTML(p);
  pop.style.visibility = 'hidden';
  pop.classList.add('show');
  positionPopover(item); // measure after content is in
  pop.style.visibility = 'visible';
}

function hidePopover() {
  pop.classList.remove('show');
  activeItem = null;
}

columns.addEventListener('mouseover', (e) => {
  const item = e.target.closest('.item');
  if (!item || item === activeItem || !item.dataset.key) return;
  activeItem = item;
  showPopover(item);
});
columns.addEventListener('mouseout', (e) => {
  const item = e.target.closest('.item');
  if (!item || item !== activeItem) return;
  if (e.relatedTarget && item.contains(e.relatedTarget)) return; // still inside
  hidePopover();
});
// A stale popover would float over scrolled-away content — hide on any scroll.
window.addEventListener('scroll', hidePopover, true);

form.addEventListener('submit', (e) => { e.preventDefault(); const q = input.value.trim(); if (q) compare(q); });
compare(input.value.trim());


/* ---------- location picker: presets + free global search ---------- */
let PRESETS = [];
let locTimer = null;

function optHTML(key, label, sub, pin) {
  return `<div class="loc-opt" data-key="${esc(key)}" data-label="${esc(label)}" data-pin="${esc(pin || '')}">`
    + `${esc(label)}${sub ? `<span class="sub">${esc(sub)}</span>` : ''}</div>`;
}

function showPresets() {
  locMenu.innerHTML = '<div class="grp">Quick picks</div>'
    + PRESETS.map((l) => optHTML(l.key, l.label, l.pincode || '', l.pincode)).join('')
    + '<div class="grp">Anywhere else</div>'
    + '<div class="empty">Type a 6-digit PIN code (500032), or any place name worldwide.</div>';
  locMenu.hidden = false;
}

async function searchPlaces(q) {
  locMenu.innerHTML = '<div class="empty">Searching…</div>';
  locMenu.hidden = false;
  try {
    const r = await fetch(`/api/geocode?q=${encodeURIComponent(q)}`);
    const { results } = await r.json();
    const presetHits = PRESETS.filter((p) => p.label.toLowerCase().includes(q.toLowerCase()));
    let html = '';
    if (presetHits.length) {
      html += '<div class="grp">Quick picks</div>'
        + presetHits.map((l) => optHTML(l.key, l.label, l.pincode || '', l.pincode)).join('');
    }
    if (results.length) {
      const isPin = /^\s*\d{6}\s*$/.test(q);
      html += `<div class="grp">${isPin ? 'PIN code' : 'OpenStreetMap'}</div>`
        + results.map((r2) => optHTML(
            `${r2.latitude},${r2.longitude}`, r2.label,
            `${r2.kind || 'place'} · ${r2.latitude.toFixed(3)}, ${r2.longitude.toFixed(3)}`,
            r2.pincode
          )).join('');
    }
    locMenu.innerHTML = html || '<div class="empty">No place found. Try a city or area name.</div>';
  } catch {
    locMenu.innerHTML = '<div class="empty">Place search unavailable.</div>';
  }
}

function pickLocation(key, label, pin) {
  currentLoc = { key, label, pin: pin || '' };
  locInput.value = label;
  locMenu.hidden = true;
  try { localStorage.setItem('pc_loc', JSON.stringify(currentLoc)); } catch {}
  if (input.value.trim()) compare(input.value.trim());
}

locMenu.addEventListener('mousedown', (e) => {
  const o = e.target.closest('.loc-opt');
  if (o) { e.preventDefault(); pickLocation(o.dataset.key, o.dataset.label, o.dataset.pin); }
});

locInput.addEventListener('focus', () => { locInput.select(); showPresets(); });
locInput.addEventListener('input', () => {
  const q = locInput.value.trim();
  clearTimeout(locTimer);
  if (q.length < 3) { showPresets(); return; }
  // Debounced — Nominatim asks for at most 1 request/second.
  locTimer = setTimeout(() => searchPlaces(q), 450);
});
locInput.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { locMenu.hidden = true; locInput.blur(); }
});
document.addEventListener('mousedown', (e) => {
  if (!locBox.contains(e.target)) {
    locMenu.hidden = true;
    locInput.value = currentLoc.label;   // never leave a half-typed place showing
  }
});

async function loadLocations() {
  try {
    const r = await fetch('/api/locations');
    PRESETS = (await r.json()).locations || [];
  } catch { PRESETS = []; }
  try {
    const saved = JSON.parse(localStorage.getItem('pc_loc') || 'null');
    if (saved && saved.key && saved.label) currentLoc = saved;
  } catch {}
  locInput.value = currentLoc.label;
}

loadLocations();
