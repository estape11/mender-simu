// Render a generated animation to MP4: frame by frame via window.renderAt(t)
// (?capture mode), piped as PNG into ffmpeg (libx264, yuv420p).
//   npm i playwright   # once, anywhere; if elsewhere: NODE_PATH=<dir>/node_modules
//   NODE_PATH=<dir>/node_modules node scripts/animation-video.js docs/animations/leo-constellation.html ~/Downloads/leo-constellation.mp4 [fps]
// Needs ffmpeg on PATH and the installed Chrome (channel: 'chrome').
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const path = require('path');
(async () => {
  const [fileArg, out, fpsArg] = process.argv.slice(2);
  const fps = Number(fpsArg || 30);
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  page.on('pageerror', e => console.error('pageerror', e.message));
  await page.goto('file://' + path.resolve(fileArg) + '?capture&t=0');
  await page.waitForTimeout(800);
  const D = await page.evaluate(() => window.DURATION);
  const n = Math.ceil(D * fps);
  console.log('duration', D, 's ->', n, 'frames @', fps, 'fps');
  const ff = spawn('ffmpeg', ['-y', '-loglevel', 'error', '-f', 'image2pipe', '-framerate', String(fps), '-i', '-',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', out], { stdio: ['pipe', 'inherit', 'inherit'] });
  const t0 = Date.now();
  for (let i = 0; i < n; i++) {
    await page.evaluate(t => window.renderAt(t), i / fps);
    const buf = await page.screenshot({ type: 'png' });
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    if (i % 300 === 0) console.log('frame', i, '/', n, ((Date.now() - t0) / 1000).toFixed(0) + 's');
  }
  ff.stdin.end();
  await new Promise((res, rej) => ff.on('close', c => c === 0 ? res() : rej(new Error('ffmpeg exit ' + c))));
  await browser.close();
  console.log('done', out, ((Date.now() - t0) / 1000).toFixed(0) + 's');
})().catch(e => { console.error(e); process.exit(1); });
