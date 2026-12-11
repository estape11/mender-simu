// ============================================================================
// Shared animation engine: Mender theme, SVG helpers, easing, the 1920x1080
// stage, icons (tiltrotor / satellite / generic box), widgets and the player.
// Extracted from the hand-made ATEC and Drone Dominance animations; the
// generated stories (story.js) only use what is exported here.
// ============================================================================

// Mender UI theme (mendersoftware/gui: themes/Mender/common.js + light.js)
const C = {
  navy: '#337a87',                 // palette.primary.main
  navy2: '#679ba5',                // palette.text.link
  tint: '#e6f2f1',                 // grey[300]
  tint2: '#d4e9e7',                // grey[50]
  ink: 'rgba(10, 10, 11, 0.78)',   // palette.text.primary
  gray: 'rgba(0, 0, 0, 0.54)',     // palette.text.secondary
  lgray: '#e9e9e9',                // grey[500]
  plum: '#5d0f43',                 // palette.secondary.main
  brand: '#015969',                // brand.mender
  ok: '#009e73',                   // palette.success.main
  bad: '#ab1000',                  // palette.error.main
  warn: '#ed6c02',                 // MUI warning.main (theme default)
  warnText: '#8a3e00',
  amber: '#ffe0b2',                // MUI warning.light
  white: '#FFFFFF',
};
const FONT = 'Lato, "Helvetica Neue", Arial, sans-serif';
// Official Mender logo (mender-server frontend: assets/img/loginlogo.svg), 145x36 viewBox
const MENDER_LOGO = '<path d="M52.1 12.7c0-.5.1-.8.3-1.1.1-.3.4-.6.7-.8.2-.1.6-.3.9-.3.4-.1.8-.1 1.1-.1.7 0 1.2 0 1.5.1.4 0 .7.2 1 .4.2.3.4.6.6 1.1.1.5.3 1.1.4 1.9l1.2 6.8v.3c0 .1.1.2.1.4 0 .1.1.2.1.3 0 .1.1.1.1.1s.1 0 .1-.1c.1-.1.1-.2.1-.3 0-.2.1-.3.1-.4 0-.1.1-.2.1-.2l1.1-6.9c.1-.8.2-1.5.4-1.9.1-.5.3-.9.6-1.1.2-.2.6-.4 1-.4.3-.1.9-.1 1.5-.1.9 0 1.6.1 2.2.5.6.3.8.9.8 1.7v12.3c0 .1 0 .2-.2.2h-2.6c-.2 0-.3-.1-.3-.2V13.5c0-.1 0-.1-.1-.1h-.2c0 .1 0 .1-.1.2v.2c0 .1-.1.2-.1.3v.3c-.1.1-.1.2-.1.3-.1.3-.2.7-.2 1-.1.4-.2.9-.4 1.5-.1.7-.3 1.5-.5 2.4-.2 1-.5 2.2-.8 3.7-.1.2-.1.5-.2.7-.1.2-.3.3-.4.5-.2.2-.5.3-.8.4-.3.1-.6.2-1.1.2-.4 0-.8-.1-1-.2-.3-.1-.5-.2-.7-.3-.1-.2-.3-.3-.4-.5 0-.2-.1-.4-.1-.5l-2.2-9.8s0-.1-.1-.2c0-.2 0-.2-.1-.3h-.1c-.1 0-.1.1-.1.2v11.4c0 .1-.1.2-.2.2h-2.7c-.1 0-.2-.1-.2-.2V12.7zm20 .8c0-.9.2-1.7.8-2.3.5-.6 1.2-.8 2.2-.8h7.3c.2 0 .3 0 .3.2v2.2c0 .2-.1.2-.2.2h-7.1c-.2 0-.2.1-.2.2V16c0 .2 0 .2.2.2h6.5c.2 0 .3.1.3.2v2.4c0 .1-.1.2-.3.2h-6.5c-.2 0-.2.1-.2.2v3c0 .1 0 .2.2.2h7.1c.1 0 .2.1.2.2v2.3c0 .1-.1.2-.2.2h-8.3c-.3 0-.5-.1-.8-.2-.2-.2-.5-.3-.7-.5-.2-.2-.3-.5-.5-.7-.1-.3-.1-.5-.1-.8v-9.4zm14.3-.1c0-.6 0-1 .1-1.4.1-.4.3-.7.6-.9.2-.3.5-.5.9-.6.4-.1.9-.1 1.6-.1.9 0 1.5.1 1.9.4.4.2.7.6.8 1.1L95.2 22c0 .2.1.2.2.2s.2 0 .2-.2V10.6c0-.2 0-.2.2-.2h2.7c.1 0 .2 0 .2.2v12.1c0 .3-.1.6-.2.8-.1.3-.3.6-.5.8-.2.2-.4.4-.6.5-.3.2-.6.3-.9.3h-2c-.1 0-.3-.1-.5-.2s-.4-.2-.5-.3c-.2-.2-.4-.3-.5-.5l-.3-.6-2.9-10.2c0-.1-.1-.1-.2-.1s-.1 0-.1.1v11.6c0 .1-.1.2-.2.2h-2.7c-.1 0-.2-.1-.2-.2V13.4zm16.2 11.5V10.6c0-.2.1-.2.2-.2h7.3c.8 0 1.5.1 2.1.4.6.3 1.1.7 1.5 1.2.4.5.7 1 .8 1.6.2.6.3 1.3.3 1.9v4.9c0 .5-.1 1.1-.3 1.6-.1.6-.4 1.1-.8 1.5-.4.5-.9.9-1.5 1.1-.5.3-1.2.5-2.1.5h-7.3c-.1 0-.2-.1-.2-.2zm3.1-2.7c0 .1.1.2.2.2h3.9c.2 0 .4-.1.6-.2.3-.1.5-.2.7-.4.2-.2.3-.4.4-.6.1-.3.2-.5.2-.7V15c0-.2-.1-.5-.2-.7-.1-.3-.3-.5-.5-.7-.2-.1-.4-.3-.7-.4-.2-.1-.5-.2-.7-.2h-3.7c-.1 0-.2.1-.2.2v9zm12.9-8.7c0-.9.2-1.7.7-2.3.6-.6 1.3-.8 2.3-.8h7.3c.2 0 .3 0 .3.2v2.2c0 .2-.1.2-.3.2h-7c-.2 0-.2.1-.2.2V16c0 .2 0 .2.2.2h6.5c.2 0 .2.1.2.2v2.4c0 .1 0 .2-.2.2h-6.5c-.2 0-.2.1-.2.2v3c0 .1 0 .2.2.2h7c.2 0 .3.1.3.2v2.3c0 .1-.1.2-.3.2h-8.2c-.3 0-.5-.1-.8-.2-.3-.2-.5-.3-.7-.5-.2-.2-.3-.5-.5-.7-.1-.3-.1-.5-.1-.8v-9.4zm14.6-3.1h7.9c.4 0 .8 0 1.2.2.4.1.8.4 1.1.8.7.6 1 1.6 1.1 2.9v.4c0 1.2-.2 2.1-.5 2.7-.2.2-.4.5-.6.7-.2.2-.5.5-.9.6v.1c-.1 0-.1.1-.1.1v.1c.4.4.6.8.7 1.1.2.3.3.6.4.9l1.2 3.5c0 .1.1.2.2.3 0 .1.1.1.1.2 0 0-.1.1-.2.1h-2.9c-.1 0-.2-.1-.3-.2-.1-.2-.2-.3-.2-.4l-1.3-3.6c-.2-.8-.6-1.2-1.2-1.3h-2.6c-.2 0-.3.1-.3.2v5.1c0 .1 0 .2-.2.2h-2.6c-.2 0-.3-.1-.3-.2V10.6c0-.2.1-.2.3-.2zm3.1 2.6c-.2 0-.3.1-.3.2v3.4c0 .1.1.2.3.2h3.9c.2 0 .4-.1.6-.3.2-.2.4-.4.5-.7.1-.3.1-.7.1-1.1v-.5c0-.2-.1-.3-.1-.4-.3-.5-.5-.7-.8-.8h-4.2z" fill="#404041"/> <path d="M10.1 30.4c0 2.8-2.3 5-5.1 5-2.7 0-5-2.2-5-5s2.3-5.1 5-5.1c2.8 0 5.1 2.3 5.1 5.1m9.4-5.1c-2.8 0-5 2.3-5 5.1s2.2 5 5 5 5.1-2.2 5.1-5-2.3-5.1-5.1-5.1m0-25.3c-2.8 0-5 2.3-5 5 0 2.8 2.2 5.1 5 5.1s5.1-2.3 5.1-5.1c0-2.7-2.3-5-5.1-5M34 25.3c-2.8 0-5.1 2.3-5.1 5.1s2.3 5 5.1 5 5-2.2 5-5-2.2-5.1-5-5.1" fill="#015969"/> <path d="M35.7 13.1V9.8c2-.7 3.3-2.6 3.3-4.8 0-2.7-2.2-5-5-5s-5.1 2.3-5.1 5c0 .5.1 1 .2 1.4L22 13.5c-.7-.4-1.6-.7-2.5-.7-1 0-1.9.3-2.7.8l-7-7c.2-.5.3-1 .3-1.6 0-2.7-2.3-5-5.1-5-2.7 0-5 2.3-5 5 0 2.2 1.4 4.1 3.3 4.8v3.3c-1.9.8-3.3 2.6-3.3 4.8 0 2.8 2.3 5 5 5 2.8 0 5.1-2.2 5.1-5 0-2.2-1.4-4-3.3-4.8V9.8c.3-.1.6-.3.8-.4l7.1 7c-.2.5-.2 1-.2 1.5 0 2.8 2.2 5 5 5s5.1-2.2 5.1-5c0-.6-.1-1.2-.3-1.7l6.9-6.9c.4.2.7.3 1 .5v3.3c-1.9.8-3.3 2.6-3.3 4.8 0 2.8 2.3 5 5.1 5s5-2.2 5-5c0-2.2-1.3-4-3.3-4.8" fill="#5D0F43"/>';
const NS = 'http://www.w3.org/2000/svg';

function el(tag, attrs = {}, parent = null, text = null) {
  const n = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (text !== null) n.textContent = text;
  if (parent) parent.appendChild(n);
  return n;
}
function set(n, attrs) { for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; }
const txt = (n, s) => { if (n.textContent !== s) n.textContent = s; };

const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
const lerp = (a, b, p) => a + (b - a) * p;
const ease = p => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2);
const seg = (t, a, b) => ease(clamp((t - a) / (b - a)));
const lin = (t, a, b) => clamp((t - a) / (b - a));
const vis = (t, a, b, f = 0.4) => Math.min(lin(t, a, a + f), 1 - lin(t, b - f, b));
function qpt(p0, p1, p2, s) {
  const u = 1 - s;
  return [u * u * p0[0] + 2 * u * s * p1[0] + s * s * p2[0],
          u * u * p0[1] + 2 * u * s * p1[1] + s * s * p2[1]];
}
const fmtN = n => n.toLocaleString('en-US');
// Fit a <text> into maxW by shrinking its font-size (never below minFs).
function fit(node, maxW, fs, minFs = 11) {
  node.setAttribute('font-size', fs);
  const w = node.getComputedTextLength();
  if (w > maxW) node.setAttribute('font-size', Math.max(minFs, Math.floor(fs * maxW / w)));
}

// Truncate a <text> with an ellipsis so it fits maxW at its current font size.
function clip(node, maxW) {
  let s = node.textContent;
  while (s.length > 4 && node.getComputedTextLength() > maxW) { s = s.slice(0, -2); txt(node, s + '…'); }
}

// ---- Stage: 1920x1080 SVG with header, caption band.
function stage(title, subtitle, brandSub) {
  document.body.style.cssText = 'margin:0;background:#111;height:100vh;overflow:hidden;font-family:' + FONT;
  const app = document.getElementById('stage');
  const svg = el('svg', { viewBox: '0 0 1920 1080', width: '100%', height: '100%', 'font-family': FONT, style: 'display:block;max-height:100%;max-width:100%;margin:auto;background:#fff' }, app);
  el('rect', { x: 0, y: 0, width: 1920, height: 1080, fill: C.white }, svg);
  const defs = el('defs', {}, svg);
  const sh = el('filter', { id: 'shadow', x: '-20%', y: '-20%', width: '140%', height: '140%' }, defs);
  el('feDropShadow', { dx: 0, dy: 4, stdDeviation: 6, 'flood-color': C.navy, 'flood-opacity': 0.18 }, sh);
  const ts = el('filter', { id: 'tshadow' }, defs);
  el('feDropShadow', { dx: 2, dy: 2, stdDeviation: 1.5, 'flood-color': '#000', 'flood-opacity': 0.18 }, ts);
  el('rect', { x: 0, y: 0, width: 1920, height: 10, fill: C.plum }, svg);
  const tt = el('text', { x: 80, y: 105, 'font-size': 54, 'font-weight': 700, fill: C.navy, filter: 'url(#tshadow)' }, svg, title);
  fit(tt, 1520, 54, 30);
  if (subtitle) { const st = el('text', { x: 82, y: 152, 'font-size': 28, fill: C.navy2 }, svg, subtitle); fit(st, 1520, 28, 16); }
  const lg = el('g', { transform: 'translate(1639,62) scale(1.39)' }, svg);
  lg.innerHTML = MENDER_LOGO;
  const bs = el('text', { x: 1840, y: 140, 'font-size': 22, fill: C.navy2, 'text-anchor': 'end' }, svg, brandSub);
  fit(bs, 300, 22, 14);
  const layer = el('g', {}, svg);
  el('rect', { x: 0, y: 960, width: 1920, height: 120, fill: C.plum }, svg);
  const cap = el('text', { x: 960, y: 1032, 'font-size': 36, fill: C.white, 'text-anchor': 'middle', 'font-weight': 700 }, svg);
  return { svg, layer, defs, cap };
}
function caption(cap, list, t) {
  let s = '', o = 0;
  for (const [a, b, c] of list) if (t >= a && t < b) { s = c; o = vis(t, a, b, 0.35); }
  if (cap.textContent !== s) { txt(cap, s); fit(cap, 1760, 36, 18); }
  cap.setAttribute('opacity', o);
}

// ---- Icons --------------------------------------------------------------
// Ambient clock: advances every frame, even while paused or held at the end of a
// chapter, so rotors and beacons never freeze. In capture mode it follows t.
let clock = 0;
// Tiltrotor (top view, nose up): V-22 silhouette with two counter-rotating proprotors.
function tiltrotor(parent, x, y, s = 1) {
  const g = el('g', { transform: `translate(${x},${y}) scale(${s})` }, parent);
  const arms = el('g', {}, g);
  el('rect', { x: -46, y: -16, width: 92, height: 11, rx: 5, fill: C.navy }, arms);        // wing
  el('rect', { x: -24, y: 32, width: 48, height: 7, rx: 3, fill: C.navy }, arms);          // horizontal stabilizer
  for (const dx of [-21, 21]) el('rect', { x: dx - 3.5, y: 24, width: 7, height: 20, rx: 2.5, fill: C.navy }, arms); // twin fins
  const body = el('path', { d: 'M0,-50 C8,-50 11,-40 11,-28 L11,32 C11,41 7,46 0,46 C-7,46 -11,41 -11,32 L-11,-28 C-11,-40 -8,-50 0,-50 Z', fill: C.navy }, g);
  el('path', { d: 'M0,-45 C5,-45 7.5,-40 7.5,-33 L-7.5,-33 C-7.5,-40 -5,-45 0,-45 Z', fill: C.white, opacity: 0.85 }, g);
  el('rect', { x: -7, y: 36, width: 14, height: 3, rx: 1.5, fill: C.white, opacity: 0.6 }, g);
  const rotors = [];
  for (const dx of [-46, 46]) {
    const r = el('g', { transform: `translate(${dx},-10)` }, g);
    const disc = el('circle', { r: 26, fill: C.navy, opacity: 0.12 }, r);
    const nac = el('ellipse', { rx: 7, ry: 12, fill: C.navy }, r);
    const blades = el('g', {}, r);
    for (let k = 0; k < 3; k++) el('line', { x1: 0, y1: 0, x2: 0, y2: -25, stroke: C.navy, 'stroke-width': 4, 'stroke-linecap': 'round', transform: `rotate(${k * 120})` }, blades);
    el('circle', { r: 3.5, fill: C.navy2 }, r);
    rotors.push({ disc, nac, blades });
  }
  return {
    g,
    spin(t, on = true) { rotors.forEach((r, i) => r.blades.setAttribute('transform', `rotate(${on ? (clock * 130 * (i ? 1 : -1) + i * 60) % 360 : 15 + i * 40})`)); },
    color(c) {
      body.setAttribute('fill', c);
      arms.querySelectorAll('rect').forEach(r => r.setAttribute('fill', c));
      rotors.forEach(r => { r.disc.setAttribute('fill', c); r.nac.setAttribute('fill', c); r.blades.querySelectorAll('line').forEach(l => l.setAttribute('stroke', c)); });
    },
  };
}
// Satellite: bus with two solar wings, a dish and a beacon. spin(t, on) blinks the beacon
// and sways the wings a little while on (mission-ready); still while updating.
function satellite(parent, x, y, s = 1) {
  const g = el('g', { transform: `translate(${x},${y}) scale(${s})` }, parent);
  const wings = [-1, 1].map(side => {
    const w = el('g', { transform: `translate(${side * 24},0)` }, g);
    const panel = el('rect', { x: side > 0 ? 0 : -70, y: -18, width: 70, height: 36, rx: 3, fill: C.navy }, w);
    for (let k = 1; k < 4; k++) el('line', { x1: side > 0 ? k * 17.5 : -k * 17.5, y1: -18, x2: side > 0 ? k * 17.5 : -k * 17.5, y2: 18, stroke: C.white, 'stroke-width': 1.5, opacity: 0.5 }, w);
    el('line', { x1: side > 0 ? 0 : -70, y1: 0, x2: side > 0 ? 70 : 0, y2: 0, stroke: C.white, 'stroke-width': 1.5, opacity: 0.5 }, w);
    return { w, panel, side };
  });
  const body = el('rect', { x: -24, y: -26, width: 48, height: 52, rx: 6, fill: C.navy }, g);
  el('rect', { x: -16, y: -18, width: 32, height: 12, rx: 2, fill: C.white, opacity: 0.6 }, g);      // radiator
  const dishArm = el('line', { x1: 0, y1: -26, x2: 0, y2: -40, stroke: C.navy, 'stroke-width': 4 }, g);
  const dish = el('path', { d: 'M-18,-40 A18,10 0 0 1 18,-40 Z', fill: C.navy2 }, g);
  el('line', { x1: -10, y1: 26, x2: -10, y2: 40, stroke: C.navy2, 'stroke-width': 3 }, g);          // thruster
  el('line', { x1: 10, y1: 26, x2: 10, y2: 40, stroke: C.navy2, 'stroke-width': 3 }, g);
  const beacon = el('circle', { cx: 16, cy: 18, r: 4, fill: '#7CF29A' }, g);
  return {
    g,
    spin(t, on = true) {
      beacon.setAttribute('opacity', on ? 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(clock * 4)) : 0.25);
      wings.forEach(w => w.w.setAttribute('transform', `translate(${w.side * 24},0) skewY(${on ? 3 * Math.sin(clock * 0.9) : 0})`));
    },
    color(c) { body.setAttribute('fill', c); dishArm.setAttribute('stroke', c); wings.forEach(w => w.panel.setAttribute('fill', c)); },
  };
}
// Generic system: a rounded box with a chip pattern.
function genericIcon(parent, x, y, s = 1) {
  const g = el('g', { transform: `translate(${x},${y}) scale(${s})` }, parent);
  const body = el('rect', { x: -46, y: -34, width: 92, height: 68, rx: 10, fill: C.navy }, g);
  const chip = el('rect', { x: -18, y: -14, width: 36, height: 28, rx: 3, fill: C.white, opacity: 0.8 }, g);
  const pins = [];
  for (let k = -2; k <= 2; k++) { pins.push(el('line', { x1: k * 8, y1: -24, x2: k * 8, y2: -14, stroke: C.white, 'stroke-width': 2, opacity: 0.6 }, g)); pins.push(el('line', { x1: k * 8, y1: 14, x2: k * 8, y2: 24, stroke: C.white, 'stroke-width': 2, opacity: 0.6 }, g)); }
  const led = el('circle', { cx: 34, cy: -22, r: 4, fill: '#7CF29A' }, g);
  return {
    g,
    spin(t, on = true) { led.setAttribute('opacity', on ? 0.4 + 0.6 * (0.5 + 0.5 * Math.sin(clock * 5)) : 0.25); },
    color(c) { body.setAttribute('fill', c); },
  };
}
// Helicopter (top view, nose up): MH-60-class silhouette with a four-blade main rotor
// and a tail rotor; spin(t, on) turns both while on (mission-ready).
function helicopter(parent, x, y, s = 1) {
  const g = el('g', { transform: `translate(${x},${y}) scale(${s})` }, parent);
  const parts = el('g', {}, g);
  el('rect', { x: -4, y: 20, width: 8, height: 30, rx: 3, fill: C.navy }, parts);                // tail boom
  el('rect', { x: -16, y: 36, width: 32, height: 5, rx: 2.5, fill: C.navy }, parts);             // stabilizer
  el('rect', { x: -2, y: 44, width: 4, height: 10, rx: 2, fill: C.navy }, parts);                // fin
  for (const dx of [-15, 15]) el('rect', { x: dx - 2.5, y: -14, width: 5, height: 36, rx: 2.5, fill: C.navy, opacity: 0.8 }, parts); // sponsons / gear
  const body = el('path', { d: 'M0,-46 C10,-46 15,-34 15,-20 L15,16 C15,26 9,32 0,32 C-9,32 -15,26 -15,16 L-15,-20 C-15,-34 -10,-46 0,-46 Z', fill: C.navy }, g);
  el('path', { d: 'M0,-41 C6,-41 9.5,-35 9.5,-28 L-9.5,-28 C-9.5,-35 -6,-41 0,-41 Z', fill: C.white, opacity: 0.85 }, g);  // cockpit glazing
  el('rect', { x: -7, y: -22, width: 14, height: 10, rx: 2, fill: C.white, opacity: 0.35 }, g);   // cabin windows
  const disc = el('circle', { cy: -8, r: 44, fill: C.navy, opacity: 0.1 }, g);
  const blades = el('g', { transform: 'translate(0,-8)' }, g);
  for (let k = 0; k < 4; k++) el('line', { x1: 0, y1: 0, x2: 0, y2: -42, stroke: C.navy, 'stroke-width': 4, 'stroke-linecap': 'round', transform: `rotate(${k * 90})` }, blades);
  el('circle', { cy: -8, r: 5, fill: C.navy2 }, g);
  const tail = el('g', { transform: 'translate(9,48)' }, g);
  const tailBlades = el('g', {}, tail);
  for (let k = 0; k < 2; k++) el('line', { x1: 0, y1: 0, x2: 0, y2: -9, stroke: C.navy, 'stroke-width': 3, 'stroke-linecap': 'round', transform: `rotate(${k * 180})` }, tailBlades);
  el('circle', { r: 2.5, fill: C.navy2 }, tail);
  return {
    g,
    spin(t, on = true) {
      blades.setAttribute('transform', `translate(0,-8) rotate(${on ? (clock * 150) % 360 : 20})`);
      tailBlades.setAttribute('transform', `rotate(${on ? (clock * 400) % 360 : 60})`);
    },
    color(c) {
      body.setAttribute('fill', c); disc.setAttribute('fill', c);
      parts.querySelectorAll('rect').forEach(r => r.setAttribute('fill', c));
      blades.querySelectorAll('line').forEach(l => l.setAttribute('stroke', c));
      tailBlades.querySelectorAll('line').forEach(l => l.setAttribute('stroke', c));
    },
  };
}
// Carrier UAS (top view, nose up): MQ-25-class swept wing, slender fuselage, V-tail and
// a refueling pod; spin(t, on) blinks the anti-collision light while on.
function uas(parent, x, y, s = 1) {
  const g = el('g', { transform: `translate(${x},${y}) scale(${s})` }, parent);
  const wing = el('path', { d: 'M-70,14 L-12,-14 L12,-14 L70,14 L70,22 L14,8 L-14,8 L-70,22 Z', fill: C.navy }, g);
  const body = el('path', { d: 'M0,-52 C7,-52 10,-42 10,-30 L10,34 C10,42 6,46 0,46 C-6,46 -10,42 -10,34 L-10,-30 C-10,-42 -7,-52 0,-52 Z', fill: C.navy }, g);
  const tails = el('g', {}, g);
  el('path', { d: 'M-4,28 L-24,44 L-18,48 L-2,36 Z', fill: C.navy }, tails);                       // V-tail
  el('path', { d: 'M4,28 L24,44 L18,48 L2,36 Z', fill: C.navy }, tails);
  el('rect', { x: -5, y: -42, width: 10, height: 14, rx: 3, fill: C.white, opacity: 0.6 }, g);    // sensor / inlet
  const pod = el('rect', { x: -40, y: 6, width: 8, height: 22, rx: 4, fill: C.navy2 }, g);        // refueling pod
  el('line', { x1: -36, y1: 28, x2: -36, y2: 40, stroke: C.navy2, 'stroke-width': 2, 'stroke-dasharray': '2 2' }, g);  // drogue hose
  const light = el('circle', { cx: 0, cy: 6, r: 3.5, fill: '#FF6B6B' }, g);
  return {
    g,
    spin(t, on = true) { light.setAttribute('opacity', on ? (Math.sin(clock * 6) > 0.6 ? 1 : 0.15) : 0.15); },
    color(c) { wing.setAttribute('fill', c); body.setAttribute('fill', c); tails.querySelectorAll('path').forEach(p => p.setAttribute('fill', c)); pod.setAttribute('fill', c); },
  };
}
const ICONS = { tiltrotor, satellite, helicopter, uas, generic: genericIcon };

function pill(parent, x, y, w = 110, h = 34, fs = 20) {
  const g = el('g', { transform: `translate(${x},${y})` }, parent);
  const r = el('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: h / 2, fill: C.tint, stroke: C.tint2, 'stroke-width': 2 }, g);
  const tx = el('text', { x: 0, y: fs * 0.36, 'font-size': fs, 'font-weight': 700, 'text-anchor': 'middle', fill: C.navy }, g);
  return { g, set(text, fill = C.tint, color = C.navy, stroke = C.tint2) { if (tx.textContent !== text) { txt(tx, text); fit(tx, w - 16, fs, 10); } set(r, { fill, stroke }); tx.setAttribute('fill', color); } };
}
function server(parent, x, y, label, sub, w = 300, h = 220) {
  const g = el('g', { transform: `translate(${x},${y})` }, parent);
  el('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 18, fill: C.navy, filter: 'url(#shadow)' }, g);
  for (let i = 0; i < 3; i++) {
    const yy = -h / 2 + 28 + i * 36;
    el('rect', { x: -w / 2 + 24, y: yy, width: w - 48, height: 24, rx: 5, fill: C.navy2 }, g);
    el('circle', { cx: w / 2 - 40, cy: yy + 12, r: 5, fill: '#7CF29A' }, g);
  }
  el('text', { x: 0, y: h / 2 - (sub ? 50 : 24), 'font-size': 30, 'font-weight': 700, fill: C.white, 'text-anchor': 'middle' }, g, label);
  if (sub) el('text', { x: 0, y: h / 2 - 18, 'font-size': 20, fill: C.tint2, 'text-anchor': 'middle' }, g, sub);
  return g;
}
function packet(parent, color = C.navy, w = 26, h = 18) {
  const g = el('g', { opacity: 0 }, parent);
  el('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 4, fill: color }, g);
  el('line', { x1: -w / 2, y1: 0, x2: w / 2, y2: 0, stroke: C.white, 'stroke-width': 2, opacity: 0.6 }, g);
  return g;
}
function check(parent, x, y, r = 18, color = C.ok) {
  const g = el('g', { transform: `translate(${x},${y})`, opacity: 0 }, parent);
  el('circle', { r, fill: color }, g);
  el('path', { d: `M${-r * 0.45},0 L${-r * 0.1},${r * 0.35} L${r * 0.5},${-r * 0.35}`, fill: 'none', stroke: C.white, 'stroke-width': r * 0.22, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, g);
  return g;
}
function cross(parent, x, y, r = 18, color = C.bad) {
  const g = el('g', { transform: `translate(${x},${y})`, opacity: 0 }, parent);
  el('circle', { r, fill: color }, g);
  const k = r * 0.38;
  el('path', { d: `M${-k},${-k} L${k},${k} M${k},${-k} L${-k},${k}`, stroke: C.white, 'stroke-width': r * 0.22, 'stroke-linecap': 'round' }, g);
  return g;
}

// ---- Update schedule: windows per component id, optional failure + rollback.
function schedule(t0, order, dur, gap, failIdx = -1, rbDur = 0.5) {
  const win = {}; let t = t0;
  order.forEach((id, i) => { if (failIdx >= 0 && i > failIdx) return; win[id] = [t, t + dur]; t += dur + gap; });
  let rb = null, end = t;
  if (failIdx >= 0) { rb = {}; let tr = t + 0.9; order.slice(0, failIdx).reverse().forEach(id => { rb[id] = [tr, tr + rbDur]; tr += rbDur; }); end = tr; }
  return { win, rb, end, failId: failIdx >= 0 ? order[failIdx] : null, t0 };
}
function stateAt(t, S, id) {
  if (S.rb && S.rb[id] && t >= S.rb[id][0]) return 'rolledback';
  const w = S.win[id];
  if (!w || t < w[0]) return 'idle';
  if (t < w[1]) return 'installing';
  return id === S.failId ? 'failed' : 'done';
}

// ============================================================================
// Player: demo (chapter) · play/pause · ±5 s · scrub · speed · keys
// build() returns render(t); CHAPTERS[0] must be the full story.
// ============================================================================
function startPlayer(CHAPTERS, D, build) {
  const q = new URLSearchParams(location.search);
  let render = build();
  window.DURATION = D; window.renderAt = t => { clock = t; return render(t); };

  const $ = id => document.getElementById(id);
  const selDemo = $('selDemo'), scrub = $('scrub'), timeEl = $('time'), chapEl = $('chap'), bPlay = $('bPlay');
  scrub.max = D;
  CHAPTERS.forEach(c => { const o = document.createElement('option'); o.value = c.key; o.textContent = c.label; selDemo.appendChild(o); });
  CHAPTERS.slice(1).forEach(c => { const m = document.createElement('i'); m.style.left = (c.a / D * 100) + '%'; $('marks').appendChild(m);
    const b = document.createElement('b'); b.style.left = (c.a / D * 100) + '%'; b.textContent = c.label.split(' ')[0]; $('marks').appendChild(b); });

  let t = q.has('t') ? parseFloat(q.get('t')) : 0, playing = !q.has('t') && !q.has('capture'), speed = 1, range = [0, D], last = performance.now();
  const loop = q.has('loop');
  if (q.has('capture')) document.body.classList.add('capture');
  const chapterAt = x => CHAPTERS.slice(1).find(c => x >= c.a && x < c.b) || CHAPTERS[CHAPTERS.length - 1];
  const fmt = x => `${String(Math.floor(x / 60)).padStart(2, '0')}:${String(Math.floor(x % 60)).padStart(2, '0')}`;
  function setRange(key) { const c = CHAPTERS.find(c => c.key === key) || CHAPTERS[0]; range = [c.a, c.b]; selDemo.value = c.key; if (t < range[0] || t >= range[1]) t = range[0]; }
  function seek(x) { t = clamp(x, 0, D - 0.001); draw(); }
  function draw() {
    render(t); scrub.value = t; txt(timeEl, `${fmt(t)} / ${fmt(D)}`);
    txt(chapEl, chapterAt(t).label); bPlay.textContent = playing ? '⏸' : '▶';
    $('bNext').classList.toggle('hot', !playing && t >= range[1] - 0.01 && selDemo.value !== 'all');
  }
  function tick(now) {
    const dt = (now - last) / 1000; last = now; clock += dt;
    if (playing) {
      t += dt * speed;
      if (t >= range[1]) { if (loop) t = range[0]; else { t = range[1] - 0.001; playing = false; } }
    }
    draw(); requestAnimationFrame(tick);
  }
  selDemo.onchange = e => { setRange(e.target.value); t = range[0]; playing = true; };
  $('selSpeed').onchange = e => { speed = parseFloat(e.target.value); };
  function togglePlay() { if (!playing && t >= range[1] - 0.01) t = range[0]; playing = !playing; }
  bPlay.onclick = () => { togglePlay(); draw(); };
  $('bBack').onclick = () => seek(t - 5); $('bFwd').onclick = () => seek(t + 5);
  const CH = CHAPTERS.slice(1);
  function goChapter(c) {
    if (selDemo.value !== 'all') { range = [c.a, c.b]; selDemo.value = c.key; }
    t = c.a; playing = true; last = performance.now(); draw();
  }
  $('bPrev').onclick = () => { const c = chapterAt(t), i = CH.indexOf(c); goChapter(t - c.a > 1.5 || i <= 0 ? c : CH[i - 1]); };
  $('bNext').onclick = () => { const i = CH.indexOf(chapterAt(t)); goChapter(CH[(i + 1) % CH.length]); };
  $('bFull').onclick = () => { const a = $('app'); document.fullscreenElement ? document.exitFullscreen() : a.requestFullscreen(); };
  scrub.oninput = e => seek(parseFloat(e.target.value));
  document.addEventListener('keydown', e => {
    if (e.target.tagName === 'SELECT' || e.target.tagName === 'INPUT') e.target.blur();
    if (e.code === 'Space') { e.preventDefault(); togglePlay(); }
    else if (e.code === 'ArrowLeft') seek(t - 5); else if (e.code === 'ArrowRight') seek(t + 5);
    else if (e.code === 'ArrowUp') { e.preventDefault(); $('bPrev').click(); } else if (e.code === 'ArrowDown') { e.preventDefault(); $('bNext').click(); }
    else if (e.key === 'f') $('bFull').click();
    else if (e.key >= '1' && e.key <= String(CH.length)) { setRange('c' + e.key); t = range[0]; playing = true; }
    else if (e.key === '0') { setRange('all'); }
    draw();
  });
  setRange(q.get('demo') || 'all');
  draw();
  if (!q.has('capture')) requestAnimationFrame(tick);
}
