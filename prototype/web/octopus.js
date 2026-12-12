// Billbom's body: one living octopus, drawn and animated in code (Ishan's single-rig design, 13 Dec 2026;
// the showcase is /mascots-v3). Every mood is a set of spring targets, so the octopus glides from one mood
// to the next instead of swapping pictures:
//   ready    teal mantle, lime glow, one arm waving
//   thinking indigo, eyes narrowed, an arm curled to the chin, three orbiting pearls
//   happy    emerald, smiling crescent eyes, one arm up, a few slow sparkles (toned down 13 Dec)
//   alert    coral and amber, wide eyes, arms flared, pulsing rings
// Two behaviours for the same creature: resting (idle, just showing the mood: slower, calmer, half-lidded,
// 30 frames a second) and awake (chatting or working: full motion, eyes follow the pointer, 60 frames).
// Under "reduce motion" it draws one still frame per change and never animates.
//
//   const o = BillbomOctopus.create(hostElement, { mood: "ready", active: false });
//   o.setMood("alert"); o.setActive(true); o.boop(); o.gesture("wave"); o.swim(dx, 2600); o.destroy();
const BillbomOctopus = (() => {
  const NS = "http://www.w3.org/2000/svg";

  // [c1x, c1y, c2x, c2y, tipX, tipY, waveAmp, waveFreq] per arm: 0..3 behind the mantle, 4..7 in front
  const TARGETS = {
    ready: {
      mantleHi: [68, 168, 162], mantleMid: [33, 106, 111], mantleLo: [16, 55, 61], armFHi: [42, 128, 132], armFLo: [20, 68, 74],
      armBHi: [26, 82, 87], armBLo: [12, 42, 47], spotCol: [146, 214, 56], irisCol: [134, 194, 50], cheekCol: [134, 194, 50],
      suckerCol: [158, 222, 198], cheekAlpha: 0.24, headY: 0, headTilt: 0, scaleX: 1, scaleY: 1, bobAmp: 6.5, bobFreq: 1.75, finAngle: 0,
      eyeTop: 15.5, eyeBot: 15.5, eyeBotArch: 0, pupilScale: 1, lookOffsetX: 0, lookOffsetY: 0, browY: -22, browTiltL: -3, browTiltR: 3,
      browAlpha: 0.65, mouthW: 13.5, mouthSmile: 6.5, mouthOpen: 0, mouthSkewX: 0, mouthY: 165, fxBubbles: 0.72, fxThink: 0, fxHappy: 0, fxAlert: 0,
      arms: [[72, 188, 52, 224, 70, 248, 6.5, 1.8], [114, 214, 102, 248, 118, 266, 5.5, 2.0], [206, 214, 218, 248, 202, 266, 5.5, 2.0],
        [248, 188, 268, 224, 250, 248, 6.5, 1.8], [86, 198, 68, 236, 92, 256, 7.0, 1.9], [134, 218, 126, 254, 145, 270, 5.0, 2.1],
        [186, 218, 194, 254, 175, 270, 5.0, 2.1], [236, 186, 268, 162, 258, 132, 9.5, 2.8]],
    },
    thinking: {
      mantleHi: [86, 118, 204], mantleMid: [43, 62, 122], mantleLo: [22, 32, 72], armFHi: [54, 78, 148], armFLo: [26, 39, 86],
      armBHi: [33, 49, 98], armBLo: [16, 24, 56], spotCol: [92, 225, 230], irisCol: [92, 225, 230], cheekCol: [92, 225, 230],
      suckerCol: [164, 206, 248], cheekAlpha: 0.16, headY: -4, headTilt: -6.5, scaleX: 0.98, scaleY: 1.03, bobAmp: 4.5, bobFreq: 1.35, finAngle: -10,
      eyeTop: 9.5, eyeBot: 14.5, eyeBotArch: 0.12, pupilScale: 0.92, lookOffsetX: 4.2, lookOffsetY: -3.2, browY: -18, browTiltL: 5, browTiltR: -2,
      browAlpha: 0.85, mouthW: 8.5, mouthSmile: -1.5, mouthOpen: 0, mouthSkewX: 5.5, mouthY: 167, fxBubbles: 0.25, fxThink: 1, fxHappy: 0, fxAlert: 0,
      arms: [[86, 202, 76, 238, 94, 256, 4.0, 1.4], [122, 220, 118, 254, 134, 268, 3.5, 1.5], [198, 220, 202, 254, 186, 268, 3.5, 1.5],
        [236, 198, 250, 232, 232, 254, 4.0, 1.4], [74, 186, 52, 166, 66, 144, 5.5, 1.6], [138, 218, 136, 252, 152, 266, 3.5, 1.5],
        [198, 208, 206, 178, 174, 172, 2.5, 1.6], [232, 202, 246, 236, 220, 256, 4.5, 1.5]],
    },
    happy: {  // calmer than the first design (Ishan, 13 Dec): a soft smile, one arm up, slow sparkles
      mantleHi: [64, 214, 176], mantleMid: [24, 140, 118], mantleLo: [12, 76, 67], armFHi: [36, 166, 140], armFLo: [16, 92, 80],
      armBHi: [22, 112, 95], armBLo: [10, 58, 52], spotCol: [172, 240, 78], irisCol: [168, 232, 74], cheekCol: [255, 136, 132],
      suckerCol: [192, 246, 222], cheekAlpha: 0.38, headY: -5, headTilt: 2.5, scaleX: 1.02, scaleY: 0.99, bobAmp: 5.5, bobFreq: 1.8, finAngle: 7,
      eyeTop: 15, eyeBot: 14, eyeBotArch: 0.8, pupilScale: 1.04, lookOffsetX: 0, lookOffsetY: -1, browY: -24, browTiltL: -4, browTiltR: 4,
      browAlpha: 0.75, mouthW: 14.5, mouthSmile: 8, mouthOpen: 4.5, mouthSkewX: 0, mouthY: 163, fxBubbles: 0.55, fxThink: 0, fxHappy: 0.55, fxAlert: 0,
      arms: [[70, 186, 50, 218, 64, 244, 6.0, 1.9], [110, 214, 98, 248, 112, 264, 5.0, 2.0], [210, 214, 222, 248, 208, 264, 5.0, 2.0],
        [250, 186, 270, 218, 256, 244, 6.0, 1.9], [84, 196, 64, 230, 86, 252, 6.0, 2.0], [132, 218, 124, 252, 142, 268, 4.5, 2.0],
        [188, 218, 196, 252, 178, 268, 4.5, 2.0], [238, 182, 268, 150, 256, 118, 7.5, 2.3]],
    },
    alert: {
      mantleHi: [236, 102, 86], mantleMid: [184, 52, 54], mantleLo: [104, 24, 34], armFHi: [206, 68, 62], armFLo: [118, 28, 38],
      armBHi: [144, 38, 44], armBLo: [78, 16, 26], spotCol: [255, 196, 56], irisCol: [255, 196, 56], cheekCol: [255, 184, 46],
      suckerCol: [255, 210, 168], cheekAlpha: 0.34, headY: -3, headTilt: 0, scaleX: 1.07, scaleY: 0.95, bobAmp: 2.6, bobFreq: 5.5, finAngle: 20,
      eyeTop: 19, eyeBot: 19, eyeBotArch: 0, pupilScale: 0.72, lookOffsetX: 0, lookOffsetY: 0, browY: -25, browTiltL: 9, browTiltR: -9,
      browAlpha: 0.92, mouthW: 6.8, mouthSmile: 0, mouthOpen: 11.5, mouthSkewX: 0, mouthY: 168, fxBubbles: 0.15, fxThink: 0, fxHappy: 0, fxAlert: 1,
      arms: [[56, 168, 30, 162, 24, 140, 4.2, 6.2], [92, 206, 66, 232, 52, 250, 3.8, 5.8], [228, 206, 254, 232, 268, 250, 3.8, 5.8],
        [264, 168, 290, 162, 296, 140, 4.2, 6.2], [68, 186, 40, 196, 32, 218, 4.5, 6.4], [122, 218, 108, 252, 104, 274, 3.5, 6.0],
        [198, 218, 212, 252, 216, 274, 3.5, 6.0], [252, 186, 280, 196, 288, 218, 4.5, 6.4]],
    },
  };
  const ARM_CONFIG = [
    { bx: 112, by: 172, baseW: 15.5, tipW: 3.4, front: false, side: -1, phase: 0.2 },
    { bx: 134, by: 183, baseW: 15.0, tipW: 3.2, front: false, side: -1, phase: 1.4 },
    { bx: 186, by: 183, baseW: 15.0, tipW: 3.2, front: false, side: 1, phase: 2.3 },
    { bx: 208, by: 172, baseW: 15.5, tipW: 3.4, front: false, side: 1, phase: 3.6 },
    { bx: 120, by: 178, baseW: 17.5, tipW: 3.8, front: true, side: -1, phase: 0.8 },
    { bx: 146, by: 185, baseW: 16.5, tipW: 3.6, front: true, side: -1, phase: 2.0 },
    { bx: 174, by: 185, baseW: 16.5, tipW: 3.6, front: true, side: 1, phase: 2.9 },
    { bx: 200, by: 178, baseW: 17.5, tipW: 3.8, front: true, side: 1, phase: 4.1 },
  ];
  const COLORS = ["mantleHi", "mantleMid", "mantleLo", "armFHi", "armFLo", "armBHi", "armBLo", "spotCol", "irisCol", "cheekCol", "suckerCol"];
  const SCALARS = { cheekAlpha: [55, 13], headY: [85, 12.5], headTilt: [75, 12], scaleX: [115, 12.5], scaleY: [115, 12.5], bobAmp: [45, 11],
    bobFreq: [40, 11], finAngle: [85, 12], eyeTop: [110, 14], eyeBot: [110, 14], eyeBotArch: [95, 13.5], pupilScale: [105, 14], browY: [90, 13],
    browTiltL: [90, 13], browTiltR: [90, 13], browAlpha: [60, 12], mouthW: [95, 13], mouthSmile: [95, 13], mouthOpen: [105, 13.5],
    mouthSkewX: [90, 13], mouthY: [90, 13], fxBubbles: [40, 11], fxThink: [45, 11], fxHappy: [45, 11], fxAlert: [55, 12] };

  const spring = (v, k = 78, d = 13.5) => ({ v, vel: 0, target: v, k, d });
  const step = (s, dt) => { s.vel += ((s.target - s.v) * s.k - s.vel * s.d) * dt; s.v += s.vel * dt; return s.v; };
  const settle = s => { s.v = s.target; s.vel = 0; };
  const f1 = n => n.toFixed(1);

  function evalCubic(p0, p1, p2, p3, t) {
    const mt = 1 - t;
    const x = mt * mt * mt * p0.x + 3 * mt * mt * t * p1.x + 3 * mt * t * t * p2.x + t * t * t * p3.x;
    const y = mt * mt * mt * p0.y + 3 * mt * mt * t * p1.y + 3 * mt * t * t * p2.y + t * t * t * p3.y;
    const tx = 3 * mt * mt * (p1.x - p0.x) + 6 * mt * t * (p2.x - p1.x) + 3 * t * t * (p3.x - p2.x);
    const ty = 3 * mt * mt * (p1.y - p0.y) + 6 * mt * t * (p2.y - p1.y) + 3 * t * t * (p3.y - p2.y);
    const len = Math.hypot(tx, ty) || 1;
    return { x, y, nx: -ty / len, ny: tx / len };
  }
  function tentacle(p0, p1, p2, p3, cfg, suckers, suckerColor) {
    const steps = 14, L = [], R = [], sheen = [];
    for (let i = 0; i <= steps; i++) {
      const t = i / steps, pt = evalCubic(p0, p1, p2, p3, t), w = cfg.baseW * Math.pow(1 - t, 0.82) + cfg.tipW * t;
      L.push(`${f1(pt.x + pt.nx * w)},${f1(pt.y + pt.ny * w)}`); R.push(`${f1(pt.x - pt.nx * w)},${f1(pt.y - pt.ny * w)}`);
      if (i >= 1 && i <= steps - 2) sheen.push(`${f1(pt.x + pt.nx * w * 0.42 * cfg.side)},${f1(pt.y + pt.ny * w * 0.42 * cfg.side)}`);
    }
    const end = evalCubic(p0, p1, p2, p3, 1);
    const cap = `${f1(end.x - end.ny * cfg.tipW * 0.6)},${f1(end.y + end.nx * cfg.tipW * 0.6)}`;
    const ts = suckers.length === 4 ? [0.42, 0.58, 0.73, 0.87] : [0.56, 0.78];
    suckers.forEach((el, n) => {
      const t = ts[n], pt = evalCubic(p0, p1, p2, p3, t), w = cfg.baseW * Math.pow(1 - t, 0.82) + cfg.tipW * t, off = w * 0.62 * -cfg.side;
      el.setAttribute("cx", f1(pt.x + pt.nx * off)); el.setAttribute("cy", f1(pt.y + pt.ny * off));
      el.setAttribute("r", f1(Math.max(1.8, w * 0.36))); el.setAttribute("fill", suckerColor);
    });
    return { body: `M${L[0]} L${L.slice(1).join(" L")} Q${cap} ${R[steps]} L${R.slice(0, steps).reverse().join(" L")} Z`,
      sheen: sheen.length > 1 ? `M${sheen[0]} L${sheen.slice(1).join(" L")}` : "" };
  }
  function eyePaths(cx, cy, w, hTop, hBot, arch, blink) {
    const top = hTop * (1 - blink * 0.96), bot = hBot * (1 - blink * 0.96);
    const bottomY = cy + bot - arch * (bot + top * 0.45), topY = cy - top, cornerY = cy + arch * 4.5;
    return {
      d: `M${f1(cx - w)},${f1(cornerY)} C${f1(cx - w)},${f1(topY)} ${f1(cx + w)},${f1(topY)} ${f1(cx + w)},${f1(cornerY)} ` +
        `C${f1(cx + w * 0.78)},${f1(bottomY)} ${f1(cx - w * 0.78)},${f1(bottomY)} ${f1(cx - w)},${f1(cornerY)} Z`,
      rim: `M${f1(cx - w - 1)},${f1(cornerY)} C${f1(cx - w)},${f1(topY - 0.8)} ${f1(cx + w)},${f1(topY - 0.8)} ${f1(cx + w + 1)},${f1(cornerY)}`,
    };
  }

  const markup = p => `<svg xmlns="${NS}" viewBox="14 22 292 292" fill="none" aria-hidden="true" focusable="false" style="overflow:visible">
  <defs>
    <radialGradient id="${p}-mantle" cx="38%" cy="24%" r="76%"><stop data-k="mantleHi" offset="0%"/><stop data-k="mantleMid" offset="52%"/><stop data-k="mantleLo" offset="100%"/></radialGradient>
    <linearGradient id="${p}-armf" x1="50%" y1="0%" x2="50%" y2="100%"><stop data-k="armFHi" offset="0%"/><stop data-k="armFLo" offset="100%"/></linearGradient>
    <linearGradient id="${p}-armb" x1="50%" y1="0%" x2="50%" y2="100%"><stop data-k="armBHi" offset="0%"/><stop data-k="armBLo" offset="100%"/></linearGradient>
    <radialGradient id="${p}-gloss" cx="40%" cy="20%" r="60%"><stop offset="0%" stop-color="#fff" stop-opacity=".46"/><stop offset="55%" stop-color="#fff" stop-opacity=".1"/><stop offset="100%" stop-color="#fff" stop-opacity="0"/></radialGradient>
    <radialGradient id="${p}-rim" cx="50%" cy="92%" r="62%"><stop data-k="rim" offset="0%" stop-color="#86C232" stop-opacity=".34"/><stop offset="70%" stop-color="#86C232" stop-opacity="0"/></radialGradient>
    <radialGradient id="${p}-floor" cx="50%" cy="50%" r="50%"><stop offset="0%" stop-color="#000" stop-opacity=".52"/><stop offset="100%" stop-color="#000" stop-opacity="0"/></radialGradient>
    <clipPath id="${p}-cl"><path data-k="clipL"/></clipPath><clipPath id="${p}-cr"><path data-k="clipR"/></clipPath>
  </defs>
  <ellipse data-k="shadow" cx="160" cy="282" rx="68" ry="12" fill="url(#${p}-floor)"/>
  <circle data-k="ring1" cx="160" cy="144" r="76" stroke="#FFB82E" stroke-width="2.5" opacity="0"/>
  <circle data-k="ring2" cx="160" cy="144" r="76" stroke="#FF6B4A" stroke-width="2" opacity="0"/>
  <g data-k="think" opacity="0"><circle r="4.8" fill="#A8E84A"/><circle r="3.8" fill="#5CE1E6"/><circle r="3.2" fill="#86C232"/></g>
  <g data-k="happyfx" opacity="0"><path d="M0-10 L2.6-2.6 L10 0 L2.6 2.6 L0 10 L-2.6 2.6 L-10 0 L-2.6-2.6 Z" fill="#A8E84A"/><path d="M0-8 L2-2 L8 0 L2 2 L0 8 L-2 2 L-8 0 L-2-2 Z" fill="#3CE8A8"/><path d="M0-6 L1.6-1.6 L6 0 L1.6 1.6 L0 6 L-1.6 1.6 L-6 0 L-1.6-1.6 Z" fill="#fff"/></g>
  <g data-k="bubbles"><circle r="4.2" stroke="#86C232" stroke-width="1.6"/><circle r="2.6" stroke="#85D3E8" stroke-width="1.4"/><circle r="3.2" stroke="#85D3E8" stroke-width="1.4"/></g>
  <g data-k="back"></g>
  <g data-k="head">
    <path d="M160 58 C204 58 228 92 222 134 C218 160 206 179 194 189 C182 198 138 198 126 189 C114 179 102 160 98 134 C92 92 116 58 160 58 Z" fill="url(#${p}-mantle)"/>
    <path data-k="finL" d="M101 114 C82 104 75 119 88 131 C94 137 101 134 103 128 Z" fill="url(#${p}-armb)"/>
    <path data-k="finR" d="M219 114 C238 104 245 119 232 131 C226 137 219 134 217 128 Z" fill="url(#${p}-armb)"/>
    <path d="M160 58 C204 58 228 92 222 134 C218 160 206 179 194 189 C182 198 138 198 126 189 C114 179 102 160 98 134 C92 92 116 58 160 58 Z" fill="url(#${p}-rim)"/>
    <ellipse cx="142" cy="86" rx="34" ry="16" transform="rotate(-18 142 86)" fill="url(#${p}-gloss)"/>
    <g data-k="spots"><ellipse cx="192" cy="84" rx="10" ry="6.5" transform="rotate(26 192 84)"/><circle cx="206" cy="103" r="4.8"/><ellipse cx="122" cy="88" rx="7.5" ry="5" transform="rotate(-24 122 88)"/><circle cx="112" cy="107" r="3.8"/><ellipse cx="160" cy="75" rx="6" ry="3.2"/></g>
    <ellipse data-k="cheekL" cx="118" cy="158" rx="11" ry="6"/><ellipse data-k="cheekR" cx="202" cy="158" rx="11" ry="6"/>
    <path data-k="sockL" fill="#0B1618" opacity=".24"/>
    <g clip-path="url(#${p}-cl)"><rect x="106" y="114" width="52" height="54" fill="#101518"/><g data-k="pupilL"><ellipse data-k="irisL" cx="133" cy="147" rx="11" ry="9" opacity=".58"/><circle cx="133" cy="142" r="7.5" fill="#0B0F11"/><circle cx="128" cy="135" r="4.6" fill="#fff"/><circle cx="138" cy="146" r="2.1" fill="#fff" opacity=".88"/></g></g>
    <path data-k="rimL" stroke="#0C2023" stroke-width="2.4" stroke-linecap="round" opacity=".65"/>
    <path data-k="sockR" fill="#0B1618" opacity=".24"/>
    <g clip-path="url(#${p}-cr)"><rect x="162" y="114" width="52" height="54" fill="#101518"/><g data-k="pupilR"><ellipse data-k="irisR" cx="187" cy="147" rx="11" ry="9" opacity=".58"/><circle cx="187" cy="142" r="7.5" fill="#0B0F11"/><circle cx="182" cy="135" r="4.6" fill="#fff"/><circle cx="192" cy="146" r="2.1" fill="#fff" opacity=".88"/></g></g>
    <path data-k="rimR" stroke="#0C2023" stroke-width="2.4" stroke-linecap="round" opacity=".65"/>
    <path data-k="browL" stroke-width="3.2" stroke-linecap="round"/><path data-k="browR" stroke-width="3.2" stroke-linecap="round"/>
    <path data-k="mouthFill" fill="#101518" opacity="0"/><path data-k="tongue" fill="#FF7C70" opacity="0"/>
    <path data-k="mouth" stroke="#0E1518" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round"/>
  </g>
  <g data-k="front"></g>
</svg>`;

  let count = 0;
  function create(host, { mood = "ready", active = false } = {}) {
    const p = `bbo${++count}`;
    host.innerHTML = markup(p);
    const svg = host.firstElementChild;
    const k = name => svg.querySelector(`[data-k="${name}"]`);
    const dom = {}; for (const el of svg.querySelectorAll("[data-k]")) dom[el.dataset.k] = el;
    const stops = Object.fromEntries(COLORS.slice(0, 7).map(c => [c, k(c)]));
    dom.spotEls = [...dom.spots.children]; dom.thinkEls = [...dom.think.children]; dom.sparkEls = [...dom.happyfx.children]; dom.bubEls = [...dom.bubbles.children];
    const arms = ARM_CONFIG.map(cfg => {
      const g = document.createElementNS(NS, "g"), body = document.createElementNS(NS, "path"), sheen = document.createElementNS(NS, "path");
      body.setAttribute("fill", `url(#${p}-${cfg.front ? "armf" : "armb"})`);
      sheen.setAttribute("stroke", "#fff"); sheen.setAttribute("stroke-linecap", "round");
      sheen.setAttribute("stroke-width", cfg.front ? "2.4" : "1.5"); sheen.setAttribute("opacity", cfg.front ? "0.18" : "0.08");
      g.append(body, sheen);
      const suckers = Array.from({ length: cfg.front ? 4 : 2 }, () => { const c = document.createElementNS(NS, "circle"); c.setAttribute("opacity", cfg.front ? "0.78" : "0.38"); g.appendChild(c); return c; });
      (cfg.front ? dom.front : dom.back).appendChild(g);
      return { body, sheen, suckers };
    });

    const t0 = TARGETS[mood] || TARGETS.ready;
    const S = {};
    for (const c of COLORS) S[c] = t0[c].map(v => spring(v, 42, 12));
    for (const [n, [kk, d]] of Object.entries(SCALARS)) S[n] = spring(t0[n], kk, d);
    S.lookX = spring(0, 72, 13); S.lookY = spring(0, 72, 13);
    S.energy = spring(active ? 1 : 0.55, 30, 10); S.lid = spring(active ? 1 : 0.8, 60, 12); S.swim = spring(0, 22, 7);
    S.arms = t0.arms.map((a, i) => ({ c1x: spring(a[0], 62 + (i % 3) * 4, 11.2), c1y: spring(a[1], 62 + (i % 3) * 4, 11.2),
      c2x: spring(a[2], 54 + (i % 3) * 4, 10.6), c2y: spring(a[3], 54 + (i % 3) * 4, 10.6), tx: spring(a[4], 48 + (i % 3) * 4, 10),
      ty: spring(a[5], 48 + (i % 3) * 4, 10), wAmp: spring(a[6], 40, 11), wFreq: spring(a[7], 36, 11) }));
    const all = () => [...COLORS.flatMap(c => S[c]), ...Object.keys(SCALARS).map(n => S[n]), S.lookX, S.lookY, S.energy, S.lid, S.swim,
      ...S.arms.flatMap(a => Object.values(a))];

    let cur = TARGETS[mood] ? mood : "ready", awake = active, px = 0, py = 0, elapsed = 0, last = 0, raf = 0, dead = false;
    let blinkTimer = 2.6, blinkP = 0, blinking = false, swimTimer = 0;
    const still = () => window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
    const rgb = cs => `rgb(${cs.map(s => Math.max(0, Math.min(255, Math.round(s.v)))).join(",")})`;

    function target(m) {
      const t = TARGETS[m];
      for (const c of COLORS) t[c].forEach((v, i) => { S[c][i].target = v; });
      for (const n of Object.keys(SCALARS)) S[n].target = t[n];
      t.arms.forEach((a, i) => { const s = S.arms[i]; [s.c1x.target, s.c1y.target, s.c2x.target, s.c2y.target, s.tx.target, s.ty.target, s.wAmp.target, s.wFreq.target] = a; });
      S.lid.target = awake || m === "alert" || m === "happy" ? 1 : 0.8;  // resting: calm, half-lidded eyes
      S.energy.target = awake ? 1 : 0.55;
    }

    function draw(dt) {
      elapsed += dt;
      if (dt > 0) {  // blink now and then (not with happy crescent eyes)
        blinkTimer -= dt;
        if (blinkTimer <= 0 && !blinking) { if (S.eyeBotArch.v < 0.5) { blinking = true; blinkP = 0; } blinkTimer = 2.6 + Math.random() * 3.4; }
      }
      let blink = 0;
      if (blinking) { blinkP += dt * 7.5; if (blinkP >= 1) blinking = false; else blink = Math.sin(blinkP * Math.PI); }
      if (swimTimer > 0 && (swimTimer -= dt) <= 0) S.swim.target = 0;

      const col = {}; for (const c of COLORS) { S[c].forEach(s => step(s, dt)); col[c] = rgb(S[c]); }
      for (const c of Object.keys(stops)) stops[c].setAttribute("stop-color", col[c]);
      dom.rim.setAttribute("stop-color", col.spotCol);
      const energy = step(S.energy, dt), swim = step(S.swim, dt), lid = step(S.lid, dt);

      const pulse = 0.78 + 0.22 * Math.sin(elapsed * (cur === "alert" ? 7.5 : 2.6));
      dom.spotEls.forEach((sp, i) => { sp.setAttribute("fill", col.spotCol); sp.setAttribute("opacity", ([0.52, 0.46, 0.4, 0.36, 0.38][i] * pulse).toFixed(2)); });
      const cheek = step(S.cheekAlpha, dt).toFixed(2);
      for (const c of [dom.cheekL, dom.cheekR]) { c.setAttribute("fill", col.cheekCol); c.setAttribute("opacity", cheek); }

      const bobAmp = step(S.bobAmp, dt) * energy, bobFreq = step(S.bobFreq, dt) * (0.6 + 0.4 * energy);
      const hover = Math.sin(elapsed * bobFreq) * bobAmp, breath = Math.sin(elapsed * 2.2 - 0.6) * 0.018;
      const hy = step(S.headY, dt) + hover;
      const tilt = step(S.headTilt, dt) + Math.sin(elapsed * 1.1) * 1.4 * energy + swim * 0.35;
      const sx = step(S.scaleX, dt) + breath, sy = step(S.scaleY, dt) - breath;
      dom.head.setAttribute("transform", `translate(160 ${(146 + hy).toFixed(2)}) rotate(${tilt.toFixed(2)}) scale(${sx.toFixed(3)} ${sy.toFixed(3)}) translate(-160 -146)`);
      const sh = 1 - hy * -0.008;
      dom.shadow.setAttribute("rx", f1(66 * sh)); dom.shadow.setAttribute("opacity", Math.max(0.28, 0.62 + hy * 0.01).toFixed(2));
      const fin = step(S.finAngle, dt), finWave = Math.sin(elapsed * 2.8) * 6 * energy;
      dom.finL.setAttribute("transform", `rotate(${f1(fin + finWave)} 101 122)`); dom.finR.setAttribute("transform", `rotate(${f1(-fin - finWave)} 219 122)`);

      const tm = TARGETS[cur], follow = awake ? 1 : 0.35;  // resting: eyes only drift toward the pointer
      S.lookX.target = px * 5.2 * follow + tm.lookOffsetX; S.lookY.target = py * 4 * follow + tm.lookOffsetY;
      const lx = step(S.lookX, dt), ly = step(S.lookY, dt);
      const eTop = step(S.eyeTop, dt) * lid, eBot = step(S.eyeBot, dt), arch = step(S.eyeBotArch, dt), ps = step(S.pupilScale, dt);
      const eL = eyePaths(133, 141, 15.2, eTop, eBot, arch, blink), eR = eyePaths(187, 141, 15.2, eTop, eBot, arch, blink);
      dom.clipL.setAttribute("d", eL.d); dom.clipR.setAttribute("d", eR.d); dom.sockL.setAttribute("d", eL.d); dom.sockR.setAttribute("d", eR.d);
      dom.rimL.setAttribute("d", eL.rim); dom.rimR.setAttribute("d", eR.rim);
      dom.pupilL.setAttribute("transform", `translate(${lx.toFixed(2)} ${ly.toFixed(2)}) translate(133 141) scale(${ps.toFixed(3)}) translate(-133 -141)`);
      dom.pupilR.setAttribute("transform", `translate(${lx.toFixed(2)} ${ly.toFixed(2)}) translate(187 141) scale(${ps.toFixed(3)}) translate(-187 -141)`);
      dom.irisL.setAttribute("fill", col.irisCol); dom.irisR.setAttribute("fill", col.irisCol);
      const bY = 141 + step(S.browY, dt), bL = step(S.browTiltL, dt), bR = step(S.browTiltR, dt), bA = step(S.browAlpha, dt).toFixed(2);
      dom.browL.setAttribute("d", `M121,${f1(bY - bL * 0.45)} Q133,${f1(bY - 3.5)} 145,${f1(bY + bL * 0.45)}`);
      dom.browR.setAttribute("d", `M175,${f1(bY + bR * 0.45)} Q187,${f1(bY - 3.5)} 199,${f1(bY - bR * 0.45)}`);
      for (const b of [dom.browL, dom.browR]) { b.setAttribute("stroke", col.spotCol); b.setAttribute("opacity", bA); }

      const mW = step(S.mouthW, dt), mS = step(S.mouthSmile, dt), mO = Math.max(0, step(S.mouthOpen, dt)), mX = 160 + step(S.mouthSkewX, dt), mY = step(S.mouthY, dt);
      const up = mY + mS * 0.45 - (mO > 3 && mS < 3 ? mO * 0.55 : 0), low = mY + mS + mO * 1.45;
      const open = `M${f1(mX - mW)},${f1(mY)} Q${f1(mX)},${f1(up)} ${f1(mX + mW)},${f1(mY)} Q${f1(mX)},${f1(low)} ${f1(mX - mW)},${f1(mY)} Z`;
      dom.mouth.setAttribute("d", mO > 1.2 ? open : `M${f1(mX - mW)},${f1(mY)} Q${f1(mX)},${f1(mY + mS)} ${f1(mX + mW)},${f1(mY)}`);
      dom.mouthFill.setAttribute("d", open); dom.mouthFill.setAttribute("opacity", Math.min(1, mO / 3).toFixed(2));
      const tongue = Math.max(0, Math.min(1, (mO - 5) / 5)) * Math.max(0, Math.min(1, mS / 6));
      if (tongue > 0.02) { const tw = mW * 0.55, ty = mY + mO * 0.95;
        dom.tongue.setAttribute("d", `M${f1(mX - tw)},${f1(ty)} Q${f1(mX)},${f1(ty - 5.5)} ${f1(mX + tw)},${f1(ty)} Q${f1(mX)},${f1(ty + 5)} ${f1(mX - tw)},${f1(ty)} Z`); }
      dom.tongue.setAttribute("opacity", (tongue * 0.92).toFixed(2));

      const rad = tilt * Math.PI / 180, cos = Math.cos(rad), sin = Math.sin(rad);
      S.arms.forEach((a, i) => {  // the arms hang from the moving mantle, wave, and trail behind when Billbom swims
        const cfg = ARM_CONFIG[i], amp = step(a.wAmp, dt) * (0.45 + 0.55 * energy), freq = step(a.wFreq, dt) * (0.7 + 0.3 * energy);
        const dx0 = (cfg.bx - 160) * sx, dy0 = (cfg.by - 146) * sy;
        const p0 = { x: 160 + dx0 * cos - dy0 * sin, y: 146 + hy + dx0 * sin + dy0 * cos };
        const w1 = Math.sin(elapsed * freq + cfg.phase) * amp * 0.55, w2 = Math.cos(elapsed * freq + cfg.phase + 0.9) * amp;
        const p1 = { x: step(a.c1x, dt) + w1 * 0.6 + swim * 0.3, y: step(a.c1y, dt) + hy * 0.55 };
        const p2 = { x: step(a.c2x, dt) + w1 + swim * 0.7, y: step(a.c2y, dt) + hy * 0.3 + w2 * 0.45 };
        const p3 = { x: step(a.tx, dt) + w2 + swim, y: step(a.ty, dt) + hy * 0.18 + w1 * 0.7 - Math.abs(swim) * 0.25 };
        const g = tentacle(p0, p1, p2, p3, cfg, arms[i].suckers, col.suckerCol);
        arms[i].body.setAttribute("d", g.body); arms[i].sheen.setAttribute("d", g.sheen);
      });

      const fb = Math.max(0, step(S.fxBubbles, dt)); dom.bubbles.setAttribute("opacity", fb.toFixed(2));
      if (fb > 0.02) dom.bubEls.forEach((b, i) => { const c = (elapsed * (0.28 + i * 0.07) + i * 0.35) % 1;
        b.setAttribute("cx", f1([242, 252, 74][i] + Math.sin(elapsed * 2 + i) * 5)); b.setAttribute("cy", f1([148, 134, 152][i] - c * 65));
        b.setAttribute("opacity", (Math.sin(c * Math.PI) * 0.85).toFixed(2)); });
      const ft = Math.max(0, step(S.fxThink, dt)); dom.think.setAttribute("opacity", ft.toFixed(2));
      if (ft > 0.02) dom.thinkEls.forEach((d, i) => { const ang = elapsed * 2.1 + i * Math.PI * 2 / 3;
        d.setAttribute("cx", f1(218 + Math.cos(ang) * 20)); d.setAttribute("cy", f1(66 + Math.sin(ang) * 9 + hy * 0.5)); });
      const fh = Math.max(0, step(S.fxHappy, dt)); dom.happyfx.setAttribute("opacity", fh.toFixed(2));
      if (fh > 0.02) { const at = [[74, 62], [248, 56], [234, 114]]; dom.sparkEls.forEach((s, i) => {
        s.setAttribute("transform", `translate(${at[i][0]} ${f1(at[i][1] + hy * 0.4)}) rotate(${f1(elapsed * 12 * (i % 2 ? -1 : 1))}) scale(${(0.7 + 0.18 * Math.sin(elapsed * 2.2 + i * 2.1)).toFixed(2)})`); }); }
      const fa = step(S.fxAlert, dt);
      [[dom.ring1, 0, 0.65], [dom.ring2, 0.5, 0.55]].forEach(([r, off, a]) => {
        const q = (elapsed * 1.15 + off) % 1; r.setAttribute("r", f1(68 + q * 76)); r.setAttribute("opacity", fa > 0.02 ? ((1 - q) * a * fa).toFixed(2) : "0"); });
    }

    function frame(now) {
      if (dead) return;
      raf = requestAnimationFrame(frame);
      const gap = now - last;
      if (gap < (awake ? 15 : 31)) return;  // 60 frames a second awake, 30 resting
      last = now;
      draw(Math.min(0.036, gap / 1000));
    }
    function still_frame() { all().forEach(settle); draw(0); }
    function run() {
      cancelAnimationFrame(raf);
      if (still()) { still_frame(); return; }
      last = performance.now(); raf = requestAnimationFrame(frame);
    }
    const onMove = e => {
      const r = svg.getBoundingClientRect(); if (!r.width) return;
      px = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / 260));
      py = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / 260));
    };
    addEventListener("pointermove", onMove, { passive: true });
    target(cur); all().forEach(settle); draw(0); run();

    return {
      el: svg,
      mood: () => cur,
      setMood(m) {
        if (!TARGETS[m] || m === cur) return;
        const was = cur; cur = m; target(m);
        S.scaleX.vel += m === "alert" ? 1.5 : -0.9; S.scaleY.vel += m === "alert" ? -1.1 : 1.1; S.headY.vel += m === "happy" ? -45 : 42;
        if (still()) still_frame();
        return was;
      },
      setActive(on) { if (awake === !!on) return; awake = !!on; target(cur); if (still()) still_frame(); },
      boop() {
        if (still()) return;
        S.scaleX.vel += 2.6; S.scaleY.vel -= 2.4; S.headY.vel += 95;
        S.arms.forEach((a, i) => { a.tx.vel += ARM_CONFIG[i].side * 130; a.ty.vel -= 75; });
        blinking = true; blinkP = 0;
      },
      gesture(name) {  // Billbom picks these itself with each answer: wave, nod, boop, cheer
        if (still() || !name || name === "none") return;
        if (name === "boop") return this.boop();
        if (name === "nod") { S.headY.vel += 90; S.headTilt.vel += 25; setTimeout(() => { S.headY.vel -= 70; }, 260); return; }
        if (name === "wave") { const a = S.arms[7]; [0, 380, 760].forEach(t => setTimeout(() => { a.ty.vel -= 240; a.tx.vel += 90; }, t)); return; }
        if (name === "cheer") { S.headY.vel -= 70; [0, 3, 4, 7].forEach(i => { S.arms[i].ty.vel -= 200; S.arms[i].tx.vel += ARM_CONFIG[i].side * 60; }); }
      },
      swim(dx, ms = 2600) {  // gliding across the page: lean in, arms trail behind
        if (still() || !dx) return;
        S.swim.target = -Math.max(-1, Math.min(1, dx / 300)) * 26; swimTimer = ms / 1000 * 0.75;
      },
      destroy() { dead = true; cancelAnimationFrame(raf); removeEventListener("pointermove", onMove); host.innerHTML = ""; },
    };
  }
  return { create, moods: Object.keys(TARGETS) };
})();
