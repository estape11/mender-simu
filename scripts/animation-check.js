#!/usr/bin/env node
// Visual check of a generated animation with Playwright: renders a frame per
// chapter (start / middle / end), saves screenshots, reports JS errors and
// overlapping or out-of-canvas <text> elements.
//
//   npm i playwright            # once, anywhere (not a project dependency);
//                               # if installed elsewhere: NODE_PATH=<dir>/node_modules
//   node scripts/animation-check.js docs/animations/leo-constellation.html /tmp/leo-shots
//   node scripts/animation-check.js docs/animations/leo-constellation.html /tmp/leo-shots 6,36,60
//
// Uses the installed Chrome (channel: 'chrome'); run `npx playwright install
// chromium` and drop the channel option to use the bundled browser instead.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

(async () => {
  const [fileArg, out, tsArg] = process.argv.slice(2);
  if (!fileArg || !out) { console.error('usage: animation-check.js <file.html> <outdir> [t1,t2,...]'); process.exit(2); }
  const file = path.resolve(fileArg);
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1920, height: 1150 } });
  const errors = [];
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
  await page.goto('file://' + file + '?capture&t=0');
  await page.waitForTimeout(800);
  const chapters = await page.evaluate(() => SCENE.chapters.slice(1).map(c => [c.key, c.a, c.b]));
  console.log('duration', await page.evaluate(() => window.DURATION), 'chapters', JSON.stringify(chapters));
  const ts = tsArg ? tsArg.split(',').map(Number) : chapters.flatMap(([, a, b]) => [a + 1.5, (a + b) / 2, b - 1.2]);
  let problems = 0;
  for (const t of ts) {
    await page.evaluate(t => window.renderAt(t), t);
    await page.waitForTimeout(60);
    await page.screenshot({ path: path.join(out, 't' + t.toFixed(1).replace('.', '_') + '.png') });
    const issues = await page.evaluate(() => {
      const visible = n => { let p = n; while (p && p.tagName !== 'svg') { if (p.getAttribute('opacity') !== null && parseFloat(p.getAttribute('opacity')) < 0.5) return false; p = p.parentNode; } return true; };
      const texts = [...document.querySelectorAll('svg text')].filter(n => visible(n) && n.textContent.trim().length > 0);
      const boxes = texts.map(n => ({ s: n.textContent.slice(0, 40), b: n.getBoundingClientRect() }));
      const found = [];
      for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i].b, b = boxes[j].b;
        const x = Math.min(a.right, b.right) - Math.max(a.left, b.left), y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (x > 4 && y > 4) found.push(boxes[i].s + ' / ' + boxes[j].s);
      }
      const svg = document.querySelector('svg').getBoundingClientRect();
      for (const b of boxes) if (b.b.right > svg.right + 2 || b.b.left < svg.left - 2) found.push('OUT: ' + b.s);
      return found;
    });
    problems += issues.length;
    console.log('t=' + t.toFixed(1), 'overlaps:', issues.length ? issues.join(' ; ') : 'none');
  }
  console.log('errors:', errors.length ? errors.join('\n') : 'none');
  await browser.close();
  process.exit(errors.length || problems ? 1 : 0);
})();
