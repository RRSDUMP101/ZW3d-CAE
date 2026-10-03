"use strict";

/* ============================ ตัวช่วย ============================ */
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g,
  c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const f = (x, d = 2) => (x === null || x === undefined || !isFinite(x))
  ? "—" : Number(x).toFixed(d);
const fi = x => (x === null || x === undefined || !isFinite(x))
  ? "—" : Math.round(x).toLocaleString();

async function api(path, opts = {}) {
  const r = await fetch(path, {
    headers: { "Content-Type": "application/json" }, ...opts
  });
  let j = null;
  try { j = await r.json(); } catch (e) { /* ไม่ใช่ JSON */ }
  if (!r.ok) throw new Error((j && j.error) || `HTTP ${r.status}`);
  return j;
}
const get = p => api(p);
const post = (p, b) => api(p, { method: "POST", body: JSON.stringify(b || {}) });
const patch = (p, b) => api(p, { method: "PATCH", body: JSON.stringify(b) });
const del = p => api(p, { method: "DELETE" });

let toastT = null;
function toast(msg, ms = 3000) {
  clearTimeout(toastT);
  let el = $(".toast");
  if (!el) { el = document.createElement("div"); el.className = "toast"; document.body.appendChild(el); }
  el.textContent = msg;
  toastT = setTimeout(() => el.remove(), ms);
}

/* ============================ สถานะ ============================ */
const TABS = [
  { id: "cert", label: "ใบเซอร์" },
  { id: "import", label: "นำเข้า PDF" },
  { id: "mat", label: "วัสดุ CAE" },
  { id: "load", label: "คำนวณโหลด" },
  { id: "check", label: "ตรวจความหนา" },
  { id: "study", label: "Study และส่งออก" },
];
let tab = "cert";
let S = null;          // /api/state
let HEATS = [];
let MATRIX = null;
let STUDIES = [];
let editing = null;    // ฟอร์มใบเซอร์
let importLog = [];

async function refresh(what = "all") {
  const jobs = [];
  if (what === "all" || what === "state") jobs.push(get("/api/state").then(x => S = x));
  if (what === "all" || what === "heats") jobs.push(get("/api/heats").then(x => HEATS = x.heats));
  if (what === "all" || what === "studies") jobs.push(get("/api/studies").then(x => STUDIES = x.studies));
  await Promise.all(jobs);
  if (tab === "check" || what === "all") {
    MATRIX = await get(`/api/matrix?thk=${S.thk}&span=${S.span}`);
  }
  render();
}

/* ============================ หน้าจอ ============================ */
function render() {
  const tb = $("#tabs");
  tb.innerHTML = TABS.map(t =>
    `<button role="tab" aria-selected="${t.id === tab}" data-tab="${t.id}">${t.label}</button>`).join("");
  tb.querySelectorAll("button").forEach(b => b.onclick = async () => {
    tab = b.dataset.tab; editing = null;
    if (tab === "check" && !MATRIX) MATRIX = await get(`/api/matrix?thk=${S.thk}&span=${S.span}`);
    render();
  });
  gauges();
  $("#view").innerHTML = ({
    cert: viewCert, import: viewImport, mat: viewMat,
    load: viewLoad, check: viewCheck, study: viewStudy
  })[tab]();
  wire();
}

function gauges() {
  if (!S) return;
  const ev = S.eval, sel = S.load.selected;
  const cls = { pass: "verdict-pass", marginal: "verdict-warn", fail: "verdict-fail" }[ev.verdict];
  const short = { pass: "ผ่านเกณฑ์", marginal: "ก้ำกึ่ง", fail: "เกินเกณฑ์" }[ev.verdict];
  $("#storeState").textContent = `ฐานข้อมูลในเครื่อง · ${S.heat_count} Heat`;
  $("#gauges").innerHTML = `
    <div class="gauge"><b>${S.heat_count}</b><small>Heat ในทะเบียน</small></div>
    <div class="gauge"><b>${S.lowest ? S.lowest.ys : "—"}<span class="u"> MPa</span></b>
      <small>YS ต่ำสุดในสต็อก${S.lowest ? " · Heat " + S.lowest.heat_no : ""}</small></div>
    <div class="gauge"><b>${f(sel.p_design, 5)}</b>
      <small>Pressure ออกแบบ (MPa) · ${esc(sel.name)}</small></div>
    <div class="gauge"><b>${f(ev.fos_lo, 2)} – ${f(ev.fos_hi, 2)}</b>
      <small>FoS ที่ ${ev.thk} มม. / คาน ${ev.span} มม.</small></div>
    <div class="gauge ${cls}"><b>${short}</b>
      <small>เทียบเกณฑ์ ${fi(ev.allow)} MPa</small></div>`;
}

/* -------------------------- แท็บ 1: ใบเซอร์ -------------------------- */
function viewCert() {
  const rows = HEATS.map(h => {
    const ce = h.ce_check, sp = h.spec_check;
    const ceTag = ce.ok === null ? `<span class="tag warn">ไม่มีค่าเทียบ</span>`
      : ce.ok ? `<span class="tag pass">ตรงกัน</span>`
        : `<span class="tag fail">ต่าง ${f(ce.diff, 3)}</span>`;
    const spTag = sp.ok === null ? `<span class="tag warn">รอผล</span>`
      : sp.ok ? `<span class="tag pass">ผ่าน</span>`
        : `<span class="tag fail" title="${esc(sp.fails.join(' / '))}">ตรวจซ้ำ</span>`;
    return `<tr>
      <td>${esc(h.heat_no)}</td><td>${esc(h.grade_name)}</td>
      <td class="num">${f(h.thk, 1)}</td><td class="num">${fi(h.width)}</td>
      <td class="num">${fi(h.mass_kg)}</td>
      <td class="num">${fi(h.ys)}</td><td class="num">${fi(h.ts)}</td>
      <td class="num">${fi(h.el)}</td>
      <td class="num">${f(h.ce_calc, 3)}</td><td class="num">${f(h.ce_cert, 2)}</td>
      <td>${ceTag}</td><td>${spTag}</td>
      <td>${esc(h.cert_no)}</td><td>${esc(h.seller || "")}</td>
      <td><span class="tag ${h.source === 'pdf' ? 'pass' : 'warn'}">${h.source === 'pdf' ? 'PDF' : 'มือ'}</span></td>
      <td class="row">
        <button class="btn ghost sm" data-edit="${h.id}">แก้</button>
        <button class="btn ghost sm" data-del="${h.id}">ลบ</button></td></tr>`;
  }).join("");

  const bad = HEATS.filter(h => h.spec_check.ok === false);
  const ceBad = HEATS.filter(h => h.ce_check.ok === false);

  return `
  ${editing !== null ? certForm() : ""}
  <section class="block">
    <div class="block-head">
      <div><h2>ทะเบียนใบเซอร์</h2>
        <p>หนึ่งแถวคือหนึ่ง Heat No. · ค่า YS/TS/%EL มาจากชิ้นทดสอบที่ YS ต่ำสุด</p></div>
      <div class="row">
        <button class="btn" id="addCert">เพิ่มด้วยมือ</button>
        <a class="btn ghost" href="/api/export/certs" download>ส่งออก .csv</a>
      </div>
    </div>
    ${HEATS.length ? `<div class="scroll"><table>
      <thead><tr><th>Heat No.</th><th>เกรด</th><th class="num">หนา</th>
      <th class="num">กว้าง</th><th class="num">น้ำหนัก</th>
      <th class="num">YS</th><th class="num">TS</th><th class="num">%EL</th>
      <th class="num">CE คำนวณ</th><th class="num">CE ใบเซอร์</th>
      <th>ตรวจการคีย์</th><th>ตรวจรับ</th><th>เลขที่ใบเซอร์</th>
      <th>ผู้ขาย</th><th>ที่มา</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div>`
      : `<div class="empty">ยังไม่มีใบเซอร์ · ไปที่แท็บนำเข้า PDF เพื่อเริ่ม</div>`}
    <div class="block-body" style="padding-top:10px">
      ${ceBad.length ? `<div class="failbar">มี ${ceBad.length} Heat ที่ค่า CE ไม่ตรงกับใบเซอร์
        (${ceBad.map(h => esc(h.heat_no)).join(", ")}) แปลว่าตัวเลขส่วนผสมถูกคีย์ผิด ต้องแก้ก่อนใช้</div>` : ""}
      ${bad.length ? `<div class="failbar">มี ${bad.length} Heat ที่ไม่ผ่านการตรวจรับ
        (${bad.map(h => esc(h.heat_no)).join(", ")}) ต้องแจ้งจัดซื้อ</div>` : ""}
      <p class="note">ธาตุที่ใบเซอร์เขียนว่า &lt;.02 หรือ &lt;.008 ให้กรอกเป็น 0
        เพื่อให้ค่า CE ที่คำนวณตรงกับที่ผู้ผลิตคำนวณ</p>
    </div>
  </section>`;
}

function certForm() {
  const h = editing && editing.id ? editing : {
    heat_no: "", grade_name: "SS400", cert_no: "", cert_date: "", seller: "",
    mill: "G J Steel Public Company Limited", form: "แผ่นรีดร้อน",
    thk: 2, width: 1524, mass_kg: 0, recv_date: "", po_rrs: "",
    c: 0, si: 0, mn: 0, p: 0, s: 0, cr: 0, mo: 0, ni: 0, cu: 0, v: 0,
    ce_cert: 0, ys: 0, ts: 0, el: 0, note: ""
  };
  const n = (k, lab, step = "0.001") =>
    `<div><label class="f">${lab}</label><input type="number" step="${step}"
      data-k="${k}" value="${h[k] ?? 0}"></div>`;
  const t = (k, lab) =>
    `<div><label class="f">${lab}</label><input type="text"
      data-k="${k}" value="${esc(h[k] || "")}"></div>`;
  return `<section class="block">
    <div class="block-head">
      <div><h2>${editing && editing.id ? "แก้ไข Heat " + esc(editing.heat_no) : "เพิ่มใบเซอร์ด้วยมือ"}</h2>
        <p>กรอกตามที่พิมพ์ในใบเซอร์ ไม่ต้องปัดเศษ · ถ้าไฟล์เป็น PDF ให้ใช้แท็บนำเข้าแทน</p></div>
      <div class="row"><button class="btn" id="saveCert">บันทึก</button>
        <button class="btn ghost" id="cancelCert">ยกเลิก</button></div></div>
    <div class="block-body">
      <fieldset><legend>เอกสารและการรับเข้า</legend><div class="grid">
        ${t("heat_no", "Heat No.")}
        <div><label class="f">เกรด</label><select data-k="grade_name">
          ${(S.grades || []).map(g => `<option ${g === h.grade_name ? "selected" : ""}>${esc(g)}</option>`).join("")}
        </select></div>
        ${t("cert_no", "เลขที่ใบเซอร์")}${t("cert_date", "วันที่ใบเซอร์ (YYYY-MM-DD)")}
        ${t("seller", "ผู้ขาย")}${t("mill", "ผู้ผลิต")}
        ${t("recv_date", "วันที่รับเข้า")}${t("po_rrs", "PO ของเรา")}
        ${n("thk", "ความหนา (มม.)", "0.1")}${n("width", "ความกว้าง (มม.)", "1")}
        ${n("mass_kg", "น้ำหนักรวม (กก.)", "1")}
      </div></fieldset>
      <fieldset><legend>ส่วนผสมทางเคมี (%)</legend><div class="grid">
        ${["c", "si", "mn", "p", "s", "cr", "mo", "ni", "cu", "v"]
      .map(k => n(k, k.toUpperCase())).join("")}
        ${n("ce_cert", "CE IIW จากใบเซอร์", "0.01")}
      </div></fieldset>
      <fieldset><legend>สมบัติเชิงกล — ถ้าทดสอบหลายชิ้นให้กรอกค่าจากชิ้นที่ YS ต่ำสุด</legend>
      <div class="grid">
        ${n("ys", "YS (MPa)", "1")}${n("ts", "TS (MPa)", "1")}${n("el", "Elongation (%)", "1")}
        <div style="grid-column:1/-1"><label class="f">หมายเหตุ</label>
          <input type="text" data-k="note" value="${esc(h.note || "")}"></div>
      </div></fieldset>
    </div></section>`;
}

/* ------------------------ แท็บ 2: นำเข้า PDF ------------------------ */
function viewImport() {
  return `<section class="block">
    <div class="block-head"><div><h2>นำเข้าใบเซอร์จากไฟล์ PDF</h2>
      <p>อ่านอัตโนมัติแล้วตรวจ CE กับสเปกให้ทันที · ตอนนี้รองรับใบเซอร์ของ G J Steel</p></div></div>
    <div class="block-body">
      <div class="grid" style="grid-template-columns:1fr auto;align-items:end">
        <div><label class="f">พาธไฟล์หรือโฟลเดอร์บนเครื่องนี้</label>
          <input type="text" id="pdfPath" placeholder="เช่น C:\\Users\\RRS\\Documents\\ใบเซอร์\\hr_3.0.pdf"></div>
        <button class="btn" id="doImport">นำเข้า</button>
      </div>
      <p class="note">คัดลอกพาธจาก File Explorer มาวางได้เลย ระบบจะคัดลอกไฟล์ PDF
        ไปเก็บไว้คู่กับข้อมูล เพื่อให้ย้อนดูต้นฉบับได้ภายหลัง</p>
      ${importLog.length ? `<pre class="log">${esc(importLog.join("\n"))}</pre>` : ""}
      <div class="warnbar">โปรแกรมไม่บันทึกเองโดยที่คนไม่เห็น ทุกครั้งที่นำเข้า
        ให้ไปตรวจที่แท็บใบเซอร์ว่าค่า CE ขึ้นว่าตรงกัน และสถานะตรวจรับผ่าน</div>
    </div></section>`;
}

/* ------------------------- แท็บ 3: วัสดุ CAE ------------------------- */
function viewMat() {
  const g = S.grade;
  const rows = S.materials.map(m => {
    const ys = m.src === "CERT" ? m.heat_ys : g.ys_min;
    const ts = m.src === "CERT" ? m.heat_ts : g.ts_min;
    return `<tr>
      <td><b>${esc(m.name)}</b></td>
      <td><span class="tag ${m.src === "STD" ? "pass" : "warn"}">${m.src}</span></td>
      <td>${esc(m.heat_no || "-")}</td>
      <td class="num">${fi(g.density)}</td>
      <td class="num">${(g.density / 1e12).toExponential(2)}</td>
      <td class="num">${fi(g.e_mpa)}</td>
      <td class="num">${(g.e_mpa * 1e6).toExponential(2)}</td>
      <td class="num">${f(g.poisson, 2)}</td>
      <td class="num">${fi(ys)}</td><td class="num">${fi(ts)}</td></tr>
      <tr><td colspan="10" style="color:var(--ink-2);font-size:12.5px;white-space:normal">
        ${esc(m.note || "")}</td></tr>`;
  }).join("");
  return `<section class="block">
    <div class="block-head">
      <div><h2>วัสดุสำหรับสร้างในไลบรารี ZW3D</h2>
        <p>สร้างครั้งเดียวต่อเกรด แล้วใช้ซ้ำทุกงาน · อย่าแก้ไลบรารีมาตรฐานของโปรแกรม</p></div>
      <a class="btn ghost" href="/api/export/material" download>ส่งออก material.csv</a>
    </div>
    <div class="scroll"><table><thead><tr>
      <th>Material Name</th><th>ที่มา</th><th>Heat</th>
      <th class="num">Density kg/m³</th><th class="num">Density t/mm³</th>
      <th class="num">E (MPa)</th><th class="num">E (Pa)</th><th class="num">Poisson</th>
      <th class="num">Yield MPa</th><th class="num">Tensile MPa</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
    <div class="block-body">
      <div class="warnbar">ระบบหน่วย mm-N-MPa ใช้ Density หน่วย t/mm³ และ E เป็น MPa ·
        ระบบ SI ใช้ kg/m³ และ Pa — หยิบคอลัมน์ให้ตรงกับที่ตั้งไว้ใน Study</div>
      <p class="note">ตรวจหลังสร้างวัสดุ: วาดกล่อง 100×100×100 มม. ใส่วัสดุนี้
        มวลต้องได้ประมาณ 7.85 กก. ถ้าผิดไปพันเท่าแปลว่ากรอกหน่วย Density ผิด</p>
    </div></section>`;
}

/* ------------------------ แท็บ 4: คำนวณโหลด ------------------------ */
function viewLoad() {
  const b = S.body, L = S.load, geo = L.geometry;
  const inp = (k, lab, step) =>
    `<div><label class="f">${lab}</label><input type="number" step="${step}"
      data-body="${k}" value="${b[k]}"></div>`;
  return `<section class="block">
    <div class="block-head"><div><h2>ขนาดกระบะและน้ำหนักบรรทุก</h2>
      <p>แก้ตัวเลข แล้วค่าทุกหน้าอัปเดตตาม</p></div></div>
    <div class="block-body"><div class="grid">
      ${inp("len_mm", "ความยาวพื้น (มม.)", 10)}
      ${inp("wid_mm", "ความกว้างพื้น (มม.)", 10)}
      ${inp("ht_mm", "ความสูงผนัง (มม.)", 10)}
      ${inp("payload_kg", "น้ำหนักบรรทุกพิกัด (กก.)", 50)}
      ${inp("df", "Dynamic Factor", 0.1)}
    </div>
    <div class="gauges" style="margin-top:14px">
      <div class="gauge"><b>${f(geo.area_m2, 3)}</b><small>พื้นที่พื้น (ตร.ม.)</small></div>
      <div class="gauge"><b>${f(geo.volume_m3, 3)}</b><small>ความจุกระบะ (ลบ.ม.)</small></div>
      <div class="gauge"><b>${fi(geo.rho_max)}</b>
        <small>ความหนาแน่นสูงสุดที่เต็มขอบแล้วไม่เกินพิกัด (กก./ลบ.ม.)</small></div>
    </div></div></section>
  <section class="block">
    <div class="block-head"><div><h2>กรณีบรรทุกและค่า Pressure</h2>
      <p>เลือกกรณีที่จะใช้ออกแบบ ค่าที่เลือกถูกใช้ทุกหน้า</p></div></div>
    <div class="scroll"><table><thead><tr>
      <th>เลือก</th><th>กรณีบรรทุก</th><th class="num">ความหนาแน่น</th>
      <th class="num">น้ำหนัก (กก.)</th><th class="num">เทียบพิกัด</th>
      <th class="num">Pressure ดิบ</th><th class="num">Pressure ออกแบบ (MPa)</th>
      </tr></thead><tbody>
      ${L.cases.map(c => `<tr>
        <td><input type="radio" name="cargo" value="${c.key}"
          ${c.key === b.cargo_key ? "checked" : ""} style="width:auto"></td>
        <td>${esc(c.name)}</td><td class="num">${c.rho ? fi(c.rho) : "—"}</td>
        <td class="num">${fi(c.mass_kg)}</td>
        <td class="num">${f(c.ratio * 100, 0)}%</td>
        <td class="num">${f(c.p_raw, 5)}</td>
        <td class="num"><b>${f(c.p_design, 5)}</b></td></tr>`).join("")}
      </tbody></table></div>
    <div class="block-body">${L.overload_warning ? `<div class="warnbar">
      ความจุกระบะรับวัสดุที่หนาแน่นเกิน ${fi(geo.rho_max)} กก./ลบ.ม. ไม่ได้โดยไม่เกินพิกัด
      คนขับตักเต็มขอบเสมอ จึงควรออกแบบด้วยกรณีทรายหรือกรวด ไม่ใช่พิกัดที่แจ้ง</div>` : ""}
    </div></section>`;
}

/* ----------------------- แท็บ 5: ตรวจความหนา ----------------------- */
function viewCheck() {
  if (!MATRIX) return `<div class="empty">กำลังคำนวณ…</div>`;
  const M = MATRIX, cur = M.current;
  const cell = (S_, t) => {
    const c = M.cells.find(x => x.span === S_ && x.thk === t);
    const here = (S_ === cur.span && t === cur.thk) ? " cell-here" : "";
    return `<td class="cell-${c.verdict}${here}" data-pick="${t}|${S_}"
      title="${esc(c.label)}">${fi(c.stress_lo)}–${fi(c.stress_hi)}
      <small>ยุบ ${f(c.defl_hi, 1)} มม.</small></td>`;
  };
  const sg = M.suggestions.map(s =>
    `<li>หนา <b>${s.thk}</b> มม. คานทุก <b>${s.span}</b> มม. —
      ${fi(s.stress_hi)} MPa, ยุบ ${f(s.defl_hi, 1)} มม., FoS ${f(s.fos_lo, 1)}</li>`).join("");

  return `<section class="block">
    <div class="block-head"><div><h2>ความหนาแผ่นพื้น × ระยะห่างคานรองพื้น</h2>
      <p>ช่วงความเค้น (MPa) ที่ Pressure ${f(M.pressure, 5)} MPa ·
        เกณฑ์ ${fi(cur.allow)} MPa · กดช่องเพื่อเลือกเป็นแบบที่ใช้</p></div></div>
    <div class="block-body">
      <div class="row" style="margin-bottom:12px">
        <div><label class="f">ความหนาที่เลือก (มม.)</label>
          <select data-design="thk">${M.thicknesses.map(t =>
    `<option ${t === cur.thk ? "selected" : ""}>${t}</option>`).join("")}</select></div>
        <div><label class="f">ระยะห่างคาน (มม.)</label>
          <select data-design="span">${M.spans.map(s =>
      `<option ${s === cur.span ? "selected" : ""}>${s}</option>`).join("")}</select></div>
      </div>
      <div class="scroll"><table class="matrix"><thead><tr>
        <th>ระยะคาน \\ ความหนา</th>
        ${M.thicknesses.map(t => `<th class="num">${f(t, 1)} มม.</th>`).join("")}
        </tr></thead><tbody>
        ${M.spans.map(s => `<tr><td class="lab"><b>${s} มม.</b></td>
          ${M.thicknesses.map(t => cell(s, t)).join("")}</tr>`).join("")}
        </tbody></table></div>
      <div class="gauges" style="margin-top:14px">
        <div class="gauge"><b>${fi(cur.stress_lo)} – ${fi(cur.stress_hi)}</b>
          <small>ความเค้นคาดหมาย (MPa)</small></div>
        <div class="gauge"><b>${f(cur.defl_lo, 1)} – ${f(cur.defl_hi, 1)}</b>
          <small>ระยะยุบคาดหมาย (มม.)</small></div>
        <div class="gauge"><b>${f(cur.fos_lo, 2)} – ${f(cur.fos_hi, 2)}</b>
          <small>Factor of Safety</small></div>
        <div class="gauge verdict-${cur.verdict === 'pass' ? 'pass' : cur.verdict === 'marginal' ? 'warn' : 'fail'}">
          <b>${esc(cur.label)}</b><small>ต้องพิสูจน์ด้วย FEA อยู่ดี</small></div>
      </div>
      ${sg ? `<div class="block-body" style="padding:12px 0 0">
        <p class="note" style="margin-bottom:4px">ตัวเลือกที่ผ่านทั้งเกณฑ์ความเค้นและระยะยุบ L/150:</p>
        <ul style="margin:0;padding-left:20px;font-size:13px">${sg}</ul></div>` : ""}
      ${cur.large_displacement ? `<div class="warnbar">ระยะยุบคาดหมาย
        ${f(cur.defl_hi, 1)} มม. เกินสองเท่าของความหนา ${cur.thk} มม.
        แผ่นจะเกิด Membrane Action ทำให้ Linear Static ให้ระยะยุบสูงเกินจริง
        ควรรัน Large Displacement เทียบด้วย</div>` : ""}
      <p class="note">ค่าเป็นช่วงเพราะแผ่นที่เชื่อมติดคานต่อเนื่องมีพฤติกรรม
        อยู่ระหว่างวางอิสระ (ค่าสูง) กับยึดแน่นสองปลาย (ค่าต่ำ)
        ผล FEA จริงควรอยู่ในช่วงนี้ ถ้าออกมาสูงกว่าขอบบน แปลว่าตั้ง Constraint
        หรือทิศ Pressure ผิด</p>
      <p class="note">ตารางนี้คิดเฉพาะน้ำหนักกระจายสม่ำเสมอ ไม่ครอบคลุม
        แรงกระแทกเฉพาะจุดจากการตักเท ซึ่งมักเป็นตัวตัดสินจริงของแผ่นบาง</p>
    </div></section>`;
}

/* ---------------------- แท็บ 6: Study และส่งออก ---------------------- */
function viewStudy() {
  const ev = S.eval, sel = S.load.selected, g = S.grade;
  const m0 = S.materials.find(m => m.src === "STD") || S.materials[0] || { name: "—" };
  const name = `Floor_t${ev.thk}_S${ev.span}`;
  const rows = STUDIES.map(s => `<tr>
    <td><b>${esc(s.name)}</b></td><td>${esc(s.part)}</td>
    <td class="num">${f(s.thk, 1)}</td><td class="num">${fi(s.span)}</td>
    <td class="num">${f(s.pressure, 5)}</td><td>${esc(s.material_name || "")}</td>
    <td class="num">${fi(s.exp_lo)}–${fi(s.exp_hi)}</td>
    <td><input type="number" step="1" data-stress="${s.id}"
      value="${s.stress_actual ?? ""}" placeholder="—" style="width:84px"></td>
    <td><input type="number" step="0.01" data-fos="${s.id}"
      value="${s.fos_actual ?? ""}" placeholder="—" style="width:78px"></td>
    <td>${s.fos_actual === null || s.fos_actual === undefined
      ? '<span class="tag warn">รอผล</span>'
      : (s.fos_actual >= 1.5 ? '<span class="tag pass">ผ่าน</span>'
        : '<span class="tag fail">ไม่ผ่าน</span>')}</td>
    <td>${esc((s.created_at || "").slice(0, 10))}</td>
    <td>${esc((s.heats || []).join(" "))}</td>
    <td><button class="btn ghost sm" data-delstudy="${s.id}">ลบ</button></td></tr>`).join("");

  return `<section class="block">
    <div class="block-head"><div><h2>ใบตั้งค่า Study ปัจจุบัน</h2>
      <p>คัดลอกทีละช่องเข้า ZW3D Simulation</p></div>
      <button class="btn" id="mkStudy">บันทึกเป็น Study</button></div>
    <div class="scroll"><table><tbody>
      <tr><td>ชื่อ Study ที่แนะนำ</td><td><b>${esc(name)}</b></td></tr>
      <tr><td>ชนิด Element</td><td>Shell (Mid-surface จาก Sheet Metal)</td></tr>
      <tr><td>ประเภทการวิเคราะห์</td><td>${ev.large_displacement
      ? "Linear Static + Large Displacement" : "Linear Static"}</td></tr>
      <tr><td>ความหนา Shell</td><td class="num">${f(ev.thk, 1)} มม.</td></tr>
      <tr><td>ระยะห่างคานรองพื้น</td><td class="num">${fi(ev.span)} มม.</td></tr>
      <tr><td>ชื่อวัสดุ</td><td><b>${esc(m0.name)}</b></td></tr>
      <tr><td>Young's Modulus</td><td class="num">${fi(g.e_mpa)} MPa</td></tr>
      <tr><td>Poisson's Ratio</td><td class="num">${f(g.poisson, 2)}</td></tr>
      <tr><td>Density</td><td class="num">${(g.density / 1e12).toExponential(2)} t/mm³
        · ${fi(g.density)} kg/m³</td></tr>
      <tr><td>Yield Strength</td><td class="num">${fi(g.ys_min)} MPa</td></tr>
      <tr><td>Pressure บนผิวพื้น</td>
        <td class="num"><b>${f(sel.p_design, 5)} MPa</b> · ${esc(sel.name)}</td></tr>
      <tr><td>Gravity</td><td>−Z, 9810 mm/s² (ระบบ mm) หรือ 9.81 m/s² (ระบบ SI)</td></tr>
      <tr><td>Constraint</td><td>แนวที่พื้นเชื่อมติดคานรองพื้นทุกตัว</td></tr>
      <tr><td>Symmetry</td><td>ผิวรอยตัดกลางตามแนวยาว ถ้าใช้โมเดลครึ่งเดียว</td></tr>
      <tr><td>Mesh</td><td>15–20 มม. ทั่วไป · 5 มม. ที่แนวเชื่อมและรอยพับ</td></tr>
      <tr><td>เกณฑ์ความเค้น</td><td class="num">${fi(ev.allow)} MPa</td></tr>
      <tr><td>ค่าคาดหมายจากคำนวณมือ</td>
        <td class="num">${fi(ev.stress_lo)}–${fi(ev.stress_hi)} MPa ·
          ยุบ ${f(ev.defl_lo, 1)}–${f(ev.defl_hi, 1)} มม.</td></tr>
    </tbody></table></div>
    <div class="block-body">
      <div class="row">
        <button class="btn" id="exportAll">เขียนไฟล์ทั้งชุดลงโฟลเดอร์</button>
        <a class="btn ghost" href="/api/export/setup" download>study_setup.md</a>
        <a class="btn ghost" href="/api/export/loadcase" download>loadcase.json</a>
        <a class="btn ghost" href="/api/export/material" download>material.csv</a>
        <a class="btn ghost" href="/api/export/trace" download>traceability.csv</a>
      </div>
      <p class="note">ปุ่มแรกเขียนไฟล์ทั้ง 5 แบบลงโฟลเดอร์ชื่อเดียวกับ Study
        ให้วางโฟลเดอร์นั้นไว้ข้างไฟล์ .Z3 เพื่อให้คนที่เปิดต่อรู้ว่าวิเคราะห์ด้วยค่าอะไร</p>
    </div></section>

  <section class="block">
    <div class="block-head"><div><h2>Study ที่บันทึกไว้</h2>
      <p>กรอกความเค้นและ FoS ที่ได้จริงจาก ZW3D กลับเข้ามา</p></div></div>
    ${STUDIES.length ? `<div class="scroll"><table><thead><tr>
      <th>ชื่อ Study</th><th>ชิ้นส่วน</th><th class="num">หนา</th>
      <th class="num">คาน</th><th class="num">Pressure</th><th>วัสดุ</th>
      <th class="num">คาดหมาย MPa</th><th>ความเค้นจริง</th><th>FoS จริง</th>
      <th>ผล</th><th>วันที่</th><th>Heat</th><th></th></tr></thead>
      <tbody>${rows}</tbody></table></div>`
      : `<div class="empty">ยังไม่มี Study · กดบันทึกเป็น Study เมื่อตั้งค่าเสร็จ</div>`}
  </section>`;
}

/* ============================ ผูกอีเวนต์ ============================ */
function wire() {
  const v = $("#view");

  v.querySelectorAll("[data-body]").forEach(el => el.onchange = async e => {
    const n = parseFloat(e.target.value);
    if (!isFinite(n)) return;
    await post("/api/body", { [e.target.dataset.body]: n });
    MATRIX = null; await refresh("state");
  });
  v.querySelectorAll('input[name="cargo"]').forEach(el => el.onchange = async e => {
    await post("/api/body", { cargo_key: e.target.value });
    MATRIX = null; await refresh("state");
  });
  v.querySelectorAll("[data-design]").forEach(el => el.onchange = async e => {
    const n = parseFloat(e.target.value);
    if (!isFinite(n)) return;
    await post("/api/body", { ["design_" + e.target.dataset.design]: n });
    MATRIX = null; await refresh("state");
  });
  v.querySelectorAll("[data-pick]").forEach(el => el.onclick = async e => {
    const [t, s] = e.currentTarget.dataset.pick.split("|").map(Number);
    await post("/api/body", { design_thk: t, design_span: s });
    MATRIX = null; await refresh("state");
  });

  const add = $("#addCert");
  if (add) add.onclick = () => { editing = {}; render(); scrollTo(0, 0); };
  const cancel = $("#cancelCert");
  if (cancel) cancel.onclick = () => { editing = null; render(); };
  const save = $("#saveCert");
  if (save) save.onclick = commitCert;

  v.querySelectorAll("[data-edit]").forEach(el => el.onclick = e => {
    editing = HEATS.find(h => h.id === +e.target.dataset.edit);
    render(); scrollTo(0, 0);
  });
  v.querySelectorAll("[data-del]").forEach(el => el.onclick = async e => {
    const h = HEATS.find(x => x.id === +e.target.dataset.del);
    if (!h || !confirm(`ลบ Heat ${h.heat_no} ออกจากทะเบียน`)) return;
    await del(`/api/heat?id=${h.id}`);
    toast("ลบแล้ว"); await refresh();
  });

  const imp = $("#doImport");
  if (imp) imp.onclick = async () => {
    const p = $("#pdfPath").value.trim();
    if (!p) { toast("ใส่พาธไฟล์ก่อน"); return; }
    imp.disabled = true; imp.textContent = "กำลังอ่าน…";
    try {
      const r = await post("/api/import-pdf", { path: p });
      importLog.unshift(
        `[${new Date().toLocaleTimeString("th-TH")}] ใบเซอร์ ${r.cert_no}` +
        (r.added.length ? `  เพิ่ม ${r.added.join(", ")}` : "") +
        (r.updated.length ? `  อัปเดต ${r.updated.join(", ")}` : "") +
        r.checks.map(c => `\n   Heat ${c.heat_no}: CE คำนวณ ${c.ce_calc.toFixed(3)}` +
          ` ใบเซอร์ ${c.ce_cert} — ${c.label}`).join("") +
        r.warnings.map(w => `\n   เตือน: ${w}`).join(""));
      toast(`นำเข้าสำเร็จ ${r.added.length + r.updated.length} Heat`);
      await refresh();
    } catch (e) {
      importLog.unshift(`[${new Date().toLocaleTimeString("th-TH")}] อ่านไม่ได้ — ${e.message}`);
      toast("อ่านไม่ได้: " + e.message, 5000);
      render();
    } finally { imp.disabled = false; imp.textContent = "นำเข้า"; }
  };

  const mk = $("#mkStudy");
  if (mk) mk.onclick = async () => {
    await post("/api/study", {});
    toast("บันทึก Study แล้ว"); await refresh("studies"); render();
  };
  const exAll = $("#exportAll");
  if (exAll) exAll.onclick = async () => {
    const r = await post("/api/export-all", {});
    toast(`เขียน ${r.files.length} ไฟล์ลง ${r.dir}`, 6000);
  };

  v.querySelectorAll("[data-fos]").forEach(el => el.onchange = async e => {
    const n = parseFloat(e.target.value);
    await patch("/api/study", {
      id: +e.target.dataset.fos, fos_actual: isFinite(n) ? n : null
    });
    await refresh("studies"); render();
  });
  v.querySelectorAll("[data-stress]").forEach(el => el.onchange = async e => {
    const n = parseFloat(e.target.value);
    await patch("/api/study", {
      id: +e.target.dataset.stress, stress_actual: isFinite(n) ? n : null
    });
    await refresh("studies"); render();
  });
  v.querySelectorAll("[data-delstudy]").forEach(el => el.onclick = async e => {
    await del(`/api/study?id=${e.target.dataset.delstudy}`);
    await refresh("studies"); render();
  });
}

async function commitCert() {
  const cert = {}, heat = {};
  const CERT_K = new Set(["cert_no", "cert_date", "seller", "mill", "thk",
    "width", "form", "recv_date", "po_rrs", "grade_name"]);
  document.querySelectorAll("[data-k]").forEach(el => {
    const k = el.dataset.k;
    const val = el.type === "number" ? (parseFloat(el.value) || 0) : el.value;
    (CERT_K.has(k) ? cert : heat)[k] = val;
  });
  if (!heat.heat_no) { toast("ต้องกรอก Heat No."); return; }
  if (!cert.cert_no) { toast("ต้องกรอกเลขที่ใบเซอร์"); return; }
  try {
    await post("/api/heat", { cert, heat });
    editing = null; toast("บันทึกแล้ว"); await refresh();
  } catch (e) { toast("บันทึกไม่สำเร็จ: " + e.message, 5000); }
}

/* ============================ เริ่มทำงาน ============================ */
refresh().catch(e => {
  document.body.innerHTML =
    `<div class="wrap"><section class="block"><div class="block-body">
     <h2>เชื่อมต่อเซิร์ฟเวอร์ไม่ได้</h2>
     <p class="note">${esc(e.message)} — ตรวจว่ารันโปรแกรมอยู่หรือไม่</p>
     </div></section></div>`;
});
