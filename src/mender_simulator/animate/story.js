// ============================================================================
// Generic five-chapter story driven by SCENE (built by scene.py from the
// simulator config + scenario YAML):
//   1 The fleet        — the devices register, each on a known baseline
//   2 Anatomy          — one system: host + components, buses, update order
//   3 One manifest     — the new release lands on the canary, in order
//   4 Rollout by group — dynamic group, one device fails → rollback → redeploy
//   5 The record       — deployment record + the Orchestrator log
// buildStory(SCENE) returns render(t).
// ============================================================================
function buildStory(SC) {
  const { svg, layer, cap } = stage(SC.title, SC.subtitle, SC.brand_sub);
  const R = SC.release, TL = SC.timeline, CH = Object.fromEntries(SC.chapters.map(c => [c.key, c]));
  const D = SC.duration, c3 = CH.c3.a, c4 = CH.c4.a, c5 = CH.c5.a;
  const N = SC.devices.length, noun = SC.noun, nouns = SC.nouns;
  const Icon = ICONS[SC.icon] || ICONS.generic;
  const comps = SC.components, host = comps.find(c => c.system_component), parts = comps.filter(c => !c.system_component);
  const changed = comps.filter(c => c.changed);
  const canary = SC.devices.find(d => d.id === SC.canary);
  const F = SC.fault && SC.fault.device ? SC.fault : null;
  const fdev = F ? SC.devices.find(d => d.id === F.device) : null;
  const fcomp = F ? comps.find(c => c.type === F.component_type) : null;
  const inScope = SC.devices.filter(d => d.in_scope), scopeN = inScope.length;
  const G = SC.group || {}, groupLabel = G.label || 'all ' + nouns;
  const cid = (dev, c) => dev.components[c.type] || c.type;
  const short = s => (s.length > 34 ? s.slice(0, 33) + '…' : s);

  // ---------- Server
  const SRV = [250, 290];
  server(layer, SRV[0], SRV[1], 'Fleet Update Server', 'Hosted Mender · enterprise', 300, 185);
  const srvSt = el('text', { x: SRV[0], y: SRV[1] + 128, 'font-size': 21, 'font-weight': 700, fill: C.navy2, 'text-anchor': 'middle' }, layer);

  // ---------- Left panel: facts (ch1 / ch4)
  const INFO = el('g', { transform: 'translate(70,470)', opacity: 0 }, layer);
  const infoLines = [];
  for (let i = 0; i < 10; i++) infoLines.push(el('text', { x: 0, y: i * 40, 'font-size': 22, fill: C.navy2 }, INFO));
  function paintInfo(lines) {
    infoLines.forEach((n, i) => { const l = lines[i]; txt(n, l ? l[0] : ''); fit(n, 470, l && l[1] ? 28 : 22, 14); n.setAttribute('font-weight', l && l[1] ? 700 : 400); n.setAttribute('fill', l && l[2] ? l[2] : l && l[1] ? C.navy : C.navy2); });
  }

  // ---------- Manifest card (ch2 / ch3)
  const MAN = el('g', { transform: 'translate(52,430)', opacity: 0 }, layer);
  const MW = 492;
  const manRect = el('rect', { x: 0, y: 0, width: MW, height: 500, rx: 16, fill: C.white, stroke: C.navy, 'stroke-width': 3, filter: 'url(#shadow)' }, MAN);
  el('rect', { x: 0, y: 0, width: MW, height: 56, rx: 16, fill: C.navy }, MAN);
  el('rect', { x: 0, y: 34, width: MW, height: 22, fill: C.navy }, MAN);
  const manTitle = el('text', { x: 20, y: 38, 'font-size': 24, 'font-weight': 700, fill: C.white }, MAN);
  el('text', { x: 20, y: 84, 'font-size': 15, 'font-weight': 700, fill: C.gray }, MAN, 'COMPONENT TYPE');
  el('text', { x: 268, y: 84, 'font-size': 15, 'font-weight': 700, fill: C.gray, 'text-anchor': 'end' }, MAN, 'CURRENT');
  el('text', { x: 390, y: 84, 'font-size': 15, 'font-weight': 700, fill: C.gray, 'text-anchor': 'end' }, MAN, 'TARGET');
  el('text', { x: 472, y: 84, 'font-size': 15, 'font-weight': 700, fill: C.gray, 'text-anchor': 'end' }, MAN, 'ORDER');
  const rowH = comps.length > 10 ? Math.floor(380 / comps.length) : 38, rowBox = Math.min(32, rowH - 6);
  const manRows = comps.map((c, i) => {
    const g = el('g', { transform: `translate(12,${96 + i * rowH})` }, MAN);
    const r = el('rect', { x: 0, y: 0, width: MW - 24, height: rowBox, rx: 8, fill: C.tint }, g);
    const ty = rowBox / 2 + 5;
    const t1 = el('text', { x: 10, y: ty, 'font-size': 15, 'font-weight': 700, fill: C.ink }, g, c.type); fit(t1, 150, 15, 10);
    const tc = el('text', { x: 256, y: ty, 'font-size': 14, 'font-weight': 700, fill: C.navy2, 'text-anchor': 'end' }, g);
    const t2 = el('text', { x: 378, y: ty, 'font-size': 14, 'font-weight': 700, fill: C.navy, 'text-anchor': 'end' }, g);
    const t3 = el('text', { x: 460, y: ty, 'font-size': 15, fill: C.navy2, 'text-anchor': 'end' }, g, String(c.order));
    return { g, r, t1, tc, t2, t3, c };
  });
  const manH = 96 + comps.length * rowH + 44;
  manRect.setAttribute('height', manH);
  const manNote = el('text', { x: 20, y: manH - 16, 'font-size': 16, fill: C.navy2 }, MAN);
  function paintManifest(title, target, note, activeOrder, curOf) {
    txt(manTitle, title); txt(manNote, note); fit(manNote, MW - 40, 16, 11);
    manRows.forEach(r => {
      const to = target ? r.c.to : r.c.from, cur = curOf(r.c);
      if (r.tc.textContent !== cur) { txt(r.tc, cur); fit(r.tc, 95, 14, 9); }
      if (r.t2.textContent !== to) { txt(r.t2, to); fit(r.t2, 112, 14, 9); }
      const hl = activeOrder && r.c.order === activeOrder, fix = target && r.c.changed, onTarget = cur === to;
      set(r.r, { fill: hl ? C.navy : fix ? '#e3f4ee' : C.tint, stroke: fix ? C.ok : 'none', 'stroke-width': fix ? 2 : 0 });
      r.t1.setAttribute('fill', hl ? C.white : C.ink); r.tc.setAttribute('fill', hl ? C.tint2 : onTarget ? C.ok : C.warnText); r.t2.setAttribute('fill', hl ? C.white : fix ? C.ok : C.navy); r.t3.setAttribute('fill', hl ? C.tint2 : C.navy2);
    });
  }

  // ---------- Record card (ch5), same footprint as the manifest card
  const AUD = el('g', { transform: 'translate(52,430)', opacity: 0 }, layer);
  el('rect', { x: 0, y: 0, width: MW, height: 500, rx: 16, fill: C.white, stroke: C.navy, 'stroke-width': 3, filter: 'url(#shadow)' }, AUD);
  el('rect', { x: 0, y: 0, width: MW, height: 56, rx: 16, fill: C.navy }, AUD);
  el('rect', { x: 0, y: 34, width: MW, height: 22, fill: C.navy }, AUD);
  const audT = el('text', { x: 20, y: 38, 'font-size': 24, 'font-weight': 700, fill: C.white }, AUD, `Deployment record · ${R.manifest_to}`); fit(audT, MW - 40, 24, 14);
  const REC = SC.record || {};
  const audRows = [
    ['target', `${groupLabel} · ${scopeN} ${nouns}`, C.ink],
    ['artifact', REC.artifact || `${R.manifest_to} · signed · verified on-device`, C.ink],
    ['created', REC.created || 'operations · ' + new Date().toISOString().slice(0, 10), C.ink],
    ['result', F ? `${scopeN - 1} success · 1 failure → rolled back` : `${scopeN} success`, F ? C.warnText : C.ok],
    [F ? '' : 'evidence', F ? `redeploy ${F.device}: success · 0 half-applied` : `log per ${noun} and component`, C.ok],
  ];
  audRows.forEach(([k, v, col], i) => {
    const y = 92 + i * 32;
    el('text', { x: 20, y, 'font-size': 14, 'font-weight': 700, fill: C.gray }, AUD, k.toUpperCase());
    const tv = el('text', { x: 112, y, 'font-size': 16, 'font-weight': k ? 700 : 400, fill: col }, AUD, v); fit(tv, MW - 130, 16, 10);
  });
  if (F) {
    el('text', { x: 20, y: 262, 'font-size': 14, 'font-weight': 700, fill: C.gray }, AUD, `ORCHESTRATOR LOG · ${F.device}`);
    F.log.slice(0, 9).forEach(([lvl, msg], i) => {
      const tl = el('text', { x: 20, y: 286 + i * 22, 'font-size': 12, 'font-family': 'Menlo, monospace', fill: lvl === 'error' ? C.bad : C.ink }, AUD, `${lvl}: ${msg}`);
      clip(tl, i >= 7 ? MW - 250 : MW - 40);  // the last two lines share the row with the stamp
    });
  }
  const audStamp = el('g', { transform: `translate(${MW - 132},462)`, opacity: 0 }, AUD);
  el('rect', { x: -100, y: -22, width: 200, height: 44, rx: 22, fill: C.ok }, audStamp);
  el('text', { x: 0, y: 7, 'font-size': 18, 'font-weight': 700, fill: C.white, 'text-anchor': 'middle' }, audStamp, REC.stamp || 'on record');

  // ---------- Site box (fleet grid in ch1 / ch4–5, system view in ch2–3)
  const SB = { x: 560, y: 210, w: 1300, h: 580 };
  const siteBox = el('rect', { x: SB.x, y: SB.y, width: SB.w, height: SB.h, rx: 20, fill: 'none', stroke: C.navy, 'stroke-width': 3, 'stroke-dasharray': '14 9' }, layer);
  const siteL = el('text', { x: SB.x + 24, y: SB.y - 14, 'font-size': 24, 'font-weight': 700, fill: C.navy }, layer);
  const siteManifest = el('text', { x: SB.x + 24, y: SB.y + 30, 'font-size': 20, 'font-weight': 700, fill: C.navy2 }, layer);
  const siteStatus = el('text', { x: SB.x + SB.w - 24, y: SB.y + 30, 'font-size': 20, 'font-weight': 700, fill: C.navy2, 'text-anchor': 'end' }, layer);

  function hostBox(parent, cx, cy, lines) {
    const g = el('g', { transform: `translate(${cx},${cy})` }, parent);
    const box = el('rect', { x: -175, y: -78, width: 350, height: 156, rx: 14, fill: C.navy, filter: 'url(#shadow)' }, g);
    const l0 = el('text', { x: -153, y: -40, 'font-size': 23, 'font-weight': 700, fill: C.white }, g, lines[0]); fit(l0, 220, 23, 13);
    const l1 = el('text', { x: -153, y: -13, 'font-size': 16, fill: C.tint2 }, g, lines[1] || ''); fit(l1, 310, 16, 10);
    const l2 = el('text', { x: -153, y: 10, 'font-size': 16, fill: C.tint2 }, g, lines[2] || ''); fit(l2, 310, 16, 10);
    const p = pill(g, -90, 50, 160, 32, 18);
    const ob = el('g', { transform: 'translate(125,-46)' }, g);  // top right, clear of the status note
    el('rect', { x: -42, y: -14, width: 84, height: 28, rx: 14, fill: C.amber }, ob);
    el('text', { x: 0, y: 6, 'font-size': 16, 'font-weight': 700, fill: C.warnText, 'text-anchor': 'middle' }, ob, 'order ' + host.order);
    const ck = check(g, 22, 50, 15), xk = cross(g, 22, 50, 15);
    const note = el('text', { x: 46, y: 56, 'font-size': 15, 'font-weight': 700, fill: C.tint2 }, g);
    return { g, box, p, ck, xk, note, host: true, cx, cy };
  }
  function compBox(parent, cx, cy, name, sub, order, w, h) {
    const g = el('g', { transform: `translate(${cx},${cy})` }, parent);
    const box = el('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 12, fill: C.white, stroke: C.navy, 'stroke-width': 3, filter: 'url(#shadow)' }, g);
    const small = h < 80;
    const tn = el('text', { x: -w / 2 + 16, y: -h / 2 + (small ? 24 : 30), 'font-size': small ? 16 : 19, 'font-weight': 700, fill: C.ink }, g, name); fit(tn, w - 110, small ? 16 : 19, 11);
    if (!small) { const ts = el('text', { x: -w / 2 + 16, y: -h / 2 + 52, 'font-size': 14, fill: C.gray }, g, sub); fit(ts, w - 110, 14, 9); }
    const rowY = h / 2 - (small ? 16 : 20);
    const note = el('text', { x: 38, y: rowY + 5, 'font-size': 14, 'font-weight': 700, fill: C.navy2 }, g);
    const p = pill(g, -w / 2 + 16 + 68, rowY, 136, 28, 15);
    const ob = el('g', { transform: `translate(${w / 2 - 44},${-h / 2 + (small ? 20 : 46)})` }, g);
    el('rect', { x: -36, y: -12, width: 72, height: 24, rx: 12, fill: C.amber }, ob);
    el('text', { x: 0, y: 5, 'font-size': 14, 'font-weight': 700, fill: C.warnText, 'text-anchor': 'middle' }, ob, 'order ' + order);
    const ck = check(g, 18, rowY, 13), xk = cross(g, 18, rowY, 13);
    return { g, box, p, ck, xk, note, cx, cy };
  }
  // The anatomy of the canary: host at left, components in two columns.
  const SYS = (() => {
    const g = el('g', { opacity: 0 }, layer);
    const hb = hostBox(g, 770, 330, [`${cid(canary, host)} · ${host.type}`, SC.host_lines[1], SC.host_lines[2]]);
    Object.assign(hb, { id: cid(canary, host), c: host });
    const icon = Icon(g, 770, 590, 2.3);
    const il = el('text', { x: 770, y: 728, 'font-size': 20, 'font-weight': 700, fill: C.navy, 'text-anchor': 'middle' }, g, `${canary.id} · ${SC.industry.device_type || SC.industry.system_type}`); fit(il, 380, 20, 12);
    const is = el('text', { x: 770, y: 754, 'font-size': 15, fill: C.gray, 'text-anchor': 'middle' }, g, SC.host_lines[0]); fit(is, 380, 15, 10);
    const rows = Math.max(1, Math.ceil(parts.length / 2));
    const boxH = rows <= 4 ? 92 : 68, pitch = rows <= 4 ? 118 : Math.floor(470 / rows);
    const rowY = r => 300 + r * pitch;
    const boxes = parts.map((c, i) => {
      const col = i < rows ? 0 : 1, row = i % rows, cx = col === 0 ? 1280 : 1640, cy = rowY(row);
      const b = compBox(g, cx, cy, `${cid(canary, c)} · ${c.type}`, c.sub, c.order, 300, boxH);
      Object.assign(b, { id: cid(canary, c), c });
      b.bus = { line: el('path', { d: `M${hb.cx + 175},${hb.cy + (col === 0 ? -20 : 20)} L${cx - 150},${cy}`, stroke: C.tint2, 'stroke-width': 5, fill: 'none' }, g),
        from: [hb.cx + 175, hb.cy + (col === 0 ? -20 : 20)], to: [cx - 150, cy] };
      return b;
    });
    boxes.forEach(b => g.insertBefore(b.bus.line, g.firstChild));
    const all = [hb, ...boxes].sort((a, b) => a.c.order - b.c.order);
    return { g, host: hb, icon, comps: boxes, all, pk: packet(g, C.navy2, 20, 14) };
  })();

  // ---------- Fleet grid: one card per device (up to 12 shown)
  const GRID = el('g', { opacity: 0 }, layer);
  const SHOWN = SC.devices.slice(0, 12), CW = 300, CHh = 160;
  const cards = SHOWN.map((d, i) => {
    const col = i % 4, row = Math.floor(i / 4);
    const x0 = 570 + col * (CW + 20), y0 = 262 + row * (CHh + 16);
    const g = el('g', { transform: `translate(${x0},${y0})` }, GRID);
    const box = el('rect', { x: 0, y: 0, width: CW, height: CHh, rx: 14, fill: C.white, stroke: C.navy, 'stroke-width': 3, filter: 'url(#shadow)' }, g);
    const tid = el('text', { x: 18, y: 34, 'font-size': 21, 'font-weight': 700, fill: C.ink }, g, d.id); fit(tid, 150, 21, 12);
    const attrs = Object.entries(d.attrs).map(([k, v]) => `${k} ${v}`).join(' · ');
    const ta = el('text', { x: 18, y: 58, 'font-size': 14, fill: C.gray }, g, attrs || SC.industry.system_type); fit(ta, CW - 36, 14, 9);
    const badge = el('g', { transform: `translate(${CW - 70},30)` }, g);
    const badgeR = el('rect', { x: -58, y: -14, width: 116, height: 28, rx: 14, fill: C.tint }, badge);
    const badgeT = el('text', { x: 0, y: 6, 'font-size': 14, 'font-weight': 700, fill: C.navy, 'text-anchor': 'middle' }, badge);
    const ic = Icon(g, CW - 50, 108, 0.42);
    const p = pill(g, 96, 90, 156, 28, 15);
    const cnt = el('text', { x: 18, y: 124, 'font-size': 14, 'font-weight': 700, fill: C.navy2 }, g);
    el('rect', { x: 18, y: 138, width: CW - 36, height: 10, rx: 5, fill: C.tint }, g);
    const bar = el('rect', { x: 18, y: 138, width: 0, height: 10, rx: 5, fill: C.ok }, g);
    const ck = check(g, 190, 90, 12), xk = cross(g, 190, 90, 12);
    return { d, g, box, badgeR, badgeT, ic, p, cnt, bar, ck, xk, x0, y0 };
  });
  const moreL = el('text', { x: SB.x + SB.w - 24, y: SB.y + SB.h - 18, 'font-size': 18, 'font-weight': 700, fill: C.navy2, 'text-anchor': 'end' }, GRID, N > 12 ? `+ ${N - 12} more ${nouns} (not shown)` : '');
  const fleetL = el('text', { x: SB.x + 24, y: SB.y + 30, 'font-size': 20, 'font-weight': 700, fill: C.navy2 }, GRID);
  const pkManifest = packet(layer);

  // ---------- Schedules
  // ch3: the canary updates the changed components in order (same order → one after the other).
  const S1 = schedule(TL.canary_start, changed.map(c => cid(canary, c)), TL.step_dur, TL.step_gap);
  // ch4: rollout to the group; each device applies the manifest in L seconds, starting 0.5 s apart.
  const L = TL.device_dur;
  const startOf = {}; inScope.forEach((d, k) => { startOf[d.id] = TL.rollout_start + k * 0.5; });
  const failFrac = F ? (changed.indexOf(fcomp) + 0.6) / changed.length : 2;
  const failAt = F ? startOf[F.device] + failFrac * L : Infinity;
  const redeployAt = TL.redeploy_at;

  // Device state in the rollout: { phase, p, step } — phase: idle | queued | updating | done | rolledback
  function devState(d, t) {
    if (!d.in_scope || t < c4) return { phase: 'idle', p: 0 };
    const t0 = startOf[d.id];
    const isF = F && d.id === F.device;
    if (isF && t >= failAt) {
      if (t < redeployAt) return { phase: 'rolledback', p: 0 };
      const p = lin(t, redeployAt, redeployAt + L);
      return { phase: p >= 1 ? 'done' : 'updating', p, step: Math.min(changed.length - 1, Math.floor(p * changed.length)) };
    }
    if (t < t0) return { phase: 'queued', p: 0 };
    const p = lin(t, t0, t0 + L);
    return { phase: p >= 1 ? 'done' : 'updating', p, step: Math.min(changed.length - 1, Math.floor(p * changed.length)) };
  }

  function paint(t, box, st, vFrom, vTo, showCheck) {
    box.ck.setAttribute('opacity', 0); box.xk.setAttribute('opacity', 0);
    const isHost = !!box.host, strokeIdle = isHost ? 'none' : C.navy;
    if (st === 'idle' || st === 'skip') {
      box.p.set(vFrom, C.tint, C.navy); txt(box.note, st === 'skip' && !isHost ? 'already at target' : ''); box.note.setAttribute('fill', C.navy2);
      set(box.box, { stroke: strokeIdle, 'stroke-width': isHost ? 0 : 3 }); if (st === 'skip' && showCheck) box.ck.setAttribute('opacity', 1); return;
    }
    if (st === 'installing') {
      box.p.set(vTo + ' …', C.white, C.navy, C.navy); txt(box.note, 'installing…'); box.note.setAttribute('fill', C.navy2);
      set(box.box, { stroke: isHost ? C.white : C.navy, 'stroke-width': 3 + 3 * (0.5 + 0.5 * Math.sin(t * 9)) }); return;
    }
    box.p.set(vTo, C.navy, C.white, isHost ? C.white : C.navy); txt(box.note, 'updated'); box.note.setAttribute('fill', C.navy2);
    set(box.box, { stroke: strokeIdle, 'stroke-width': isHost ? 0 : 3 }); if (showCheck) box.ck.setAttribute('opacity', 1);
  }
  function paintSystem(t, S, showCheck, afterDeploy) {
    let busy = null;
    SYS.all.forEach(b => {
      let st = stateAt(t, S, b.id);
      if (st === 'idle' && afterDeploy && !b.c.changed) st = 'skip';
      paint(t, b, st, b.c.from, b.c.to, showCheck && (st === 'done' || st === 'skip'));
      if (st === 'installing' && !b.host) busy = b;
    });
    SYS.comps.forEach(c => c.bus.line.setAttribute('stroke', c === busy ? C.navy : C.tint2));
    if (busy) { const s = (t * 1.6) % 1; set(SYS.pk, { opacity: 1, transform: `translate(${lerp(busy.bus.from[0], busy.bus.to[0], s)},${lerp(busy.bus.from[1], busy.bus.to[1], s)})` }); }
    else SYS.pk.setAttribute('opacity', 0);
  }
  const activeOrder = (t, S) => { const b = SYS.all.find(b => stateAt(t, S, b.id) === 'installing'); return b ? b.c.order : 0; };
  const currentOf = (t, S) => c => { const b = SYS.all.find(b => b.c === c); if (!b) return c.from; return stateAt(t, S, b.id) === 'done' ? c.to : c.from; };

  function paintCards(t, mode) {
    let onTarget = 0;
    cards.forEach((cd, i) => {
      const d = cd.d;
      const arrive = mode === 'arrive' ? seg(t, 0.8 + i * 0.7, 1.6 + i * 0.7) : 1;
      cd.g.setAttribute('transform', `translate(${cd.x0 + (1 - arrive) * 900},${cd.y0})`); cd.g.setAttribute('opacity', arrive);
      const st = devState(d, t), accepted = mode === 'arrive' && arrive >= 1 && t >= 1.9 + i * 0.7;
      const ver = st.phase === 'done' ? R.manifest_to : R.manifest_from;
      cd.p.set(ver, st.phase === 'done' ? C.navy : C.tint, st.phase === 'done' ? C.white : C.navy, st.phase === 'done' ? C.navy : C.tint2);
      let badge = mode === 'arrive' ? (accepted ? 'accepted ✓' : 'pending') : 'not in scope', bf = C.tint, bc = C.navy, col = C.navy, spin = true;
      cd.ck.setAttribute('opacity', 0); cd.xk.setAttribute('opacity', 0);
      if (mode === 'arrive') { if (accepted) cd.ck.setAttribute('opacity', 1); else { bf = C.lgray; bc = C.gray; } }
      else if (st.phase === 'queued') { badge = 'in scope'; bf = C.amber; bc = C.warnText; }
      else if (st.phase === 'updating') { badge = 'updating…'; bf = C.navy; bc = C.white; col = C.navy2; spin = false; }
      else if (st.phase === 'done') { badge = 'on target ✓'; bf = C.ok; bc = C.white; col = C.ok; cd.ck.setAttribute('opacity', 1); }
      else if (st.phase === 'rolledback') { badge = 'rolled back'; bf = C.warn; bc = C.white; col = C.warn; cd.xk.setAttribute('opacity', 1); }
      else if (st.phase === 'idle' && mode === 'rollout') { bf = C.lgray; bc = C.gray; col = C.lgray; }
      txt(cd.badgeT, badge); set(cd.badgeR, { fill: bf }); cd.badgeT.setAttribute('fill', bc);
      set(cd.box, { stroke: st.phase === 'done' ? C.ok : st.phase === 'rolledback' ? C.warn : C.navy, 'stroke-width': st.phase === 'updating' ? 4 : 3, opacity: mode === 'rollout' && !d.in_scope ? 0.55 : 1 });
      cd.ic.color(col); cd.ic.spin(t, spin);
      let line = '';
      if (mode === 'arrive') line = accepted ? `${parts.length + 1} components · baseline on record` : '';
      else if (st.phase === 'idle') line = `${groupLabel.split('=')[0].trim()} ≠ ${G.value || '…'} · untouched`;
      else if (st.phase === 'queued') line = 'manifest queued';
      else if (st.phase === 'updating') line = `updating ${cid(d, changed[st.step])} (${st.step + 1}/${changed.length})`;
      else if (st.phase === 'done') line = `${changed.length} updated · ${comps.length - changed.length} already at target`;
      else if (st.phase === 'rolledback') line = `${F.component_id} did not commit · on hold`;
      txt(cd.cnt, line); fit(cd.cnt, CW - 36 - 72, 14, 10); clip(cd.cnt, CW - 36 - 72); cd.cnt.setAttribute('fill', st.phase === 'rolledback' ? C.warnText : C.navy2);
      cd.bar.setAttribute('width', (CW - 36) * (st.phase === 'done' ? 1 : st.phase === 'updating' ? st.p : 0));
      cd.bar.setAttribute('fill', st.phase === 'done' ? C.ok : C.navy2);
      if (d.in_scope && st.phase === 'done') onTarget++;
    });
    // devices beyond the 12 shown follow the last visible one
    SC.devices.slice(12).forEach(d => { if (d.in_scope && devState(d, t).phase === 'done') onTarget++; });
    return onTarget;
  }

  // ---------- Captions (scenario overrides per chapter: list of [from, to, text])
  const orderList = changed.length > 4 ? `${changed[0].type} → … → ${changed[changed.length - 1].type} (${changed.length} steps)` : changed.map(c => c.type).join(' → ');
  const defaults = {
    c1: [[0, 4, `${N} ${nouns} of type ${SC.industry.system_type}, each a System: a ${host.type} host and ${parts.length} components managed as one`],
         [4, 8, `Every ${noun} registers at acceptance: identity${G.attribute ? ', ' + G.attribute : ''}, the installed manifest and every component version`],
         [8, 12, `Fleet on record: ${N} ${nouns} on ${R.manifest_from} — a known baseline per ${noun}`]],
    c2: [[12, 16, `${canary.id}: ${host.type} host plus ${parts.length} components, each with its own firmware on its own bus`],
         [16, 19, 'A Manifest declares the target version of every component type and the order to apply them'],
         [19, c3, 'The host is the only part that talks to the server; the Orchestrator drives the components']],
    c3: [[c3, c3 + 2.6, `Release ${R.manifest_to}: ${changed.length} of ${comps.length} component types change`],
         [c3 + 2.6, TL.canary_start, `Deployed to ${canary.id} first: the Orchestrator compares every component with its target`],
         [TL.canary_start, TL.canary_end, `Components update in order — ${orderList}; the ones already at target are skipped`],
         [TL.canary_end, c4, `${canary.id} is consistent on ${R.manifest_to}: mission-ready`]],
    c4: F ? [[c4, c4 + 3.5, `Rollout to the dynamic group ${groupLabel}: ${scopeN} of ${N} ${nouns} in scope, the rest untouched`],
             [c4 + 3.5, failAt + 0.4, `Each ${noun} applies the same manifest in the same order`],
             [failAt + 0.4, redeployAt, `${F.device} fails to commit ${F.component_id} (${F.component_type}): ${F.rollback.length ? F.rollback.join(', ') + ' rolled back, ' : ''}still mission-ready on ${R.manifest_from}`],
             [redeployAt, c5, `Redeploy to ${F.device} after inspection: success — the whole group converges on ${R.manifest_to}`]]
         : [[c4, c4 + 3.5, `Rollout to the dynamic group ${groupLabel}: ${scopeN} of ${N} ${nouns} in scope, the rest untouched`],
            [c4 + 3.5, c5, `Each ${noun} applies the same manifest in the same order; the group converges on ${R.manifest_to}`]],
    c5: [[c5, c5 + 5, `The record: who deployed what, when, and the result per ${noun}${F ? ' — with the Orchestrator log of the failed commit' : ''}`],
         [c5 + 5, D, `Known baselines · updates in order · automatic rollback · evidence per ${noun}`]],
  };
  const caps = [];
  for (const k of ['c1', 'c2', 'c3', 'c4', 'c5']) (SC.captions[k] || defaults[k]).forEach(x => caps.push(x));

  function render(t) {
    const sysOn = seg(t, 12.0, 12.8) * (1 - seg(t, c4 - 0.6, c4));
    const gridOn = t < 12 ? 1 - seg(t, 11.4, 12.0) : seg(t, c4, c4 + 0.8);
    SYS.g.setAttribute('opacity', sysOn); GRID.setAttribute('opacity', gridOn);
    [siteManifest, siteStatus].forEach(n => n.setAttribute('opacity', sysOn));
    const inSys = t >= 12 && t < c4, fixDone = t >= S1.end;

    // ----- system view (ch2–3)
    if (inSys) {
      paintSystem(t, S1, fixDone && t < c4 - 0.6, t >= TL.canary_start);
      const ms = t < S1.t0 ? 'mission-ready' : fixDone ? 'mission-ready' : 'updating';
      SYS.icon.color(fixDone ? C.ok : C.navy);
      SYS.icon.spin(t, ms !== 'updating');
      txt(siteL, `${canary.id} · System device (tier: system) · system_type: ${SC.industry.system_type}`);
      txt(siteManifest, 'installed manifest: ' + (fixDone ? R.manifest_to : R.manifest_from)); siteManifest.setAttribute('fill', fixDone ? C.ok : C.navy2);
      txt(siteStatus, 'mission_status: ' + ms); siteStatus.setAttribute('fill', ms === 'mission-ready' ? C.ok : C.navy2);
      if (fixDone && t < c4 - 0.6) set(siteBox, { stroke: C.ok, 'stroke-width': 3 + 2 * (0.5 + 0.5 * Math.sin(t * 5)) });
      else set(siteBox, { stroke: C.navy, 'stroke-width': 3 });
    } else {
      set(siteBox, { stroke: C.navy, 'stroke-width': 3 });
      txt(siteL, t < 12 ? `Fleet · ${SC.industry.system_type} · one card per ${noun}` : `Fleet · rollout ${R.manifest_to} → dynamic group ${groupLabel}`);
    }

    // ----- fleet grid (ch1, ch4–5)
    let onTarget = 0;
    if (t < 12) { paintCards(t, 'arrive'); txt(fleetL, ''); }
    else if (t >= c4) { onTarget = paintCards(t, 'rollout'); txt(fleetL, `in scope: ${onTarget} / ${scopeN} on ${R.manifest_to}`); fleetL.setAttribute('fill', onTarget >= scopeN ? C.ok : C.navy2); }

    // ----- left panel
    MAN.setAttribute('opacity', seg(t, 15.6, 16.4) * (1 - seg(t, c4 - 0.6, c4)));
    AUD.setAttribute('opacity', seg(t, c5, c5 + 0.8));
    audStamp.setAttribute('opacity', seg(t, c5 + 5, c5 + 5.6));
    INFO.setAttribute('opacity', t < 12 ? seg(t, 0.3, 1.0) : seg(t, c4, c4 + 0.8) * (1 - seg(t, c5 - 0.6, c5)));
    if (t < 12) {
      const acc = cards.filter((c, i) => t >= 1.9 + i * 0.7).length + (t >= 1.9 + 11 * 0.7 ? N - cards.length : 0);
      const lines = [[`${SC.brand_sub || SC.industry.system_type}`, 1]];
      SC.facts.slice(0, 4).forEach(f => lines.push([f]));
      lines.push(['']);
      lines.push([`At acceptance each ${noun} reports:`, 1]);
      lines.push([`identity${G.attribute ? ' · ' + G.attribute : ''} · system_type`]);
      lines.push(['manifest + every component version']);
      lines.push([acc ? `accepted: ${acc} / ${N} · on record` : '', 0, C.ok]);
      paintInfo(lines);
    } else if (t >= c4) {
      const rbNow = F && t >= failAt && t < redeployAt + L;
      paintInfo([
        [`Deployment ${R.manifest_to}`, 1],
        [`group: ${groupLabel}`],
        [`${scopeN} ${nouns} in scope · ${N - scopeN} not in scope`],
        [''],
        [`on target: ${onTarget} / ${scopeN}`, 1, onTarget >= scopeN ? C.ok : C.navy],
        [rbNow ? `rolled back: 1 · ${F.device} on hold` : '', 0, C.warnText],
        [F && t >= redeployAt ? `redeploy ${F.device} → ${t >= redeployAt + L ? 'success' : 'updating'}` : '', 0, C.navy2],
        [t >= c4 + 3 ? 'other groups: untouched' : ''],
        [onTarget >= scopeN ? `${scopeN} / ${scopeN} on ${R.manifest_to}` : '', 1, C.ok],
      ]);
    } else paintInfo([]);
    if (inSys) {
      const ao = activeOrder(t, S1);
      if (t < c3) paintManifest(`Manifest ${R.manifest_from} · installed`, false, `Accepted baseline · ${comps.length} component types`, 0, currentOf(t, S1));
      else paintManifest(`Manifest ${R.manifest_to} · the release`, true, `${changed.length} row${changed.length === 1 ? '' : 's'} change; the Orchestrator skips the rest`, ao, currentOf(t, S1));
    }

    // ----- manifest packet server → canary
    const pkA = TL.canary_start - 1.6;
    if (t >= pkA && t < TL.canary_start) { const [x, y] = qpt([SRV[0] + 150, SRV[1]], [560, 240], [770 - 175, 330 - 40], ease(lin(t, pkA, TL.canary_start))); set(pkManifest, { opacity: 1, transform: `translate(${x},${y})` }); }
    else pkManifest.setAttribute('opacity', 0);

    // ----- server status line
    let ss = '', sc = C.navy2;
    if (t >= 1.9 && t < 12) ss = `accepting ${nouns} · inventory per ${noun}`;
    else if (t >= 12 && t < c3) ss = `${canary.id} · reporting · ${R.manifest_from}`;
    else if (t >= c3 && t < pkA) ss = `release ${R.manifest_to} · uploaded · signed`;
    else if (t >= pkA && t < S1.end) ss = `deployment: ${R.manifest_to} · ${canary.id}`;
    else if (t >= S1.end && t < c4) { ss = `● ${R.manifest_to} · ${canary.id} · success`; sc = C.ok; }
    else if (t >= c4 && onTarget < scopeN) ss = `deployment: ${R.manifest_to} · group · in progress`;
    else if (t >= c4) { ss = `● ${R.manifest_to} · ${scopeN}/${scopeN} on target`; sc = C.ok; }
    txt(srvSt, ss); fit(srvSt, 300, 21, 12); srvSt.setAttribute('fill', sc);
    caption(cap, caps, t);
  }
  return render;
}
