import { compareAll, closeBrowser } from './scrapers/index.js';

const query = process.argv.slice(2).join(' ') || 'Milk';
const res = await compareAll(query);
for (const s of res.stores) {
  console.log(`\n=== ${s.label} === ok=${s.ok} count=${s.count}${s.error ? ' ERROR: ' + s.error : ''}`);
  for (const p of s.products.slice(0, 4)) {
    console.log(`  ₹${p.price ?? '?'}${p.mrp ? ` (mrp ₹${p.mrp})` : ''}  ${p.name}  [${p.packSize || ''}]  img:${p.image ? 'y' : 'n'}`);
  }
}
await closeBrowser();
process.exit(0);
