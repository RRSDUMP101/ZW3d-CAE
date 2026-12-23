"use strict";
/* Viewport — มุมมอง 3 มิติของพื้นกระบะแบบหน้าจอ ZW3D Simulation
 *
 * วาดด้วย Canvas 2D ล้วน (ไม่มีไลบรารีภายนอก) ฉายภาพแบบ Orthographic
 * แล้วเรียงหน้าตามความลึก (Painter's algorithm)
 *
 * ค่าสีบนแผ่นเป็นการกระจายโดยประมาณจากสูตรคำนวณมือในแท็บตรวจความหนา
 * ไม่ใช่ผล FEA — ใช้ดูภาพรวมก่อนตั้ง Study จริงใน ZW3D
 */
const Viewport = (() => {
  const VIEWS = {
    iso: { yaw: -0.62, pitch: 0.52 },
    top: { yaw: 0, pitch: Math.PI / 2 },
    front: { yaw: 0, pitch: 0 },
    right: { yaw: -Math.PI / 2, pitch: 0 },
  };
  // แถบสีผลลัพธ์ 9 ระดับ แบบ FEA ทั่วไป (น้ำเงิน → แดง)
  const BANDS = ["#0000FF", "#0059FF", "#00B2FF", "#00FFD5", "#00FF5A",
    "#7DFF00", "#F2FF00", "#FF9900", "#FF0000"];

  let cv, ctx, els = {}, dpr = 1, W = 0, H = 0;
  let cam = { ...VIEWS.iso, zoom: 1, px: 0, py: 0 };
  let opt = { result: "stress", display: "shaded", loads: true, cons: true, walls: true };
  let M = null;          // ข้อมูลโมเดล
  let blank = false;     // หน้าว่าง (รุ่น 2.72): ไม่วาดโมเดล — แท็บ "พื้นกระบะ" ปิดอยู่และไม่มีแท็บอื่นเปิด
  let prims = [];        // primitive ที่ฉายแล้วและเรียงแล้ว
  let fitScale = 1;

  /* ---------------------------------------------------------- math */
  function rot(p) {
    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
    const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const x1 = p[0] * cy - p[1] * sy;
    const y1 = p[0] * sy + p[1] * cy;
    return [x1, y1 * sp + p[2] * cp, y1 * cp - p[2] * sp];   // [sx, sy, depth]
  }
  function scr(r) {
    const s = fitScale * cam.zoom;
    return [W / 2 + cam.px + r[0] * s, H / 2 + cam.py - r[1] * s];
  }
  const lerp = (a, b, t) => a + (b - a) * t;
  function bandColor(t) {
    const i = Math.max(0, Math.min(BANDS.length - 1, Math.floor(t * BANDS.length)));
    return BANDS[i];
  }
  function shade(hex, k) {
    const n = parseInt(hex.slice(1), 16);
    const r = Math.round(((n >> 16) & 255) * k), g = Math.round(((n >> 8) & 255) * k),
      b = Math.round((n & 255) * k);
    return `rgb(${Math.min(255, r)},${Math.min(255, g)},${Math.min(255, b)})`;
  }

  /* ----------------------------------------------- distribution */
  // ตำแหน่งคานรองพื้นตามระยะห่างที่เลือก (คานแรกที่ท้ายกระบะ)
  function members(L, span) {
    const xs = [];
    for (let x = 0; x < L - 40; x += span) xs.push(x);
    xs.push(L);
    return xs;
  }
  // Envelope ระหว่างวางอิสระ (กลางช่วงสูงสุด) กับยึดแน่น (ที่คานสูงสุด)
  function stressAt(u, s) {
    const k = (s / M.span) ** 2;
    const ss = M.stressHi * 4 * u * (s - u) / (s * s);
    const ff = M.stressLo * Math.abs(6 * s * u - 6 * u * u - s * s) / (s * s);
    return Math.max(ss, ff) * k;
  }
  // ระยะยุบแบบวางอิสระ (ขอบบน) — รูปร่าง 16/5·ξ(1−2ξ²+ξ³)
  function deflAt(u, s) {
    const xi = u / s, k = (s / M.span) ** 4;
    return M.deflHi * k * (16 / 5) * xi * (1 - 2 * xi * xi + xi * xi * xi);
  }

  /* ------------------------------------------------------ build */
  function build() {
    prims = [];
    if (!M) return;
    const L = M.L, Wd = M.W, Ht = M.H, x0 = -L / 2, y0 = -Wd / 2;
    const xs = members(L, M.span);
    const showRes = opt.result !== "none";
    const maxV = opt.result === "disp" ? M.deflHi : Math.max(M.stressHi, 1e-9);
    const defScale = opt.result === "disp" && M.deflHi > 0
      ? Math.min(200, (0.05 * Math.max(L, Wd)) / M.deflHi) : 0;
    M.defScale = defScale;
    const zOf = (u, s) => defScale ? -deflAt(u, s) * defScale : 0;

    // แผ่นพื้น — แบ่ง element ตามช่วงคาน
    const NY = 14;
    for (let i = 0; i < xs.length - 1; i++) {
      const a = xs[i], s = xs[i + 1] - xs[i];
      const NX = Math.max(3, Math.round(6 * s / M.span));
      for (let ix = 0; ix < NX; ix++) {
        const u0 = s * ix / NX, u1 = s * (ix + 1) / NX, um = (u0 + u1) / 2;
        const val = opt.result === "disp" ? deflAt(um, s) : stressAt(um, s);
        for (let iy = 0; iy < NY; iy++) {
          const ya = y0 + Wd * iy / NY, yb = y0 + Wd * (iy + 1) / NY;
          const pts = [[x0 + a + u0, ya, zOf(u0, s)], [x0 + a + u1, ya, zOf(u1, s)],
            [x0 + a + u1, yb, zOf(u1, s)], [x0 + a + u0, yb, zOf(u0, s)]];
          prims.push({
            k: "poly", pts, base: showRes ? bandColor(val / maxV) : "#9AA7B4",
            edge: opt.display !== "shaded", val: showRes ? val : null, plate: true, layer: 0
          });
        }
      }
    }

    // คานรองพื้น (Cross member) และคานแชสซี
    // กล่องยาวต้องแบ่งเป็นท่อนสั้น ไม่งั้นเรียงความลึกด้วยจุดกลางหน้าแล้วโผล่ทะลุแผ่นพื้น
    const box = (xa, xb, ya, yb, za, zb, col) => {
      const SEG = 160;
      if (xb - xa > SEG) {
        const n = Math.ceil((xb - xa) / SEG);
        for (let i = 0; i < n; i++) box(lerp(xa, xb, i / n), lerp(xa, xb, (i + 1) / n), ya, yb, za, zb, col);
        return;
      }
      if (yb - ya > SEG) {
        const n = Math.ceil((yb - ya) / SEG);
        for (let i = 0; i < n; i++) box(xa, xb, lerp(ya, yb, i / n), lerp(ya, yb, (i + 1) / n), za, zb, col);
        return;
      }
      const P = (x, y, z) => [x, y, z];
      const f = [
        [P(xa, ya, za), P(xb, ya, za), P(xb, yb, za), P(xa, yb, za)],
        [P(xa, ya, zb), P(xb, ya, zb), P(xb, yb, zb), P(xa, yb, zb)],
        [P(xa, ya, za), P(xb, ya, za), P(xb, ya, zb), P(xa, ya, zb)],
        [P(xa, yb, za), P(xb, yb, za), P(xb, yb, zb), P(xa, yb, zb)],
        [P(xa, ya, za), P(xa, yb, za), P(xa, yb, zb), P(xa, ya, zb)],
        [P(xb, ya, za), P(xb, yb, za), P(xb, yb, zb), P(xb, ya, zb)]];
      f.forEach(pts => prims.push({ k: "poly", pts, base: col, edge: false, solid: true, layer: -1 }));
    };
    const CM = 50, CH = 75;
    xs.forEach(x => {
      const xa = Math.max(0, Math.min(L - CM, x - CM / 2));
      box(x0 + xa, x0 + xa + CM, y0, y0 + Wd, -CH, -1, "#5E6E7E");
    });
    [-0.28, 0.28].forEach(f =>
      box(x0, x0 + L, f * Wd - 35, f * Wd + 35, -CH - 110, -CH, "#43505C"));

    // ผนังกระบะ (โปร่งแสง)
    if (opt.walls) {
      const wall = pts => prims.push({ k: "poly", pts, base: "#7F93A6", alpha: .16, edge: true, wall: true, layer: 1 });
      wall([[x0, y0, 0], [x0 + L, y0, 0], [x0 + L, y0, Ht], [x0, y0, Ht]]);
      wall([[x0, -y0, 0], [x0 + L, -y0, 0], [x0 + L, -y0, Ht], [x0, -y0, Ht]]);
      wall([[x0 + L, y0, 0], [x0 + L, -y0, 0], [x0 + L, -y0, Ht * 1.6], [x0 + L, y0, Ht * 1.6]]);
      wall([[x0, y0, 0], [x0, -y0, 0], [x0, -y0, Ht], [x0, y0, Ht]]);
    }

    // Constraint — แนวเชื่อมกับคานรองพื้น (สีเขียว)
    if (opt.cons) {
      xs.forEach(x => {
        const xx = x0 + Math.max(CM / 2, Math.min(L - CM / 2, x));
        prims.push({ k: "line", a: [xx, y0, 2], b: [xx, -y0, 2], col: "#1E9E4A", w: 3, layer: 1 });
        for (let j = 0; j <= 6; j++) {
          const y = y0 + Wd * j / 6;
          prims.push({
            k: "poly", base: "#1E9E4A", glyph: true, layer: -1,
            pts: [[xx, y, 2], [xx - 28, y - 22, -40], [xx + 28, y + 22, -40]]
          });
        }
      });
    }

    // Load — Pressure (ลูกศรแดง) และ Gravity
    if (opt.loads) {
      const NXA = Math.max(4, Math.round(L / 330)), NYA = 5;
      for (let i = 0; i <= NXA; i++) for (let j = 0; j <= NYA; j++) {
        const x = x0 + L * i / NXA, y = y0 + Wd * j / NYA;
        const loc = locate(xs, x - x0);
        const z = loc ? zOf(loc.u, loc.s) : 0;
        prims.push({ k: "arrow", a: [x, y, z + 190], b: [x, y, z + 6], col: "#D3261C", w: 1.6, layer: 1 });
      }
      const gx = x0 - 260, gy = y0 - 200;
      prims.push({ k: "arrow", a: [gx, gy, 300], b: [gx, gy, -40], col: "#8A2BE2", w: 2.4, label: "g", layer: 1 });
    }

    // ฉายภาพทั้งหมด แล้ววาดเป็นชั้น (ใต้พื้น → พื้น → เหนือพื้น เมื่อมองจากด้านบน)
    // ภายในชั้นเดียวกันเรียงจากไกลไปใกล้
    prims.forEach(p => {
      const ptsR = (p.k === "poly" ? p.pts : [p.a, p.b]).map(rot);
      p.r = ptsR;
      p.s = ptsR.map(scr);
      p.d = ptsR.reduce((t, r) => t + r[2], 0) / ptsR.length + (p.k === "poly" ? 0 : -2);
      if (p.k === "poly" && !p.alpha && !p.glyph) {
        const [a, b, c] = ptsR;
        const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
        const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
        const nz = ux * vy - uy * vx, len = Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, nz) || 1;
        p.light = 0.62 + 0.38 * Math.abs(nz / len);
      }
    });
    const dir = cam.pitch >= 0 ? 1 : -1;
    prims.sort((a, b) => dir * (a.layer - b.layer) || b.d - a.d);
  }

  function locate(xs, x) {
    for (let i = 0; i < xs.length - 1; i++)
      if (x >= xs[i] - 1e-6 && x <= xs[i + 1] + 1e-6) return { u: x - xs[i], s: xs[i + 1] - xs[i] };
    return null;
  }

  /* ------------------------------------------------------- draw */
  function draw() {
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    if (!M || blank) { prims = []; if (els.probe) els.probe.hidden = true; return; }
    build();
    const ink = getComputedStyle(cv).color || "#1E2B38";
    ctx.lineJoin = "round";
    for (const p of prims) {
      if (p.k === "poly") {
        ctx.beginPath();
        p.s.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
        ctx.closePath();
        if (opt.display !== "wire" || p.glyph) {
          ctx.globalAlpha = p.alpha || 1;
          ctx.fillStyle = p.light ? shade(p.base, p.light) : p.base;
          ctx.fill();
          ctx.globalAlpha = 1;
        }
        if (p.edge || opt.display === "wire") {
          ctx.strokeStyle = p.plate ? "rgba(20,30,40,.45)" : (p.wall ? "rgba(40,60,80,.55)" : "rgba(15,20,25,.6)");
          ctx.lineWidth = p.plate ? .5 : .8;
          ctx.stroke();
        }
      } else {
        const [[ax, ay], [bx, by]] = p.s;
        ctx.strokeStyle = p.col; ctx.fillStyle = p.col; ctx.lineWidth = p.w;
        ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
        if (p.k === "arrow") {
          const ang = Math.atan2(by - ay, bx - ax), h = 7 + p.w * 1.5;
          ctx.beginPath(); ctx.moveTo(bx, by);
          ctx.lineTo(bx - h * Math.cos(ang - .38), by - h * Math.sin(ang - .38));
          ctx.lineTo(bx - h * Math.cos(ang + .38), by - h * Math.sin(ang + .38));
          ctx.closePath(); ctx.fill();
          if (p.label) {
            ctx.font = "600 13px IBM Plex Mono, monospace";
            ctx.fillText(p.label, ax + 6, ay + 4);
          }
        }
      }
    }
    triad(ink);
    legend();
  }

  function triad(ink) {
    const ox = 46, oy = H - 46, len = 30;
    const ax = [["X", [1, 0, 0], "#D32F2F"], ["Y", [0, 1, 0], "#2E9E4A"], ["Z", [0, 0, 1], "#1667C7"]];
    ax.map(([n, v, c]) => ({ n, c, r: rot(v) }))
      .sort((a, b) => b.r[2] - a.r[2])
      .forEach(({ n, c, r }) => {
        const ex = ox + r[0] * len, ey = oy - r[1] * len;
        ctx.strokeStyle = c; ctx.fillStyle = c; ctx.lineWidth = 2.4;
        ctx.beginPath(); ctx.moveTo(ox, oy); ctx.lineTo(ex, ey); ctx.stroke();
        ctx.font = "600 11px IBM Plex Mono, monospace";
        ctx.fillText(n, ox + r[0] * (len + 9) - 4, oy - r[1] * (len + 9) + 4);
      });
    ctx.fillStyle = ink;
    ctx.beginPath(); ctx.arc(ox, oy, 2.5, 0, 7); ctx.fill();
  }

  function legend() {
    const el = els.legend;
    if (!el) return;
    if (!M || opt.result === "none") { el.hidden = true; return; }
    el.hidden = false;
    const disp = opt.result === "disp";
    const maxV = disp ? M.deflHi : M.stressHi;
    const n = BANDS.length;
    let rows = "";
    for (let i = n - 1; i >= 0; i--) {
      rows += `<i style="background:${BANDS[i]}"></i><span>${(maxV * (i + 1) / n).toFixed(disp ? 2 : 1)}</span>`;
    }
    rows += `<i></i><span>${(0).toFixed(disp ? 2 : 1)}</span>`;
    el.innerHTML = `<h4>${disp ? "Displacement (mm)" : "Stress (MPa)"}</h4>
      <div class="lg">${rows}</div>
      <div class="lgf">${disp
        ? `วางอิสระ (ขอบบน) · สเกลการเสียรูป ×${Math.round(M.defScale || 0)}`
        : `Envelope วางอิสระ/ยึดแน่น · เกณฑ์ ${M.allow.toFixed(0)} MPa`}</div>`;
  }

  /* ------------------------------------------------------ fit */
  function fit() {
    if (!M) return;
    const R = Math.hypot(M.L, M.W, M.H * 1.6) / 2 + 150;
    fitScale = Math.min(W, H) / (1.7 * R);
    cam.zoom = 1; cam.px = 0; cam.py = 0;
  }

  /* ---------------------------------------------------- input */
  function bindInput() {
    let drag = null;
    const pointers = new Map();
    cv.addEventListener("contextmenu", e => e.preventDefault());
    cv.addEventListener("pointerdown", e => {
      cv.setPointerCapture(e.pointerId);
      pointers.set(e.pointerId, [e.clientX, e.clientY]);
      const pan = e.button === 2 || e.shiftKey;
      drag = { x: e.clientX, y: e.clientY, pan, pinch: pointers.size === 2 ? pinchDist() : null };
      cv.classList.add("drag");
      if (els.probe) els.probe.hidden = true;
    });
    const pinchDist = () => {
      const [a, b] = [...pointers.values()];
      return Math.hypot(a[0] - b[0], a[1] - b[1]);
    };
    cv.addEventListener("pointermove", e => {
      if (!drag) { probe(e); return; }
      pointers.set(e.pointerId, [e.clientX, e.clientY]);
      if (pointers.size === 2 && drag.pinch) {
        const d = pinchDist();
        cam.zoom = Math.max(.2, Math.min(12, cam.zoom * d / drag.pinch));
        drag.pinch = d; draw(); return;
      }
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      drag.x = e.clientX; drag.y = e.clientY;
      if (drag.pan) { cam.px += dx; cam.py += dy; }
      else {
        cam.yaw += dx * 0.008;
        cam.pitch = Math.max(-Math.PI / 2, Math.min(Math.PI / 2, cam.pitch + dy * 0.008));
      }
      draw();
    });
    const up = e => {
      pointers.delete(e.pointerId);
      if (!pointers.size) { drag = null; cv.classList.remove("drag"); }
    };
    cv.addEventListener("pointerup", up);
    cv.addEventListener("pointercancel", up);
    cv.addEventListener("pointerleave", () => { if (els.probe) els.probe.hidden = true; });
    cv.addEventListener("wheel", e => {
      e.preventDefault();
      const rect = cv.getBoundingClientRect();
      const mx = e.clientX - rect.left - W / 2 - cam.px, my = e.clientY - rect.top - H / 2 - cam.py;
      const k = Math.exp(-e.deltaY * 0.0015);
      const nz = Math.max(.2, Math.min(12, cam.zoom * k)), r = nz / cam.zoom;
      cam.px -= mx * (r - 1); cam.py -= my * (r - 1); cam.zoom = nz;
      draw();
    }, { passive: false });
  }

  function inside(pt, poly) {
    let c = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i], [xj, yj] = poly[j];
      if ((yi > pt[1]) !== (yj > pt[1]) &&
        pt[0] < (xj - xi) * (pt[1] - yi) / (yj - yi) + xi) c = !c;
    }
    return c;
  }
  function probe(e) {
    const el = els.probe;
    if (!el || blank || opt.result === "none") return;
    const rect = cv.getBoundingClientRect();
    const pt = [e.clientX - rect.left, e.clientY - rect.top];
    for (let i = prims.length - 1; i >= 0; i--) {
      const p = prims[i];
      if (p.k !== "poly" || p.wall || p.glyph) continue;
      if (!inside(pt, p.s)) continue;
      if (p.val === null || p.val === undefined) break;
      el.hidden = false;
      el.textContent = opt.result === "disp" ? `${p.val.toFixed(2)} mm` : `${p.val.toFixed(1)} MPa`;
      el.style.left = (pt[0] + 14) + "px";
      el.style.top = (pt[1] + 10) + "px";
      return;
    }
    el.hidden = true;
  }

  /* ---------------------------------------------------- public */
  function resize() {
    const r = cv.getBoundingClientRect();
    if (!r.width || !r.height) return;
    dpr = window.devicePixelRatio || 1;
    const firstFit = !W;
    W = r.width; H = r.height;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    if (firstFit || !fitScale || fitScale === 1) fit();
    else {
      const R = M ? Math.hypot(M.L, M.W, M.H * 1.6) / 2 + 150 : 1;
      fitScale = Math.min(W, H) / (1.7 * R);
    }
    draw();
  }

  return {
    init(canvas, elements) {
      cv = canvas; ctx = cv.getContext("2d"); els = elements || {};
      bindInput();
      new ResizeObserver(resize).observe(cv);
    },
    setModel(m) {
      const first = !M;
      M = m;
      if (first) fit(); else {
        const R = Math.hypot(M.L, M.W, M.H * 1.6) / 2 + 150;
        fitScale = Math.min(W || 1, H || 1) / (1.7 * R);
      }
      draw();
    },
    set(o) { Object.assign(opt, o); draw(); },
    get opts() { return { ...opt }; },
    view(name) {
      if (name === "fit") fit();
      else if (VIEWS[name]) { Object.assign(cam, VIEWS[name]); fit(); }
      draw();
    },
    redraw: draw,
    setBlank(on) { blank = !!on; draw(); },
    BANDS,
  };
})();
