"use strict";
/* RRS CAE — หน้าจอแบบ ZW3D Simulation
 *
 * Ribbon (คำสั่ง) → ฟอร์มคำสั่งใน Manager (✓ / ✗) → อัปเดตฐานข้อมูลผ่าน REST API
 * Study Manager แสดงต้นไม้ Part · วัสดุ · Constraint · Load · Mesh · ผลคาดหมาย
 * พื้นที่ทำงานมีแท็บ 3D Viewport และแท็บตาราง (ใบเซอร์ วัสดุ กรณีบรรทุก ตารางความหนา Study)
 */

/* ============================ ตัวช่วย ============================ */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g,
  c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const f = (x, d = 2) => (x === null || x === undefined || x === "" || !isFinite(x))
  ? "—" : Number(x).toFixed(d);
const fi = x => (x === null || x === undefined || x === "" || !isFinite(x))
  ? "—" : Math.round(x).toLocaleString("en-US");
const studyName = (t, s) => `Floor_t${+t}_S${+s}`;

const NET_TXT = "ติดต่อโปรแกรมไม่ได้ — ตรวจว่า RRS CAE ยังเปิดอยู่ แล้วลองอีกครั้ง";
async function api(path, opts = {}) {
  let r;
  try { r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts }); }
  catch (e) { const x = new Error(NET_TXT); x.net = true; throw x; }      // เดิมขึ้นข้อความอังกฤษของเบราว์เซอร์ "Failed to fetch"
  Sys.sawVersion(r.headers.get("X-RRS-Version"));
  let j = null;
  try { j = await r.json(); } catch (e) { /* ไม่ใช่ JSON */ }
  if (!r.ok) throw new Error((j && j.error) || `HTTP ${r.status}`);
  return j;
}
const get = p => api(p);
const post = (p, b) => api(p, { method: "POST", body: JSON.stringify(b || {}) });
const patch = (p, b) => api(p, { method: "PATCH", body: JSON.stringify(b) });
const del = p => api(p, { method: "DELETE" });

const store = {
  get(k, d) { try { return localStorage.getItem("rrs." + k) ?? d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("rrs." + k, v); } catch (e) { /* โหมดส่วนตัว */ } },
};

let toastT = null;
function toast(msg, ms = 3000) {
  const el = $("#toast");
  clearTimeout(toastT);
  el.textContent = msg; el.hidden = false;
  toastT = setTimeout(() => { el.hidden = true; }, ms);
}

function log(msg, type = "") {
  const box = $("#log");
  const t = new Date().toLocaleTimeString("th-TH");
  const line = document.createElement("div");
  line.innerHTML = `<span class="t">[${t}]</span> <span class="${type}">${esc(msg)}</span>`;
  box.appendChild(line);
  while (box.childElementCount > 300) box.firstChild.remove();
  box.scrollTop = box.scrollHeight;
}

function prompt_(msg) { const p = $("#statusbar .prompt"); if (p) p.textContent = msg; }

/* ============================ ไอคอน ============================ */
const IC = {
  study: '<path d="M8 3h8v3H8z"/><path d="M6 5H5v16h14V5h-1"/><path d="M8 11h8M8 15h8M8 19h5"/>',
  list: '<path d="M8 6h12M8 12h12M8 18h12"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
  material: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
  cert: '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4M9 12h7M9 16h5"/>',
  body: '<path d="M2 9h17l-2 8H4z"/><path d="M19 9l3-4"/><circle cx="7" cy="19.5" r="1.5"/><circle cx="15" cy="19.5" r="1.5"/>',
  shell: '<path d="M3 10l9-4 9 4-9 4z"/><path d="M3 14l9 4 9-4"/>',
  fixed: '<path d="M4 17h16"/><path d="M6 17l-2 3M10 17l-2 3M14 17l-2 3M18 17l-2 3"/><path d="M8 13l4-8 4 8z"/>',
  pressure: '<path d="M3 20h18"/><path d="M6 4v12M12 4v12M18 4v12"/><path d="M4 14l2 2 2-2M10 14l2 2 2-2M16 14l2 2 2-2"/>',
  gravity: '<path d="M12 3v14"/><path d="M7 12l5 5 5-5"/><path d="M5 21h14"/>',
  mesh: '<path d="M4 4h16v16H4z"/><path d="M4 9.3h16M4 14.6h16M9.3 4v16M14.6 4v16M4 20L20 4"/>',
  matrix: '<path d="M3 4h18v16H3z"/><path d="M3 9h18M3 14h18M9 4v16M15 4v16"/>',
  cargo: '<path d="M3 19h18"/><path d="M5 19c1-6 4-10 7-10s6 4 7 10"/><path d="M9 14h.01M13 12h.01M15 15h.01"/>',
  stress: '<rect x="3" y="4" width="4" height="16" fill="#1f5fff" stroke="none"/><rect x="7" y="4" width="4" height="16" fill="#00d08a" stroke="none"/><rect x="11" y="4" width="4" height="16" fill="#f2e600" stroke="none"/><rect x="15" y="4" width="5" height="16" fill="#ff3b1f" stroke="none"/><path d="M3 4h17v16H3z"/>',
  disp: '<path d="M3 7h18" stroke-dasharray="2 2"/><path d="M3 7c4 0 5 9 9 9s5-9 9-9"/>',
  none: '<path d="M3 15l9 4 9-4-9-4z"/><path d="M3 15V9l9-4 9 4v6"/>',
  sheet: '<path d="M5 3h14v18H5z"/><path d="M8 8h8M8 12h8M8 16h5"/>',
  export: '<path d="M12 3v12"/><path d="M7 10l5 5 5-5"/><path d="M4 17v3h16v-3"/>',
  import: '<path d="M12 15V3"/><path d="M7 8l5-5 5 5"/><path d="M4 17v3h16v-3"/>',
  add: '<path d="M12 5v14M5 12h14"/>',
  csv: '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4"/><path d="M9 13h6M9 17h6M12 11v8"/>',
  iso: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
  top: '<path d="M5 5h14v14H5z"/><path d="M12 9v6M9 12h6"/>',
  front: '<path d="M5 7h14v12H5z"/><path d="M5 7l3-3h14v12l-3 3"/>',
  right: '<path d="M9 5h10v14H9z"/><path d="M9 5L5 8v14l4-3"/>',
  fit: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/><path d="M9 9h6v6H9z"/>',
  shaded: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z" fill="currentColor" fill-opacity=".35"/>',
  wire: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z" stroke-dasharray="2 1.5"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
  walls: '<path d="M3 18V8l4 2v10M21 18V8l-4 2v10M7 20h10"/>',
  panel: '<path d="M3 4h18v16H3z"/><path d="M9 4v16"/>',
  output: '<path d="M3 4h18v16H3z"/><path d="M3 15h18M6 18h6"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6L19 19M5 19l1.4-1.4M17.6 6.4L19 5"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  auto: '<circle cx="12" cy="12" r="8"/><path d="M12 4v16" /><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
  save: '<path d="M5 3h12l3 3v15H5z"/><path d="M8 3v5h8V3M8 21v-7h8v7"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  folder: '<path d="M3 6h7l2 2h9v11H3z"/>',
  heat: '<path d="M12 3c3 4 6 6 6 10a6 6 0 0 1-12 0c0-2 1-3 2-4 0 2 1 3 2 3 0-3 0-6 2-9z"/>',
  result: '<path d="M4 20V10M9 20V6M14 20v-8M19 20V4"/>',
  power: '<path d="M12 3v9"/><path d="M6.3 6.3a8 8 0 1 0 11.4 0"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14M12 17h.01"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1"/><path d="M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1"/>',
  plug: '<path d="M9 3v5M15 3v5"/><path d="M6 8h12v3a6 6 0 0 1-12 0z"/><path d="M12 17v4"/>',
  report: '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4"/><path d="M9 14l2 2 4-4"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  ai: '<path d="M4 5h16v11H9l-5 4z"/><path d="M12 7.5l.9 2.1 2.1.9-2.1.9-.9 2.1-.9-2.1-2.1-.9 2.1-.9z"/>',
};
function icon(name, cls = "") {
  return `<svg viewBox="0 0 24 24" class="${cls}" fill="none" stroke="currentColor" stroke-width="1.6"
    stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${IC[name] || ""}</svg>`;
}

/* ============================ สถานะ ============================ */
let S = null;          // /api/state
let HEATS = [];
let MATRIX = null;
let STUDIES = [];
let ZW = null;         // /api/zw3d/package
let ZWREPORTS = [];    // /api/zw3d/reports
let ribbonTab = "fea";   // เปิดที่หน้าวิเคราะห์โครงสร้างทุกครั้ง ไม่จำแท็บเดิม (เคยทำให้เข้าใจว่าเป็นรุ่นเก่า)
let mgrTab = "study";
let cmd = null;        // คำสั่งที่เปิดอยู่ใน Manager
// "3d" = พื้นหลังของพื้นที่งาน (อยู่ในรายการเสมอ) · แท็บ "พื้นกระบะ" ของมันมีเฉพาะตอน floorOpen
let docs = [{ id: "3d", title: "พื้นกระบะ", icon: "none" }];
let activeDoc = "3d";
// รุ่น 2.72: ภาพพื้นกระบะแบบคำนวณมือเป็นของส่วน Simulation เดิม ไม่เปิดเองอีกแล้ว — เดิมแท็บ "พื้นกระบะ" ค้างอยู่ทุกหน้า
// กดเข้าไประหว่างทำงาน FEA แล้วเห็นแผ่นพื้นของ Study เก่าที่ไม่เกี่ยวกับแบบบนจอ
//   floorOpen = แท็บ "พื้นกระบะ" เปิดอยู่ (เปิดเมื่อเข้าแท็บ Simulation หรือสั่งดูภาพนั้น · ปิดด้วย × หรือเมื่อกลับมาหน้างานโครงสร้าง FEA)
//   ไม่มีแท็บไหนเปิด = หน้าว่าง (blankDoc)
//   wsTab = แท็บบนแถบคำสั่งล่าสุดที่ไม่ใช่ "มุมมอง" (แท็บมุมมองใช้ร่วมกันทั้งสองหน้างาน จึงไม่เปลี่ยนหน้างาน)
let floorOpen = false;
let wsTab = "fea";
let feaReady = false;                      // FEA.init() เสร็จแล้ว — ก่อนหน้านั้นแผงซ้ายยังเป็นของส่วนเดิม
const simWs = () => wsTab !== "fea";
const blankDoc = () => activeDoc === "3d" && !floorOpen;
const FEA_DOCS = new Set(["fea", "feamodels", "featm", "feaadv", "feamount"]);
// แท็บ "มุมมอง" และ "ผู้ช่วย AI" ใช้ร่วมกันทั้งสองหน้างาน จึงไม่เปลี่ยนหน้างาน
function setRibbon(k) { ribbonTab = k; if (k !== "view" && k !== "ai") wsTab = k; }
let selNode = null;
const collapsed = new Set(["studies", "fea:g:saved"]);
// หน้าโครงสร้าง FEA เปิดอยู่: แผงซ้ายและแถบสถานะต้องเป็นของแบบ FEA — ผลคำนวณมือของส่วน Simulation เดิมห้ามขึ้นคู่กัน
// หน้าคู่มือเป็นกลาง: คงแผงซ้ายของงานที่ทำอยู่ก่อนเปิดคู่มือ
let feaLast = true;
// หน้าว่างนับเป็นหน้างานตามแท็บบนแถบคำสั่ง: อยู่ฝั่งโครงสร้าง FEA แผงซ้ายยังเป็นต้นไม้ของแบบ FEA
// หน้าผู้ช่วย AI เป็นกลางเหมือนคู่มือ: แผงซ้ายและแถบสถานะยังเป็นของแบบที่กำลังถามถึง
const feaCtx = () => { if (activeDoc !== "help" && activeDoc !== "ai") feaLast = FEA_DOCS.has(activeDoc) || (feaReady && blankDoc() && !simWs()); return feaLast; };

async function refresh(what = "all") {
  const jobs = [];
  if (what === "all" || what === "state") jobs.push(get("/api/state").then(x => S = x));
  if (what === "all" || what === "heats") jobs.push(get("/api/heats").then(x => HEATS = x.heats));
  if (what === "all" || what === "studies") jobs.push(get("/api/studies").then(x => STUDIES = x.studies));
  await Promise.all(jobs);
  if (what === "all" || what === "state")
    MATRIX = await get(`/api/matrix?thk=${S.thk}&span=${S.span}`);
  if ((what === "all" || what === "state") && docs.find(d => d.id === "zw3d")) await loadZw3d();
  renderAll();
}

/* ============================ Ribbon ============================ */
const dl = href => () => { const a = document.createElement("a"); a.href = href; a.download = ""; document.body.appendChild(a); a.click(); a.remove(); };
const vpOn = (k, v) => () => Viewport.opts[k] === v;
// ปุ่มที่ปรับภาพพื้นกระบะ: เปิดแท็บ "พื้นกระบะ" ให้เห็นผลด้วย (รุ่น 2.72 แท็บนี้ปิดได้ จึงอาจไม่ได้เปิดอยู่)
const vpDo = o => () => { setVp(typeof o === "function" ? o() : o); openFloor(); };

const RIBBON = {
  fea: FEA.ribbon,
  ai: AI.ribbon,
  sim: {
    label: "Simulation", groups: [
      { name: "Study", btns: [
        { label: "Study ใหม่", icon: "study", ic: "blue", tip: "บันทึกค่าปัจจุบันเป็น Study สำหรับตั้งใน ZW3D", run: () => openCmd("study") },
        { label: "Study ที่บันทึก", icon: "list", ic: "steel", tip: "ดู Study ทั้งหมดและกรอกผลจาก ZW3D กลับ", run: () => openDoc("studies") }] },
      { name: "วัสดุ", btns: [
        { label: "วัสดุ", icon: "material", ic: "steel", tip: "Material Card ที่จะสร้างในไลบรารี ZW3D", run: () => openCmd("material") },
        { label: "ใบเซอร์", icon: "cert", ic: "amber", tip: "ทะเบียนใบเซอร์ (Mill Certificate) ราย Heat", run: () => openDoc("certs") }] },
      { name: "รูปทรง", btns: [
        { label: "ขนาดกระบะ", icon: "body", ic: "steel", tip: "ขนาดพื้น ความสูงผนัง และน้ำหนักบรรทุกพิกัด", run: () => openCmd("body") },
        { label: "Shell", icon: "shell", ic: "blue", tip: "ความหนาแผ่นพื้น (Shell thickness)", run: () => openCmd("shell") }] },
      { name: "Constraint", btns: [
        { label: "Fixed", icon: "fixed", ic: "green", tip: "ยึดแนวเชื่อมกับคานรองพื้น และระยะห่างคาน", run: () => openCmd("constraint") }] },
      { name: "Load", btns: [
        { label: "Pressure", icon: "pressure", ic: "red", tip: "แรงดันบนผิวพื้นจากกรณีบรรทุก", run: () => openCmd("pressure") },
        { label: "Gravity", icon: "gravity", ic: "violet", tip: "แรงโน้มถ่วงทิศ −Z", run: () => openCmd("gravity") }] },
      { name: "Mesh", btns: [
        { label: "Mesh", icon: "mesh", ic: "steel", tip: "ขนาด Element ที่แนะนำ", run: () => openCmd("mesh") }] },
      { name: "ตรวจสอบ", btns: [
        { label: "ตารางความหนา", icon: "matrix", ic: "blue", tip: "ความหนา × ระยะคาน — กดช่องเพื่อเลือกแบบ", run: () => openDoc("matrix") },
        { label: "กรณีบรรทุก", icon: "cargo", ic: "amber", tip: "Pressure ของทุกกรณีบรรทุก", run: () => openDoc("loads") }] },
      { name: "ผลลัพธ์", btns: [
        { label: "Stress", icon: "stress", tip: "แสดงความเค้นโดยประมาณบน Viewport", run: vpDo({ result: "stress" }), on: vpOn("result", "stress") },
        { label: "Displace", icon: "disp", ic: "blue", tip: "แสดงระยะยุบโดยประมาณและรูปร่างเสียรูป", run: vpDo({ result: "disp" }), on: vpOn("result", "disp") },
        { label: "รูปทรง", icon: "none", ic: "steel", tip: "แสดงรูปทรงอย่างเดียว", run: vpDo({ result: "none" }), on: vpOn("result", "none") }] },
      { name: "ส่งออก", btns: [
        { label: "ใบตั้งค่า", icon: "sheet", ic: "steel", tip: "ใบตั้งค่า Study สำหรับคีย์ตามใน ZW3D", run: () => openDoc("setup") },
        { label: "ส่งออกไป ZW3D", icon: "export", ic: "green", tip: "เขียนค่าทั้งหมดที่ ZW3D ใช้ทำ Simulation ลงโฟลเดอร์ชื่อเดียวกับ Study", run: () => openCmd("export") },
        { label: "ZW3D 2027", icon: "link", ic: "blue", tip: "แพ็กเกจและ add-on สำหรับ ZW3D WuKong 2027", run: () => openDoc("zw3d") }] },
    ]
  },
  zw3d: {
    label: "ZW3D 2027", groups: [
      { name: "ส่งออก", btns: [
        { label: "ส่งออกไป ZW3D", icon: "export", ic: "green", tip: "เขียนค่าทั้งหมดที่ ZW3D ใช้ทำ Simulation ลงโฟลเดอร์ แล้ววางไว้ข้างไฟล์ .Z3", run: () => openCmd("export") },
        { label: "rrs_zw3d.ini", icon: "csv", ic: "green", tip: "แพ็กเกจที่ add-on อ่าน (ASCII · หน่วย SI)", run: dl("/api/export/zw3d") },
        { label: "ภาพรวม", icon: "link", ic: "blue", tip: "ขั้นตอนใน ZW3D WuKong 2027: ส่วนที่ add-on ทำ และส่วนที่ต้องคีย์เอง", run: () => openDoc("zw3d") }] },
      { name: "Add-on (C++)", btns: [
        { label: "ดาวน์โหลด add-on", icon: "plug", ic: "violet", tip: "ซอร์สโค้ด RRSZW3D สำหรับ build ด้วย Visual Studio", run: dl("/api/zw3d/addon") },
        { label: "วิธีติดตั้ง", icon: "help", ic: "steel", tip: "build, โหลด DLL และเพิ่มปุ่มบน Ribbon ของ ZW3D", run: () => { openDoc("zw3d"); setTimeout(() => $("#zw3d-install")?.scrollIntoView(), 200); } }] },
      { name: "ตรวจกลับ", btns: [
        { label: "นำเข้ารายงาน", icon: "report", ic: "green", tip: "นำเข้า rrs_zw3d_report.ini ที่ add-on เขียนไว้", run: () => openCmd("zw3dreport") }] },
    ]
  },
  cert: {
    label: "ใบเซอร์ / วัสดุ", groups: [
      { name: "ทะเบียนใบเซอร์", btns: [
        { label: "ทะเบียน", icon: "cert", ic: "amber", tip: "ตารางใบเซอร์ทั้งหมด", run: () => openDoc("certs") },
        { label: "เพิ่มด้วยมือ", icon: "add", ic: "green", tip: "คีย์ใบเซอร์ด้วยมือ", run: () => openCmd("cert", {}) },
        { label: "นำเข้า PDF", icon: "import", ic: "blue", tip: "อ่านใบเซอร์ PDF อัตโนมัติ (G J Steel)", run: () => openCmd("import") }] },
      { name: "วัสดุ CAE", btns: [
        { label: "ตารางวัสดุ", icon: "material", ic: "steel", tip: "ค่าที่ต้องคีย์เข้าไลบรารีวัสดุ ZW3D", run: () => openDoc("materials") },
        { label: "Material Card", icon: "material", ic: "blue", tip: "เลือกวัสดุและ Safety factor", run: () => openCmd("material") }] },
      { name: "ส่งออก", btns: [
        { label: "mill_certs.csv", icon: "csv", ic: "green", tip: "สำรองทะเบียนใบเซอร์", run: dl("/api/export/certs") },
        { label: "material.csv", icon: "csv", ic: "green", tip: "ค่าวัสดุสำหรับไลบรารี ZW3D", run: dl("/api/export/material") }] },
    ]
  },
  out: {
    label: "ส่งออก", groups: [
      { name: "ไฟล์ตั้ง Study", btns: [
        { label: "study_setup.md", icon: "sheet", ic: "steel", tip: "ใบตั้งค่า Study", run: dl("/api/export/setup") },
        { label: "loadcase.json", icon: "csv", ic: "blue", tip: "ค่าทั้งหมดในรูปแบบที่โปรแกรมอ่านได้", run: dl("/api/export/loadcase") },
        { label: "material.csv", icon: "csv", ic: "green", tip: "ค่าวัสดุสำหรับไลบรารี ZW3D", run: dl("/api/export/material") }] },
      { name: "บันทึกคุณภาพ", btns: [
        { label: "traceability.csv", icon: "csv", ic: "amber", tip: "ผูก Study กับ Heat สำหรับงานตรวจรับรอง", run: dl("/api/export/trace") },
        { label: "mill_certs.csv", icon: "csv", ic: "amber", tip: "สำรองทะเบียนใบเซอร์", run: dl("/api/export/certs") }] },
      { name: "ทั้งชุด", btns: [
        { label: "เขียนลงโฟลเดอร์", icon: "export", ic: "green", tip: "เขียนไฟล์ทั้ง 5 แบบลงโฟลเดอร์", run: () => openCmd("export") }] },
    ]
  },
  view: {
    label: "มุมมอง", groups: [
      { name: "ทิศมุมมอง", when: simWs, btns: [
        { label: "Isometric", icon: "iso", ic: "blue", run: () => view("iso") },
        { label: "Top", icon: "top", ic: "blue", run: () => view("top") },
        { label: "Front", icon: "front", ic: "blue", run: () => view("front") },
        { label: "Right", icon: "right", ic: "blue", run: () => view("right") },
        { label: "Zoom All", icon: "fit", ic: "steel", run: () => view("fit") }] },
      { name: "การแสดงผล", when: simWs, btns: [
        { label: "Shaded", icon: "shaded", ic: "steel", run: vpDo({ display: "shaded" }), on: vpOn("display", "shaded") },
        { label: "Mesh", icon: "mesh", ic: "steel", run: vpDo({ display: "mesh" }), on: vpOn("display", "mesh") },
        { label: "Wireframe", icon: "wire", ic: "steel", run: vpDo({ display: "wire" }), on: vpOn("display", "wire") }] },
      { name: "แสดง/ซ่อน", when: simWs, btns: [
        { label: "Load", icon: "pressure", ic: "red", run: vpDo(() => ({ loads: !Viewport.opts.loads })), on: () => Viewport.opts.loads },
        { label: "Constraint", icon: "fixed", ic: "green", run: vpDo(() => ({ cons: !Viewport.opts.cons })), on: () => Viewport.opts.cons },
        { label: "ผนังกระบะ", icon: "walls", ic: "steel", run: vpDo(() => ({ walls: !Viewport.opts.walls })), on: () => Viewport.opts.walls }] },
      { name: "หน้าต่าง", btns: [
        { label: "Manager", icon: "panel", ic: "steel", run: toggleManager, on: () => !$("#main").classList.contains("no-mgr") },
        { label: "ข้อความ", icon: "output", ic: "steel", run: () => toggleOutput(), on: () => !$("#output").classList.contains("min") }] },
      { name: "ธีม", btns: [
        { label: "ตามระบบ", icon: "auto", ic: "steel", run: () => setTheme("auto"), on: () => theme() === "auto" },
        { label: "สว่าง", icon: "sun", ic: "amber", run: () => setTheme("light"), on: () => theme() === "light" },
        { label: "มืด", icon: "moon", ic: "violet", run: () => setTheme("dark"), on: () => theme() === "dark" }] },
    ]
  },
};

function renderRibbon() {
  if (!RIBBON[ribbonTab]) ribbonTab = "sim";
  $("#ribbonTabs").innerHTML = Object.entries(RIBBON).map(([k, t]) =>
    `<button role="tab" aria-selected="${k === ribbonTab}" data-rt="${k}">${t.label}</button>`).join("");
  $$("#ribbonTabs button").forEach(b => b.onclick = () => {
    const fromFea = feaCtx(), had = floorOpen;
    setRibbon(b.dataset.rt); store.set("ribbon", ribbonTab);
    // แท็บบนแถบคำสั่งพาหน้างานไปด้วย: โครงสร้าง FEA ↔ ส่วน Simulation เดิม (ภาพพื้นกระบะ)
    // ภาพพื้นกระบะเปิดเมื่อเข้าแท็บ Simulation และปิดเองเมื่อกลับมาแท็บโครงสร้าง FEA
    if (ribbonTab === "fea") floorOpen = false;
    else if (ribbonTab === "sim") floorOpen = true;
    renderRibbon();
    if (ribbonTab === "ai") { openDoc("ai"); return; }       // 2.76: แท็บผู้ช่วย AI เปิดหน้าสนทนาของมันเอง
    if (ribbonTab === "fea" && (activeDoc === "3d" || activeDoc === "ai" || !fromFea)) openDoc("fea");
    else if (ribbonTab === "sim" && (fromFea || activeDoc === "ai")) openDoc("3d");
    else if (had !== floorOpen) renderDocs();
  });
  // when: กลุ่มปุ่มที่มีเฉพาะบางหน้างาน (กลุ่มของภาพพื้นกระบะในแท็บ "มุมมอง" ไม่มีในหน้างานโครงสร้าง FEA)
  const T = { groups: RIBBON[ribbonTab].groups.filter(g => !g.when || g.when()) };
  $("#ribbon").innerHTML = T.groups.map((g, gi) => `<div class="rgroup">
      <div class="rgroup-btns">${g.btns.map((b, bi) =>
        `<button class="rbtn ${b.on && b.on() ? "on" : ""}" data-b="${gi}.${bi}" title="${esc(b.tip || b.label)}">
          ${icon(b.icon, b.ic ? "ic-" + b.ic : "")}<span>${esc(b.label)}</span></button>`).join("")}</div>
      <div class="rgroup-name">${esc(g.name)}</div></div>`).join("");
  $$("#ribbon .rbtn").forEach(el => {
    const [gi, bi] = el.dataset.b.split(".").map(Number);
    const b = T.groups[gi].btns[bi];
    el.onclick = () => {
      // ปุ่มที่ทำงานไม่สำเร็จต้องบอกผู้ใช้ — เดิมบางปุ่มเงียบ (เช่นเซิร์ฟเวอร์ปิดอยู่)
      try { const p = b.run(); if (p && p.catch) p.catch(e => { toast(e.message || String(e), 6000); log(`${b.label}: ${e.message || e}`, "e"); }); }
      catch (e) { toast(e.message || String(e), 6000); log(`${b.label}: ${e.message || e}`, "e"); }
      if (b.on) renderRibbon();
    };
    el.onmouseenter = () => prompt_(b.tip || b.label);
    el.onmouseleave = () => prompt_(cmd ? cmdPrompt() : IDLE_PROMPT);
  });
}

/* ========================= Manager (ต้นไม้) ========================= */
const IDLE_PROMPT = "เลือกคำสั่งจากแถบด้านบน หรือคลิกรายการในแผงซ้ายเพื่อแก้ไข · กด F1 เพื่อเปิดคู่มือ";

function renderManager() {
  const m = $("#manager");
  if (cmd) { renderCmd(); return; }
  const fea = feaCtx(), keepTop = ($(".mgr-body", m) || {}).scrollTop || 0;
  m.innerHTML = `<div class="mgr-tabs" role="tablist">
      <button role="tab" aria-selected="${mgrTab === "study"}" data-mt="study">${fea ? "แบบที่วิเคราะห์" : "Study Manager"}</button>
      <button role="tab" aria-selected="${mgrTab === "certs"}" data-mt="certs">ใบเซอร์ (${HEATS.length})</button>
    </div><div class="mgr-body"><ul class="tree">${mgrTab === "study" ? (fea ? FEA.tree() : studyTree()) : certTree()}</ul>
    ${mgrTab === "study" && !fea ? `<p class="mgr-note">ส่วน Simulation นี้เป็น<b>ค่าประมาณจากสูตรคำนวณมือ</b>ของแผ่นพื้นอย่างเดียว ใช้เตรียมค่าไปตั้ง Study ใน ZW3D — ผลตัดสินว่าแบบผ่านหรือไม่ให้ดูที่แท็บ <b>โครงสร้าง FEA</b></p>` : ""}</div>`;
  $(".mgr-body", m).scrollTop = keepTop;
  $$(".mgr-tabs button", m).forEach(b => b.onclick = () => { mgrTab = b.dataset.mt; renderManager(); });
  $$(".tnode", m).forEach(el => {
    el.onclick = e => {
      const id = el.dataset.id;
      if (e.target.closest(".tw") && el.dataset.kids) {
        collapsed.has(id) ? collapsed.delete(id) : collapsed.add(id);
        renderManager(); return;
      }
      selNode = id;
      const act = TREE_ACT[id] || (id.startsWith("heat:") && (() => openCmd("cert", HEATS.find(h => h.id === +id.slice(5)))))
        || (id.startsWith("mat:") && (() => openCmd("material", { pick: +id.slice(4) })))
        || (id.startsWith("st:") && (() => openDoc("studies")))
        || (id.startsWith("fea:") && !id.startsWith("fea:g:") && (() => FEA.treeAct(id)));
      if (act) act(); else if (el.dataset.kids) { collapsed.has(id) ? collapsed.delete(id) : collapsed.add(id); }
      closeDrawerOnMobile();
      renderManager();
    };
  });
}

function node(id, ic, label, val = "", kids = null, cls = "", icCls = "") {
  const open = kids !== null && !collapsed.has(id);
  return `<li><div class="tnode ${selNode === id ? "sel" : ""} ${cls}" data-id="${esc(id)}" ${kids !== null ? 'data-kids="1"' : ""}>
    <span class="tw">${kids !== null ? (open ? "▾" : "▸") : ""}</span>${icon(ic, icCls)}
    <span class="tl">${label}</span>${val ? `<span class="tv">${val}</span>` : ""}</div>
    ${kids !== null && open ? `<ul>${kids}</ul>` : ""}</li>`;
}

const TREE_ACT = {
  study: () => openDoc("setup"),
  part: () => openCmd("body"),
  shell: () => openCmd("shell"),
  cons: () => openCmd("constraint"),
  pressure: () => openCmd("pressure"),
  gravity: () => openCmd("gravity"),
  mesh: () => openCmd("mesh"),
  rstress: () => { setVp({ result: "stress" }); openFloor(); },
  rdisp: () => { setVp({ result: "disp" }); openFloor(); },
  rfos: () => openDoc("matrix"),
  studies: () => openDoc("studies"),
  zw3d: () => openDoc("zw3d"),
};

function studyTree() {
  if (!S) return "";
  const ev = S.eval, b = S.body, sel = S.load.selected;
  const nMem = Math.ceil((b.len_mm - 40) / ev.span) + 1;
  const vtag = { pass: "pass", marginal: "warn", fail: "fail" }[ev.verdict];
  const mats = S.materials.map(m => node("mat:" + m.id, "material",
    `${esc(m.name)}${m.src === "STD" ? ' <span class="badge tag pass">ใช้งาน</span>' : ""}`,
    m.src === "CERT" ? `YS ${fi(m.heat_ys)}` : `YS ${fi(S.grade.ys_min)}`, null, "", "ic-steel")).join("");
  const saved = STUDIES.map(s => node("st:" + s.id, "study", esc(s.name),
    s.fos_actual == null ? "รอผล" : `FoS ${f(s.fos_actual, 2)}`, null, "", "ic-blue")).join("");
  const analysis = ev.large_displacement ? "Static + Large Disp." : "Linear Static";
  return node("study", "study", `<b>${esc(studyName(ev.thk, ev.span))}</b>`, analysis,
    node("partg", "folder", "Part", "", node("part", "body", esc(b.name || "พื้นกระบะ"),
      `${fi(b.len_mm)}×${fi(b.wid_mm)}`, null, "", "ic-steel")
      + node("shell", "shell", "Shell", `t ${f(ev.thk, 1)} mm`, null, "", "ic-blue"), "", "ic-amber")
    + node("matg", "folder", "วัสดุ", "", mats, "", "ic-amber")
    + node("consg", "folder", "Constraints", "", node("cons", "fixed", `Fixed — แนวเชื่อมคาน ${nMem} ตัว`,
      `@${fi(ev.span)}`, null, "", "ic-green"), "", "ic-amber")
    + node("loadg", "folder", "Loads", "",
      node("pressure", "pressure", `Pressure · ${esc(sel.name)}`, `${f(sel.p_design, 5)} MPa`, null, "", "ic-red")
      + node("gravity", "gravity", "Gravity −Z", "9810 mm/s²", null, "", "ic-violet"), "", "ic-amber")
    + node("mesh", "mesh", "Mesh", "15–20 / 5 mm", null, "", "ic-steel")
    + node("resg", "folder", "ผลคาดหมาย (คำนวณมือ)", "",
      node("rstress", "stress", "Stress", `${fi(ev.stress_lo)}–${fi(ev.stress_hi)} MPa`)
      + node("rdisp", "disp", "Displacement", `${f(ev.defl_lo, 1)}–${f(ev.defl_hi, 1)} mm`, null, "", "ic-blue")
      + node("rfos", "result", `FoS <span class="badge tag ${vtag}">${esc({ pass: "ผ่าน", marginal: "ก้ำกึ่ง", fail: "เกิน" }[ev.verdict])}</span>`,
        `${f(ev.fos_lo, 2)}–${f(ev.fos_hi, 2)}`, null, "", "ic-green"), "", "ic-amber"))
    + node("zw3d", "link", `ZW3D 2027 <span class="badge tag ${zwState().tag}">${esc(zwState().short)}</span>`,
      "add-on", null, "", "ic-blue")
    + node("studies", "list", "Study ที่บันทึก", String(STUDIES.length), saved || "", "", "ic-steel");
}

function certTree() {
  const groups = {};
  HEATS.forEach(h => { (groups[f(h.thk, 1)] ||= []).push(h); });
  const keys = Object.keys(groups).sort((a, b) => a - b);
  const add = `<li><div class="row" style="padding:6px 8px">
      <button class="btn sm" id="tAdd">${icon("add")}เพิ่ม</button>
      <button class="btn ghost sm" id="tImp">${icon("import")}นำเข้า PDF</button>
      <button class="btn ghost sm" id="tReg">ตาราง</button></div></li>`;
  setTimeout(() => {
    const a = $("#tAdd"), i = $("#tImp"), r = $("#tReg");
    if (a) a.onclick = e => { e.stopPropagation(); openCmd("cert", {}); };
    if (i) i.onclick = e => { e.stopPropagation(); openCmd("import"); };
    if (r) r.onclick = e => { e.stopPropagation(); openDoc("certs"); };
  });
  if (!HEATS.length) return add + `<li class="empty">ยังไม่มีใบเซอร์</li>`;
  return add + keys.map(k => node("thk:" + k, "folder", `หนา ${k} มม.`, String(groups[k].length),
    groups[k].map(h => {
      const bad = h.ce_check.ok === false || h.spec_check.ok === false;
      return node("heat:" + h.id, "heat", `${esc(h.heat_no)} <span class="badge tag ${bad ? "fail" : "pass"}">${bad ? "ตรวจ" : "OK"}</span>`,
        `YS ${fi(h.ys)}`, null, "", bad ? "ic-red" : "ic-amber");
    }).join(""), "", "ic-amber")).join("");
}

/* ======================= ฟอร์มคำสั่ง (✓ / ✗) ======================= */
function openCmd(id, arg) {
  cmd = { id, arg, def: CMDS[id] };
  if ($("#main").classList.contains("no-mgr") && innerWidth > 760) toggleManager();
  openDrawerOnMobile();
  renderCmd();
  prompt_(cmdPrompt());
}
function closeCmd() { cmd = null; renderManager(); prompt_(IDLE_PROMPT); }
// ปิดฟอร์มด้วย ✕ หรือ Esc: ฟอร์มที่บอกได้ว่ามีค่าที่พิมพ์ค้าง (def.typed) ต้องถามก่อนทิ้ง
let closeAsking = false;
async function closeCmdAsk() {
  if (!cmd || closeAsking) return;
  let typed = false;
  try { typed = !!(cmd.def.typed && cmd.def.typed()); } catch (e) { typed = false; }
  if (typed) {
    closeAsking = true;
    const a = await ask({ title: "ปิดฟอร์มโดยไม่ใช้ค่าที่พิมพ์ไว้?", text: "มีค่าที่พิมพ์ในฟอร์มแล้วยังไม่ได้กด ✓ — ถ้าปิดตอนนี้ค่าเหล่านั้นจะหายไป",
      buttons: [["", "กลับไปที่ฟอร์ม", "primary"], ["drop", "ปิดและทิ้งค่า"]] });
    closeAsking = false;
    if (a !== "drop") return;
  }
  closeCmd();
}
function cmdPrompt() { return cmd ? (cmd.def.prompt || `${cmd.def.title}: กรอกค่าแล้วกด ✓ หรือ Enter`) : IDLE_PROMPT; }

const fld = (lab, inner, cls = "") => `<div class="fld ${cls}"><label>${lab}</label>${inner}</div>`;
const num = (k, v, step = "any", unit = "") =>
  `<div class="unit"><input type="number" step="${step}" data-k="${k}" value="${v ?? ""}">${unit ? `<span>${unit}</span>` : ""}</div>`;
const txt = (k, v, ph = "") => `<input type="text" data-k="${k}" value="${esc(v ?? "")}" placeholder="${esc(ph)}">`;
const ro = v => `<div class="ro">${v}</div>`;
const sec = (title, body, open = true) =>
  `<details class="cmd-sec" ${open ? "open" : ""}><summary>${title}</summary><div class="sec-body">${body}</div></details>`;
function vals(root) {
  const o = {};
  $$("[data-k]", root).forEach(el => {
    o[el.dataset.k] = el.type === "number" ? (el.value === "" ? null : parseFloat(el.value)) : el.value;
  });
  return o;
}

function renderCmd() {
  const m = $("#manager"), d = cmd.def;
  const inner = d.html(cmd.arg);   // html() ตั้งชื่อหัวฟอร์มได้ จึงต้องเรียกก่อน
  m.innerHTML = `<div class="cmd-head">${icon(d.icon, d.ic ? "ic-" + d.ic : "")}<h2>${esc(d.title)}</h2>
      ${d.readonly ? "" : `<button class="okx ok" id="cmdOk" title="ตกลง (Enter)">✓</button>`}
      <button class="okx x" id="cmdX" title="${d.readonly ? "ปิด" : "ยกเลิก"} (Esc)">✕</button></div>
    <div class="mgr-body" id="cmdBody">${inner}</div>`;
  const body = $("#cmdBody");
  $("#cmdX").onclick = closeCmdAsk;
  const ok = $("#cmdOk");
  if (ok) ok.onclick = async () => {
    ok.disabled = true;
    try {
      const keep = await d.ok(vals(body), body, cmd.arg);
      if (!keep) closeCmd();
    } catch (e) { toast(e.message, 5000); log(`${d.title}: ${e.message}`, "e"); }
    finally { if ($("#cmdOk")) $("#cmdOk").disabled = false; }
  };
  body.addEventListener("keydown", e => {
    // Enter = ✓ เฉพาะช่องพิมพ์ค่า — ช่องติ๊ก ช่องชื่อในคลัง และช่องของแผงย่อยมีปุ่มของตัวเอง
    if (e.key === "Enter" && e.target.tagName === "INPUT" && ok && !["checkbox", "radio", "file", "button"].includes(e.target.type)
        && !e.target.closest("[data-lib-name], .sec-pick, [data-pal-ed]")) { e.preventDefault(); ok.click(); }
  });
  if (d.wire) d.wire(body, cmd.arg);
}

const CMDS = {
  body: {
    title: "ขนาดกระบะ", icon: "body", ic: "steel",
    prompt: "ขนาดกระบะ: แก้ขนาดพื้น ความสูงผนัง หรือน้ำหนักบรรทุก แล้วกด ✓",
    html() {
      const b = S.body, g = S.load.geometry;
      return sec("ที่ต้องกรอก",
        fld("ชื่อกระบะ", txt("name", b.name))
        + fld("ความยาวพื้น", num("len_mm", b.len_mm, 10, "mm"))
        + fld("ความกว้างพื้น", num("wid_mm", b.wid_mm, 10, "mm"))
        + fld("ความสูงผนัง", num("ht_mm", b.ht_mm, 10, "mm"))
        + fld("น้ำหนักบรรทุกพิกัด", num("payload_kg", b.payload_kg, 50, "kg")))
        + sec("ค่าที่คำนวณได้", `<div id="geoPrev">${geoPrev(g)}</div>`)
        + `<p class="cmd-note" style="padding:0 10px">แก้แล้วค่า Pressure ตารางความหนา และใบตั้งค่า Study อัปเดตตามทั้งหมด</p>`;
    },
    wire(body) {
      body.addEventListener("input", () => {
        const v = vals(body);
        const area = v.len_mm * v.wid_mm / 1e6, vol = v.len_mm * v.wid_mm * v.ht_mm / 1e9;
        $("#geoPrev").innerHTML = geoPrev({ area_m2: area, volume_m3: vol, rho_max: vol ? v.payload_kg / vol : null });
      });
    },
    async ok(v) {
      for (const k of ["len_mm", "wid_mm", "ht_mm", "payload_kg"])
        if (!(v[k] > 0)) throw new Error("ค่าขนาดและน้ำหนักต้องมากกว่า 0");
      await post("/api/body", v);
      log(`ขนาดกระบะ ${v.len_mm}×${v.wid_mm}×${v.ht_mm} มม. พิกัด ${v.payload_kg} กก.`, "o");
      await refresh("state");
    }
  },
  shell: {
    title: "Shell — ความหนาแผ่นพื้น", icon: "shell", ic: "blue",
    prompt: "Shell: เลือกความหนาแผ่นและระยะคาน ดูผลประเมินทันที แล้วกด ✓",
    html() {
      return sec("ที่ต้องกรอก",
        fld("ความหนา Shell", `<div class="unit"><input type="number" step="0.1" min="0.5" data-k="design_thk" value="${S.thk}" list="thkList"><span>mm</span></div>
          <datalist id="thkList">${(MATRIX?.thicknesses || []).map(t => `<option value="${t}">`).join("")}</datalist>`)
        + fld("ระยะห่างคานรองพื้น", `<div class="unit"><input type="number" step="10" min="50" data-k="design_span" value="${S.span}" list="spanList"><span>mm</span></div>
          <datalist id="spanList">${(MATRIX?.spans || []).map(t => `<option value="${t}">`).join("")}</datalist>`))
        + sec("ผลประเมินเบื้องต้น", `<div id="evPrev">${evPrev(S.eval)}</div>`)
        + sec("Settings", fld("ชนิด Element", ro("Shell (Mid-surface จาก Sheet Metal)"))
          + fld("ประเภทการวิเคราะห์", ro(S.eval.large_displacement ? "Linear Static + Large Displacement" : "Linear Static")), false);
    },
    wire(body) {
      let t = null;
      body.addEventListener("input", () => {
        clearTimeout(t);
        t = setTimeout(async () => {
          const v = vals(body);
          if (!(v.design_thk > 0 && v.design_span > 0)) return;
          try {
            const m = await get(`/api/matrix?thk=${v.design_thk}&span=${v.design_span}`);
            const el = $("#evPrev"); if (el) el.innerHTML = evPrev(m.current);
          } catch (e) { /* ค่าไม่ครบ */ }
        }, 200);
      });
    },
    async ok(v) {
      if (!(v.design_thk > 0 && v.design_span > 0)) throw new Error("ความหนาและระยะคานต้องมากกว่า 0");
      await post("/api/body", v);
      log(`Shell t ${v.design_thk} มม. · คานทุก ${v.design_span} มม.`, "o");
      await refresh("state");
    }
  },
  constraint: {
    title: "Fixed — แนวเชื่อมคานรองพื้น", icon: "fixed", ic: "green",
    html() {
      const nMem = Math.ceil((S.body.len_mm - 40) / S.span) + 1;
      return sec("ที่ต้องกรอก",
        fld("ชนิด", ro("Fixed (ยึดทุกทิศ)"))
        + fld("ตำแหน่ง", ro("แนวที่พื้นเชื่อมติดคานรองพื้นทุกตัว"))
        + fld("ระยะห่างคาน", num("design_span", S.span, 10, "mm"))
        + fld("จำนวนคาน", ro(`${nMem} ตัว (ยาว ${fi(S.body.len_mm)} มม.)`)))
        + sec("Optional", fld("Symmetry", ro("ผิวรอยตัดกลางตามแนวยาว ถ้าใช้โมเดลครึ่งเดียว"), "full"), false)
        + `<p class="cmd-note" style="padding:0 10px">ใน ZW3D ให้เลือก Edge แนวเชื่อมทุกเส้นใน Constraint เดียว
          ถ้าผลความเค้นสูงกว่าขอบบนที่คำนวณมือ แปลว่าตั้ง Constraint ไม่ครบหรือทิศ Pressure ผิด</p>`;
    },
    async ok(v) {
      if (!(v.design_span > 0)) throw new Error("ระยะคานต้องมากกว่า 0");
      await post("/api/body", { design_span: v.design_span });
      log(`Constraint: คานทุก ${v.design_span} มม.`, "o");
      await refresh("state");
    }
  },
  pressure: {
    title: "Pressure — แรงดันบนผิวพื้น", icon: "pressure", ic: "red",
    prompt: "Pressure: เลือกกรณีบรรทุกที่ใช้ออกแบบ แล้วกด ✓",
    html() {
      const b = S.body;
      return sec("กรณีบรรทุก", `<div class="opt-list">${S.load.cases.map(c => `
          <label class="opt ${c.key === b.cargo_key ? "on" : ""}">
            <input type="radio" name="cargo" value="${c.key}" ${c.key === b.cargo_key ? "checked" : ""}>
            <span>${esc(c.name)}<br><small style="color:var(--ink-3)">${c.rho ? fi(c.rho) + " กก./ลบ.ม. · " : ""}${fi(c.mass_kg)} กก.</small></span>
            <span class="v">${f(c.p_design, 5)}</span></label>`).join("")}</div>
          <p class="cmd-note">ค่าขวาคือ Pressure ออกแบบ (MPa) = น้ำหนัก × g ÷ พื้นที่พื้น × Dynamic Factor</p>`)
        + sec("Settings", fld("Dynamic Factor", num("df", b.df, 0.1)) + fld("ผิวที่รับแรง", ro("ผิวบนแผ่นพื้น ทิศ −Z")))
        + (S.load.overload_warning ? `<div class="warnbar" style="margin:8px 10px">ความจุกระบะรับวัสดุหนักกว่า
            ${fi(S.load.geometry.rho_max)} กก./ลบ.ม. ไม่ได้โดยไม่เกินพิกัด ควรออกแบบด้วยกรณีทรายหรือกรวด</div>` : "");
    },
    wire(body) {
      $$('input[name="cargo"]', body).forEach(r => r.onchange = () =>
        $$(".opt", body).forEach(o => o.classList.toggle("on", o.contains(r) && r.checked)));
    },
    async ok(v, body) {
      const key = $('input[name="cargo"]:checked', body)?.value;
      if (!(v.df > 0)) throw new Error("Dynamic Factor ต้องมากกว่า 0");
      await post("/api/body", { cargo_key: key, df: v.df });
      await refresh("state");
      log(`Pressure ${f(S.load.selected.p_design, 5)} MPa (${S.load.selected.name}) DF ${v.df}`, "o");
    }
  },
  gravity: {
    title: "Gravity", icon: "gravity", ic: "violet", readonly: true,
    html: () => sec("ค่าที่ใช้ใน ZW3D",
      fld("ทิศทาง", ro("−Z"))
      + fld("ระบบ mm-N-MPa", ro("9810 mm/s²"))
      + fld("ระบบ SI", ro("9.81 m/s²")))
      + `<p class="cmd-note" style="padding:0 10px">ใส่ Gravity เพื่อให้น้ำหนักแผ่นพื้นเองถูกนับด้วย
        ตรวจหน่วย Density ให้ตรงกับระบบหน่วยของ Study (ดูแท็บวัสดุ)</p>`,
  },
  mesh: {
    title: "Mesh", icon: "mesh", ic: "steel", readonly: true,
    html: () => sec("ขนาด Element ที่แนะนำ",
      fld("ชนิด", ro("Shell"))
      + fld("ทั่วไป", ro("15–20 mm"))
      + fld("แนวเชื่อม / รอยพับ", ro("5 mm")))
      + sec("ตรวจการลู่เข้า", `<p class="cmd-note">รันซ้ำโดยลดขนาด Element ลงครึ่งหนึ่ง
        ถ้าความเค้นสูงสุดเปลี่ยนไม่เกิน 5% ถือว่า Mesh ละเอียดพอ</p>`),
  },
  material: {
    title: "วัสดุ — Material Card", icon: "material", ic: "steel",
    prompt: "วัสดุ: เลือก Material Card เพื่อดูค่า หรือแก้ Safety factor ของวัสดุ แล้วกด ✓",
    html(arg) {
      const pick = (arg && arg.pick) || (S.materials.find(m => m.src === "STD") || S.materials[0] || {}).id;
      const m = S.materials.find(x => x.id === pick) || S.materials[0];
      if (!m) return `<div class="empty">ยังไม่มี Material Card</div>`;
      const g = S.grade;
      const ys = m.src === "CERT" ? m.heat_ys : g.ys_min, ts = m.src === "CERT" ? m.heat_ts : g.ts_min;
      return sec("Material Card", `<div class="opt-list">${S.materials.map(x => `
          <label class="opt ${x.id === m.id ? "on" : ""}" data-pick="${x.id}">
            <input type="radio" name="mat" ${x.id === m.id ? "checked" : ""}>
            <span>${esc(x.name)}</span><span class="tag ${x.src === "STD" ? "pass" : "warn"}">${x.src}</span></label>`).join("")}</div>`)
        + sec("คุณสมบัติ (คีย์เข้าไลบรารี ZW3D)",
          fld("เกรด", ro(`${esc(m.grade_name)} · ${esc(g.standard)}`))
          + fld("Density", ro(`${fi(g.density)} kg/m³ · ${(g.density / 1e12).toExponential(2)} t/mm³`))
          + fld("Young's Modulus", ro(`${fi(g.e_mpa)} MPa`))
          + fld("Poisson's Ratio", ro(f(g.poisson, 2)))
          + fld("Yield Strength", ro(`${fi(ys)} MPa ${m.src === "CERT" ? "(Heat " + esc(m.heat_no) + ")" : "(ขั้นต่ำมาตรฐาน)"}`))
          + fld("Tensile Strength", ro(`${fi(ts)} MPa`)))
        + sec("Settings",
          fld("Safety factor วัสดุ", num("df_mat", m.df_mat, 0.1))
          + fld("เกณฑ์ความเค้น", ro(`${fi(ys / (m.df_mat || 1))} MPa`))
          + `<p class="cmd-note">${esc(m.note || "")}</p>`)
        + `<p class="cmd-note" style="padding:0 10px">ตรวจหลังสร้างวัสดุใน ZW3D: กล่อง 100×100×100 มม. ต้องหนักประมาณ 7.85 กก.</p>`;
    },
    wire(body) {
      $$("[data-pick]", body).forEach(o => o.onclick = () => { cmd.arg = { pick: +o.dataset.pick }; renderCmd(); });
    },
    async ok(v, body, arg) {
      const pick = (arg && arg.pick) || (S.materials.find(m => m.src === "STD") || S.materials[0]).id;
      const m = S.materials.find(x => x.id === pick);
      if (!(v.df_mat > 0)) throw new Error("Safety factor ต้องมากกว่า 0");
      await post("/api/material", { name: m.name, grade_name: m.grade_name, src: m.src,
        heat_id: m.heat_id, df_mat: v.df_mat, note: m.note });
      log(`วัสดุ ${m.name}: Safety factor ${v.df_mat}`, "o");
      await refresh("state");
    }
  },
  study: {
    title: "Study ใหม่", icon: "study", ic: "blue",
    prompt: "Study ใหม่: ตรวจชื่อและข้อมูลงาน แล้วกด ✓ เพื่อบันทึก",
    html() {
      const ev = S.eval;
      return sec("ที่ต้องกรอก",
        fld("ชื่อ Study", txt("name", studyName(ev.thk, ev.span)))
        + fld("ชิ้นส่วน", txt("part", "พื้นกระบะ")))
        + sec("ข้อมูลงาน",
          fld("SO / Job", txt("so_no", "", "เช่น SO6901-012"))
          + fld("ลูกค้า", txt("customer", ""))
          + fld("ไฟล์ .Z3", txt("z3_file", "", "เช่น champ_floor.Z3"))
          + fld("หมายเหตุ", txt("note", "")))
        + sec("ค่าที่จะบันทึก",
          fld("Shell / คาน", ro(`t ${f(ev.thk, 1)} · @${fi(ev.span)} mm`))
          + fld("Pressure", ro(`${f(S.load.selected.p_design, 5)} MPa`))
          + fld("เกณฑ์", ro(`${fi(ev.allow)} MPa`))
          + fld("คาดหมาย", ro(`${fi(ev.stress_lo)}–${fi(ev.stress_hi)} MPa`)), false);
    },
    async ok(v) {
      const r = await post("/api/study", v);
      log(`บันทึก Study ${v.name} (id ${r.id})`, "o");
      toast("บันทึก Study แล้ว");
      await refresh("studies");
      openDoc("studies");
    }
  },
  cert: {
    title: "ใบเซอร์", icon: "cert", ic: "amber",
    prompt: "ใบเซอร์: กรอกตามที่พิมพ์ในใบเซอร์ ไม่ต้องปัดเศษ แล้วกด ✓",
    html(h0) {
      const isEdit = h0 && h0.id;
      this.title = isEdit ? `แก้ไข Heat ${h0.heat_no}` : "เพิ่มใบเซอร์ด้วยมือ";
      const h = isEdit ? h0 : {
        heat_no: "", grade_name: "SS400", cert_no: "", cert_date: "", seller: "",
        mill: "G J Steel Public Company Limited", form: "แผ่นรีดร้อน",
        thk: 2, width: 1524, mass_kg: 0, recv_date: "", po_rrs: "",
        c: 0, si: 0, mn: 0, p: 0, s: 0, cr: 0, mo: 0, ni: 0, cu: 0, v: 0,
        ce_cert: 0, ys: 0, ts: 0, el: 0, note: ""
      };
      const chk = isEdit ? `<div style="padding:8px 10px">
          <span class="tag ${h.ce_check.ok === false ? "fail" : h.ce_check.ok ? "pass" : "warn"}">CE ${esc(h.ce_check.label)}</span>
          <span class="tag ${h.spec_check.ok === false ? "fail" : h.spec_check.ok ? "pass" : "warn"}">ตรวจรับ ${esc(h.spec_check.label)}</span>
          ${h.spec_check.fails.length ? `<div class="failbar">${esc(h.spec_check.fails.join(" · "))}</div>` : ""}</div>` : "";
      return chk + sec("ที่ต้องกรอก",
        fld("Heat No.", txt("heat_no", h.heat_no))
        + fld("เลขที่ใบเซอร์", txt("cert_no", h.cert_no))
        + fld("เกรด", `<select data-k="grade_name">${(S.grades || []).map(g =>
          `<option ${g === h.grade_name ? "selected" : ""}>${esc(g)}</option>`).join("")}</select>`))
        + sec("เอกสารและการรับเข้า",
          fld("วันที่ใบเซอร์", txt("cert_date", h.cert_date, "YYYY-MM-DD"))
          + fld("ผู้ขาย", txt("seller", h.seller)) + fld("ผู้ผลิต", txt("mill", h.mill))
          + fld("วันที่รับเข้า", txt("recv_date", h.recv_date)) + fld("PO ของเรา", txt("po_rrs", h.po_rrs))
          + fld("ความหนา", num("thk", h.thk, 0.1, "mm")) + fld("ความกว้าง", num("width", h.width, 1, "mm"))
          + fld("น้ำหนักรวม", num("mass_kg", h.mass_kg, 1, "kg")), !isEdit)
        + sec("ส่วนผสมทางเคมี (%)",
          ["c", "si", "mn", "p", "s", "cr", "mo", "ni", "cu", "v"].map(k => fld(k.toUpperCase(), num(k, h[k] ?? 0, 0.001))).join("")
          + fld("CE IIW ใบเซอร์", num("ce_cert", h.ce_cert ?? 0, 0.01))
          + `<p class="cmd-note">ธาตุที่ใบเซอร์เขียน &lt;.02 หรือ &lt;.008 ให้กรอก 0 เพื่อให้ CE ตรงกับผู้ผลิต</p>`, !isEdit)
        + sec("สมบัติเชิงกล (ชิ้นที่ YS ต่ำสุด)",
          fld("YS", num("ys", h.ys, 1, "MPa")) + fld("TS", num("ts", h.ts, 1, "MPa"))
          + fld("Elongation", num("el", h.el, 1, "%")) + fld("หมายเหตุ", txt("note", h.note)))
        + (isEdit ? `<div style="padding:10px"><button class="btn ghost sm" id="delHeat">${icon("trash")}ลบ Heat นี้</button></div>` : "");
    },
    wire(body, h) {
      const d = $("#delHeat", body);
      if (d) d.onclick = async () => {
        if (!confirm(`ลบ Heat ${h.heat_no} ออกจากทะเบียน`)) return;
        await del(`/api/heat?id=${h.id}`);
        log(`ลบ Heat ${h.heat_no}`, "w"); closeCmd(); await refresh();
      };
    },
    async ok(v, body, h0) {
      const CERT_K = new Set(["cert_no", "cert_date", "seller", "mill", "thk", "width", "recv_date", "po_rrs", "grade_name"]);
      const cert = { form: (h0 && h0.form) || "แผ่นรีดร้อน" }, heat = {};
      // ค่าที่ฟอร์มไม่ได้แสดง (Al, B, Ti, ผลทดสอบทุกชิ้น ฯลฯ) ต้องคงไว้ ไม่งั้นถูกเขียนทับเป็นค่าว่าง
      if (h0 && h0.id) HEAT_KEEP.forEach(k => { if (h0[k] !== undefined) heat[k] = h0[k]; });
      Object.entries(v).forEach(([k, x]) => { (CERT_K.has(k) ? cert : heat)[k] = x === null ? 0 : x; });
      if (!heat.heat_no) throw new Error("ต้องกรอก Heat No.");
      if (!cert.cert_no) throw new Error("ต้องกรอกเลขที่ใบเซอร์");
      const r = await post("/api/heat", { cert, heat });
      log(`${r.created ? "เพิ่ม" : "อัปเดต"} Heat ${heat.heat_no} (ใบเซอร์ ${cert.cert_no})`, "o");
      await refresh();
      const h = HEATS.find(x => x.heat_no === heat.heat_no);
      if (h && h.ce_check.ok === false) log(`Heat ${h.heat_no}: CE คำนวณ ${f(h.ce_calc, 3)} ไม่ตรงใบเซอร์ ${h.ce_cert} — ตรวจการคีย์`, "w");
      if (h && h.spec_check.ok === false) log(`Heat ${h.heat_no}: ${h.spec_check.fails.join(" / ")} — แจ้งจัดซื้อ`, "w");
    }
  },
  import: {
    title: "นำเข้าใบเซอร์ PDF", icon: "import", ic: "blue",
    prompt: "นำเข้า PDF: ลากไฟล์มาวาง หรือวางพาธไฟล์บนเครื่องนี้แล้วกด ✓",
    html: () => sec("ลากไฟล์มาวาง",
      `<label class="dropzone" id="drop">${icon("import", "ic-blue")}<br>ลากไฟล์ PDF มาวางที่นี่ หรือคลิกเพื่อเลือก
        <input type="file" id="pdfFiles" accept="application/pdf,.pdf" multiple hidden></label>`)
      + sec("หรือระบุพาธบนเครื่องนี้",
        fld("พาธไฟล์", `<input type="text" data-k="path" class="mono" placeholder="C:\\Users\\RRS\\ใบเซอร์\\hr_3.0.pdf">`, "full"))
      + `<p class="cmd-note" style="padding:0 10px">อ่านอัตโนมัติเฉพาะใบเซอร์ G J Steel · ระบบเก็บ PDF ต้นฉบับไว้ใน data/certs
        ผลการอ่านและการตรวจ CE แสดงในหน้าต่างข้อความด้านล่าง</p>`,
    wire(body) {
      const dz = $("#drop", body), inp = $("#pdfFiles", body);
      inp.onchange = () => uploadFiles([...inp.files]);
      ["dragenter", "dragover"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add("over"); }));
      ["dragleave", "drop"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove("over"); }));
      dz.addEventListener("drop", e => uploadFiles([...e.dataTransfer.files]));
    },
    async ok(v) {
      if (!v.path) throw new Error("ใส่พาธไฟล์ หรือลากไฟล์มาวาง");
      try { logImport(await post("/api/import-pdf", { path: v.path })); }
      catch (e) { log(`อ่านไม่ได้ ${v.path} — ${e.message}`, "e"); throw e; }
      await refresh();
      return true;   // เปิดฟอร์มค้างไว้ให้นำเข้าไฟล์ถัดไป
    }
  },
  zw3dreport: {
    title: "นำเข้ารายงานจาก ZW3D", icon: "report", ic: "green",
    prompt: "นำเข้ารายงาน: เลือกไฟล์ rrs_zw3d_report.ini ที่ add-on เขียนไว้ข้าง rrs_zw3d.ini แล้วกด ✓",
    html: () => sec("ไฟล์รายงาน",
      `<label class="dropzone" id="zwDrop">${icon("report", "ic-green")}<br>ลากไฟล์ rrs_zw3d_report.ini มาวาง หรือคลิกเพื่อเลือก
        <input type="file" id="zwFile" accept=".ini,text/plain" hidden></label>`)
      + sec("ข้อความในไฟล์",
        `<textarea data-k="text" id="zwText" rows="10" class="mono" spellcheck="false"
          placeholder="[report]&#10;schema=rrs-zw3d-report/1&#10;..."></textarea>`)
      + `<p class="cmd-note" style="padding:0 10px">ระบบเทียบค่าที่ ZW3D เก็บจริงกับแพ็กเกจปัจจุบัน
        ตรวจความหนา Sheet Metal และบันทึกมวลชิ้นงาน ผลแสดงในหน้า ZW3D 2027</p>`,
    wire(body) {
      const dz = $("#zwDrop", body), inp = $("#zwFile", body), ta = $("#zwText", body);
      const load = async file => {
        if (!file) return;
        ta.value = await file.text();
        log(`อ่านไฟล์ ${file.name} แล้ว · กด ✓ เพื่อตรวจ`);
      };
      inp.onchange = () => load(inp.files[0]);
      ["dragenter", "dragover"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add("over"); }));
      ["dragleave", "drop"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove("over"); }));
      dz.addEventListener("drop", e => load(e.dataTransfer.files[0]));
    },
    async ok(v) {
      if (!(v.text || "").trim()) throw new Error("เลือกไฟล์รายงาน หรือวางข้อความก่อน");
      const r = await post("/api/zw3d/report", { text: v.text });
      log(`รายงาน ZW3D (${r.command || "-"}) ของ ${r.study || "-"} · ${r.zw3d_file || ""}: ${r.ok ? "ผ่านทุกข้อ" : "มีข้อที่ไม่ผ่าน"}`, r.ok ? "o" : "w");
      r.checks.filter(c => c.ok === false).forEach(c => log(`  ${c.label}: ${c.detail}`, "w"));
      toast(r.ok ? "รายงานจาก ZW3D ผ่านการตรวจ" : "รายงานจาก ZW3D มีข้อที่ไม่ผ่าน", 4000);
      await refresh("state");
      await loadZw3d();
      openDoc("zw3d");
    }
  },
  export: {
    title: "ส่งออกไป ZW3D", icon: "export", ic: "green",
    prompt: "ส่งออก: ระบุโฟลเดอร์ปลายทาง (เว้นว่าง = data/exports) แล้วกด ✓",
    html: () => sec("ปลายทาง",
      fld("โฟลเดอร์", `<input type="text" data-k="dir" class="mono" placeholder="data/exports (ค่าเริ่มต้น)">`, "full")
      + fld("ชื่อโฟลเดอร์ย่อย", ro(esc(studyName(S.thk, S.span)))))
      + sec("ค่าที่ส่งไป ZW3D", `<table><tbody>
        <tr><td>Material</td><td class="num">${esc((S.materials.find(m => m.src === "STD") || {}).name || "-")}</td></tr>
        <tr><td>Shell</td><td class="num">${f(S.thk, 1)} mm</td></tr>
        <tr><td>Fixed @</td><td class="num">${fi(S.span)} mm</td></tr>
        <tr><td>Pressure</td><td class="num">${f(S.load.selected.p_design, 5)} MPa</td></tr>
        <tr><td>Gravity</td><td class="num">−Z 9810 mm/s²</td></tr></tbody></table>`)
      + sec("ไฟล์ที่จะเขียน · ใช้ใน ZW3D", `<table><tbody>
        <tr><td>rrs_zw3d.ini</td><td>add-on RRSMaterialSync อ่าน สร้างวัสดุให้เอง</td></tr>
        <tr><td>study_setup_*.md</td><td>คีย์ Study · Shell · Load · Mesh ตามนี้</td></tr>
        <tr><td>material.csv</td><td>คีย์วัสดุเอง ถ้าไม่ใช้ add-on</td></tr>
        <tr><td>loadcase_*.json</td><td>ค่าทั้งหมดแบบโปรแกรมอ่านได้</td></tr>
        <tr><td>traceability.csv</td><td>หลักฐาน Study ↔ Heat</td></tr>
        <tr><td>mill_certs.csv</td><td>สำรองทะเบียนใบเซอร์</td></tr></tbody></table>
        <p class="cmd-note">วางโฟลเดอร์นี้ไว้ข้างไฟล์ .Z3 เพื่อให้รู้ว่าวิเคราะห์ด้วยค่าอะไร</p>`),
    async ok(v) {
      const r = await post("/api/export-all", v.dir ? { dir: v.dir } : {});
      log(`เขียน ${r.files.length} ไฟล์ลง ${r.dir}: ${r.files.join(", ")}`, "o");
      (r.warnings || []).forEach(w => log(w, "w"));
      toast(`เขียน ${r.files.length} ไฟล์แล้ว`);
    }
  },
};

Object.assign(CMDS, FEA.cmds);

const HEAT_KEEP = ["al", "als", "b", "n", "nb", "ti", "pcm_cert", "sample_no", "specimens", "products"];

function geoPrev(g) {
  return fld("พื้นที่พื้น", ro(`${f(g.area_m2, 3)} ตร.ม.`))
    + fld("ความจุกระบะ", ro(`${f(g.volume_m3, 3)} ลบ.ม.`))
    + fld("ความหนาแน่นสูงสุด", ro(`${fi(g.rho_max)} กก./ลบ.ม.`))
    + `<p class="cmd-note">ความหนาแน่นสูงสุดที่ตักเต็มขอบแล้วไม่เกินพิกัด</p>`;
}
function evPrev(ev) {
  return fld("ความเค้นคาดหมาย", ro(`${fi(ev.stress_lo)}–${fi(ev.stress_hi)} MPa`))
    + fld("ระยะยุบ", ro(`${f(ev.defl_lo, 1)}–${f(ev.defl_hi, 1)} mm`))
    + fld("เกณฑ์", ro(`${fi(ev.allow)} MPa`))
    + fld("FoS", ro(`${f(ev.fos_lo, 2)}–${f(ev.fos_hi, 2)}`))
    + `<div class="vd ${ev.verdict}" style="padding:4px 6px;margin-top:6px;border-radius:2px">${esc(ev.label)}</div>`
    + (ev.large_displacement ? `<div class="warnbar">ระยะยุบเกินสองเท่าความหนา ควรรัน Large Displacement เทียบ</div>` : "");
}

async function uploadFiles(files) {
  const pdfs = files.filter(x => /\.pdf$/i.test(x.name));
  if (!pdfs.length) { toast("เลือกไฟล์ PDF"); return; }
  for (const file of pdfs) {
    log(`กำลังอ่าน ${file.name}…`);
    try {
      const r = await fetch(`/api/upload-pdf?name=${encodeURIComponent(file.name)}`,
        { method: "POST", headers: { "Content-Type": "application/pdf" }, body: file });
      const j = await r.json();
      if (!r.ok) throw new Error(j.error || `HTTP ${r.status}`);
      logImport(j);
    } catch (e) { log(`อ่านไม่ได้ ${file.name} — ${e.message}`, "e"); }
  }
  await refresh();
  if (cmd && cmd.id === "import") renderCmd();
}
function logImport(r) {
  log(`ใบเซอร์ ${r.cert_no}` + (r.added.length ? ` · เพิ่ม ${r.added.join(", ")}` : "")
    + (r.updated.length ? ` · อัปเดต ${r.updated.join(", ")}` : ""), "o");
  r.checks.forEach(c => log(`  Heat ${c.heat_no}: CE คำนวณ ${f(c.ce_calc, 3)} ใบเซอร์ ${c.ce_cert ?? "—"} — ${c.label}`,
    c.ce_ok === false ? "w" : ""));
  r.warnings.forEach(w => log(`  เตือน: ${w}`, "w"));
  toast(`นำเข้า ${r.added.length + r.updated.length} Heat`);
}

/* ========================= เอกสาร (แท็บ) ========================= */
const DOCS = {
  certs: { title: "ทะเบียนใบเซอร์", icon: "cert", view: docCerts },
  materials: { title: "วัสดุ CAE", icon: "material", view: docMaterials },
  loads: { title: "กรณีบรรทุก", icon: "cargo", view: docLoads },
  matrix: { title: "ตารางความหนา", icon: "matrix", view: docMatrix },
  setup: { title: "ใบตั้งค่า Study", icon: "sheet", view: docSetup },
  studies: { title: "Study ที่บันทึก", icon: "list", view: docStudies },
  zw3d: { title: "ZW3D 2027", icon: "link", view: docZw3d },
  fea: { title: "โครงสร้าง FEA", icon: "stress", view: FEA.doc },
  feamodels: { title: "ทะเบียนแบบ FEA", icon: "list", view: FEA.docModels },
  featm: { title: "ค่าที่ต้องวัดจริง", icon: "list", view: FEA.docToMeasure },
  feaadv: { title: "วิเคราะห์เชิงลึก", icon: "sheet", view: FEA.docAdvanced },
  feamount: { title: "แนะนำตำแหน่งชุดยก", icon: "link", view: FEA.docMount },
  help: { title: "คู่มือการใช้งาน", icon: "help", view: docHelp },
  ai: { title: "ผู้ช่วย AI", icon: "ai", view: () => "" },       // ตัวหน้าอยู่ในกล่อง #aiPage ที่ไม่ถูกสร้างใหม่ (ดู renderDocs)
};
// 2.76: แถบคำสั่งตามหน้าที่เปิด — เข้าหน้าผู้ช่วย AI แถบเป็นของผู้ช่วย · ออกจากหน้านั้นแถบกลับไปหน้างานเดิม
function syncAiRibbon() {
  const want = activeDoc === "ai" ? "ai" : ribbonTab === "ai" ? wsTab : ribbonTab;
  if (want !== ribbonTab) { ribbonTab = want; renderRibbon(); }
}
// เปิดคู่มือ แล้วเลื่อนไปหัวข้อที่ต้องการ (เช่น "about" = เกี่ยวกับโปรแกรม)
function openHelp(sec) {
  openDoc("help");
  const el = sec && $(`#docPage [data-help="${sec}"]`);
  if (el) el.scrollIntoView({ block: "start" }); else $("#docPage").scrollTop = 0;
}
function openDoc(id) {
  if (id !== "3d" && !docs.find(d => d.id === id)) docs.push({ id, ...DOCS[id] });
  activeDoc = id;
  if (id === "fea" && simWs()) {             // เปิดงาน FEA จากฝั่ง Simulation: กลับหน้างาน FEA และปิดแท็บ "พื้นกระบะ"
    wsTab = "fea"; floorOpen = false;
    if (ribbonTab !== "view") ribbonTab = "fea";
    renderRibbon();
  }
  syncAiRibbon();
  renderDocs();
  if (id === "zw3d" && !ZW) loadZw3d().then(() => { if (activeDoc === "zw3d") renderDocs(); });
}
// ภาพพื้นกระบะของส่วน Simulation: เปิดแท็บ "พื้นกระบะ" (สั่งจากหน้างาน FEA จะพาแถบคำสั่งไปแท็บ Simulation ด้วย)
function openFloor() {
  floorOpen = true;
  if (!simWs()) { setRibbon("sim"); renderRibbon(); }
  openDoc("3d");
}
function closeDoc(id) {
  if (id === "3d") {                         // ปิดแท็บ "พื้นกระบะ": ตัวพื้นหลังยังอยู่ในรายการ เหลือเป็นหน้าว่างถ้าไม่มีแท็บอื่น
    floorOpen = false;
    if (activeDoc === "3d" && docs.length > 1) activeDoc = docs[docs.length - 1].id;
    renderDocs();
    return;
  }
  docs = docs.filter(d => d.id !== id);
  if (activeDoc === id) activeDoc = docs[docs.length - 1].id;
  syncAiRibbon();
  renderDocs();
}
function renderDocs() {
  const blank = blankDoc();
  $("#docTabs").innerHTML = docs.filter(d => d.id !== "3d" || floorOpen).map(d => `<div class="dtab" role="tab" tabindex="0"
      aria-selected="${d.id === activeDoc}" data-doc="${d.id}">${icon(d.icon)}<span>${esc(d.title)}</span>
      ${d.fixed ? "" : `<button class="cl" data-close="${d.id}" title="ปิด">×</button>`}</div>`).join("");
  $$("#docTabs .dtab").forEach(t => {
    t.onclick = e => { if (e.target.dataset.close) { closeDoc(e.target.dataset.close); return; } activeDoc = t.dataset.doc; syncAiRibbon(); renderDocs(); };
    t.onkeydown = e => { if (e.key === "Enter") t.click(); };
  });
  const pg = $("#docPage"), ai = $("#aiPage");
  if (S) renderStatus();
  $("#viewport").classList.toggle("blank", blank);
  ai.hidden = activeDoc !== "ai";
  if (activeDoc === "3d") { pg.hidden = true; Viewport.setBlank(blank); }
  else if (activeDoc === "ai") { pg.hidden = true; AI.show(ai); }   // หน้าสนทนาไม่ถูกสร้างใหม่: ข้อความที่พิมพ์ค้างและคำตอบที่กำลังมาไม่หาย
  else {
    const top = pg.dataset.doc === activeDoc ? pg.scrollTop : 0;
    pg.hidden = false; pg.dataset.doc = activeDoc;
    pg.innerHTML = DOCS[activeDoc].view();
    pg.scrollTop = top;
    wireDoc(pg);
  }
  const ad = $("#advDlg");                    // 2.74: หน้าต่างผู้ช่วยที่ย่อไว้ข้างภาพ ซ่อนชั่วคราวเมื่อเปิดหน้าอื่น กลับมาหน้า FEA แล้วแสดงต่อ (ไม่ได้ปิด)
  if (ad) ad.classList.toggle("away", activeDoc !== "fea");
  // แผงซ้ายตามหน้างานที่เปิดอยู่ (ต้นไม้ FEA หรือ Study เดิม) — ฟอร์มคำสั่งที่เปิดค้างไม่ถูกแตะ
  if (S && !cmd) renderManager();
}

/* คู่มือในโปรแกรม: เขียนสำหรับคนที่ไม่ได้เรียนวิศวะหรือเขียนแบบ — บอกว่ากดอะไร อ่านผลอย่างไร และอะไรที่โปรแกรมไม่ได้ตรวจ */
function docHelp() {
  const h = (id, t) => `<h3 data-help="${id}">${t}</h3>`;
  const toc = [["start", "เริ่มใช้ใน 4 ขั้น"], ["read", "อ่านผล"], ["sec", "กรอกหน้าตัดเหล็ก"], ["import", "นำแบบเข้าจาก ZW3D"],
    ["assist", "ผู้ช่วย"], ["ai", "ผู้ช่วย AI"], ["measure", "วัดของจริงเทียบกับโปรแกรม"], ["save", "บันทึกและรายงาน"], ["data", "ข้อมูล สำรอง อัปเดต"], ["limits", "สิ่งที่โปรแกรมไม่ได้ตรวจ"],
    ["sim", "แท็บ Simulation และ ZW3D"], ["faq", "ปัญหาที่พบบ่อย"], ["about", "เกี่ยวกับโปรแกรม"]];
  return `<div class="help"><div class="pg-head"><div><h2>คู่มือการใช้งาน RRS CAE</h2>
    <p>รุ่น ${esc(S.version || "")} · เปิดหน้านี้ได้ทุกเมื่อด้วยปุ่ม <b>?</b> มุมซ้ายบน เมนู <b>ไฟล์ › คู่มือการใช้งาน</b> หรือกด <b>F1</b></p></div></div>
    <p class="help-toc">${toc.map(([k, t]) => `<a href="#" data-help-go="${k}">${t}</a>`).join("")}</p>

    ${h("start", "เริ่มใช้ใน 4 ขั้น")}
    <ol>
      <li><b>เลือกงาน</b> — แถบด้านบนแท็บ <b>โครงสร้าง FEA</b> กด <b>กระบะดั้มพ์</b> <b>พื้นเรียบ</b> หรือ <b>หางลาก</b> เพื่อเริ่มจากค่าตัวอย่าง
        หรือกด <b>นำเข้าจาก ZW3D</b> ถ้ามีแบบอยู่แล้ว</li>
      <li><b>กรอกค่าตามแบบจริง</b> — ฟอร์มเปิดในแผงซ้าย กรอกขนาดพื้น ความหนา หน้าตัดคาน และน้ำหนักบรรทุก
        ค่าตัวอย่างไม่ใช่ค่าของงานจริง ต้องแก้ให้ตรงแบบก่อนใช้ผล — กระบะดั้มพ์จากปุ่มตั้งต้นมีแถบแดง
        <b>"ค่าตัวอย่าง ไม่ใช่แบบจริง — ห้ามใช้อ้างอิงการผลิต"</b> บนจอและในรายงาน จนกว่าจะแก้ค่าหรือกด "ค่านี้ถูกแล้ว" ครบทุกเรื่อง</li>
      <li><b>กด ✓ หรือปุ่มวิเคราะห์</b> — โปรแกรมสร้าง Mesh ใส่จุดรองรับและน้ำหนัก แล้วคำนวณทุกกรณีให้เอง ใช้เวลาไม่กี่วินาที</li>
      <li><b>อ่านคำตอบ</b> — การ์ดคำตอบอยู่ด้านซ้าย ภาพ 3 มิติอยู่ด้านขวา คลิกการ์ดเพื่อดูกรณีนั้นบนภาพ</li>
    </ol>

    ${h("read", "อ่านผล")}
    <ul>
      <li><span class="tag pass">ผ่าน</span> ต่ำกว่า 90 % ของเกณฑ์ · <span class="tag warn">ก้ำกึ่ง</span> 90–100 % ผลิตได้แต่เหลือเผื่อน้อย ควรยืนยันด้วยการทดสอบบรรทุกจริง
        · <span class="tag fail">ไม่ผ่าน</span> เกินเกณฑ์ ต้องแก้แบบ</li>
      <li><b>ยังตรวจไม่ครบ</b> (ป้ายสีเหลืองข้างชื่อแบบ) = ยังมีค่าที่โปรแกรมใส่ให้เองหรือข้อมูลรถที่ยังไม่ได้กรอก ผล "ผ่าน" ยังไม่ใช่คำตอบสุดท้าย
        ให้กดปุ่ม <b>แก้ค่า</b> ในรายการนั้น</li>
      <li><b>เทียบเกณฑ์ %</b> = ความเค้นหรือระยะยุบที่เกิดขึ้น เทียบกับค่าที่ยอมได้ในการออกแบบ · ความเค้นที่ยอมได้ = จุดครากของเหล็ก ÷ ค่าความปลอดภัย (ตั้งต้น 1.5)
        ดังนั้น 100 % ยังไม่ถึงจุดคราก — ตารางผลบอก "% ของจุดคราก" ไว้ใต้ค่าความเค้นด้วย · ตัวเลขปัดลงเมื่อผ่าน ปัดขึ้นเมื่อเกิน (ไม่มี 100 % ที่ไม่ผ่าน)</li>
      <li><b>ระยะยุบ</b> บนภาพ ในตาราง และตอนชี้เมาส์ = ระยะยุบลงที่น้ำหนักใช้งานจริง (ไม่คูณตัวคูณแรงกระแทก) เทียบกับจุดรองรับ
        ตารางบอกตำแหน่ง x, y ของจุดที่ยุบมากที่สุด ให้วัดของจริงที่จุดเดียวกัน · <b>ความเค้น</b> เป็นค่าที่น้ำหนักคูณตัวคูณของกรณีนั้นแล้ว (เช่น ×1.5)</li>
      <li><b>สีบนภาพ</b> เขียว = เหลือเผื่อมาก เหลือง = ใกล้เกณฑ์ (ตั้งแต่ 90 %) แดง = เกินเกณฑ์ · หมุดบนภาพชี้จุดที่ใกล้เกณฑ์มากที่สุด · สามเหลี่ยมเขียว = จุดรองรับ</li>
      <li>หมุนภาพ = ลากเมาส์ · เลื่อน = กด Shift แล้วลาก · ซูม = ล้อเมาส์ · ชี้ที่ชิ้นงานเพื่อดูค่า — ชี้ที่คานจะเห็นค่าของคานเส้นนั้น
        ชี้ที่จุดรองรับจะเห็นความเค้นพร้อมคำว่า "ไม่นำมาตัดสิน"
        · แผ่นพื้นรอบจุดต่อคาน (รัศมี 100 มม.) เป็นสีเทา ไม่นำมาตัดสินเพราะค่าขึ้นกับขนาด Mesh ยอดตรงนั้นแสดงในตารางเป็น "ข้อมูล" ถ้าสงสัยให้วัดด้วย Strain gauge</li>
      <li><b>แผ่นพื้นบางที่ยุบมาก</b> (เกินราว 0.3 เท่าความหนา) ตึงเหมือนผ้าใบ ยุบจริงน้อยกว่าที่คิดแบบตรงไปตรงมา
        ตารางจึงบอก <b>"ค่าที่คาดว่าจะวัดได้จริง"</b> เป็นช่วง (ขอบแผ่นยึดแน่น – ขอบแผ่นเลื่อนเข้าได้ ของจริงอยู่ระหว่างนี้) ตัดสินที่ค่าบน
        และบอก <b>"ค่าเชิงเส้น (ปลอดภัยไว้ก่อน)"</b> ไว้ด้วย · วัดของจริงด้วยไม้บรรทัดตรงพาดคานขวางสองตัว วัดกลางช่องแผ่น แล้วเทียบกับช่วงนี้</li>
      <li><b>สมมติฐานในการคำนวณ</b> (ใต้คำตอบ) บอกสิ่งที่โปรแกรมเดาไว้: แผ่นพื้นเชื่อมกับคานอย่างไร จุดยึดแข็งหรือยุบได้ พาเลทวางแบบไหน
        — ถ้าของจริงต่างไป ให้แก้ในฟอร์ม (ส่วน "แผ่นพื้น" "จุดยึดกับแชสซี" "พาเลท") · พื้นเรียบ: คานยาวบอกเป็นช่วง
        "จุดยึดแข็ง – แชสซีรถอ่อนตัว" ช่วงนี้เป็น<b>ขอบเขต ไม่ใช่ผลตัดสิน</b> ถ้าค่าบนเกินเกณฑ์จะขึ้นว่า <b>"ต้องมีข้อมูลแชสซี"</b>
        ให้กรอกหน้าตัดรางแชสซี ฐานล้อ และตำแหน่งเพลาหลัง หรือวัดคานยาวตอนทดสอบบรรทุก</li>
      <li><b>บรรทุกได้สูงสุด</b> — โปรแกรมประมาณแล้วคำนวณยืนยันที่ค่านั้นอีกรอบ จะบอกว่า "ทุกรายการตรวจยังผ่าน" เฉพาะเมื่อรอบยืนยันผ่านจริง
        หางลากคิดแรงกดลูกบอลทั้งขีดล่างและขีดบนด้วย (หางเปล่าแรงกดลูกบอลผิดเกณฑ์อยู่แล้ว = บรรทุกได้ 0 กก. และบอกว่าติดข้อนี้)
        · <b>เกณฑ์แรงกดลูกบอล</b> (รุ่น 2.14) มาตรฐานโรงงาน <b>10–15 % ของน้ำหนักรวม</b> ทั้งหางเปล่าและบรรทุก — ช่องที่ไม่กรอกใช้ค่ามาตรฐาน
        (ต่ำสุด 10 % สูงสุด 15 %) · แบบที่บันทึกด้วยค่าตั้งต้นเดิม 4–10 % เปลี่ยนเป็น 10–15 % ให้เองและขึ้นรายการให้ตรวจ
        · <b>ของหนักชิ้นเดียว</b> บอกทั้งตอนจอดนิ่งและขณะวิ่ง และบอกว่าติดที่พื้นยุบหรือความเค้น</li>
      <li><b>หางลากตู้ทึบ — ผนังตู้</b> (รุ่น 2.13 · ฟอร์มหัวข้อ "ผนังตู้") ผนังข้างช่วยรับน้ำหนักของทั้งคัน แต่ช่วยได้แค่ไหนขึ้นกับการยึดแผ่นผนัง
        ซึ่งรู้ได้จากการวัดเท่านั้น — ก่อนวัด โปรแกรม <b>ตัดสินที่เสา + ขอบบน</b> (ไม่คิดแผ่นผนัง ปลอดภัยไว้ก่อน)
        และแสดงช่วง <b>"ขอบเขต … (ค่าที่คาดว่าจะวัดได้จริง)"</b> ใต้ท้ายตกและความเค้นคาน กับกล่อง <b>"ผนังตู้ยังไม่ได้ปรับเทียบ"</b>
        — ช่วงนี้ <b>ยังไม่ใช่คำตัดสิน</b> · ท้ายตกในกล่องคือค่าที่กล้องระดับกลางท้ายพื้นอ่านได้ (ตั้งศูนย์ตอนหางเปล่า) ให้จดไปหน้างาน
        · วัดท้ายตกของคันจริงแล้วกดปรับเทียบ "ผนังตู้" (หัวข้อ <a href="#" data-help-go="measure">วัดของจริงเทียบกับโปรแกรม</a>)
        หลังปรับเทียบขึ้น "ผนังตู้ปรับเทียบแล้ว" และไม่แสดงช่วงอีก · ถ้าขึ้นว่า <b>แผ่นผนังน่าจะโก่ง (ย่น)</b> แปลว่าแบบแผ่นผนังช่วยรับเต็มที่แข็งเกินจริง ค่าจริงอยู่ระหว่างสองแบบ</li>
      <li><b>น้ำหนัก</b> — ตารางน้ำหนักแยก เหล็กที่คิดกำลัง · ส่วนที่ไม่อยู่ในโมเดล (บอกว่าวางไว้ที่ไหน) · ล้อ เพลา แหนบ ·
        <b>น้ำหนักเปล่าที่ควรชั่งได้</b> ใช้เทียบกับใบชั่ง · ข้อกำหนดน้ำหนักบอกที่มา "ชั่งจริง" หรือ "ประมาณ (ยังไม่ชั่ง)"
        ค่าประมาณที่เกิน 95 % ของเกณฑ์เป็น "ก้ำกึ่ง" จนกว่าจะชั่งของจริง</li>
      <li><b>ค่าที่โปรแกรมยังไม่รู้</b> (ความหนาเหล็กจริง การเชื่อม จุดยึด ขอบแผ่น น้ำหนักส่วนที่ไม่อยู่ในโมเดล ตัวคูณแรงกระแทก)
        ใต้รายการตรวจบอก "ยังไม่ปรับเทียบ: …" หรือ "ปรับเทียบแล้ว: …" — ปรับได้จากการวัดของจริง (หัวข้อ <a href="#" data-help-go="measure">วัดของจริงเทียบกับโปรแกรม</a>)</li>
      <li>ตารางใต้ภาพบอกทุกรายการตรวจของกรณีที่เลือก และสรุปทุกกรณีโหลด</li>
    </ul>

    ${h("sec", "กรอกหน้าตัดเหล็ก")}
    <p>ช่องหน้าตัดทุกช่องมีปุ่ม <b>เลือก…</b> — เลือกขนาดเหล็กกล่องที่มีในสต็อก หรือเลือกชนิดเหล็กแล้วกรอก สูง กว้าง หนา ทีละช่อง
      โปรแกรมเขียนรหัสลงช่องให้ ใต้ช่องจะบอกเป็นภาษาไทยว่าเป็นเหล็กอะไร หนักเมตรละเท่าไร และ <b>มีในสต็อกหรือไม่</b></p>
    <div class="scroll"><table class="fea-tbl" style="max-width:640px"><thead><tr><th>รหัส</th><th>ความหมาย</th></tr></thead><tbody>
      <tr><td><code>box 100x50x3</code></td><td>เหล็กกล่อง สูง 100 กว้าง 50 หนา 3 มม.</td></tr>
      <tr><td><code>hat 60x80x3</code></td><td>กระดูกพับตัวยู (พับจากแผ่น) สูง 60 กว้าง 80 หนา 3</td></tr>
      <tr><td><code>channel 100x50x5</code></td><td>เหล็กราง / C ไม่มีขอบ</td></tr>
      <tr><td><code>c 180x70x20x3</code></td><td>C พับมีขอบ สูง 180 ปีก 70 ขอบพับ 20 หนา 3</td></tr>
      <tr><td><code>flat 50x6</code> · <code>angle 50x50x4</code> · <code>pipe 60x3</code></td><td>เหล็กแบน · เหล็กฉาก · ท่อกลม</td></tr>
      <tr><td>เติม <code>@90</code></td><td>วางนอน (หมุน 90°)</td></tr>
      <tr><td>เติม <code>@180</code></td><td>คว่ำ (กลับบนลง) — ตัวยูที่ปากคว่ำลง ท้องแนบใต้พื้น · ฉากหรือรางที่ขานอนอยู่บน เช่น <code>hat 50x50x1.5@180</code></td></tr>
      <tr><td>เติม <code>@m</code></td><td>กลับด้านซ้าย–ขวา (รุ่น 2.73) — ปกติโปรแกรมวางราง ฉาก และหน้าตัดประกอบของชิ้นตามยาว เสา และชิ้นรอบขอบ ให้เอว/ขาตั้ง<b>หันออกนอกตัวกระบะ</b>ทั้งสองข้าง
        (ซ้าย–ขวาเป็นภาพสะท้อนกัน) · ของจริงที่หันปาก/ขานอนออกนอก ให้เติม <code>@m</code> เช่น <code>channel 100x50x3@m</code> หรือติ๊ก <b>กลับด้าน</b> ในแผงเลือกหน้าตัด · หน้าตัดสมมาตร (กล่อง ท่อ) ใส่แล้วไม่มีผล</td></tr>
      <tr><td><code>box 100x50x3 r6</code></td><td>เหล็กกล่องที่มุมนอกโค้งรัศมี 6 มม. — ไม่เติม = 2 เท่าความหนา (เหล็กกล่องทั่วไป) · <code>r0</code> = มุมฉาก (กล่องเชื่อมจากแผ่น)
        · เหล็กพับคิดมุมพับด้านในโค้งเท่าความหนาให้เอง น้ำหนักต่อเมตรจึงน้อยกว่าคิดมุมฉาก 1–4 %</td></tr>
      <tr><td><code>box 100x50x3 + box 75x38x3 ^62.5 >44</code></td><td>สองชิ้นเชื่อมติดกันตลอดแนว (^ = ชิ้นที่สองสูงกว่า, > = เยื้องข้าง มม.)</td></tr></tbody></table></div>
    <p>ตัวเลขทศนิยมใช้จุด (2.5 ไม่ใช่ 2,5) · ค่าที่อ่านไม่ออกโปรแกรมจะขึ้นขอบแดงที่ช่องและไม่คำนวณจนกว่าจะแก้</p>

    ${h("import", "นำแบบเข้าจาก ZW3D")}
    <ol>
      <li>ใน ZW3D เปิดไฟล์ชุดประกอบตัวบนสุดของกระบะ แล้วไปที่ <b>File › Export</b> เลือกชนิดไฟล์ <b>STEP (*.stp)</b></li>
      <li>ลากไฟล์ .stp มาวางในหน้าโครงสร้าง FEA หรือกดปุ่ม <b>นำเข้าจาก ZW3D</b></li>
      <li>โปรแกรมอ่านขนาดพื้น ตำแหน่งคาน และหน้าตัดให้ ตรวจรายการที่อ่านได้ แล้วกด <b>ใช้ค่านี้และวิเคราะห์</b></li>
    </ol>
    <p>ไฟล์ .Z3 เปิดตรง ๆ ไม่ได้ ต้องส่งออกเป็น STEP ก่อน · ค่าที่อ่านจากแบบไม่ได้ (เช่น น้ำหนักบรรทุก ข้อมูลรถ) โปรแกรมจะใส่ค่าตั้งต้นและทำพื้นเหลืองไว้ให้ตรวจ</p>
    <p><b>กระบะดั้มพ์จากแบบ</b> (รุ่น 2.36): ส่งออกทั้งชุด (กระบะ + เฟรมล่าง + ชุดยก) ได้เลย โปรแกรมแยกให้ว่าชิ้นไหนเป็นโครงกระบะ ชิ้นไหนเป็นเฟรมล่าง/ชุดยก · ในหน้าตรวจรับให้ดูแถว <b>คานขวางเฉพาะตัว</b> <b>กระดูกพื้นตามยาว</b> <b>ชุดยก</b> และ <b>เฟรมล่าง</b> ว่าตรงของจริง · <b>พิกัดน้ำหนักบรรทุกของชุดยก</b>และ<b>น้ำหนักบรรทุก</b>อ่านจากแบบไม่ได้ ต้องกรอกเอง (พื้นเหลือง) · ตำแหน่งจุดยกอ่านจากแบบตอนกระบะวางราบ ให้ตรวจกับของจริง · ฝาข้างที่เปิดได้ ฝาท้าย และชิ้นหน้ากระบะ แสดงเป็นชิ้นสีเทาโปร่งในภาพผล (ไม่ได้คิดให้ช่วยรับแรง) ซ่อนได้ด้วยปุ่ม <b>ชิ้นอื่นในแบบ</b> · รุ่น 2.37: โปรแกรมอ่านรูหูยกใต้พื้น (หูที่เชื่อมกับกระดูกพื้นหรือคานของกระบะ) ด้วย — ใช้ยืนยันตำแหน่งเพลาจุดยก และใช้เป็นจุดยกเมื่อแบบที่ส่งมาไม่มีชุดยก · รุ่น 2.38: ถ้าแบบมีแขนชุดยกและกระบอก โปรแกรมอ่านตำแหน่งสลักของกลไกชุดยก (จุดหมุนบนเฟรมล่าง หัวเข่า ปลายก้านกระบอก หูยก บานพับ) ให้ด้วย — ตรวจในฟอร์ม หมวด "กลไกชุดยกแบบกรรไกร" ว่าแต่ละจุดตรงกับของจริง</p>
    <p><b>ภาพ 3 มิติของหางลากที่นำเข้า:</b> ล้อในไฟล์แสดงเป็นยางสีเข้ม · เพลา แหนบ หูแหนบ และโตงเตง วาดเพิ่มตามตำแหน่งในฟอร์ม
      (ศูนย์ชุดเพลา ระยะหูแหนบ) เพราะไฟล์แบบส่วนใหญ่ไม่มีชิ้นเหล่านี้ · ปุ่ม <b>ล้อ/เพลา</b> ซ่อนหรือแสดงชุดนี้</p>
    <p><b>ดูชิ้นส่วนบนภาพ:</b> คลิกชิ้นส่วนในต้นไม้ซ้าย (เช่น คานขวาง/กระดูกรองพื้น) ภาพ 3 มิติจะหันไปที่ชิ้นนั้น ทำชิ้นอื่นให้จาง
      และปักป้ายสีน้ำเงินชี้ชิ้นที่เลือก พร้อมเปิดช่องแก้ค่า · กดปุ่ม <b>✕ … แสดงทั้งหมด</b> เพื่อกลับไปดูทั้งคัน</p>
    <p><b>หางลากตู้ทึบ</b> (รุ่น 2.13): ผิวผนัง หลังคา ประตู เสา และขอบบน จัดเป็นกลุ่ม <b>ตู้</b> — แผ่นพื้นคือชั้นแผ่นที่มีคานรองอยู่ใต้
      (ผิวตู้บาง 0.7 มม. จึงไม่ถูกอ่านเป็นพื้นอีก) · น้ำหนักตู้เป็นรายการแยก วางรอบขอบพื้น ไม่นับซ้ำ · ถ้าอ่านเสาได้ ผนังข้างคิดเป็นโครงสร้างให้เอง
      (ฟอร์มหัวข้อ "ผนังตู้" — ตรวจความสูง แผ่นผนัง เสา ระยะเสา ขอบบน ให้ตรงของจริง) · ภาพ 3 มิติวาดตู้โปร่ง ปุ่ม <b>ตู้</b>
      <b>แผ่นผนังตู้</b> <b>เสาผนังตู้</b> <b>ขอบบนผนังตู้</b> ซ่อน/แสดง · ตรวจขนาดพื้นและความหนาแผ่นพื้นในหน้าผลนำเข้าทุกครั้งก่อนกดใช้ค่า</p>
    <p><b>แบบแก้ไขรอบใหม่:</b> เมื่อนำเข้าไฟล์ของแบบที่เคยทำไว้แล้ว ในช่อง <b>ไฟล์นี้คือ</b> ให้เลือก <b>แบบแก้ไขของ …</b>
      โปรแกรมจะใช้รูปทรงตามไฟล์ใหม่ แต่คงน้ำหนักบรรทุก ข้อมูลรถ เกณฑ์ วัสดุ ชื่อลูกค้า และค่าที่เคยยืนยันแล้วไว้ตามแบบเดิม
      พร้อมแสดงรายการที่ต่างจากแบบเดิมให้ตรวจ · เมื่อบันทึกจะเป็นฉบับถัดไปของแบบเดิม</p>

    ${h("assist", "ผู้ช่วย")}
    <p><b>การ์ดสถานะงาน</b> (รุ่น 2.20) — บนสุดของหน้าผลมีการ์ดตอบคำถามเดียว: <b>งานนี้ส่งวิศวกรรับรองเพื่อสั่งผลิตได้หรือยัง ถ้ายัง ต้องทำอะไรต่อ</b>
      · ฟ้า = ยังเป็นค่าตัวอย่าง · แดง = ยังสั่งผลิตไม่ได้ · เหลือง = ผ่านการคำนวณแต่ยังมีเรื่องค้าง · เขียว = ผ่านครบ ส่งวิศวกรรับรอง
      · กด<b>ปุ่มใหญ่ปุ่มเดียว</b>บนการ์ดเพื่อทำขั้นถัดไป (โปรแกรมเลือกให้) แต่ละรายการมีปุ่มของตัวเองด้วย
      · ต้องตอบ <b>สถานะงาน</b>: <u>งานใหม่ ยังไม่ผลิต</u> (ผู้ช่วยจะเปลี่ยนขนาดเหล็ก) หรือ <u>คันที่ผลิตแล้ว</u> (ผู้ช่วยจะเสริมโดยไม่รื้อของเดิม)
      · ท้ายการ์ดบอกว่า<b>ตัดสินด้วยเกณฑ์อะไร ที่มาจากไหน</b> (กด "ดูเกณฑ์ที่ใช้ตัดสิน") และ<b>โปรแกรมไม่ได้ตรวจอะไร</b> (รอยเชื่อม สลัก น็อต ความล้า การโก่งเดาะ)
      — "ผ่านการคำนวณ" จึงยังไม่ใช่ "พร้อมผลิต" ต้องให้วิศวกรตรวจและรับรองก่อนเสมอ</p>
    <ul>
      <li><b>บรรทุกได้สูงสุด</b> — หาน้ำหนักบรรทุกมากที่สุดที่ทุกรายการตรวจยังผ่าน</li>
      <li><b>แก้แบบให้ผ่าน</b> — สำหรับแบบที่<u>ยังไม่ผลิต</u> โปรแกรมเปลี่ยนขนาดชิ้นส่วนโดยใช้เฉพาะเหล็กในสต็อก และเลือกทางที่เพิ่มน้ำหนักน้อยที่สุด
        · เลือกเฉพาะทางที่ผลิตได้จริง: คงชนิดเหล็กเดิม (ท่อกล่องไม่เปลี่ยนเป็นรางพับ) ลึกขึ้นไม่เกิน 50 มม. ชิ้นพับพับได้บนเครื่องพับ
        เสริมได้ชั้นเดียว และคานขวางวางห่างเท่ากันไม่ถี่กว่า 250 มม. (งานเสริมแทรกในช่องเดิมได้ถึง 175 มม.)</li>
      <li><b>เสริมของที่ผลิตแล้ว</b> — สำหรับงานที่<u>สร้างเสร็จแล้ว</u> เสนอการเชื่อมเหล็กเพิ่มโดยไม่รื้อของเดิม · หางลากที่แรงกดลูกบอลไม่ผ่าน (รุ่น 2.16): ผู้ช่วย<b>ย้ายชุดเพลาให้ด้วย</b> (ตัดย้ายหูแหนบ) บอกตำแหน่งใหม่จากขอบหน้าพื้น แล้วคิดเหล็กเสริมจากตำแหน่งเพลาใหม่</li>
      <li><b>รุ่น 2.77:</b> <b>โมเดลคาน: การบิดงอของปีก เอว/ขาตั้งงอได้ และรอยต่อที่ปลายชิ้น</b> — ราง / C / ไอ คิดความแข็งต้านบิดจากการบิดงอของปีก (warping)
        · ราง / C / เหล็กฉากที่เชื่อมติดใต้พื้น <b>เอว/ขาตั้งงอได้</b> (เดิมหน้าตัดหมุนตามพื้นทั้งก้อน ซึ่งแข็งเกินจริง) คิดศูนย์เฉือนสองแกน และใช้กับคานยาว/คานรับกระบอกแบบรางได้แล้ว
        · คานยาวแบบราง / C ที่ซ้อนใต้คานขวางคิดการบิดแล้ว (เดิมไม่บิดเลย) — แบบที่ใช้รางเป็นคานยาวซ้อน ความเค้นคานยาวจะสูงขึ้นมาก ข้อที่เคยผ่านอาจเปลี่ยนเป็นไม่ผ่าน
        · รอยต่อที่ปลายชิ้น (ปลายคานขวาง/คานยื่นข้างที่เชื่อมชนเอว ขายึด หูยก บานพับ ชิ้นที่ต่อแนวเดียวกัน) ใช้กติกาของโปรแกรมเอง
        · เทียบกับโมเดลแผ่นของโปรแกรมเอง: ชิ้นตามยาวที่เชื่อมติดพื้น รุ่นเดิมให้ค่าต่ำกว่า 18–41 % รุ่นนี้ต่างไม่เกิน 3 %
        · ตัวเลขที่เปลี่ยนของแบบตั้งต้น: พื้นเรียบ คานขอบ 59.9 → 85.8 MPa · ดั้มพ์ คานขอบ 31.1 → 26.6 MPa (ผลรวมยังผ่าน) · หางลากเท่าเดิม
        · <b>ยังไม่ได้แก้:</b> คานยาว<b>เหล็กฉาก</b>ที่ซ้อนใต้คานขวาง (แบบตั้งต้นของพื้นเรียบ) ยังคิดแบบเดิม ผลวิเคราะห์ขึ้นคำเตือนว่าค่าจริงอาจสูงกว่าที่แสดง
        · มีแถวข้อมูลใหม่ “ความเค้นดัดเฉพาะที่ของเอว/ขาตั้งที่แนวเชื่อมกับพื้น” เป็นค่าประมาณ <b>ไม่นำมาตัดสิน</b>
        · ตรวจซ้ำด้วย CalculiX เทียบบนโมเดลคานแบบเดิม เพราะ CalculiX ไม่มีกติกาใหม่ (เป็นการตรวจตัวแก้สมการ ไม่ได้ตรวจกติกาคาน)
        · ทั้งหมดเป็นข้อสมมติของโปรแกรม เทียบกับตำราและโมเดลแผ่นของโปรแกรมเอง <b>ยังไม่ได้ทวนกับผลวัดจริง</b> และโปรแกรมไม่ได้ตรวจรอยเชื่อม</li>
      <li><b>รุ่น 2.76:</b> <b>แท็บ “ผู้ช่วย AI”</b> — ถามเป็นภาษาคนเรื่องแบบที่เปิดอยู่หรือวิธีใช้โปรแกรม ผู้ช่วย (โมเดล Claude ของ Anthropic ผ่านอินเทอร์เน็ต)
        อ่านค่าของแบบและผลวิเคราะห์จากโปรแกรม ลองเปลี่ยนขนาดเหล็กบนสำเนาแล้วคำนวณจริงก่อนแนะนำ ค้นคู่มือ และเสนอการแก้แบบเป็นการ์ดให้กดใช้เอง
        · ผู้ช่วยเปลี่ยนแบบ บันทึก หรือรับรองแทนไม่ได้ · คำตอบเป็นคำแนะนำจากโมเดล AI ผิดได้ ไม่ใช่ผลตัดสิน
        · ต้องตั้งกุญแจ API ของโรงงานเองก่อน — ยังไม่ตั้ง = ไม่มีข้อมูลออกจากเครื่อง · รายละเอียดที่หัวข้อ <a href="#" data-help-go="ai">ผู้ช่วย AI</a></li>
      <li><b>รุ่น 2.75:</b> <b>ราง / C / เหล็กฉากที่เชื่อมติดใต้พื้น คิดศูนย์เฉือนและแนวเชื่อมจริง</b> — ตำแหน่งที่กรอกของคานขวาง ขอบ คานกลาง คานซอย
        (และคานยาวเหล็กฉากที่ไม่ได้ซ้อนใต้คานขวาง) คือ<b>แนวเอว (ราง) หรือขาตั้ง (ฉาก)</b> ซึ่งเป็นแนวที่เชื่อมและรับแรงจากพื้น
        (เดิมโมเดลวางศูนย์ถ่วงไว้ตรงแนวนั้น รางของคานขอบจึงยื่นพ้นขอบพื้น) และคิดว่าแรงกดที่ไม่ผ่านศูนย์เฉือนทำให้หน้าตัดบิด
        (รางบิด ฉากที่รับแรงตรงขาตั้งไม่บิด) · แผงเลือกหน้าตัดบอกระยะศูนย์เฉือน ·
        <b>คงแบบเดิม</b>: คานยาวที่ซ้อนใต้คานขวาง คานยาว/คานรับกระบอกแบบราง ชิ้นผนัง กล่อง ท่อ ตัวยู หน้าตัดประกอบ — โมเดลไม่รู้แนวที่แรงลงหน้าตัดของชิ้นเหล่านั้น
        (ลองคิดกับคานยาวแบบรางแล้วได้ค่าบิดเกินจริงมาก จึงไม่ใช้) ·
        ตัวเลขที่ขยับ (แบบตั้งต้น ผ่าน/ไม่ผ่านไม่เปลี่ยน): พื้นเรียบ คานขอบ 39.0 → 52.5 MPa ฝาหน้า 7.9 → 11.6 MPa ชิ้นอื่นเปลี่ยนไม่เกิน 2 % ·
        กระบะดั้มพ์ คานขอบ 17.0 → 18.2 ฝาข้าง 5.6 → 9.5 MPa · หางลากเท่าเดิม ·
        พื้นเรียบตั้งต้น: ค่าบนของคานยาวเมื่อแชสซีอ่อนตัว (กรณีพาเลท) จาก 100.2 % เป็น 99.7 % ของเกณฑ์ คำเตือน <b>ต้องมีข้อมูลแชสซี</b> ของแบบตั้งต้นจึงไม่ขึ้นแล้ว
        — เฉียดเกณฑ์ทั้งสองรุ่น ยังควรกรอกข้อมูลแชสซีหรือวัดของจริงเหมือนเดิม · แบบที่ใช้รางเป็นคานขวาง ความเค้นคานขวางสูงขึ้น 5–26 % ข้อที่เฉียดเกณฑ์อาจเปลี่ยนเป็นไม่ผ่าน ·
        <b>เป็นข้อสมมติของโปรแกรม ยังไม่ได้ทวนกับผลวัดจริง</b> และโมเดลคานยังไม่คิดความแข็งต้านบิดจากการบิดงอของปีก ความเค้นจากการบิดจึงออกทางสูง ·
        <b>ตรวจซ้ำด้วย CalculiX</b>: โปรแกรมสั่งให้ตัวแก้สมการของ CalculiX ใช้เธรดเดียว เพราะวัดแล้วหลายเธรดให้ผลผิดเป็นครั้งคราวทุกขนาดโมเดล (ช้าลงไม่ถึง 30 %) ·
        หาสาเหตุที่ความเค้นคานของพื้นเรียบต่างจาก CalculiX ได้แล้ว: ไฟล์ที่ส่งให้ CalculiX ทำให้หน้าตัดเปิดแข็งบิดเกินจริงราวพันเท่า (รายละเอียดในเอกสาร RRS_FEA)</li>
      <li><b>รุ่น 2.74:</b> <b>หน้าต่างผู้ช่วยไม่ปิดเองเมื่อไปดูภาพ 3 มิติ</b> — กด <b>หมุนดูในภาพ 3 มิติ ▶</b> (หรือ <b>ดูบนภาพ</b> ในตารางรายการตรวจ)
        แล้วหน้าต่างผู้ช่วย<b>ย่อไปอยู่ด้านซ้ายข้างภาพ</b> เนื้อหาเดิมอยู่ครบ หมุน ขยาย และเลือกชิ้นในภาพได้ตามปกติ ·
        กด <b>ขยายเต็ม</b> ที่หัวหน้าต่างเพื่อกลับเป็นหน้าต่างเต็ม หรือ <b>ย่อไว้ข้างภาพ</b> เพื่อย่อเองเมื่อใดก็ได้ ·
        หน้าต่างหายเมื่อกดปิดเองเท่านั้น (✕ ปุ่ม ปิด หรือ Esc) หรือเมื่อกด ใช้แบบที่แก้แล้ว · เปิดหน้าอื่นระหว่างที่ย่อไว้ หน้าต่างจะซ่อนชั่วคราวและกลับมาเมื่อกลับหน้าโครงสร้าง FEA</li>
      <li><b>รุ่น 2.73:</b> <b>ชิ้นคู่ซ้าย–ขวาเป็นภาพสะท้อนกัน</b> — ราง ฉาก และหน้าตัดประกอบของคานยาว ขอบข้าง ขอบบน เสา และแขนคันลาก
        วางให้เอว/ขาตั้งหันออกนอกตัวกระบะทั้งสองข้างเหมือนของจริง (เดิมหันทางเดียวกันทั้งสองข้าง) ทั้งในภาพ 3 มิติ การคำนวณ และไฟล์ CalculiX ·
        ของจริงที่หันกลับทาง ติ๊ก <b>กลับด้าน</b> ในแผงเลือกหน้าตัด หรือพิมพ์ <code>@m</code> ต่อท้ายรหัส ·
        แบบที่ใช้กล่องและรางล้วน (เช่น กระบะดั้มพ์ตั้งต้น) <b>ผลเท่าเดิมทุกข้อ</b> · แบบที่ใช้เหล็กฉากหรือคานประกบข้าง ตัวเลขขยับเล็กน้อย
        (พื้นเรียบตั้งต้น คานกลาง 23.3 → 24.7 MPa · หางลากตั้งต้น ท้ายตก 52.9 → 53.0 มม.) ผลผ่าน/ไม่ผ่านไม่เปลี่ยน — ทิศหันเป็นข้อสมมุติ ดูของจริงประกอบ<br>
        <b>ยกเลิกงานคำนวณที่กำลังรันได้</b> — ปุ่ม <b>ยกเลิกงานนี้</b> ในหน้าต่างสถานะ · <b>ยกเลิกการคำนวณ</b> ในหน้าต่างผู้ช่วย · <b>ยกเลิก</b> บนหน้าเอกสาร ·
        งานหยุดที่จุดพักถัดไป (ไม่กี่วินาที ไม่ใช่ทันทีที่กด) ไม่มีอะไรถูกบันทึก แบบและผลเดิมอยู่ครบ ·
        ยกเลิกไม่ได้: การอ่านไฟล์ตอนนำเข้าจาก ZW3D และการสร้างรายงาน</li>
      <li><b>รุ่น 2.72:</b> แท็บ <b>“พื้นกระบะ”</b> (ภาพแผ่นพื้นแบบคำนวณมือของส่วน Simulation) <b>ไม่เปิดค้างไว้อีกแล้ว</b> —
        หน้างานโครงสร้าง FEA มีแต่แท็บของงาน FEA ปิดแท็บหมดจะเป็น<b>หน้าว่าง</b> ·
        ภาพพื้นกระบะเปิดเมื่อกดแท็บ <b>Simulation</b> บนแถบคำสั่ง (หรือปุ่มผลลัพธ์/มุมมองของส่วนนั้น) ปิดได้ด้วย × และปิดเองเมื่อกลับมาแท็บ <b>โครงสร้าง FEA</b> ·
        แท็บ <b>มุมมอง</b> ระหว่างทำงาน FEA เหลือกลุ่มหน้าต่างและธีม (ปุ่มทิศมุมมองชุดเดิมเป็นของภาพพื้นกระบะ — ภาพโครงสร้าง FEA เปลี่ยนมุมด้วยปุ่มบนภาพ) ·
        <b>Study ที่บันทึกไว้และผลคำนวณไม่ถูกลบหรือเปลี่ยน</b></li>
      <li><b>รุ่น 2.71:</b> เพิ่มในแท็บ <b>“วิเคราะห์เชิงลึก”</b> (ทั้งหมดเป็นข้อมูลและคำเตือน <b>ไม่รวมในผลตัดสิน</b> ผลตัดสินและตัวเลขของกรณีเดิมไม่เปลี่ยน):
        <b>กรณีเบรกและเข้าโค้งในโมเดล</b> (อยู่ในรายการกรณีโหลดพร้อมป้าย “ข้อมูล” ดูภาพความเค้นได้) ·
        <b>การโก่งด้านข้างของคาน</b> (โมเมนต์วิกฤตเทียบโมเมนต์ใช้งาน ต่ำกว่า 3 เท่า = เตือน เกณฑ์ของโปรแกรมเอง) ·
        <b>การโก่งของแผ่นทั้งแผง</b> (แผ่นพื้นระหว่างคาน ฝาข้างระหว่างเสา หน้าโปร — เกิน 100 % คือแผ่นเริ่มย่น) ·
        <b>ความล้าของรอยเชื่อม</b> (เฉพาะรอยเชื่อมที่กรอกขารอยเชื่อม · ชั้นรายละเอียด 36 MPa เป็นค่าอ้างอิงยืมจาก EN 1993-1-9 ไม่ได้รับรองตามมาตรฐาน) ·
        <b>หัวข้อ 7 จำลองการไหลของวัสดุ</b> ของกระบะดั้มพ์ (ตามเวลา ใช้มุมที่วัสดุเริ่มไหลและช่องใหม่ “เวลายกกระบะ” — ไม่ใช่การจำลองแบบเม็ดต่อเม็ด ต้องเทียบกับการเทจริง)
        · <b>หน้าจอ:</b> ฟอร์มมีช่อง “คานยาวเริ่มที่ / สิ้นสุดที่” (เว้นว่าง = ตลอดความยาวพื้น) ·
        <b>แต่ละแท็บของเบราว์เซอร์เก็บแบบร่างของตัวเอง</b> เปิดสองแท็บแก้คนละแบบได้ไม่ทับกัน (แบบที่บันทึกลงทะเบียนยังเห็นร่วมกัน)</li>
      <li><b>รุ่น 2.70:</b> ตรวจโปรแกรมทั้งระบบแล้วแก้ข้อบกพร่องที่ยืนยันได้ — <b>ผลคำนวณที่เปลี่ยน:</b> กระบอกที่ยืดสุดยังสั้นกว่าระยะสลักตอนวางราบขึ้นว่า “สั้นเกิน ใส่ไม่ถึง” ·
        แรงตลอดช่วงยกไม่พุ่งเป็นค่าไร้ความหมายใกล้ขีดของชุดแขน · กระบอกดันตรงที่กรอกลูกสูบ × ความดันมีแถวตรวจแรงกระบอก · ค่าความปลอดภัยแสดงแบบปัดลง ·
        <b>แนะนำตำแหน่งติดตั้ง:</b> มุมยกสุดเป็นค่าจริงที่กระบอกสุดระยะชัก ตัดตำแหน่งที่ยกเลยมุมที่ต้องการเกิน 10° และผลที่คิดจากค่าก่อนแก้ถูกซ่อนปุ่มเติมลงฟอร์ม ·
        <b>Mesh</b> รับ 20–200 มม. กรอกนอกช่วงโปรแกรมปรับและบอกในผล (ลองเร็ว ๆ 75–100 · สรุปผลใช้ค่าตั้งต้น ดั้มพ์ 35 · พื้นเรียบ 50 · หางลาก 75 หรือละเอียดกว่า) ·
        <b>กันงานหาย:</b> ค่าที่พิมพ์ค้างในฟอร์มถามก่อนทิ้ง · บันทึกซ้ำที่ไม่ได้แก้อะไรถามก่อน · ระหว่างผู้ช่วยคำนวณเปิดแบบอื่นไม่ได้ · เซิร์ฟเวอร์ปิดอยู่มีแถบแดงบอก ·
        <b>เอกสารพิมพ์ทุกใบ:</b> หัวตารางซ้ำทุกหน้า มีเลขรายงานและเลขหน้าท้ายกระดาษ บอกรุ่นโปรแกรม · <b>ค่าที่ต้องวัดจริง</b>มีแถวของกระบอกดันตรง ขนาดชิ้นส่วนที่กรอกเอง และค่าหน้างานของวิเคราะห์เชิงลึก
        · โปรแกรมรับคำขอเฉพาะจากหน้าโปรแกรมบนเครื่องนี้ (รายละเอียดและข้อที่ยังไม่ได้แก้ดูคู่มือ หัวข้อ “รุ่น 2.70”)</li>
      <li><b>รุ่น 2.69:</b> แก้ตัวหนังสือซ้อนทับกันในแท็บ “ค่าที่ต้องวัดจริง” (ข้อความยาวตัดบรรทัดในช่องของตัวเอง) · <b>เปิดโปรแกรมซ้ำ</b>ขณะที่ยังมีหน้า RRS CAE เปิดอยู่
        จะไม่เปิดแท็บใหม่ซ้อน: แท็บเดิมขึ้นข้อความและเครื่องหมาย ● ที่ชื่อแท็บ (ถ้าปิดแท็บไปแล้ว เปิดโปรแกรมอีกครั้งจะเปิดหน้าใหม่ตามเดิม)
        · ใบพิมพ์ (รายงาน เอกสารส่งผลิต ใบค่าที่ต้องวัด) เปิดทับแท็บเดิมของใบชนิดนั้น ไม่เปิดแท็บใหม่ทุกครั้งที่กด</li>
      <li><b>รุ่น 2.68:</b> <b>แนะนำตำแหน่งติดตั้งชุดยก</b> (ปุ่ม “แนะนำตำแหน่งชุดยก” กลุ่มผู้ช่วย · กระบะดั้มพ์): บอกมุมยกที่ต้องการ สิ่งที่เน้น
        (แรงกระบอกต่ำสุด · มุมยกสูงสุด · ใช้ระยะชักให้คุ้ม) จุดที่ขยับได้/ตายตัว และขอบเขตที่ติดตั้งได้บนแชสซี แล้วโปรแกรมไล่หาตำแหน่งสลักหูยก จุดหมุนบนเฟรมล่าง
        และบานพับท้าย ที่กระบอกใส่ได้ตอนวางราบ ยืดถึงมุมที่ต้องการก่อนชุดแขนถึงขีด และแรงกระบอกไม่เกินแรงที่กระบอกดันได้ — แสดงภาพด้านข้าง เทียบกับตำแหน่งปัจจุบัน
        และมีปุ่มเติมลงฟอร์ม · ใช้ได้กับชุดยกแบบกรรไกร (จากคลัง หรือที่กรอกสลักครบ) และกระบอกดันตรง · <b>เป็นข้อมูลช่วยตัดสินใจ ไม่ใช่ผลตัดสิน</b>:
        ยังไม่ได้ตรวจการชนกับคานขวาง/แชสซี ที่ยึดบนเฟรมล่าง และกำลังของชิ้นส่วนที่ตำแหน่งใหม่ ต้องเติมแล้ววิเคราะห์ใหม่ทุกครั้ง</li>
      <li><b>รุ่น 2.67:</b> <b>แท็บ “วิเคราะห์เชิงลึก”</b> (ปุ่มบนแถบเครื่องมือ กลุ่มเอกสาร) — 6 หัวข้อจากผลบนจอ:
        <b>ความล้า</b> (รอบบรรทุก–ขนถ่าย รอบยกเท แรงกระแทกบนถนน เทียบเส้น S–N) · <b>รอยเชื่อม</b> (ความเค้นเฉือนเฉลี่ยที่คอรอยเชื่อมของหูยก บานพับ จุดหมุน และคานขวางกับคานยาว)
        · <b>การโก่งเดาะ</b> (ก้านกระบอก แขนล่าง ผนังบาง และคานยาวเฟรมล่างรับแรงอัด) · <b>เฟรมล่างและจุดยึดกับแชสซี</b> (แรงที่จุดยึด สลักเกลียว)
        · <b>แรงพลวัต</b> (เบรก เข้าโค้ง กระแทก แบบกึ่งสถิต) · <b>ของบรรทุกเคลื่อนตัว</b> (ไหลออกตามมุม ติดค้างท้าย ฝาท้ายไม่เปิด กองเยื้องข้าง)
        — กรอกค่าได้ในหัวข้อ “วิเคราะห์เชิงลึก” ของฟอร์ม (ไม่บังคับ) · ค่าที่ยืมมาเป็นค่าอ้างอิง ไม่ได้รับรองตามมาตรฐาน · <b>เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน</b> ให้วิศวกรเป็นผู้ตัดสิน</li>
      <li><b>รุ่น 2.66:</b> <b>แท็บ “ค่าที่ต้องวัดจริง”</b> (กลุ่มเอกสารบนแถบเครื่องมือ) — รายการค่าที่ต้องไปวัดจากชิ้นงานและคันจริง แยกตามผู้วัด:
        <b>ฝ่ายผลิต / ช่าง</b> (ตำแหน่งสลักชุดยก ขนาดกระบอก ขนาดชิ้นส่วนที่ยังเป็นค่าตั้งต้น เฟรมล่าง และขนาดหลักตามแบบ) · <b>ข้อมูลรถที่ติดตั้ง</b> · <b>ฝ่ายตรวจสอบ</b> (ชั่งน้ำหนัก มุมยกสุด แรงดัน ระยะยุบ ความหนา เทียบกับค่าที่โปรแกรมคาด)
        แต่ละแถวบอกวิธีวัด ค่าที่ใช้อยู่ และที่มา (ยังไม่ได้กรอก · ค่าตั้งต้นของโปรแกรม · ค่าสมมติ · กรอกแล้ว) มีปุ่มพาไปช่องกรอกหรือหน้าผลวัดจริง · พิมพ์เป็นใบวัดแยกฝ่ายได้จากฉบับที่บันทึกไว้
        · เป็นรายการ ไม่ใช่ผลตัดสินและไม่ใช่ใบตรวจรับ</li>
      <li><b>รุ่น 2.66:</b> <b>สีม่วง = ถึงจุดคราก</b> ในภาพโหมด “เทียบเกณฑ์ %” — บริเวณที่ความเค้นจากผลคำนวณ ÷ จุดครากของชิ้นนั้น ถึง 100 % ขึ้นไปเป็นสีม่วง (ขอบสีม่วงอยู่ที่ ค่าความปลอดภัย × 100 % ของเกณฑ์ ตามค่าที่ตั้งไว้ ไม่ใช่ 150 % ตายตัว)
        · สีแดง = เกินเกณฑ์ออกแบบ และบอกว่า “ยังไม่ถึงจุดคราก” เฉพาะเมื่อไม่มีจุดไหนในภาพถึงจุดคราก · ป้ายชี้จุดสูงสุดบอกทั้ง % ของเกณฑ์และ % ของจุดคราก
        · มีชิ้นที่ถึงจุดคราก = มีแถบเตือนในหน้าผลและในรายงานคำนวณ: โปรแกรมคำนวณแบบเชิงเส้น ตัวเลขที่เกินจุดครากไม่ใช่ค่าจริง</li>
      <li><b>รุ่น 2.65:</b> <b>ภาพเล่นของโมเดลคำนวณแบบลงน้ำหนักจริง</b> — ปุ่ม ▶ เล่น ในภาพโมเดลคำนวณ: น้ำหนักค่อย ๆ ลงจนเต็ม ค้างไว้ แล้วปลดออก
        รูปทรงและสีเปลี่ยนตามน้ำหนักที่ลงแล้ว มีป้ายบอกน้ำหนักกี่ % ค่าสูงสุดขณะนั้น และภาพขยายกี่เท่า · ข้างแถบ “ขยาย” บอกจำนวนเท่า และมีช่อง “ขนาดจริง” (×1 ไม่ขยาย)
        · ภาพจำลองการยกเล่นตามความเร็วกระบอก (กระบอกยืดด้วยอัตราคงที่ เร่งเวลาจากของจริง) · เป็นเรื่องการแสดงผล ผลคำนวณไม่เปลี่ยน</li>
      <li><b>รุ่น 2.64:</b> <b>เฟรมล่างตอนยก · เทบนพื้นเอียงข้าง · ผนังบางโก่งเฉพาะที่</b>
        — การวิเคราะห์เพิ่มสามเรื่อง ทั้งหมดเป็น<u>ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน</u> สูตรมืออย่างง่าย ไม่ได้รับรองตามมาตรฐานใด
        · <b>เฟรมล่างตอนยก</b> (กระบะดั้มพ์ ชุดยกแบบกรรไกร): กรอกหน้าตัดคานยาวของเฟรมล่างและตำแหน่งจุดยึดกับแชสซีในหัวข้อใหม่
        “เฟรมล่างตอนยก · เทบนพื้นเอียง” ของฟอร์ม = ได้แรงดัด + แรงตามแนวของเฟรมล่างตลอดช่วงยก และ<b>แรงกด/แรงดึงขึ้นที่จุดยึดแต่ละจุด</b>
        (คิดแบบถ่ายแรงที่จุดยึดเท่านั้น = ขอบบน · ไม่ได้ตรวจยูโบลท์ แผ่นยึด และแชสซีรถ)
        · <b>เทบนพื้นเอียงซ้าย–ขวา / ของหนักเยื้องข้าง</b>: บานพับข้างต่ำรับแรงกี่เท่าของตอนแบ่งเท่ากัน บานพับข้างสูงถูกดึงขึ้นเมื่อไร
        และน้ำหนักลงล้อข้างต่ำกี่เปอร์เซ็นต์ (ต้องกรอกระยะล้อและความสูงท้องพื้น) — ไม่กรอกมุมเอียง โปรแกรมใช้<u>มุมตัวอย่าง 5° ซึ่งไม่ใช่เกณฑ์</u>
        · <u>ไม่ใช่การรับรองว่าเทบนพื้นเอียงได้</u>
        · <b>ผนังบางโก่งเฉพาะที่</b> (ทุกชนิดงาน): หน้าตัดที่ผนังบางเริ่มโก่งก่อนถึงจุดคราก (เช่น ขาเหล็กฉากบาง ปีกรางบาง) มีแถวข้อมูลเทียบกับความเค้นสูงสุดของชิ้นนั้น
        และแถบเตือนเมื่อเกิน — โปรแกรมคิดความเค้นแบบหน้าตัดเต็ม ผลของชิ้นที่ถูกเตือนอาจต่ำกว่าจริง ให้วิศวกรตรวจ</li>
      <li><b>รุ่น 2.63:</b> <b>ใบสั่งงานช่างเก็บกับฉบับ อยู่ในเอกสารส่งฝ่ายผลิต</b>
        — กด “ใช้แบบที่แก้แล้ว” ในหน้าต่างผู้ช่วยแก้แบบ แล้วกด <b>“บันทึกผล”</b>: โปรแกรมเก็บใบสั่งงานช่างกับฉบับที่บันทึก จึง<b>พิมพ์ซ้ำได้และมีเลขรายงาน</b>
        · เปิดได้จากปุ่ม “เอกสารส่งผลิต” (ใบสั่งงานช่างเป็นหน้าต่อ พร้อมแถบสถานะเดียวกับหน้าแรก) หรือปุ่ม <b>“ใบสั่งงานช่าง”</b> ในประวัติฉบับของทะเบียนแบบ
        · <b>รายการตัดเหล็กคิดจากแบบที่บันทึกจริงของฉบับนั้น</b> เทียบกับแบบก่อนแก้ — ถ้าแก้แบบต่อหลังใช้คำแนะนำ ใบจะเตือนว่า “แบบถูกแก้ต่อ”
        · ฉบับถัดไปที่ไม่ได้มาจากผู้ช่วยไม่มีใบของตัวเอง เอกสารจะบอกว่าใบล่าสุดอยู่กับฉบับไหน
        · <u>ภาพตำแหน่งบนโมเดล 3 มิติไม่ได้เก็บกับฉบับ</u> (มีรูปหน้าตัด รูปย้ายเพลา และผังคานขวาง) — ต้องการภาพ 3 มิติให้พิมพ์จากหน้าต่างผู้ช่วยก่อนกดใช้
        · <u>ต้องกด “บันทึกผล” ก่อนปิดโปรแกรมหรือเปิดแบบอื่น ไม่เช่นนั้นใบไม่ถูกเก็บ · โปรแกรมไม่ได้ตรวจกำลังของรอยเชื่อม</u></li>
      <li><b>รุ่น 2.62:</b> <b>ใบบันทึกทดสอบคันแรก · ผลวัดจริงของดั้มพ์และกระบะบนรถ</b>
        — หน้า “ผลวัดจริง” มีชนิดการวัดใหม่: <b>มุมยกสุดของกระบะดั้มพ์</b> (เทียบกับมุมยกสุดจากตำแหน่งสลักและความยาวกระบอกที่กรอก เกณฑ์ ±2° ของโปรแกรมเอง)
        · <b>ชั่งเพลาหน้า / เพลาหลัง / ทั้งคัน ของรถที่ติดตั้งกระบะ</b> (เทียบกับข้อมูลรถที่กรอก + กระบะตามโมเดล คิดว่าไม่มีคนบนรถ — <u>เป็นข้อมูล ไม่ตัดสิน</u> เพราะน้ำหนักรถเปล่าเป็นค่าที่กรอก)
        · “แรงดันกระบอกยก” ระบุชัดว่าเทียบที่<b>ตอนเริ่มยก</b>
        · ปุ่มใหม่ <b>“พิมพ์ใบบันทึกทดสอบคันแรก”</b> ในหน้าผลวัดจริง (และในเอกสารส่งฝ่ายผลิต · ประวัติของทะเบียนแบบ): กระดาษหน้างานของฉบับที่บันทึกไว้ มีช่อง
        “โปรแกรมคาด · อ่านได้ · ตรวจแล้ว” สำหรับชั่งน้ำหนัก ชุดยกดั้มพ์ และระยะยุบหนึ่งจุด — <u>ไม่มีช่องตัดสิน</u> กรอกค่ากลับแล้วโปรแกรมเทียบให้
        · รุ่นที่ยังไม่เคยชั่งไม่มีช่วงยอมรับของน้ำหนัก (การชั่งครั้งแรกคือการปรับเทียบครั้งแรก) · จุดวัดระยะยุบให้วิศวกรเลือก และต้องจดฐานรองกับจุดอ้างอิงของเกจ
        · รายงานคำนวณ: ตรา “ตรวจเทียบกับการวัดจริง” เป็นกรอบแดงเมื่อผลวัดมีจุดที่ไม่ผ่านเกณฑ์ยอมรับ (เดิมเขียวเสมอ)
        · <u>ใบนี้ไม่ใช่ใบรับรองความปลอดภัย การวัดคันจริงยังเป็นงานหน้างานของโรงงาน</u></li>
      <li><b>รุ่น 2.61:</b> <b>บันทึกผู้รับรองผูกกับฉบับ · เอกสารส่งฝ่ายผลิต</b>
        — การ์ดสถานะงานของฉบับที่บันทึกแล้วและผ่านการคำนวณมีปุ่ม <b>“บันทึกการรับรองฉบับนี้”</b>: พิมพ์ชื่อผู้รับรอง วันที่ และเหตุผล (ต้องกรอกเมื่อยังมีเรื่องค้าง)
        · รับรองแล้วการ์ดขึ้น <b>“รับรองแล้ว · ฉบับ R… · โดย … · วันที่ …”</b> ทะเบียนแบบมีป้าย และรายงานคำนวณพิมพ์สถานะนี้ · การรับรองผูกกับฉบับเดียว —
        แก้ค่าแล้วบันทึก = ฉบับใหม่ที่ยังไม่ได้รับรอง (โปรแกรมถามก่อน) · แบบที่รับรองแล้ว<b>ลบไม่ได้</b>จนกว่าจะถอนการรับรอง (พิมพ์ชื่อและเหตุผล) · บันทึกเพิ่มได้อย่างเดียว แก้หรือลบไม่ได้ ดูได้ที่ปุ่ม “ประวัติ” ในทะเบียนแบบ
        · <u>ชื่อที่พิมพ์ไม่ใช่ลายมือชื่อ ไม่มีระบบรหัสผ่าน — หลักฐานจริงคือเอกสารที่ลงลายมือชื่อ และโปรแกรมไม่ได้ตัดสินว่าพร้อมผลิต</u>
        · ปุ่มใหม่ <b>“เอกสารส่งผลิต”</b> (แถบเอกสาร · ทะเบียนแบบ): พิมพ์จากฉบับที่บันทึกไว้ — หน้าแรกเป็นใบสรุปผล มีแถบ <b>ห้ามใช้ผลิต</b> (บอกเหตุ ไม่มีช่องลงชื่อ) / <b>ยังไม่ได้รับรอง</b> / <b>รับรองแล้ว</b>
        · หน้าสองเป็น<b>รายการเหล็กโครงหลัก</b> (จำนวนท่อน ความยาว น้ำหนัก ช่อง “ตรวจแล้ว”) — ความยาวเป็นแนวศูนย์กลางของโมเดล ยังไม่เผื่อรอยต่อ และยังไม่ครบทั้งคัน <u>จึงไม่ใช่ใบเบิกเหล็ก วัดจากงานจริงก่อนตัด</u></li>
      <li><b>รุ่น 2.60:</b> <b>กำลังของบานพับท้ายและจุดหมุนบนเฟรมล่าง · ข้อมูลรอยเชื่อม</b>
        — แรงจากชุดยกลงสองจุดที่ก่อนนี้ยังไม่ได้ตรวจ: <b>สลักและหูบานพับท้าย</b> กับ <b>หูและคานที่รับจุดหมุนของชุดยกบนเฟรมล่าง</b> · ตอนนี้ตารางข้อกำหนดมีแถวข้อมูลเพิ่ม
        คิดจาก<b>แรงสูงสุดตลอดช่วงยก</b> (ไม่ใช่เฉพาะตอนเริ่มยก): สลักบานพับรับแรงเฉือนสองหน้าตัด · หูบานพับ (แรงกดที่รูสลัก/แรงดึงที่หน้าตัดผ่านรู)
        · แรงกดที่รูสลักของหูจุดหมุน · แรงดัดของคานที่รับจุดหมุน (ตรวจเมื่อกรอกหน้าตัดคาน) · ช่องกรอกใหม่อยู่ท้ายหัวข้อ “ขนาดชิ้นส่วนของชุดยก” ช่องที่เว้นว่างใช้ค่าตั้งต้นและผลจะบอกว่าต้องกรอกเพิ่ม
        · <b>รอยเชื่อม</b>: กรอกความยาวรวมของรอยเชื่อมหูยก หูบานพับ หูจุดหมุน = ได้<b>แรงต่อความยาวรอยเชื่อม (นิวตัน/มม.)</b> · ถ้าวิศวกรกรอก “ความเค้นเฉือนที่ยอมให้ของรอยเชื่อม” ด้วย
        = บอกขนาดคอและขารอยเชื่อมฉากต่ำสุดจากแรงเฉือนเฉลี่ย — <u>โปรแกรมไม่มีค่าที่ยอมให้ตั้งต้น และนี่ไม่ใช่ผลตรวจรอยเชื่อม</u> (ไม่คิดแรงเยื้องศูนย์ คุณภาพรอยเชื่อม ความล้า)
        · ทั้งหมดเป็น<u>ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน</u> สูตรมืออย่างง่าย · ยังไม่ได้ตรวจคานยาวของเฟรมล่าง ที่ยึดเฟรมล่างกับแชสซี และความล้า · ใช้กับชุดยกแบบกรรไกรที่กรอกตำแหน่งสลักครบ</li>
      <li><b>รุ่น 2.59:</b> <b>แรงตลอดช่วงยก · น้ำหนักลงเพลาและเสถียรภาพตอนเท</b>
        — หน้าผลของกระบะดั้มพ์มีหัวข้อใหม่ <b>“แรงตลอดช่วงยก · น้ำหนักลงเพลาตอนเท”</b>: แรงกระบอกที่ต้องใช้ทุก 5° จนยกสุด (กราฟ + ตาราง ความดัน และ % ของแรงที่กระบอกดันได้)
        แรงในแขนล่าง แรงที่สลักหูยกและบานพับ · กล่องภาพจำลองการยกแสดงแรงกระบอก ณ มุมที่ภาพแสดง
        · กรอกข้อมูลรถแล้วได้<b>น้ำหนักลงเพลาหน้า/หลังระหว่างเท</b> และเตือนเมื่อ<b>หน้ารถลอย</b> · กรอก “ระยะกึ่งกลางล้อซ้าย–ขวา” กับ “ความสูงท้องพื้นกระบะจากพื้นดิน”
        (หัวข้อรถที่ติดตั้ง) เพิ่ม = ความสูงจุดศูนย์ถ่วงรวมและมุมเอียงข้างที่รถเริ่มล้ม · ช่องใหม่ “ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้นกระบะ” (ไม่กรอก = ครึ่งความสูงฝาข้าง)
        — เป็น<u>ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน</u>: คิดแบบสถิต พื้นราบและแน่น ของบรรทุกยังอยู่ครบไม่ไหลออก มุมเอียงข้างคิดแบบรถแข็ง (รถจริงล้มที่มุมน้อยกว่า)
        ไม่ใช่การรับรองว่าเทบนพื้นเอียงได้</li>
      <li><b>รุ่น 2.58:</b> <b>ตัวช่วยจากมุมยกที่ต้องการ · ภาพช่วยกรอก</b>
        — กรอก<b>มุมยกที่ต้องการ</b> (หัวข้อ “กระบอกไฮดรอลิกของคันนี้”) แล้วหัวข้อวิเคราะห์ระยะชักจะบอก<b>ทางเลือกที่ได้มุมนั้นพอดี</b>:
        คงตำแหน่งติดตั้ง → กระบอกต้องยืดสุด/ระยะชักเท่าไร · คงตำแหน่งและกระบอก → ใส่ตัวหยุดมุมยก · คงกระบอก → เลื่อนชุดยกทั้งชุดไปทางหน้า/ท้ายกี่มิลลิเมตร
        · ปุ่ม “เติม…ลงฟอร์ม ▶” ใส่ค่าลงช่องให้ (พื้นเหลือง) แล้วต้องกด ✓ เองเพื่อวิเคราะห์ใหม่
        — เป็น<u>ข้อมูลช่วยตัดสินใจ</u> คิดจากตำแหน่งสลักในภาพด้านข้างเท่านั้น ยังไม่ได้ตรวจการชน ที่ยึดบนเฟรมล่าง และกำลังของชิ้นส่วนที่ตำแหน่งใหม่
        · <b>ภาพช่วยกรอก</b>: หัวข้อ “กลไกชุดยกแบบกรรไกร” มีภาพด้านข้างบอกว่าสลักจุดไหน (C หูยก · H บานพับ · D จุดหมุนล่าง · A หัวเข่า · B ปลายก้าน) คือช่องไหน
        คลิกจุดในภาพเพื่อไปช่องนั้น และภาพวาดตามค่าที่พิมพ์ทันที · หัวข้อกระบอกมีภาพบอกว่าหดสุด/ยืดสุดวัดจากศูนย์สลักถึงศูนย์สลัก</li>
      <li><b>รุ่น 2.57:</b> <b>คลังชุดยก · คลังกระบอก · ส่งออก/นำเข้างาน</b>
        — <b>ชุดยกจากคลัง</b> (หัวข้อ “ชุดยกดั้มพ์”): กรอกสลักของชุดยกให้ครบครั้งเดียว ตั้งชื่อ แล้วกด “บันทึกชุดยกของคันนี้เข้าคลัง”
        คันต่อไปที่ใช้ชุดยกรุ่นเดียวกันเลือกจากคลัง แล้วกรอกแค่<b>ตำแหน่งติดตั้งของคันนั้น</b> (หูยก และจุดหมุนบนเฟรมล่าง)
        โปรแกรมคิดสลักหัวเข่าและสลักปลายก้านกระบอกให้ตอนกด ✓ · ช่องที่เติมจากคันอ้างอิง (พื้นเหลือง) ต้องตรวจกับคันจริงก่อนใช้ผล
        · <b>กระบอกจากคลัง</b> (หัวข้อ “กระบอกไฮดรอลิกของคันนี้”): ตั้งชื่อ/รุ่น แล้วบันทึกเข้าคลัง คันอื่นเลือกแล้วช่องของกระบอกถูกเติมให้
        · คลังเริ่มต้นว่าง และอยู่ในฐานข้อมูลของเครื่อง (สำรอง/กู้คืนไปด้วย)
        · <b>ส่งออกงาน / นำเข้างาน</b> (กลุ่ม “เอกสาร” · เมนู ไฟล์ · ทะเบียนแบบ): ส่งแบบเป็นไฟล์ <code>.rrsjob.json</code> ไฟล์เดียวให้เครื่องอื่นเปิดต่อ
        — ไฟล์มีค่าของแบบเท่านั้น <u>ไม่มี</u>ผลคำนวณ ภาพแบบ ZW3D และรูปถ่าย เครื่องปลายทางคำนวณเองและต้องกด “บันทึกผล” เพื่อเก็บลงทะเบียนของเครื่องนั้น</li>
      <li><b>รุ่น 2.56:</b> <b>ภาพจำลองการยก</b> — เมื่อยังหามุมยกสุดไม่ได้ ภาพบอกชัดว่า 50° เป็นมุมตัวอย่าง ไม่ใช่ขีดจำกัด และช่อง “มุมเอียงของตัวกระบอกตอนกระบะวางราบ” บอกกำกับว่าไม่ใช่มุมยกของกระบะ</li>
      <li><b>รุ่น 2.55:</b> <b>วิเคราะห์ระยะชัก: บอกว่าอะไรจำกัดมุมยก</b> — เปลี่ยนกระบอกแล้วมุมยกสุดไม่เปลี่ยน มักเป็นเพราะ<b>ชุดแขนเป็นตัวจำกัด ไม่ใช่กระบอก</b>
        (กระบอกยาวกว่าที่ชุดแขนใช้) ตอนนี้หัวข้อวิเคราะห์ระยะชักบอกเป็นข้อแรกว่าจำกัดโดยระยะชักของกระบอก ชุดแขน หรือตัวหยุด และเปลี่ยนกระบอกแล้วอะไรจะเปลี่ยน
        · ถ้าโปรแกรม<b>หามุมยกสุดไม่ได้</b> (กระบอกยาวกว่าที่ใช้และชุดแขนไม่ถึงขีด) จะเตือนให้ตรวจตำแหน่งสลักหรือกรอกมุมของตัวหยุด
        · แสดง "กระบอกที่ใช้คิด" ทั้งในหัวข้อและบนภาพจำลอง · ช่อง หดสุด/ระยะชัก/ยืดสุด ไม่เขียนทับช่องที่เพิ่งพิมพ์</li>
      <li><b>รุ่น 2.54:</b> <b>ปุ่ม "กรอก/แก้ข้อมูลกระบอกของคันนี้"</b> ในหัวข้อวิเคราะห์ระยะชัก (หน้าผลและหน้าจำลองการยก)
        — กดแล้วเปิดช่องกรอกข้อมูลกระบอกให้ทันที ไม่ต้องหาหัวข้อในแก้ค่าเอง</li>
      <li><b>รุ่น 2.53:</b> <b>ภาพจำลองการยก: ชื่อสลักบนภาพโปร่งขึ้นอีก</b></li>
      <li><b>รุ่น 2.52:</b> <b>ภาพจำลองการยก: ชื่อสลักบนภาพโปร่งขึ้น</b> ไม่บังโมเดล</li>
      <li><b>รุ่น 2.51:</b> <b>ภาพจำลองการยก: เอาเส้นชี้ของกล่องค่าบนภาพออก</b> — เหลือกล่องค่าชิดขอบภาพ</li>
      <li><b>รุ่น 2.50:</b> <b>ภาพจำลองการยก: กล่องค่าบนภาพไม่บังโมเดล</b> — กล่องย้ายไปชิดขอบภาพ พื้นโปร่ง เส้นชี้เป็นเส้นประบางสีฟ้า
        (สีแดงใช้เฉพาะชิ้นที่ตรวจพบว่าทับกัน)</li>
      <li><b>รุ่น 2.49:</b> <b>ภาพจำลองการยกดั้มพ์มีผลวิเคราะห์ระยะชักในกล่องเดียวกัน</b> — ใต้ภาพมีหัวข้อ "วิเคราะห์ระยะชักของกระบอก (Stroke)"
        พร้อมตารางมุมยก → ความยาวกระบอก/ระยะชัก · <b>แถวของมุมที่ภาพกำลังแสดงถูกเน้น</b> และ<b>คลิกแถวเพื่อดูท่าที่มุมนั้น</b>
        · <b>ค่าตัวเลขแสดงบนภาพตรงกระบอก</b> (กระบอกยาว · ระยะชักที่ใช้/ที่เหลือ · น้ำมันที่จ่ายแล้ว) และมุมยกที่บานพับ เปลี่ยนตามมุมระหว่างเล่น
        ปิดได้ที่ตัวเลือก "ค่าบนภาพ" · ช่องตัวเลขสดเพิ่ม "ระยะชักที่เหลือ" · ผลชุดเดิมยังอยู่ในหน้าผลและรายงาน</li>
      <li><b>รุ่น 2.48:</b> <b>กระบะดั้มพ์: วิเคราะห์ระยะชักของกระบอก (Stroke) และข้อมูลกระบอกของแต่ละคัน</b> — แก้แบบมีหัวข้อใหม่
        <b>"กระบอกไฮดรอลิกของคันนี้"</b>: Ø ลูกสูบ · Ø ก้าน · ความดัน · จำนวน · ความยาวหดสุด · <b>ระยะชัก</b> · ยืดสุด (กรอก 2 ใน 3 โปรแกรมคิดช่องที่เหลือให้)
        · มุมยกที่ต้องการ · อัตราไหลของปั๊ม — กรอกตามแบบของกระบอกที่ติดตั้งในคันนั้น บันทึกไปกับแบบของแต่ละคัน
        · หน้าผลมีหัวข้อ <b>"วิเคราะห์ระยะชักของกระบอก"</b>: ระยะชักที่ใช้ถึงมุมยกสุดและที่เหลือ · ตารางมุมยก → ความยาวกระบอก/ระยะชัก
        · กระบอกนี้ยกถึงมุมที่ต้องการไหม ขาดกี่ มม. · แรงดัน/แรงดึงกลับ · ปริมาตรน้ำมันและเวลายก · การโก่งของก้าน (ประมาณ)
        — เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน · ใช้กับชุดยกแบบกรรไกรที่กรอกตำแหน่งสลักแล้ว</li>
      <li><b>รุ่น 2.47:</b> <b>กระบะดั้มพ์: นำเข้าแบบแล้วกรอกขนาดชิ้นส่วนของชุดยกให้</b> — "นำเข้าจาก ZW3D" ของแบบที่มีชุดยกแบบกรรไกร อ่าน
        Ø สลัก · ความหนาและขอบของแผ่นแขนบน · หน้าตัดแขนล่าง · ความหนาและความกว้างหูยก · Ø นอกเสื้อกระบอก · ความกว้างชุดยก จากรูปชิ้นในแบบ
        ใส่ในหัวข้อ "ขนาดชิ้นส่วนของชุดยก" ให้ (ตรวจกับของจริง) · <b>วัสดุไม่มีในแบบ ต้องเลือกเอง</b>
        · ช่องใหม่ <b>"เพลาหัวเข่าเป็นเพลายาวพาดข้ามแนวกระบอก"</b> (นำเข้าแบบอ่านให้): ถ้าใช่ กระบอกจะแตะเพลาก่อนชุดแขนสุดทาง —
        มุมยกสุด คำเตือน และภาพจำลองจึง<b>หยุดที่มุมที่กระบอกแตะเพลา</b> ภาพไม่ยกเลยจนชิ้นส่วนทะลุกัน · มุมยกสุดจริงยังต้องวัดจากของจริง</li>
      <li><b>รุ่น 2.46:</b> <b>กระบะดั้มพ์: ตรวจกำลังของชิ้นส่วนชุดยก และตรวจการชนระหว่างยก</b> — ฟอร์มกระบะดั้มพ์มีหัวข้อใหม่ <b>"ขนาดชิ้นส่วนของชุดยก"</b>
        (Ø สลัก · ความหนาแผ่นแขนบน · หน้าตัดแขนล่าง · ความหนาและความกว้างหูยก · วัสดุ · Ø นอกเสื้อกระบอก · ความกว้างชุดยก · คานขวางของเฟรมล่าง)
        <b>ช่องที่เว้นว่างใช้ค่าตั้งต้นของโปรแกรมไปก่อน</b> และหน้าผลมีแถบ <b>"ชุดยก — ต้องกรอกเพิ่ม"</b> บอกว่าช่องไหนยังเป็นค่าตั้งต้น
        · <b>ตรวจกำลัง</b> (ตอนเริ่มยก): แรงเฉือนในสลัก · แรงกดที่รูสลักและแรงดัดของแผ่นแขนบน · แรงดึง/อัดของแขนล่าง · หูยก — เป็นแถวข้อมูลในตารางผล บอกร้อยละที่ใช้
        · <b>ตรวจการชน</b>: ไล่มุมยกทุก 0.5° เทียบกระบอก แผ่นแขนบน แขนล่าง กับท้องพื้น คานขวาง กระดูกพื้น คานยาว และคานขวางของเฟรมล่างที่กรอก —
        ดูสรุปในกล่อง "▶ จำลองการยก" ชิ้นที่ทับกันเป็นสีแดงตอนเลื่อนถึงมุมนั้น
        · ทั้งสองเรื่องเป็น<b>คำเตือนให้ตรวจกับของจริง ไม่รวมในผลตัดสินผ่าน/ไม่ผ่าน</b>: สูตรมืออย่างง่าย เกณฑ์ของโปรแกรมเอง รูปชิ้นส่วนเป็นรูปทั่วไป
        · ยังไม่ได้ตรวจรอยเชื่อม ความล้า เฟรมล่าง และสลักบานพับ
        · <b>ภาพจำลองการยก: แก้ชิ้นส่วนวาดทะลุกันตอนยกสุด</b> — สลักหัวเข่าเป็นสลักสั้นข้างละตัว และท่อค้ำระหว่างแผ่นแขนย้ายพ้นแนวกระบอก ก้านกระบอกจึงไม่ทะลุผ่านเพลาอีก</li>
      <li><b>รุ่น 2.45:</b> <b>ภาพจำลองการยกดั้มพ์: แก้ภาพวูบวาบ (กะพริบ) ตอนกระบะขยับ</b> — ลอนนอนของฝาข้าง ฝาท้าย และแผงหน้า เดิมวาดเป็นสันนูนที่มีขอบแคบมาก แสงของขอบต่างจากผิวฝา พอกระบะเอียงทีละนิดจึงเห็นเป็นริ้ววูบวาบ · ตอนนี้ลอนเป็นแถบสีอ่อนเรียบ ไม่มีขอบแคบ · เสามุมไม่ซ้อนระนาบเดียวกับคานขอบพื้นแล้ว (มุมล่างของกระบะไม่กะพริบ) · ปรับช่วงความลึกของภาพให้พอดีตัวกระบะ ผิวที่อยู่ใกล้กันไม่สลับหน้า-หลัง · ไม่ได้แก้การคำนวณ</li>
      <li><b>รุ่น 2.44:</b> <b>ภาพจำลองการยกดั้มพ์: แผ่นแขน ตำแหน่งกระบอก และตัวกระบะ วาดตามรูปแบบของจริง</b> — <b>ชุดยก</b>: กระบอกอยู่กลาง แผ่นแขนบนเป็นคู่ประกบกระบอกเสมอ (เดิมถ้ามีหูยกสองข้าง แผ่นแขนถูกวาดห่างไปอยู่ที่หูยก) มีปีกพับตามขอบบนและขอบหน้า ท่อค้ำระหว่างแผ่น และท่อหัวก้านกระบอกที่สลักระหว่างแผ่นคู่ · แขนล่างเป็นเหล็กกล่องอยู่นอกแผ่นแขน · โคนกระบอกและโคนแขนล่างหมุนรอบท่อขวางบนเฟรมล่าง · เพลาหูยกยาวตลอดระหว่างหูยกสองข้าง · เฟรมล่างอยู่นอกชุดยก (ไม่ได้วาดตามระยะคานยาวของกระบะแล้ว) ยาวตามช่วงเฟรมล่างที่กรอก · <b>กระบะ</b>: แบบฝาเปิดข้าง — เสามุม ฝาข้างและฝาท้ายลอนนอนพร้อมบานพับฝา คอกตะแกรงเหนือฝา แผงหน้าสูงพร้อมบังแค็บ (ตัวเลือก <b>"คอกสูง"</b> เอาออกได้) · <b>ใต้พื้น</b>: คานขวางรายตัวตามช่วงที่กรอก (ระหว่างคานยาว / ยื่นนอกคานยาว / เต็มความกว้าง) กระดูกพื้นตามยาว คานขอบหน้า-ข้าง-ท้าย ตามหน้าตัดในแบบ · "กระบะโปร่ง" ทำโครงใต้พื้นให้โปร่งด้วย เห็นชุดยกจากด้านข้าง · ตำแหน่งสลักและความยาวกระบอกยังตรงตามค่าที่กรอกเหมือนเดิม ส่วนรูปและระยะตามขวางของชุดยก เสา ลอนฝา คอกสูง เป็นสัดส่วนทั่วไป <b>ยังเป็นภาพแผนผัง ไม่ใช่รูปจริงของงาน · โปรแกรมไม่ได้ตรวจการชนกันของชิ้นส่วน และไม่ได้ตรวจกำลังของแผ่นแขน แขนล่าง สลัก หูยก</b></li>
      <li><b>รุ่น 2.43:</b> <b>กระบะดั้มพ์: ภาพจำลอง 3 มิติของการยก</b> — ปุ่ม <b>"▶ จำลองการยก"</b> บนแถบเครื่องมือของภาพ 3 มิติ (หลังวิเคราะห์กระบะดั้มพ์ที่เป็นชุดยกแบบกรรไกรและกรอกตำแหน่งสลักครบ) เปิดภาพเคลื่อนไหว: กระบะหมุนรอบบานพับท้าย แผ่นแขนกาง ก้านกระบอกยืด จากวางราบถึงมุมยกสุด · กดเล่น/หยุด หรือเลื่อนแถบดูทีละมุม · อ่านค่าได้ทุกมุม: มุมยก ความยาวกระบอกสลักถึงสลัก ก้านที่โผล่ และร้อยละของระยะชักที่ใช้ไป · บอกว่าหยุดเพราะอะไร (กระบอกสุดระยะชัก ตัวหยุด หรือชุดแขนถึงขีด) · มุมมอง ข้าง/เฉียง/หน้า/ใต้ท้อง ลากหมุน Shift+ลากเลื่อน ล้อเมาส์ซูมเข้าหาจุดที่ชี้ · "กระบะโปร่ง" มองทะลุพื้นและฝา · ตำแหน่งสลัก ความยาวกระบอก และขนาดกระบะ (คานขวางใต้พื้น คานยาว ฝา เสา ขนาดลูกสูบ) วาดตามค่าที่กรอก ส่วนรูปแผ่นแขน หูยึด เฟรมล่าง และก้าน/ฝาของกระบอกวาดตามสัดส่วนทั่วไป <b>เป็นภาพแผนผัง ไม่ใช่รูปจริง · โปรแกรมไม่ได้ตรวจการชนกันของชิ้นส่วนระหว่างยก</b> และยังคิดแรงในชุดยกเฉพาะตอนเริ่มยก</li>
      <li><b>รุ่น 2.42:</b> <b>ของหนัก/พาเลทวางตามตำแหน่ง: กรอกง่ายขึ้นและเห็นตำแหน่งทันที</b> — เดิมเป็นกล่องข้อความบรรทัดละชิ้น ต้องจำลำดับค่าเอง และกรอกแล้วไม่เห็นในภาพจนกว่าจะเลือกกรณีนั้น · ตอนนี้กด <b>"+ เพิ่ม"</b> แล้วกรอกทีละชิ้นในช่องที่มีป้ายชื่อ (น้ำหนัก · ศูนย์ห่างจากขอบหน้า · ยาวตามรถ · กว้างตามขวาง · เยื้องจากกึ่งกลาง) · ใต้รายการมี <b>ภาพมองจากด้านบน</b>ที่วาดตามค่าที่กรอกทันที (หน้ารถอยู่ซ้าย เหมือนมุม "บน" ของภาพ 3 มิติ) และ <b>ลากกรอบในภาพเพื่อย้ายตำแหน่ง</b>ได้ · ชิ้นที่วางเกินพื้นเป็นกรอบแดง · กระบะดั้มพ์แยกเป็นหัวข้อ <b>"ของหนักวางตามตำแหน่ง"</b> ของตัวเอง (คนละเรื่องกับ "ของหนักกดเป็นจุด" ที่ใช้หาว่าพื้นรับของชิ้นเดียวได้กี่กิโล) · กด ✓ วิเคราะห์แล้วภาพ 3 มิติจะเปิดกรณีของหนักตามตำแหน่งให้เอง และ "ภาพรวมทุกกรณี" ก็แสดงกรอบของหนักด้วย · ใช้ได้ทั้งกระบะดั้มพ์ พื้นเรียบ และหางลาก · วิธีคำนวณไม่เปลี่ยน</li>
      <li><b>รุ่น 2.41:</b> <b>กระบะดั้มพ์: มุมยกสุดของชุดยกแบบกรรไกร</b> — หมวด "กลไกชุดยกแบบกรรไกร" มีช่องใหม่ <b>ความยาวกระบอกหดสุด / ยืดสุด</b> (ระยะสลักถึงสลัก ตามค่า Min/Max ในแบบของกระบอก) และ <b>มุมยกที่ตัวหยุดจำกัดไว้</b> (ถ้ามี) · โปรแกรมไล่มุมยกจากตำแหน่งสลักที่กรอก แล้วบอก <b>มุมยกสุดของกระบะ</b> และเหตุที่หยุด ตรวจว่า <b>กระบอกใส่ได้ตอนกระบะวางราบ</b> และ <b>เตือน</b>ถ้าชุดแขนถึงขีดก่อนกระบอกสุดระยะชัก (ทุกครั้งที่ยกสุด กระบอกจะดันด้วยแรงเต็มลงที่แขน สลัก และหูยก) หรือสุดระยะชักใกล้ขีดมาก · เป็น<b>คำเตือน ไม่รวมในผลตัดสินผ่าน/ไม่ผ่าน</b>: แสดงเป็นแถบเตือนบนหน้าผล ในรายงาน และเป็นรายการค้างในการ์ดสถานะงาน · ตำแหน่งสลักคลาดราว 10 มม. เปลี่ยนมุมยกสุดได้หลายองศา จึงต้องวัดมุมยกสุดและระยะก้านที่โผล่ของของจริงมาเทียบ · ยังไม่ได้ตรวจการชนกันของชิ้นส่วนระหว่างยก และกำลังของแขน สลัก หูยก เฟรมล่าง</li>
      <li><b>รุ่น 2.40:</b> <b>กระบะดั้มพ์: พิกัดของชุดยกเป็นน้ำหนักบรรทุกที่ยกได้</b> — ฟอร์มกระบะดั้มพ์ หมวดชุดยก มีช่องใหม่ <b>"พิกัดน้ำหนักบรรทุกของชุดยก"</b> (เช่น ชุดยก 3 ตัน ใส่ 3000) โปรแกรมเทียบ <b>น้ำหนักบรรทุกของแบบ</b> กับพิกัดนี้ตรง ๆ (ไม่คูณตัวคูณตอนยก) · เดิมโปรแกรมเอาพิกัด 3,000 กก. ไปเทียบกับแรงยกแนวดิ่งที่หูยก ซึ่งรวมน้ำหนักกระบะและไม่ใช่ความหมายของพิกัดชุดยก · ช่องเดิมเปลี่ยนชื่อเป็น "กระบอกรับได้ / แรงยกแนวดิ่งที่ชุดยกรับได้ (ถ้ามี)" เว้นว่างได้ · แบบดั้มพ์ที่นำเข้าจากแบบ 3 มิติไว้ก่อนหน้านี้และยังไม่ได้ยืนยันพิกัดชุดยก โปรแกรมย้ายค่าไปช่องใหม่ให้ (ขึ้นในรายการที่ต้องตรวจ) · ข้อนี้ผ่านไม่ได้แปลว่าแขน เหล็กเส้นดึง สลัก หูยก และเฟรมล่างแข็งแรงพอ — โปรแกรมยังไม่ได้ตรวจกำลังของชิ้นส่วนชุดยก</li>
      <li><b>รุ่น 2.39:</b> <b>กระบะดั้มพ์: อ่านขนาดลูกสูบของกระบอกชุดยกจากแบบ</b> — ถ้าแบบวาดเสื้อกระบอกเป็นท่อ (มีรูใน) โปรแกรมอ่าน <b>ขนาดลูกสูบ</b> จากเส้นผ่านศูนย์กลางในของเสื้อกระบอกให้ (พื้นเหลือง ตรวจกับป้ายกระบอก) · เมื่อรู้ขนาดลูกสูบแล้ว แถว "แรงกระบอกที่ต้องใช้ตอนเริ่มยก" บอก <b>ความดันที่ต้องใช้ (บาร์)</b> ให้ทันที แม้ยังไม่ได้กรอกความดันใช้งาน · ใส่ความดันใช้งานของชุดไฮดรอลิก (ค่าตั้งวาล์วระบาย) เมื่อต้องการให้ตัดสินผ่าน/ไม่ผ่าน · แบบที่วาดกระบอกเป็นแท่งตัน โปรแกรมไม่เดาขนาดลูกสูบ</li>
      <li><b>รุ่น 2.38:</b> <b>กระบะดั้มพ์: แรงกระบอกและแรงในแขนชุดยกแบบกรรไกร ตอนเริ่มยก</b> — ฟอร์มกระบะดั้มพ์มีหมวดใหม่ "กลไกชุดยกแบบกรรไกร: ตำแหน่งสลักและกระบอก" กรอกตำแหน่งสลักตอนกระบะวางราบ (มองจากด้านข้าง: ห่างจากขอบหน้าพื้น · ต่ำกว่าท้องแผ่นพื้น) 5 จุด คือ <b>สลักหูยกของกระบะ</b> <b>สลักบานพับท้าย</b> <b>จุดหมุนบนเฟรมล่าง</b> (โคนกระบอกกับโคนแขนล่างอยู่เพลาเดียวกัน) <b>สลักหัวเข่า</b> (แขนล่างต่อแขนบน) และ <b>สลักปลายก้านกระบอก</b> (บนแขนบน) · กรอกครบแล้วหน้าผลมีแถว <b>แรงกระบอกที่ต้องใช้ตอนเริ่มยก</b> ของทุกกรณีเริ่มยก และแถวข้อมูล <b>แรงในแขนล่าง</b> <b>แรงที่สลักหูยก</b> (แนวดิ่ง/แนวนอน) <b>แรงลงจุดหมุนบนเฟรมล่าง</b> · ใส่ <b>ขนาดลูกสูบ</b> กับ <b>ความดันใช้งาน</b> = เทียบกับแรงที่กระบอกดันได้ (ผ่าน/ไม่ผ่าน) และบอกความดันที่ต้องใช้ · ไม่ใส่ = แสดงเป็นข้อมูล ไม่ตัดสิน · <b>นำเข้าแบบดั้มพ์:</b> ถ้าแบบมีแขนชุดยกและกระบอก โปรแกรมอ่านตำแหน่งสลักทั้ง 5 จุดจากรูสลักในแบบให้ (พื้นเหลือง ต้องตรวจกับของจริง) และตั้งพิกัดยกของชุดยกเริ่มต้น 3,000 กก. (แก้ได้) · การวัดแรงดันกระบอกตอนทดสอบยกใช้แรงกระบอกจากกลไกนี้เมื่อกรอกแล้ว · <b>ข้อจำกัด:</b> คิดเฉพาะตอนเริ่มยก (กระบะวางราบ ซึ่งปกติเป็นจังหวะที่กระบอกออกแรงมากที่สุด) ไม่คิดแรงเสียดทานที่สลัก · โมเดลกระบะรับเฉพาะแรงยกแนวดิ่งที่หูยก (แรงแนวนอนที่หูยกแสดงเป็นข้อมูล ไม่ได้ใส่ในโมเดล) · <b>ยังไม่ได้ตรวจกำลัง</b>ของแขน สลัก หูยกและรอยเชื่อม เฟรมล่าง และสลักบานพับ</li>
      <li><b>รุ่น 2.37:</b> <b>กระบะดั้มพ์: ของหนักกดเป็นจุดตามตำแหน่งที่กำหนด</b> — ในฟอร์มกระบะดั้มพ์ หมวด "ของหนักกดเป็นจุด และวัสดุเต็มขอบ" มีช่องรายการใหม่ กรอกเหมือนรายการพาเลท: บรรทัดละชิ้น <b>กก. · ศูนย์ห่างจากขอบหน้าพื้น · ยาวตามรถ · กว้างตามขวาง</b> และค่าที่ 5 (ไม่บังคับ) = เยื้องจากกึ่งกลางความกว้าง · มีรายการแล้วโปรแกรมเพิ่มกรณีตัดสิน 2 กรณี คือ <b>วิ่งบนถนน</b> และ <b>เริ่มยก</b> ที่ของหนักกดตามตำแหน่งนั้น (ไม่รวมวัสดุแผ่เต็มพื้น) พร้อมแถวแรงที่จุดยกของกรณีนี้ · ภาพ 3 มิติแสดงกรอบรอยกดของแต่ละชิ้น · ช่อง "น้ำหนักของชิ้นเดียว" เดิมยังอยู่ ใช้บอกว่าพื้นรับของชิ้นเดียวได้กี่กิโลที่จุดอ่อนสุด (ไม่ใช้ตัดสินแบบ) · รายการพาเลทของกระบะพื้นเรียบและหางลากใส่ค่าที่ 5 (เยื้องตามขวาง) ได้เช่นกัน · <b>นำเข้าแบบดั้มพ์:</b> โปรแกรมอ่าน <b>รูหูยกใต้พื้น</b> (หูที่เชื่อมกับกระดูกพื้น/คานของกระบะ) — ใช้ยืนยันว่าเพลาจุดยกร้อยผ่านหูของกระบะ และใช้เป็นจุดยกเมื่อแบบที่ส่งมาไม่มีชุดยก · ยังไม่ได้คิด: แรงจากของเลื่อนหรือกลิ้งตอนยก จุดผูกรัดของ กำลังของหูยกและรอยเชื่อม แรงในกระบอกและแขนชุดยก</li>
      <li><b>รุ่น 2.36:</b> <b>นำเข้าแบบกระบะดั้มพ์จริงจาก ZW3D</b> (ขั้นแรก) — โปรแกรมอ่านโครงของกระบะดั้มพ์ตามที่วาด: แผ่นพื้นพับขอบ (ขอบที่พับลงเป็นคานขอบข้างในตัว) · คานขวางที่อยู่ระหว่างคานยาว · <b>คานยื่นรับขอบพื้น</b> · <b>กระดูกพื้นตามยาว</b> (เช่น คานรับชุดยก) · <b>เฟรมล่าง</b> (ช่วงที่กระบะนั่ง — น้ำหนักเฟรมล่างและชุดยกไม่นับเป็นน้ำหนักกระบะ) · แนวบานพับท้ายจากรูสลักในหูบานพับ · จุดยกของ<b>ชุดยกแบบกรรไกร/คานงัดใต้พื้น</b> · ฝาข้างเปิดได้และฝาท้ายคิดเป็นน้ำหนักจากแบบ · แก้ค่าเหล่านี้ได้ในฟอร์มหัวข้อ "โครงใต้พื้นของกระบะดั้มพ์" · <u>รุ่นนี้ยังไม่ตรวจ</u>กำลังของเฟรมล่าง กลไกชุดยก กระบอก และสลัก/หูบานพับ (ตรวจแต่โครงกระบะตอนวิ่งและตอนเริ่มยก และเทียบแรงยกที่จุดยกกับพิกัดชุดยกที่กรอก) · แก้ด้วย: ส่วนที่ตัดออกจากแบบ (เช่น ไม่มีหน้าโปร) ไม่กลับมาเป็นค่าตั้งต้นเองเมื่อคำนวณรอบถัดไป</li>
      <li><b>รุ่น 2.35:</b> การจัดหน้าผลแบบสองคอลัมน์ตั้งแต่ขอบบน (รุ่น 2.34) ใช้กับ<b>จอใหญ่</b>ด้วย — ภาพ 3 มิติสูงเต็มหน้า บนจอ 1920 × 1080 ภาพสูงขึ้นจากราว 430 เป็น 600 px โมเดลจึงใหญ่ขึ้นราว 40 % · หัวเรื่อง การ์ดสถานะ และคำตอบอยู่คอลัมน์ซ้าย · จอสูงยังแสดงรายการ "แสดงชิ้นส่วน" ไว้ตามเดิม (พับเฉพาะจอเตี้ย) · ภาพปรับความสูงตามเมื่อกาง/ย่อช่องข้อความด้านล่าง</li>
      <li><b>รุ่น 2.34:</b> <b>จอเตี้ย (โน้ตบุ๊ก 1366 × 768 · 1600 × 900)</b> เห็นภาพ 3 มิติทั้งภาพโดยไม่ต้องเลื่อน — หน้าผลจัดเป็นสองคอลัมน์ตั้งแต่ขอบบน: ซ้ายเป็นหัวเรื่อง การ์ดสถานะ และคำตอบ ขวาเป็นภาพ 3 มิติสูงเต็มหน้าและค้างอยู่ขณะเลื่อนอ่าน · รายการ "แสดงชิ้นส่วน" พับไว้ กดปุ่ม <b>"เลือกชิ้นส่วนที่แสดง ▸"</b> เพื่อกาง </li>
      <li><b>รุ่น 2.33:</b> ภาพ 3 มิติในหน้าผล<b>ใหญ่ขึ้น</b> — กว้างขึ้นราว 13 % และสูงได้เต็มจอสูง · ปุ่มใหม่ <b>"ขยายเต็มจอ"</b> มุมขวาของแถบเครื่องมือเหนือภาพ ขยายภาพให้เต็มจอโดยซ่อนส่วนอื่นไว้ชั่วคราว (กด "ย่อกลับ" หรือ Esc เพื่อกลับ) · <b>แถบสี</b>มุมล่างซ้ายแคบลง ไม่บังโมเดล หมายเหตุยาว (ชื่อไฟล์ ชิ้นสีเทา ภาพประกอบ) ย้ายไปบรรทัดล่างสุดของภาพ</li>
      <li><b>รุ่น 2.32:</b> รอยต่อคันลากแบบแผ่นประกบคิด<b>ผิวสัมผัสที่แยกออกได้</b> — ผิวที่คันลากแนบใต้คานยาวรับแรงกดอย่างเดียวตลอดช่วงที่แนบ ถูกดึงแล้วแยกออกไม่ส่งแรง (ไม่คิดแรงเสียดทาน) แรงดึงจึงไปลงที่แผ่นประกบตามจริง ตัวเลขแรงที่จุดยึดจึงตรงขึ้น (โปรแกรมคำนวณวนซ้ำหาว่าผิวจุดใดแนบ จุดใดแยก ในแต่ละกรณีโหลด) · ผู้ช่วยแก้แบบมีทางแก้ใหม่ <b>ยืดช่วงยึดคันลาก / เพิ่มแถวแผ่นประกบ</b> เมื่อจุดวิกฤตอยู่ที่รอยต่อคันลากกับโครงบน โดยใช้แผ่นประกบที่อ่านเจอในแบบแต่ยังไม่นับเป็นจุดยึดก่อน — ผลของหางลากที่กรอกตำแหน่งแผ่นประกบจะเปลี่ยนจากรุ่นก่อน (โปรแกรมยังไม่ตรวจสลัก แผ่นประกบ และรอยเชื่อม)</li>
      <li><b>รุ่น 2.31:</b> โครงคันลากของหางลากครบชิ้นขึ้น — เพิ่ม<b>คานขวางหน้าของโครงคันลาก</b> · <b>ค้ำระหว่างแขน</b> · <b>คานกลางโครงบน</b>ที่วางทับคานกลางคันลาก เข้าโมเดลคำนวณ (เดิมนับเฉพาะน้ำหนัก) และเลือกได้ว่าคันลากยึดกับโครงบนแบบ<b>เชื่อมตลอดแนวที่แนบ</b> หรือ<b>แผ่นประกบเป็นจุด ๆ</b> (ช่อง "ตำแหน่งแผ่นประกบ") — แบบแผ่นประกบจะรายงาน<b>แรงที่แต่ละจุดยึดต้องรับ</b>ให้ผู้ออกแบบใช้ตรวจสลักและแผ่นประกบเอง (โปรแกรมไม่ตรวจสลัก แผ่นประกบ หรือรอยเชื่อม) · อ่านชิ้นเหล่านี้จากไฟล์ STEP ให้เอง และเตือนเมื่อแผ่นประกบชุดใดไม่ติดกับชิ้นของโครงคันลากในแบบ — ผลของหางลากที่มีชิ้นเหล่านี้จะเปลี่ยนจากรุ่นก่อน</li>
      <li><b>รุ่น 2.30:</b> โมเดลจุดต่อคันลากของหางลากตรงแบบจริงขึ้น — แขนคันลากที่<b>หักมุมแล้วแนบใต้คานยาว</b> (ช่องใหม่ "แขนคันลากเริ่มแนบใต้คานยาวที่" · อ่านจากไฟล์ STEP ให้เอง) ยึดกับคานยาวตลอดช่วงที่แนบ แทนการยึดสองจุด · คานยาวที่ห่างขอบพื้นไม่ถึง 25 มม. คิดว่าอยู่ใต้ขอบพื้น (เดิมเกิดแถบแผ่นพื้นแคบในตาราง ทำให้ความเค้นแผ่นพื้นและคานขวางสูงเกินจริง) — ผลของแบบที่มีลักษณะนี้จะเปลี่ยนจากรุ่นก่อน</li>
      <li><b>รุ่น 2.29:</b> ผู้ช่วยที่ย้ายชุดเพลาได้ ไม่ปัดการย้ายชุดเพลาทิ้งเพียงเพราะคันลากและโครงด้านหน้ารับแรงมากขึ้นหลังแรงกดลูกบอลถูกต้อง (เดิม: หางลากที่หัวลากแทบไม่กดลูกบอลและคานขวางบาง ผู้ช่วยไม่ย้ายชุดเพลาเลย) — ย้ายก่อนแล้วเสริมเหล็กตาม และบอกเหตุในบันทึก · ขั้น build ทดสอบหน้าจอจริงบน Windows ด้วย Microsoft Edge กับโปรแกรมที่ติดตั้งแล้ว</li>
      <li><b>รุ่น 2.28:</b> ผู้ช่วยความแข็งแรงของหางลากมี <b>สองแบบ</b> — <b>ย้ายชุดเพลาได้</b> (แบบเดิม: ย้ายชุดเพลาให้แรงกดลูกบอลอยู่ในช่วง แล้วเสริมเหล็ก) และ <b>คงชุดเพลา</b> (ไม่ย้ายชุดเพลา เสริมเฉพาะเหล็ก แรงกดลูกบอลไม่ใช่เกณฑ์ตัดสิน แสดงเป็นข้อมูลคู่กับน้ำหนัก และเตือนเมื่อแรงกดติดลบ) · แถวแรงกดลูกบอลเปลี่ยนป้ายจาก "ข้อกำหนดน้ำหนัก" เป็น "ข้อกำหนดการลาก"</li>
      <li><b>รุ่น 2.27:</b> ปุ่มใหม่ <b>ผู้ช่วยความแข็งแรง</b> — ระบบแยกจาก "แก้แบบให้ผ่าน": แก้ให้ความแข็งแรงผ่านอย่างเดียว <b>น้ำหนักโครงและน้ำหนักบรรทุกไม่มีเกณฑ์ตัดสิน</b> (ไม่ตรวจน้ำหนักหางเปล่า น้ำหนักรวม น้ำหนักรวมรถ พิกัดเพลา) น้ำหนักก่อน → หลังแก้แสดงเป็นตารางข้อมูลต่างหาก · ใช้แบบแล้วโปรแกรมวิเคราะห์ใหม่ตามปกติและแสดงข้อกำหนดน้ำหนักในหน้าผล</li>
      <li><b>รุ่น 2.26:</b> ผู้ช่วยแก้แบบ<b>แก้ความแข็งแรงก่อน โดยไม่นำข้อกำหนดน้ำหนัก (กก.) มาจำกัด</b> — เสริมจนผ่านหรือใกล้เกณฑ์ที่สุด · เรื่องน้ำหนักแยกเป็นหัวข้อ <b>ข้อเสนอแนะเรื่องน้ำหนัก</b>: ตารางข้อกำหนดก่อน → หลังแก้ และ (ถ้ามี) แบบที่ลดขนาดชิ้นที่เหลือกำลังให้น้ำหนักผ่านด้วย เลือกใช้หรือไม่ก็ได้ · ตำแหน่งชุดเพลาของหางลากยังแก้ในขั้นความแข็งแรง เพราะกำหนดแรงในโครงทั้งคัน</li>
      <li><b>รุ่น 2.25:</b> <b>คัดลอกส่งผู้เขียนแบบ</b>มีภาพตำแหน่งด้วย — วางในอีเมลหรือ Word ได้ข้อความพร้อมภาพใต้แต่ละข้อ · ไลน์วางได้เฉพาะข้อความ ให้กด <b>คัดลอกภาพตำแหน่ง</b> (รูปแผ่นเดียวรวมทุกข้อ) แล้ววางต่อ</li>
      <li><b>รุ่น 2.24:</b> การ์ดสถานะงานย่อเหลือหัวข้อ ปุ่มไปต่อ และสรุปบรรทัดเดียว เพื่อให้เห็นภาพโมเดลทันที — กด <b>ดูทั้งหมด</b> เพื่อเปิดรายการเต็ม เกณฑ์ และที่มา</li>
      <li><b>รุ่น 2.23:</b> ใบสั่งงานช่างที่พิมพ์มี<b>ภาพตำแหน่งบนโมเดล</b>ของทางแก้แต่ละข้อ (ชิ้นที่ต้องแก้สีน้ำเงิน ตำแหน่งใหม่เส้นแดงพร้อมระยะ)</li>
      <li><b>รุ่น 2.22:</b> หน้าต่างผู้ช่วยแก้แบบ: ทางแก้แต่ละข้อมีปุ่ม <b>แสดงตำแหน่งบนโมเดล</b> — เห็นภาพว่าต้องแก้ชิ้นไหน ตรงไหนของคัน (ชิ้นที่ต้องแก้สีน้ำเงิน ตำแหน่งใหม่เส้นแดงพร้อมระยะ) และกด <b>หมุนดูในภาพ 3 มิติ</b> ไปดูบนภาพหลักได้ — สำหรับส่งผู้เขียนแบบแก้แบบให้ถูกชิ้น</li>
      <li><b>รุ่น 2.21:</b> ภาพโมเดล 3 มิติในหน้าผลสูงเต็มพื้นที่หน้าต่างอีกครั้ง (รุ่น 2.20 การ์ดสถานะงานดันให้ภาพเตี้ยลงมาก)</li>
      <li><b>รุ่น 2.20:</b> ผู้ช่วยแก้แบบ<b>ถอดเหล็กที่ใส่เกินออก</b>หลังแก้ผ่านแล้ว (บอกว่าถอดได้กี่รายการ กี่กิโลกรัม) ลองทางแก้มากขึ้นก่อนยอมลดน้ำหนักบรรทุก
        และถ้าทำไม่ได้จะ<b>บอกเหตุที่ติด</b> · ใบสั่งงานบอกจำนวนชิ้นเหล็กและความยาวแนวเชื่อมรวม
        · ข้อเสนอทางเลือกเลือกทางที่<b>ปรับรวมน้อยที่สุด</b> (ลดน้ำหนักบรรทุก % + ขอปรับเกณฑ์ %) ละเอียด 10 กก. / 0.1 % แรงกดลูกบอลนับเป็นเกณฑ์เดียว และบอกตำแหน่งชุดเพลาที่ไม่ต้องขอปรับ</li>
      <li><b>ข้อเสนอทางเลือก</b> (รุ่น 2.17–2.18) — กดปุ่ม <b>ข้อเสนอทางเลือก</b> (แถบเครื่องมือกลุ่มผู้ช่วย หรือแผงผู้ช่วย) หรือ <b>เปิดข้อเสนอทางเลือก</b> ในหน้าต่างผู้ช่วย เมื่อแบบ<u>ยังผ่านไม่ครบ</u> จะได้หน้าต่างทางเลือก <b>ก ข …</b> สำหรับเสนอผู้บริหารและปรึกษาลูกค้า
        (เพิ่งให้ผู้ช่วยแก้แบบ = ใช้แบบที่แก้แล้ว · ไม่อย่างนั้นคิดจากแบบบนจอ — ถ้าความแข็งแรงยังไม่ผ่าน ควรกด "แก้แบบให้ผ่าน" ก่อน · แรงกดลูกบอลติดลบไม่เสนอให้ขอปรับ ต้องแก้ที่แบบ):
        น้ำหนักบรรทุกพิกัดที่แนะนำ (ลดจากเดิมกี่ กก. กี่ %) และ<b>เกณฑ์ที่ต้องขอปรับ</b> (ค่าต่ำสุดที่ต้องได้ และค่าที่เสนอ) · เกณฑ์ความแข็งแรงไม่เสนอให้ผ่อน ทุกทางเลือกคำนวณยืนยันแล้ว
        · กด <b>พิมพ์ใบเสนอทางเลือก</b> (มีช่องผลการพิจารณาและช่องลงชื่อ) · <b>คัดลอกข้อความ</b> · หรือ <b>ใช้น้ำหนักบรรทุกนี้และวิเคราะห์ใหม่</b> (ไม่แก้เกณฑ์ให้เอง — แก้เมื่อตกลงกับลูกค้าแล้ว)</li>
      <li><b>หน้าต่างสถานะการคำนวณ</b> (รุ่น 2.16) — กดปุ่มที่ต้องคำนวณ (<b>วิเคราะห์ · บันทึกผล · บรรทุกได้สูงสุด · ตรวจซ้ำ CalculiX · เทียบผลวัด · ปรับเทียบ · นำเข้าจาก ZW3D</b>)
        จะมีหน้าต่างขึ้นทันที บอก <b>ร้อยละที่ทำไปแล้ว</b> ขั้นตอนที่กำลังทำ (สร้าง Mesh → แก้สมการ → ตรวจเกณฑ์ → สรุปผล) และเวลาที่ใช้ · เสร็จแล้วขึ้น 100 % พร้อมผลสั้น ๆ แล้วปิดเอง
        · ถ้าค่าผิด หน้าต่างค้างไว้บอกเหตุผลจนกดปิด · กด <b>ซ่อนหน้าต่าง</b> หรือ Esc ได้ โปรแกรมยังคำนวณต่อ · กด <b>ยกเลิกงานนี้</b> เพื่อหยุดงาน (รุ่น 2.73 — หยุดที่จุดพักถัดไป ไม่มีอะไรถูกบันทึก ผลเดิมอยู่ครบ · การนำเข้าจาก ZW3D ยกเลิกไม่ได้) · ร้อยละระหว่างขั้นที่ใช้เวลานาน (แก้สมการ) เป็นค่าประมาณ จะไม่ถึงขั้นถัดไปจนกว่าตัวคำนวณทำเสร็จจริง</li>
      <li><b>คำแนะนำละเอียด</b> (รุ่น 2.15) — ทุกข้อใน "สิ่งที่ต้องแก้" บอก <b>ตำแหน่งที่วัดได้จริง</b>: ระยะตามยาววัดจาก<u>ขอบหน้าของพื้น</u> (ด้านหัวลาก/หัวรถ) ไปทางท้าย
        และเทียบกึ่งกลางความยาวพื้น เช่น "ย้ายชุดเพลาไปทางท้าย 840 มม. · ศูนย์ชุดเพลาใหม่ห่างขอบหน้าพื้น 3,380 มม. = หลังกึ่งกลางพื้น 530 มม." พร้อมตำแหน่งหูแหนบ
        และ <b>ช่วงตำแหน่งที่แรงกดลูกบอลยังผ่าน</b> (ใช้เมื่อต้องขยับหลบโครงหรือล้อ) · คาน: กี่ท่อน อยู่ตรงไหน ชิ้นไหนคงเดิม/เพิ่ม เชื่อมใต้ท้องหรือประกบข้าง · คานขวาง: ตำแหน่งทุกเส้น
        · แต่ละข้อมีรูปประกอบ <b>ทำไมต้องแก้</b> <b>ผลที่ได้</b> <b>วิธีตรวจหลังทำ</b> และ <b>เหล็กที่ใช้</b> · ปุ่ม <b>คัดลอกส่งผู้เขียนแบบ</b> คัดลอกสรุปทั้งหมดไปวางในไลน์หรืออีเมล
        · ผู้ช่วยย้ายชุดเพลาก่อน แล้วจึงคิดเหล็กเสริมจากตำแหน่งเพลาใหม่ (ทั้งแบบที่ยังไม่ผลิตและงานที่ผลิตแล้ว)</li>
      <li><b>น้ำหนักและแรงกดลูกบอล (หางลาก)</b> (รุ่น 2.15) — บนภาพโมเดลมีลูกศรและป้ายบอก <b>น้ำหนักบนโครง</b> ที่จุดศูนย์ถ่วง <b>แรงกดลูกบอล</b> (เขียว ✓ = อยู่ในเกณฑ์ · แดง ✕ = ไม่ผ่าน ลูกศรชี้ขึ้น = หัวลากถูกยก)
        <b>น้ำหนักลงชุดเพลา</b> และ <b>ตำแหน่งเพลาที่แนะนำ</b> (เส้นประเขียว) · ปิด/เปิดด้วยชิป "น้ำหนัก / แรงกดลูกบอล"
        · ใต้ภาพมีแผง <b>น้ำหนักและแรงกดลูกบอล</b>: รูปมองจากด้านข้าง ตาราง 3 กรณี (หางเปล่า บรรทุกเต็ม พาเลท) พร้อมแถบเทียบเกณฑ์ และ <b>วิธีแก้เป็นข้อ ๆ</b>
        — ข้อ 1 ย้ายชุดเพลา (บอกว่าไปทางไหน กี่ มม. อยู่ที่กี่ มม. จากขอบหน้าพื้น จะได้แรงกดเท่าไร) กดปุ่ม <b>"ย้ายเพลาในแบบ … แล้ววิเคราะห์ใหม่"</b> ได้เลย · ข้อ 2 เลื่อนตำแหน่งวางของ (บอกระยะ และบอกเมื่ออย่างเดียวไม่พอ)
        · วิธีคิดแบบง่าย: หางลากเหมือนกระดานหก ชุดเพลาเป็นจุดหมุน น้ำหนักหน้าเพลากดลูกบอลลง น้ำหนักหลังเพลายกลูกบอลขึ้น</li>
      <li><b>หน้าต่างผู้ช่วย</b> (รุ่น 2.14) — กด "แก้แบบให้ผ่าน" หรือ "เสริมของที่ผลิตแล้ว" แล้วหน้าต่างเปิดขึ้นทันที บอกทีละขั้น:
        ① ตรวจแบบปัจจุบัน (รายการที่ไม่ผ่านพร้อมค่าเทียบเกณฑ์) ② หาทางแก้ (ทางที่กำลังลอง จำนวนรอบ เวลา รายการที่ยังไม่ผ่าน) ③ ยืนยันผล ④ สรุป
        · ผลสรุปบอก <b>ก่อน → หลังแก้</b> ของผลรวม จำนวนรายการไม่ผ่าน น้ำหนักโครง และค่าความปลอดภัย
        · <b>สิ่งที่ต้องแก้</b> เป็นข้อ ๆ: ชิ้นไหน จากอะไรเป็นอะไร ทำอย่างไร และช่วยรายการตรวจไหนลดจากกี่ % เหลือกี่ %
        · ตาราง <b>รายการตรวจ ก่อน → หลังแก้</b> พร้อมแถบเทียบเกณฑ์ (เส้นขีด = 100 %) และปุ่ม <b>ดูบนภาพ</b>
        · ถ้าแก้ให้ผ่านครบไม่ได้ บอกว่า "แบบที่ใกล้เคียงที่สุด" เหลืออะไร เพราะอะไร และทางเลือก (ลดน้ำหนักบรรทุกพิกัดที่คำนวณยืนยันแล้ว เพิ่มเหล็กในสต็อก ทบทวนเกณฑ์)
        · ปิดหน้าต่างระหว่างคำนวณได้ เปิดกลับจากปุ่ม "หน้าต่างผู้ช่วย"</li>
      <li><b>สต็อกเหล็ก</b> — รายการความหนาแผ่น ขนาดเหล็กกล่อง เกรดเหล็ก ความยาวเครื่องพับ และความหนาที่เครื่องพับพับได้ ที่โรงงานมีจริง ผู้ช่วยและรายการเลือกหน้าตัดใช้รายการนี้</li>
      <li><b>ผลวัดจริง</b> — บันทึกผลชั่งน้ำหนัก ไดอัลเกจ หรือ Strain gauge ของคันที่ผลิตจริง โปรแกรมคำนวณค่าที่จุดเดียวกันมาเทียบ (ผ่าน/ไม่ผ่านเกณฑ์ ±15 %) แล้วปรับเทียบทีละเรื่องได้ เช่น น้ำหนักจากใบชั่ง ความแข็งจุดยึด การเชื่อมแผ่นพื้น · ช่อง "คลาด" คิดจากช่วงที่คาด (อยู่ในช่วง = 0) · Strain gauge บนแผ่นพื้นให้ติดกลางช่องระหว่างคาน · ค่าที่ปรับแล้วขึ้นว่า "ปรับเทียบแล้ว" ในผลและรายงาน · ใส่ความหนาเหล็กที่วัดได้ใน "ของที่ผลิตจริง"
        · หางลากตู้ทึบ: ปรับเทียบ <b>ผนังตู้</b> จากท้ายตกที่วัด · ปุ่ม <b>รูป (n)</b> แนบรูปถ่ายประกอบผลวัด</li>
      <li><b>ตรวจซ้ำ CalculiX</b> — ให้ตัวแก้อีกตัวหนึ่ง (ตัวเดียวกับ PrePoMax) คำนวณโมเดลเดียวกันเพื่อเทียบ ต้องมี PrePoMax ในเครื่อง</li>
      <li><b>รายการตัดเหล็กสำหรับส่งช่าง</b> — ใต้คำแนะนำของผู้ช่วยมีตารางบอกเหล็กที่ใช้ จำนวนท่อน ความยาว น้ำหนัก และตำแหน่งวัดจากหน้ากระบะ
        กด <b>พิมพ์ใบสั่งงานช่าง</b> ได้ใบพร้อมผังตำแหน่งคานขวาง · ความยาวเป็นความยาวในโมเดล ช่างต้องวัดจากงานจริงก่อนตัด</li>
    </ul>

    ${h("ai", "ผู้ช่วย AI")}
    <p><b>แท็บ “ผู้ช่วย AI”</b> (รุ่น 2.76) — ถามเป็นภาษาคนเรื่องแบบที่เปิดอยู่หรือวิธีใช้โปรแกรม ผู้ช่วยเป็นโมเดลภาษา Claude ของ Anthropic ทำงานผ่านอินเทอร์เน็ต
      ต่างจากปุ่ม <b>ผู้ช่วยแก้แบบ</b> ในแท็บโครงสร้าง FEA ซึ่งเป็นกฎของโปรแกรมเองและคำนวณในเครื่องทั้งหมด</p>
    <ul>
      <li><b>ทำอะไรได้</b> — อ่านค่าของแบบและผลวิเคราะห์จากโปรแกรม อธิบายว่าไม่ผ่านเพราะอะไร · ลองเปลี่ยนขนาดเหล็ก ความหนา หรือระยะบนสำเนา
        แล้วให้โปรแกรมคำนวณจริงก่อนแนะนำ · ดูเหล็กในสต็อก · ค้นคู่มือให้ · เสนอการแก้แบบเป็น<b>การ์ด</b> มีตารางค่าเดิม–ค่าที่เสนอและผลลองคำนวณ</li>
      <li><b>ทำอะไรไม่ได้</b> — เปลี่ยนแบบ บันทึก พิมพ์รายงาน หรือรับรองแทนไม่ได้ · การ์ดข้อเสนอต้อง<b>กดปุ่มและยืนยันเอง</b>
        แล้วโปรแกรมจึงใส่ค่าและวิเคราะห์ใหม่ด้วยตัวคำนวณปกติ (ยังไม่บันทึกลงทะเบียน) · ผู้ช่วยเปลี่ยนเกณฑ์ ตัวคูณแรงกระแทก และค่า Mesh ไม่ได้
        · ไม่เห็นไฟล์ CAD ภาพ 3 มิติ ใบเซอร์ หรือรูปถ่าย</li>
      <li><b>คำตอบเป็นคำแนะนำ ไม่ใช่ผลตัดสิน</b> — โมเดล AI ตอบผิดได้ ตัวเลขที่ใช้ได้คือตัวเลขที่โปรแกรมคำนวณ (ผู้ช่วยถูกสั่งให้อ่านจากโปรแกรมทุกครั้ง
        แต่ให้ตรวจกับหน้าผลเสมอ) · ผลตัดสินมาจากรายการตรวจของโปรแกรมเท่านั้น และยังต้องให้วิศวกรตรวจและรับรองก่อนสั่งผลิต
        · สิ่งที่โปรแกรมไม่ได้ตรวจ (รอยเชื่อม สลัก น็อต ความล้า การโก่งเดาะ แชสซีรถ ข้อกำหนดตามกฎหมาย) ผู้ช่วยก็ไม่ได้ตรวจ</li>
      <li><b>ข้อมูลที่ออกจากเครื่อง</b> — เมื่อกดส่งเท่านั้น: คำถาม และสิ่งที่ผู้ช่วยอ่าน (ชื่อและตัวเลขของแบบ ผลวิเคราะห์ที่ย่อแล้ว ข้อความคู่มือ รายการสต็อก
        รายชื่อแบบในทะเบียน) ถูกส่งไปยังบริการ Claude ของ Anthropic · <b>ไม่ส่ง</b>ไฟล์ CAD ใบเซอร์ รูปถ่าย ช่องชื่อลูกค้า เลขที่ใบสั่งขาย ชื่อผู้ออกแบบและผู้รับรอง
        (ถ้าพิมพ์ชื่อลูกค้าไว้ในชื่อแบบ ชื่อแบบจะถูกส่งไปด้วย) · ยังไม่ตั้งค่า = ไม่มีอะไรออกจากเครื่อง ส่วนอื่นของโปรแกรมไม่ต้องใช้อินเทอร์เน็ตเหมือนเดิม</li>
      <li><b>เริ่มใช้</b> — ต้องมีบัญชี Claude Console ของโรงงาน (ค่าใช้จ่ายคิดตามปริมาณที่ใช้ เรียกเก็บโดย Anthropic) · กด <b>ตั้งค่า</b> วางกุญแจ API
        แล้วกด <b>ทดสอบการเชื่อมต่อ</b> · กุญแจเก็บในโฟลเดอร์ข้อมูลของเครื่องนี้ (บน Windows เข้ารหัสด้วยบัญชีผู้ใช้ของเครื่อง) ไม่อยู่ในฐานข้อมูล
        ไม่อยู่ในไฟล์สำรอง ย้ายเครื่องต้องวางใหม่ · หรือถ้าเครื่องลงชื่อเข้าใช้ด้วยคำสั่ง <code>ant auth login</code> ไว้แล้ว โปรแกรมใช้ให้เอง</li>
      <li><b>รุ่นโมเดลและค่าใช้จ่าย</b> — ตั้งต้นใช้ Claude Fable 5.2 (ฉลาดที่สุด ราคาสูงสุด) เปลี่ยนเป็นรุ่นที่ถูกกว่าได้ในตั้งค่า
        · ใต้คำตอบบอกค่าใช้จ่ายโดยประมาณของคำถามนั้น (คิดจากราคาต่อโทเคนที่โปรแกรมจำไว้ ยอดจริงดูที่บัญชี Claude Console)
        · ถ้ารุ่นที่เลือกไม่ตอบคำขอ บริการจะสลับไปรุ่นสำรองให้เอง และโปรแกรมแจ้งไว้ใต้คำตอบ
        · รุ่น Fable 5.2 และ Opus 5.6 ใช้ไม่ได้กับบัญชีที่ตั้งไม่เก็บข้อมูลเลย (zero data retention)</li>
      <li><b>บทสนทนา</b> — เก็บในหน่วยความจำของโปรแกรมเท่านั้น ปิดโปรแกรมแล้วหาย ไม่บันทึกลงดิสก์
        · คำถามที่กดหยุดหรือผิดพลาดกลางทาง ผู้ช่วยจะไม่เห็นในคำถามถัดไป · เปลี่ยนกุญแจหรือรุ่นโมเดล = เริ่มบทสนทนาใหม่
        · ตอบได้ทีละคำถาม และงานคำนวณของผู้ช่วยเข้าคิวเดียวกับงานคำนวณของหน้าวิเคราะห์</li>
    </ul>

    ${h("measure", "วัดของจริงเทียบกับโปรแกรม")}
    <p>ตัวเลขทุกตัวของโปรแกรม<b>เทียบกับสูตรตำราและโปรแกรม CalculiX แล้ว แต่ยังไม่เคยเทียบกับของที่ผลิตจริง</b>
      ทำตามขั้นนี้กับของจริงคันแรกของแต่ละแบบ แล้วกรอกที่ปุ่ม <b>ผลวัดจริง</b> · <a href="/help/measure" target="_blank" rel="noopener"><b>เปิดขั้นตอนเต็ม เครื่องมือ และแบบฟอร์มจดผล (พิมพ์ได้)</b></a></p>
    <ol>
      <li><b>กรอกแบบให้ตรงคันที่จะวัด แล้วกดบันทึกผล</b> — ผลวัดผูกกับแบบและฉบับในทะเบียน</li>
      <li><b>สำรวจของจริงก่อน</b> — หน้าตัดและทิศวางทุกชิ้น ตำแหน่งหูแหนบ/จุดยึด แผ่นพื้นเชื่อมกับคานแบบไหน
        ความหนาเหล็กจริง (เกจอัลตราโซนิก 5 จุดต่อชนิด) → กรอกใน <b>ผลวัดจริง › ของที่ผลิตจริง</b></li>
      <li><b>ชั่งน้ำหนักตอนเปล่า</b> (หางลาก: น้ำหนักรวม + แรงกดลูกบอลใต้หัวลาก) → ปรับเทียบ "น้ำหนักจากใบชั่ง"</li>
      <li><b>ทดสอบวางของเป็นขั้น</b> 25 / 50 / 75 / 100 % แล้วเอาออก อ่านค่าทุกขั้น · <b>ตั้งศูนย์เกจตอนตัวรถเปล่าก่อนวางของ</b>
        (เกจอ่านเฉพาะส่วนที่ของทำให้ยุบเพิ่ม — ในผลกรณีโหลด ดูแถว "ไดอัลเกจที่จุดนี้ควรอ่านได้" ไม่ใช่ระยะยุบสูงสุดที่รวมน้ำหนักตัวรถเอง) ·
        ทำเครื่องหมายจุดวัดด้วยสี จด <b>x</b> จากขอบหน้าพื้น และ <b>y</b> จากกึ่งกลางรถ (ซ้ายติดลบ)</li>
      <li><b>เลือก "เทียบกับ" ให้ตรงวิธีวัด</b> — พื้นยุบ: ไม้บรรทัดพาดคานขวางสองตัว วัดกลางช่องแผ่น · คานแอ่น: ไดอัลเกจบนขาที่ยึดกับพื้นโรงงาน (ห้ามยึดกับตัวรถ)
        · ท้ายหางลาก: กล้องระดับ เทียบเส้นหัวลาก–เพลา · จุดยึดพื้นเรียบ: ไดอัลเกจคร่อมคานยาวกับแชสซี
        · Strain gauge แผ่นพื้นติดกลางช่องแผ่น (ไม่เกิน 15 % ของด้านจากกลาง) ห่างรอยเชื่อมเกิน 100 มม. · เกจบนคานติด<b>ตามแนวคาน</b> (โปรแกรมเทียบความเครียดตามแนวคาน) ·
        ตำแหน่งเกจบนความกว้างผิวคาน: คานยาวกรอก <b>y</b> · คานขวางกรอก <b>x</b> ให้ตรงตำแหน่งจริง (ตารางเทียบบอกว่าโปรแกรมคิดที่ไหน)</li>
      <li><b>เทียบกับโมเดล</b> — แถวเขียว = ตรง แถวแดง = ไม่ตรง · เกณฑ์: ระยะยุบ ±15 % · ความเครียด ±15 % (แผ่นพื้น ±20 %) · น้ำหนัก ±2 % · แรงกดลูกบอล ±10 กก.
        · รายงานของฉบับนั้นประทับ "ตรวจเทียบกับการวัดจริง เลขที่ … วันที่ …"</li>
      <li><b>ปรับเทียบทีละเรื่อง</b> แล้วกด "ใช้ค่านี้กับแบบ" และบันทึก — โปรแกรมปรับเฉพาะในช่วงที่เป็นไปได้จริง</li>
      <li><b>หางลากตู้ทึบ — ปรับเทียบผนังตู้</b> (รุ่น 2.13): วางพาเลท อ่านกล้องระดับที่ <b>กลางท้ายพื้น · โครงที่หัวลาก · โครงเหนือศูนย์เพลาสองข้าง</b>
        (ที่โครง ไม่ใช่ดุมล้อ) ก่อนและหลังวางของ · ค่าที่กรอก = ท้ายตก − เส้นตรงหัวลาก–เพลาที่ท้าย (วิธีคิดและตัวอย่างในขั้นตอนเต็ม ข้อ 3ก)
        เทียบกับ = "ท้ายตกเทียบเส้นหัวลาก–เพลา" · ก่อนปรับเทียบตารางเทียบขึ้น <b>"อยู่ในขอบเขต"</b> (ข้อมูล ยังไม่ใช่ผ่าน) ·
        ในแถว "ปรับเทียบทีละเรื่อง" กดปุ่ม <b>ผนังตู้หางลาก (ความแข็งแผ่นผนัง จากท้ายตกที่วัด)</b> (คำนวณหลายรอบ แบบใหญ่ราว 1 นาที) → ใช้ค่านี้กับแบบ → วิเคราะห์และบันทึก ·
        ถ้าขึ้น "อาศัยแผ่นผนังช่วยรับ" ผลใช้ได้กับหางที่ยึดผนังแบบเดียวกับคันที่วัดเท่านั้น</li>
      <li><b>รูปถ่ายประกอบผลวัด</b> (รุ่น 2.13): บันทึกผลวัดแล้วแผงรูปเปิดให้เอง (ผลวัดเดิม: ปุ่ม <b>รูป (n)</b>) → <b>+ เพิ่มรูปจากเครื่อง</b>
        หรือ <b>ถ่ายรูปด้วยกล้อง</b> → พิมพ์คำอธิบายใต้รูป · ถ่ายจุดที่ทำเครื่องหมายพร้อมชื่อจุดและตลับเมตร · การติดตั้งเกจ/กล้องระดับ
        · หน้าปัดเกจที่อ่านได้ทุกขั้น · ใบชั่ง · ของที่วางทุกขั้น · การหนุนล้อและขาตั้ง · JPEG/PNG/WebP ไม่เกิน 15 MB
        (iPhone ตั้งกล้องเป็น "เข้ากันได้มากที่สุด") · รูปจากมือถือส่งเข้าเครื่องนี้ก่อน · รูปพิมพ์ในรายงานใต้ตารางผลวัด</li>
    </ol>
    <div class="warnbar"><b>ผลไม่ตรง:</b> ตรวจการกรอก (ตำแหน่ง หน่วย เครื่องหมาย "เทียบกับ") → ตรวจการวัด → ตรวจว่าของจริงตรงแบบ →
      ถ้าโปรแกรมขึ้น <b>"แบบกับของจริงไม่ตรงกัน ให้ตรวจ"</b> ให้หยุดและส่งวิศวกร <b>ห้ามแก้ตัวเลขในโปรแกรมให้ตรงเอง</b></div>

    ${h("save", "บันทึกและรายงาน")}
    <ul>
      <li><b>บันทึกผล</b> — เก็บแบบลงทะเบียนแบบและออกเลขรายงาน · ถ้ายังไม่กดบันทึก จะมีข้อความสีเหลือง "ยังไม่ได้บันทึก" ใต้ชื่อแบบ
        · บันทึกแบบเดิมซ้ำ = <b>ฉบับใหม่</b> (R2, R3 …) ฉบับเก่าไม่ถูกเขียนทับ</li>
      <li><b>บันทึกเป็นแบบใหม่</b> — เก็บค่าบนจอเป็นอีกแบบหนึ่งในทะเบียน (สำเนา) โดยไม่แตะแบบเดิม ใช้ทำรุ่นย่อยหรือลองแก้</li>
      <li><b>รายงานคำนวณ</b> — เปิดรายงานพิมพ์ได้ของผลที่อยู่บนจอ (โปรแกรมบันทึกให้ก่อนถ้ายังไม่ได้บันทึก) มีภาพโครงสร้าง 2 มุม
        ชื่อลูกค้า เลขที่งาน และผู้คำนวณ ซึ่งกรอกในฟอร์ม <b>ขนาดและโครง › ทั่วไป</b></li>
      <li><b>ทะเบียนแบบ</b> — แบบทั้งหมดที่บันทึกไว้ เปิดกลับมาดูหรือแก้ต่อได้ · ปุ่ม <b>ประวัติ</b> แสดงทุกฉบับของแบบนั้น
        เปิดฉบับเก่าหรือพิมพ์รายงานของฉบับเก่าได้ · ปุ่ม <b>ทำสำเนา</b> เปิดค่าของแบบนั้นเป็นแบบใหม่</li>
      <li><b>เทียบสองฉบับ</b> — ท้ายหน้าทะเบียนแบบ เลือกสองฉบับแล้วกด <b>เทียบ</b> โปรแกรมแสดงค่าที่ต่างกัน
        และผลที่เปลี่ยน (ค่าความปลอดภัย น้ำหนักโครง รายการที่ไม่ผ่าน)</li>
      <li>ถ้ามีค่าที่แก้ไว้แล้วกดเริ่มแบบใหม่ เปิดแบบอื่น หรือนำเข้าไฟล์ โปรแกรมจะถามก่อนว่าจะบันทึกหรือไม่</li>
      <li><b>ผลที่บันทึกด้วยรุ่นก่อน 2.12</b> — รายงานมีแถบ "ผลนี้คำนวณด้วยโปรแกรมรุ่นก่อน 2.12 — วิเคราะห์ใหม่ก่อนใช้อ้างอิง"
        ทะเบียนแบบ ประวัติ และการเทียบสองฉบับ มีป้าย "คำนวณด้วยรุ่นก่อน 2.12 — วิเคราะห์ใหม่"
        ให้เปิดแบบแล้วกดวิเคราะห์และบันทึกใหม่ · หางลากที่บันทึกก่อนรุ่น 2.7 เปิดแล้วคิดเป็น "ไม่มีโตงเตง" ตามตอนบันทึก และขึ้นในรายการ "ยังตรวจไม่ครบ"</li>
      <li><b>พื้นเรียบและหางลากที่บันทึกก่อน 2.12</b> — ขึ้นในรายการ "ยังตรวจไม่ครบ" ว่าน้ำหนักส่วนที่ไม่อยู่ในโมเดลแผ่ทั่วพื้น:
        โปรแกรมคง <b>วางน้ำหนักนี้ที่ = แผ่ทั่วพื้น</b> ไว้ให้ผลเท่ากับตอนบันทึก · ถ้าน้ำหนักนี้เป็นผนัง ตู้ ฝา หรือประตู
        กด <b>แก้ค่า</b> แล้วเลือก <b>รอบขอบพื้นทั้งสี่ด้าน</b> (ใกล้ของจริงกว่า) · ถ้าเป็นของที่แผ่ทั่วพื้นจริง กด <b>ค่านี้ถูกแล้ว</b> · แล้ววิเคราะห์และบันทึก</li>
      <li><b>กระบะดั้มพ์ที่บันทึกก่อน 2.12 จากค่าตัวอย่างโดยไม่ได้แก้</b> — ขึ้นแถบแดง "ค่าตัวอย่าง ไม่ใช่แบบจริง" เหมือนแบบใหม่ แก้ค่าให้ตรงแบบจริงหรือยืนยันทีละเรื่อง</li>
      <li><b>แบบที่นำเข้าจาก ZW3D ก่อน 2.12</b> — เปิดแล้วยังแสดงภาพจาก ZW3D ตามเดิม (ไม่นับค่าตั้งต้นที่รุ่นใหม่เติมให้ว่าเป็นการแก้แบบ)</li>
    </ul>

    ${h("data", "ข้อมูล สำรอง อัปเดต")}
    <ul>
      <li>ข้อมูลเก็บในเครื่องนี้ แยกจากไฟล์โปรแกรม ติดตั้งรุ่นใหม่ทับแล้วข้อมูลยังอยู่ · ดูที่เก็บได้จากเมนู <b>ไฟล์ › รุ่นโปรแกรมและอัปเดต</b></li>
      <li><b>ไฟล์ › สำรองข้อมูล</b> ได้ไฟล์ .zip หนึ่งไฟล์ (รวมใบเซอร์และรูปถ่ายประกอบผลวัด) เก็บไว้นอกเครื่อง (แฟลชไดรฟ์หรือไดรฟ์กลาง) อย่างน้อยเดือนละครั้ง
        และหลังวัดของจริงทุกครั้ง — สำรองอัตโนมัติประจำวันเก็บเฉพาะฐานข้อมูล ไม่รวมรูป</li>
      <li><b>ไฟล์ › กู้คืนหรือย้ายข้อมูล</b> ใช้ไฟล์สำรองนั้นย้ายข้อมูลไปเครื่องอื่น หรือดึงข้อมูลจากโฟลเดอร์รุ่นเก่า</li>
      <li>ปิดโปรแกรมที่ <b>ไฟล์ › ปิดโปรแกรม</b> — ปิดแท็บเบราว์เซอร์อย่างเดียวโปรแกรมยังทำงานอยู่เบื้องหลัง</li>
    </ul>

    ${h("limits", "สิ่งที่โปรแกรมไม่ได้ตรวจ")}
    <div class="warnbar">ผล "ผ่าน" หมายถึงผ่านรายการที่โปรแกรมตรวจเท่านั้น รายการต่อไปนี้ <b>ไม่ได้ตรวจ</b> และต้องอาศัยวิศวกรหรือการทดสอบจริง:
      <ul><li>รอยเชื่อม สลัก น็อต และหูยึด</li><li>ความล้าจากการใช้งานซ้ำ ๆ เป็นเวลานาน</li><li>การโก่งเดาะของแผ่นบางและชิ้นรับแรงอัด</li>
      <li>แรงกระแทกจริง การบรรทุกเกินพิกัด และการใช้งานผิดวิธี</li><li>รูปทรงที่ต่างจากโมเดลของโปรแกรมมาก (งานพิเศษ)</li></ul></div>
    <p>โปรแกรมคำนวณแบบสถิต (แผ่น Shell และคาน 3 มิติ แผ่นพื้นที่ยุบมากปรับด้วยตารางแผ่นยุบมาก) ตามค่าที่กรอก — กรอกผิด ผลก็ผิด
      · แบบใหม่หรือผลก้ำกึ่งควรยืนยันด้วยการทดสอบบรรทุกจริงก่อนส่งมอบ</p>
    <p><b>ยังเป็นค่าสมมติจนกว่าจะวัด:</b> ตัวคูณแรงกระแทก 1.5 / 2.0 · ขอบแผ่นพื้น (จึงแสดงเป็นช่วง) · จุดยึดและแชสซีรถ (พื้นเรียบแสดงคานยาวเป็นช่วง)
      · ผนังตู้หางลากช่วยรับแรงแค่ไหน (ตัดสินที่เสา + ขอบบนจนกว่าจะวัดท้ายตกและปรับเทียบ · หางที่ไม่มีตู้ในแบบไม่คิดผนัง ท้ายตกจริงอาจน้อยกว่ามาก)
      · น้ำหนักส่วนที่ไม่อยู่ในโมเดลและตำแหน่ง
      · <b>ค่าช่วง "ค่าที่คาดว่าจะวัดได้จริง" เป็นขอบเขต ไม่ใช่ผลวัด</b> ของจริงควรอยู่ในช่วงนั้น</p>

    ${h("sim", "แท็บ Simulation และ ZW3D")}
    <p>แท็บ <b>Simulation</b> <b>ZW3D 2027</b> <b>ใบเซอร์ / วัสดุ</b> และ <b>ส่งออก</b> เป็นส่วนทะเบียนใบเซอร์เหล็กและการเตรียมค่าไปตั้ง Study ใน ZW3D Simulation
      ตัวเลขและสีในส่วนนั้นเป็น<b>ค่าประมาณจากสูตรคำนวณมือของแผ่นพื้นอย่างเดียว</b> ไม่ใช่ผลไฟไนต์เอลิเมนต์
      การตัดสินว่าแบบผ่านหรือไม่ให้ใช้ผลจากแท็บ <b>โครงสร้าง FEA</b> เสมอ</p>
    <p>ภาพแผ่นพื้นของส่วนนั้นอยู่ในแท็บ <b>“พื้นกระบะ”</b> ซึ่งเปิดเมื่อกดแท็บ <b>Simulation</b> บนแถบคำสั่ง ปิดได้ด้วย ×
      และปิดเองเมื่อกลับมาแท็บ <b>โครงสร้าง FEA</b> (รุ่น 2.72) — ระหว่างทำงาน FEA จึงไม่มีภาพนี้ ถ้าปิดแท็บหมดจะเป็นหน้าว่าง
      กดแท็บ <b>โครงสร้าง FEA</b> บนแถบคำสั่งเพื่อเปิดหน้างานกลับมา</p>

    ${h("faq", "ปัญหาที่พบบ่อย")}
    <ul>
      <li><b>แผงซ้ายหาย</b> — กดปุ่ม ☰ มุมซ้ายบน (ข้างปุ่มไฟล์) เพื่อเปิด/ซ่อนแผงซ้าย</li>
      <li><b>จอเล็ก มองไม่เห็นภาพ</b> — โปรแกรมจัดภาพไว้ข้างคำตอบตั้งแต่ขอบบนให้เอง และจอเตี้ยพับรายการชิ้นส่วนไว้ (รุ่น 2.34–2.35) · ต้องการภาพใหญ่ขึ้นอีก กดปุ่ม <b>"ขยายเต็มจอ"</b> เหนือภาพ 3 มิติในหน้าผล FEA (กด Esc เพื่อย่อกลับ) · หรือซ่อนแผงซ้ายด้วยปุ่ม ☰ และย่อช่องข้อความด้านล่างด้วยปุ่ม ▾ หรือกด F11 ให้เบราว์เซอร์เต็มจอ</li>
      <li><b>กดวิเคราะห์แล้วไม่คำนวณ</b> — มีช่องขอบแดงในฟอร์ม อ่านข้อความใต้ช่องนั้นแล้วแก้</li>
      <li><b>ขึ้นว่าเหล็กไม่มีในสต็อก</b> — เปลี่ยนเป็นขนาดที่มี หรือถ้าโรงงานมีจริง เพิ่มในปุ่ม <b>สต็อกเหล็ก</b></li>
      <li><b>ตัวหนังสืออ่านยาก</b> — แท็บ <b>มุมมอง</b> เลือกธีม สว่าง หรือ มืด</li>
      <li><b>หน้าจอค้างหรือขึ้นว่าเป็นรุ่นเก่า</b> — กด Ctrl+F5 เพื่อโหลดหน้าใหม่</li>
      <li><b>ช่อง Mesh ใส่เท่าไร</b> — รับ 20–200 มม. (ค่าตั้งต้น ดั้มพ์ 35 · พื้นเรียบ 50 · หางลาก 75) · ลองแบบเร็ว ๆ ใช้ 75–100 ·
        สรุปผลใช้ค่าตั้งต้นหรือละเอียดกว่า — Mesh หยาบกว่า 75 โปรแกรมไม่ใช้ตัดสินแบบ และความเค้นแผ่นพื้นจะต่ำกว่าจริง</li>
      <li><b>ขึ้นว่าหน่วยความจำเครื่องไม่พอ</b> — Mesh ละเอียดเกินไปสำหรับเครื่องนี้ ให้เพิ่มขนาด Mesh (เช่น 35 → 50) แล้วคำนวณใหม่
        · Mesh ที่ใช้ตัดสินแบบไม่ควรเกิน 75 มม. (หยาบกว่านี้มีคำเตือน) · กระบะดั้มพ์ตั้งต้น 35 มม.</li>
      <li><b>ขึ้นว่า "รอคิว…"</b> — โปรแกรมคำนวณได้ทีละงาน (วิเคราะห์ ผู้ช่วย บรรทุกสูงสุด CalculiX) งานถัดไปรอจนงานก่อนเสร็จ หน้าจออื่นยังใช้ได้</li>
      <li><b>นำเข้าหางลากตู้ทึบแล้วขึ้น "ความหนาแผ่นพื้นต้องอยู่ในช่วง 0.8–25 มม."</b> — แก้แล้วในรุ่น 2.13 (เดิมอ่านผิวตู้ 0.7 มม. เป็นพื้น)
        ถ้ายังขึ้น ให้ตรวจว่าแผ่นพื้นในแบบเป็นแผ่นทึบ (ไม่ใช่ผิว/Surface) และมีคานรองใต้พื้น แล้วส่งไฟล์ STEP ให้ผู้ดูแลโปรแกรม</li>
      <li><b>เพิ่มรูปแล้วขึ้นว่าไม่รับไฟล์</b> — รับเฉพาะ JPEG PNG WebP ไม่เกิน 15 MB · รูป HEIC จาก iPhone ให้ตั้งกล้องเป็น "เข้ากันได้มากที่สุด" แล้วถ่ายใหม่
        หรือเปิดรูปแล้วบันทึกเป็น JPEG</li>
      <li><b>ขึ้นข้อความแดงว่าค่าเป็นไปไม่ได้</b> — เช่น ระยะ 0 หรือติดลบ มุมกระบอกนอก 5–85° ของหรือพาเลทวางเกินพื้น หน้าตัดผนังหนาเกินขนาด
        ข้อความบอกชื่อช่องและช่วงที่ถูก ให้แก้ช่องนั้น</li>
    </ul>

    ${h("about", "เกี่ยวกับโปรแกรม")}
    <p><b>RRS CAE รุ่น ${esc(S.version || "")}</b>${S.build ? ` <small>(build ${esc(String(S.build))})</small>` : ""} — โปรแกรมวิเคราะห์โครงสร้างกระบะดั้มพ์ กระบะพื้นเรียบ และหางลาก ของ RRS</p>
    <ul>
      <li><b>โครงสร้าง FEA</b> — ตัวแก้ไฟไนต์เอลิเมนต์ที่ RRS สร้างเอง คำนวณในเครื่องนี้ทั้งหมด การวิเคราะห์ไม่ส่งข้อมูลออกนอกเครื่อง
        สร้าง Mesh ใส่จุดรองรับและน้ำหนัก แล้วสรุปผ่าน/ไม่ผ่านพร้อมรายงาน</li>
      <li><b>ผู้ช่วย AI</b> (แท็บแยก ใช้ได้เมื่อตั้งกุญแจ API เอง) — ส่วนเดียวของโปรแกรมที่ส่งข้อมูลออกนอกเครื่อง: คำถามและข้อมูลของแบบที่ผู้ช่วยอ่าน
        ถูกส่งไปยังบริการ Claude ของ Anthropic เมื่อกดส่ง · ยังไม่ตั้งค่า = ไม่มีอะไรออกจากเครื่อง
        · <a href="#" data-help-go="ai">ดูว่าส่งอะไรและไม่ส่งอะไร</a></li>
      <li><b>ทะเบียนใบเซอร์และค่าตั้งต้นสำหรับ ZW3D</b> — บันทึกใบเซอร์เหล็กราย Heat และออกชุดไฟล์สำหรับตั้ง Study ใน ZW3D Simulation ส่วนนี้ไม่แก้ไฟล์ .Z3</li>
    </ul>
    <p><button class="btn ghost" data-help-sys>รุ่นโปรแกรม ที่เก็บข้อมูล และตรวจรุ่นใหม่</button></p></div>`;
}

function docCerts() {
  const rows = HEATS.map(h => {
    const ce = h.ce_check, sp = h.spec_check;
    const ceTag = ce.ok === null ? `<span class="tag warn">ไม่มีค่าเทียบ</span>`
      : ce.ok ? `<span class="tag pass">ตรงกัน</span>` : `<span class="tag fail">ต่าง ${f(ce.diff, 3)}</span>`;
    const spTag = sp.ok === null ? `<span class="tag warn">รอผล</span>`
      : sp.ok ? `<span class="tag pass">ผ่าน</span>`
        : `<span class="tag fail" title="${esc(sp.fails.join(" / "))}">ตรวจซ้ำ</span>`;
    return `<tr data-heat="${h.id}" style="cursor:pointer">
      <td><b>${esc(h.heat_no)}</b></td><td>${esc(h.grade_name)}</td>
      <td class="num">${f(h.thk, 1)}</td><td class="num">${fi(h.width)}</td><td class="num">${fi(h.mass_kg)}</td>
      <td class="num">${fi(h.ys)}</td><td class="num">${fi(h.ts)}</td><td class="num">${fi(h.el)}</td>
      <td class="num">${f(h.ce_calc, 3)}</td><td class="num">${f(h.ce_cert, 2)}</td>
      <td>${ceTag}</td><td>${spTag}</td><td>${esc(h.weld.level)}</td>
      <td>${esc(h.cert_no)}</td><td>${esc(h.seller || "")}</td>
      <td><span class="tag ${h.source === "pdf" ? "info" : "warn"}">${h.source === "pdf" ? "PDF" : "มือ"}</span></td></tr>`;
  }).join("");
  const bad = HEATS.filter(h => h.spec_check.ok === false), ceBad = HEATS.filter(h => h.ce_check.ok === false);
  return `<div class="pg-head"><div><h2>ทะเบียนใบเซอร์</h2>
      <p>หนึ่งแถวคือหนึ่ง Heat No. · YS/TS/%EL มาจากชิ้นทดสอบที่ YS ต่ำสุด · คลิกแถวเพื่อแก้ไข</p></div>
      <div class="row"><button class="btn" data-cmd="cert">${icon("add")}เพิ่มด้วยมือ</button>
      <button class="btn ghost" data-cmd="import">${icon("import")}นำเข้า PDF</button>
      <a class="btn ghost" href="/api/export/certs" download>${icon("csv")}.csv</a></div></div>
    ${ceBad.length ? `<div class="failbar">${ceBad.length} Heat ค่า CE ไม่ตรงใบเซอร์ (${ceBad.map(h => esc(h.heat_no)).join(", ")}) — ส่วนผสมถูกคีย์ผิด ต้องแก้ก่อนใช้</div>` : ""}
    ${bad.length ? `<div class="failbar">${bad.length} Heat ไม่ผ่านการตรวจรับ (${bad.map(h => esc(h.heat_no)).join(", ")}) — แจ้งจัดซื้อ</div>` : ""}
    ${HEATS.length ? `<div class="scroll" style="margin-top:8px"><table><thead><tr>
      <th>Heat No.</th><th>เกรด</th><th class="num">หนา</th><th class="num">กว้าง</th><th class="num">น้ำหนัก</th>
      <th class="num">YS</th><th class="num">TS</th><th class="num">%EL</th><th class="num">CE คำนวณ</th>
      <th class="num">CE ใบเซอร์</th><th>ตรวจการคีย์</th><th>ตรวจรับ</th><th>การเชื่อม</th>
      <th>เลขที่ใบเซอร์</th><th>ผู้ขาย</th><th>ที่มา</th></tr></thead><tbody>${rows}</tbody></table></div>`
      : `<div class="empty">ยังไม่มีใบเซอร์ · กดนำเข้า PDF เพื่อเริ่ม</div>`}`;
}

function docMaterials() {
  const g = S.grade;
  const rows = S.materials.map(m => {
    const ys = m.src === "CERT" ? m.heat_ys : g.ys_min, ts = m.src === "CERT" ? m.heat_ts : g.ts_min;
    return `<tr data-mat="${m.id}" style="cursor:pointer"><td><b>${esc(m.name)}</b></td>
      <td><span class="tag ${m.src === "STD" ? "pass" : "warn"}">${m.src}</span></td><td>${esc(m.heat_no || "-")}</td>
      <td class="num">${fi(g.density)}</td><td class="num">${(g.density / 1e12).toExponential(2)}</td>
      <td class="num">${fi(g.e_mpa)}</td><td class="num">${(g.e_mpa * 1e6).toExponential(2)}</td>
      <td class="num">${f(g.poisson, 2)}</td><td class="num">${fi(ys)}</td><td class="num">${fi(ts)}</td>
      <td class="num">${f(m.df_mat, 2)}</td><td style="white-space:normal;min-width:220px;color:var(--ink-2)">${esc(m.note || "")}</td></tr>`;
  }).join("");
  return `<div class="pg-head"><div><h2>วัสดุสำหรับไลบรารี ZW3D</h2>
      <p>สร้างครั้งเดียวต่อเกรดแล้วใช้ซ้ำ · อย่าแก้ไลบรารีมาตรฐานของโปรแกรม · คลิกแถวเพื่อเปิด Material Card</p></div>
      <a class="btn ghost" href="/api/export/material" download>${icon("csv")}material.csv</a></div>
    <div class="scroll"><table><thead><tr><th>Material Name</th><th>ที่มา</th><th>Heat</th>
      <th class="num">Density kg/m³</th><th class="num">Density t/mm³</th><th class="num">E (MPa)</th>
      <th class="num">E (Pa)</th><th class="num">Poisson</th><th class="num">Yield</th><th class="num">Tensile</th>
      <th class="num">SF</th><th>หมายเหตุ</th></tr></thead><tbody>${rows}</tbody></table></div>
    <div class="warnbar">ระบบหน่วย mm-N-MPa ใช้ Density t/mm³ และ E เป็น MPa · ระบบ SI ใช้ kg/m³ และ Pa — เลือกคอลัมน์ให้ตรงกับ Study</div>
    <p class="note">ตรวจหลังสร้างวัสดุ: วาดกล่อง 100×100×100 มม. ใส่วัสดุนี้ มวลต้องได้ประมาณ 7.85 กก.
      ถ้าผิดไปพันเท่าแปลว่ากรอกหน่วย Density ผิด</p>`;
}

function docLoads() {
  const b = S.body, L = S.load, geo = L.geometry;
  return `<div class="pg-head"><div><h2>กรณีบรรทุกและค่า Pressure</h2>
      <p>${esc(b.name)} · ${fi(b.len_mm)}×${fi(b.wid_mm)}×${fi(b.ht_mm)} มม. · พิกัด ${fi(b.payload_kg)} กก. · DF ${b.df} · คลิกแถวเพื่อเลือกกรณีออกแบบ</p></div>
      <div class="row"><button class="btn ghost" data-cmd="body">${icon("body")}ขนาดกระบะ</button>
      <button class="btn ghost" data-cmd="pressure">${icon("pressure")}Pressure</button></div></div>
    <div class="stats"><div class="stat"><b>${f(geo.area_m2, 3)}</b><small>พื้นที่พื้น (ตร.ม.)</small></div>
      <div class="stat"><b>${f(geo.volume_m3, 3)}</b><small>ความจุ (ลบ.ม.)</small></div>
      <div class="stat"><b>${fi(geo.rho_max)}</b><small>ความหนาแน่นสูงสุดไม่เกินพิกัด (กก./ลบ.ม.)</small></div>
      <div class="stat"><b>${f(L.selected.p_design, 5)}</b><small>Pressure ที่ใช้ (MPa)</small></div></div>
    <div class="scroll" style="margin-top:10px"><table><thead><tr><th></th><th>กรณีบรรทุก</th><th class="num">ความหนาแน่น</th>
      <th class="num">น้ำหนัก (กก.)</th><th class="num">เทียบพิกัด</th><th class="num">Pressure ดิบ</th>
      <th class="num">Pressure ออกแบบ (MPa)</th><th>หมายเหตุ</th></tr></thead><tbody>
      ${L.cases.map(c => `<tr data-cargo="${c.key}" class="${c.key === b.cargo_key ? "sel" : ""}" style="cursor:pointer">
        <td>${c.key === b.cargo_key ? "●" : "○"}</td><td>${esc(c.name)}</td><td class="num">${c.rho ? fi(c.rho) : "—"}</td>
        <td class="num">${fi(c.mass_kg)}</td><td class="num">${f(c.ratio * 100, 0)}%</td>
        <td class="num">${f(c.p_raw, 5)}</td><td class="num"><b>${f(c.p_design, 5)}</b></td>
        <td style="color:var(--ink-2)">${esc(c.note)}</td></tr>`).join("")}</tbody></table></div>
    ${L.overload_warning ? `<div class="warnbar">ความจุกระบะรับวัสดุหนาแน่นเกิน ${fi(geo.rho_max)} กก./ลบ.ม. ไม่ได้โดยไม่เกินพิกัด
      คนขับตักเต็มขอบเสมอ จึงควรออกแบบด้วยกรณีทรายหรือกรวด ไม่ใช่พิกัดที่แจ้ง</div>` : ""}`;
}

function docMatrix() {
  if (!MATRIX) return `<div class="empty">กำลังคำนวณ…</div>`;
  const M = MATRIX, cur = M.current;
  const cell = (sp, t) => {
    const c = M.cells.find(x => x.span === sp && x.thk === t);
    const here = (sp === cur.span && t === cur.thk) ? " cell-here" : "";
    return `<td class="cell-${c.verdict}${here}" data-pick="${t}|${sp}" title="${esc(c.label)}">
      ${fi(c.stress_lo)}–${fi(c.stress_hi)}<small>ยุบ ${f(c.defl_hi, 1)} มม.</small></td>`;
  };
  const sg = M.suggestions.map(s => `<li>หนา <b>${s.thk}</b> มม. คานทุก <b>${s.span}</b> มม. —
      ${fi(s.stress_hi)} MPa, ยุบ ${f(s.defl_hi, 1)} มม., FoS ${f(s.fos_lo, 1)}</li>`).join("");
  return `<div class="pg-head"><div><h2>ความหนาแผ่นพื้น × ระยะห่างคานรองพื้น</h2>
      <p>ช่วงความเค้น (MPa) ที่ Pressure ${f(M.pressure, 5)} MPa · เกณฑ์ ${fi(cur.allow)} MPa · คลิกช่องเพื่อใช้เป็นแบบ</p></div>
      <button class="btn ghost" data-cmd="shell">${icon("shell")}Shell</button></div>
    <div class="scroll"><table class="matrix"><thead><tr><th>ระยะคาน \\ ความหนา</th>
      ${M.thicknesses.map(t => `<th class="num">${f(t, 1)} มม.</th>`).join("")}</tr></thead><tbody>
      ${M.spans.map(s => `<tr><td class="lab"><b>${s} มม.</b></td>${M.thicknesses.map(t => cell(s, t)).join("")}</tr>`).join("")}
      </tbody></table></div>
    <div class="stats"><div class="stat"><b>${fi(cur.stress_lo)} – ${fi(cur.stress_hi)}</b><small>ความเค้นคาดหมาย (MPa)</small></div>
      <div class="stat"><b>${f(cur.defl_lo, 1)} – ${f(cur.defl_hi, 1)}</b><small>ระยะยุบคาดหมาย (มม.)</small></div>
      <div class="stat"><b>${f(cur.fos_lo, 2)} – ${f(cur.fos_hi, 2)}</b><small>Factor of Safety</small></div>
      <div class="stat ${cur.verdict}"><b style="font-family:var(--sans);font-size:14px">${esc(cur.label)}</b><small>ต้องพิสูจน์ด้วย FEA อยู่ดี</small></div></div>
    ${sg ? `<div class="pg-sec"><h3>ตัวเลือกที่ผ่านทั้งความเค้นและระยะยุบ L/150</h3><ul style="margin:0;padding-left:20px">${sg}</ul></div>` : ""}
    ${cur.large_displacement ? `<div class="warnbar">ระยะยุบคาดหมาย ${f(cur.defl_hi, 1)} มม. เกินสองเท่าของความหนา ${cur.thk} มม.
      แผ่นจะเกิด Membrane Action ทำให้ Linear Static ให้ระยะยุบสูงเกินจริง ควรรัน Large Displacement เทียบด้วย</div>` : ""}
    <p class="note">ค่าเป็นช่วงเพราะแผ่นที่เชื่อมติดคานต่อเนื่องมีพฤติกรรมระหว่างวางอิสระ (ค่าสูง) กับยึดแน่นสองปลาย (ค่าต่ำ)
      ผล FEA จริงควรอยู่ในช่วงนี้ ถ้าสูงกว่าขอบบน แปลว่าตั้ง Constraint หรือทิศ Pressure ผิด</p>
    <p class="note">ตารางนี้คิดเฉพาะน้ำหนักกระจายสม่ำเสมอ ไม่ครอบคลุมแรงกระแทกเฉพาะจุดจากการตักเท ซึ่งมักเป็นตัวตัดสินจริงของแผ่นบาง</p>`;
}

function docSetup() {
  const ev = S.eval, sel = S.load.selected, g = S.grade;
  const m0 = S.materials.find(m => m.src === "STD") || S.materials[0] || { name: "—" };
  const r = (a, b) => `<tr><td>${a}</td><td>${b}</td></tr>`;
  return `<div class="pg-head"><div><h2>ใบตั้งค่า Study — ${esc(studyName(ev.thk, ev.span))}</h2>
      <p>คัดลอกทีละช่องเข้า ZW3D Simulation · ระบบหน่วย mm-N-MPa</p></div>
      <div class="row"><button class="btn" data-cmd="study">${icon("study")}บันทึกเป็น Study</button>
      <button class="btn ghost" data-cmd="export">${icon("export")}ส่งออกทั้งชุด</button></div></div>
    <div class="scroll" style="border:0"><table class="kv"><tbody>
      ${r("ชื่อ Study", `<b>${esc(studyName(ev.thk, ev.span))}</b>`)}
      ${r("ชนิด Element", "Shell (Mid-surface จาก Sheet Metal)")}
      ${r("ประเภทการวิเคราะห์", ev.large_displacement ? "Linear Static + Large Displacement" : "Linear Static")}
      ${r("ความหนา Shell", `${f(ev.thk, 1)} มม.`)}
      ${r("ระยะห่างคานรองพื้น", `${fi(ev.span)} มม.`)}
      ${r("ชื่อวัสดุ", `<b>${esc(m0.name)}</b>`)}
      ${r("Young's Modulus", `${fi(g.e_mpa)} MPa`)}
      ${r("Poisson's Ratio", f(g.poisson, 2))}
      ${r("Density", `${(g.density / 1e12).toExponential(2)} t/mm³ · ${fi(g.density)} kg/m³`)}
      ${r("Yield Strength", `${fi(g.ys_min)} MPa`)}
      ${r("Pressure บนผิวพื้น", `<b>${f(sel.p_design, 5)} MPa</b> · ${esc(sel.name)}`)}
      ${r("Gravity", "−Z, 9810 mm/s² (ระบบ mm) หรือ 9.81 m/s² (ระบบ SI)")}
      ${r("Constraint", "แนวที่พื้นเชื่อมติดคานรองพื้นทุกตัว")}
      ${r("Symmetry", "ผิวรอยตัดกลางตามแนวยาว ถ้าใช้โมเดลครึ่งเดียว")}
      ${r("Mesh", "15–20 มม. ทั่วไป · 5 มม. ที่แนวเชื่อมและรอยพับ")}
      ${r("เกณฑ์ความเค้น", `${fi(ev.allow)} MPa (Yield ${fi(g.ys_min)} ÷ ${S.df_mat})`)}
      ${r("ค่าคาดหมายจากคำนวณมือ", `${fi(ev.stress_lo)}–${fi(ev.stress_hi)} MPa · ยุบ ${f(ev.defl_lo, 1)}–${f(ev.defl_hi, 1)} มม.`)}
      ${r("ผลประเมินเบื้องต้น", `<span class="tag ${{ pass: "pass", marginal: "warn", fail: "fail" }[ev.verdict]}">${esc(ev.label)}</span>`)}
    </tbody></table></div>
    <div class="pg-sec"><h3>ดาวน์โหลดทีละไฟล์</h3><div class="row">
      <a class="btn ghost" href="/api/export/setup" download>study_setup.md</a>
      <a class="btn ghost" href="/api/export/loadcase" download>loadcase.json</a>
      <a class="btn ghost" href="/api/export/material" download>material.csv</a>
      <a class="btn ghost" href="/api/export/trace" download>traceability.csv</a>
      <a class="btn ghost" href="/api/export/certs" download>mill_certs.csv</a></div>
      <p class="note">ค่า E, Poisson และ Density ไม่ได้มาจากใบเซอร์ ใบเซอร์ให้เฉพาะ YS, TS, %EL และส่วนผสมทางเคมี</p></div>`;
}

function docStudies() {
  const rows = STUDIES.map(s => `<tr>
    <td><b>${esc(s.name)}</b></td><td>${esc(s.part)}</td><td>${esc(s.so_no || "")}</td><td>${esc(s.customer || "")}</td>
    <td class="num">${f(s.thk, 1)}</td><td class="num">${fi(s.span)}</td><td class="num">${f(s.pressure, 5)}</td>
    <td>${esc(s.material_name || "")}</td><td class="num">${fi(s.exp_lo)}–${fi(s.exp_hi)}</td><td class="num">${fi(s.allow_mpa)}</td>
    <td><input type="number" step="1" data-stress="${s.id}" value="${s.stress_actual ?? ""}" placeholder="—" style="width:80px"></td>
    <td><input type="number" step="0.01" data-fos="${s.id}" value="${s.fos_actual ?? ""}" placeholder="—" style="width:72px"></td>
    <td>${s.fos_actual === null || s.fos_actual === undefined ? '<span class="tag warn">รอผล</span>'
      : (s.fos_actual >= 1.5 ? '<span class="tag pass">ผ่าน</span>' : '<span class="tag fail">ไม่ผ่าน</span>')}</td>
    <td>${esc(s.z3_file || "")}</td><td>${esc((s.created_at || "").slice(0, 10))}</td>
    <td>${esc((s.heats || []).join(" "))}</td>
    <td><button class="btn ghost sm" data-delstudy="${s.id}" title="ลบ">${icon("trash")}</button></td></tr>`).join("");
  return `<div class="pg-head"><div><h2>Study ที่บันทึกไว้</h2>
      <p>หลังรันใน ZW3D ให้กรอกความเค้นสูงสุดและ FoS ที่ได้จริงกลับเข้ามา · ผ่านเมื่อ FoS ≥ 1.5</p></div>
      <div class="row"><button class="btn" data-cmd="study">${icon("study")}Study ใหม่</button>
      <a class="btn ghost" href="/api/export/trace" download>${icon("csv")}traceability.csv</a></div></div>
    ${STUDIES.length ? `<div class="scroll"><table><thead><tr><th>ชื่อ Study</th><th>ชิ้นส่วน</th><th>SO</th><th>ลูกค้า</th>
      <th class="num">หนา</th><th class="num">คาน</th><th class="num">Pressure</th><th>วัสดุ</th>
      <th class="num">คาดหมาย MPa</th><th class="num">เกณฑ์</th><th>ความเค้นจริง</th><th>FoS จริง</th>
      <th>ผล</th><th>ไฟล์ .Z3</th><th>วันที่</th><th>Heat</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
      : `<div class="empty">ยังไม่มี Study · กด Study ใหม่ เมื่อตั้งค่าเสร็จ</div>`}`;
}

/* ========================= ZW3D WuKong 2027 ========================= */
async function loadZw3d() {
  try {
    const [pk, rp] = await Promise.all([get("/api/zw3d/package"), get("/api/zw3d/reports")]);
    ZW = pk; ZWREPORTS = rp.reports;
  } catch (e) { log(`โหลดแพ็กเกจ ZW3D ไม่ได้ — ${e.message}`, "e"); }
}

// สถานะการตรวจจาก add-on ของ Study ปัจจุบัน
function zwState() {
  const z = S && S.zw3d_last;
  if (!z) return { tag: "warn", short: "ยังไม่ตรวจ", text: "ยังไม่มีรายงานจาก add-on" };
  if (z.study !== studyName(S.thk, S.span))
    return { tag: "warn", short: "ยังไม่ตรวจ", text: `รายงานล่าสุดเป็นของ ${z.study} ไม่ใช่แบบปัจจุบัน` };
  return z.ok ? { tag: "pass", short: "ตรวจแล้ว", text: `ผ่านทุกข้อ · ${z.created_at.slice(0, 16).replace("T", " ")}` }
    : { tag: "fail", short: "ไม่ผ่าน", text: z.failed.join(" · ") };
}

function docZw3d() {
  if (!ZW) return `<div class="empty">กำลังโหลดแพ็กเกจ ZW3D…</div>`;
  const P = ZW.package, cur = P.study.name;
  const lastRow = ZWREPORTS.find(r => r.study_name === cur);
  const checks = lastRow ? lastRow.result.checks : [];
  const stepOk = key => {
    if (!lastRow) return null;
    if (key === "material") {
      const cs = checks.filter(c => c.key.startsWith("material:"));
      return cs.length ? cs.every(c => c.ok) : null;
    }
    const c = checks.find(x => x.key === key);
    return c ? c.ok : null;
  };
  const tagOk = v => v === null || v === undefined ? '<span class="tag warn">รอรายงาน</span>'
    : v ? '<span class="tag pass">ผ่าน</span>' : '<span class="tag fail">ไม่ผ่าน</span>';
  const nAuto = P.steps.filter(x => x.mode === "auto").length, nMan = P.steps.length - nAuto;
  const zs = zwState();
  const rv = lastRow ? lastRow.result : null;
  const measured = key => !rv ? ""
    : key === "thickness" && rv.sheet_metal_thickness_mm != null ? ` · โมเดล ${f(rv.sheet_metal_thickness_mm, 2)} mm`
    : key === "mass" && rv.mass_kg != null ? ` · ${f(rv.mass_kg, 2)} kg` : "";
  const rows = P.steps.map((x, i) => `<tr>
    <td class="num">${i + 1}</td><td><b>${esc(x.title)}</b></td>
    <td>${x.mode === "auto" ? '<span class="tag info">add-on</span>' : '<span class="tag warn">คีย์เอง</span>'}</td>
    <td style="white-space:normal">${esc(x.value)}${esc(measured(x.key))}${x.copy ? ` <button class="btn ghost sm" data-copy="${esc(x.copy)}" title="คัดลอก ${esc(x.copy)}">คัดลอก</button>` : ""}</td>
    <td style="white-space:normal;color:var(--ink-2);min-width:200px">${esc(x.how)}</td>
    <td>${x.mode === "auto" ? tagOk(stepOk(x.key)) : ""}</td></tr>`).join("");
  const chk = checks.map(c => `<tr><td>${esc(c.label)}</td>
    <td>${c.ok === null ? '<span class="tag warn">ไม่ทราบ</span>' : c.ok ? '<span class="tag pass">ผ่าน</span>' : '<span class="tag fail">ไม่ผ่าน</span>'}</td>
    <td style="white-space:normal">${esc(c.detail || "")}</td></tr>`).join("");
  const hist = ZWREPORTS.map(r => `<tr><td>${esc((r.created_at || "").slice(0, 16).replace("T", " "))}</td>
    <td>${esc(r.study_name || "-")}</td><td>${esc(r.zw3d_file || "")}</td><td>${esc(r.result.command || "")}</td>
    <td>${r.ok ? '<span class="tag pass">ผ่าน</span>' : '<span class="tag fail">ไม่ผ่าน</span>'}</td>
    <td><button class="btn ghost sm" data-delzw="${r.id}" title="ลบ">${icon("trash")}</button></td></tr>`).join("");
  return `<div class="pg-head"><div><h2>เชื่อมต่อ ZW3D WuKong 2027 — ${esc(cur)}</h2>
      <p>add-on RRSZW3D สร้างวัสดุ กำหนดวัสดุ และตรวจโมเดลให้อัตโนมัติ · ส่วน Simulation ต้องคีย์เอง
        เพราะ API ของ ZW3D 2027 ไม่มีฟังก์ชันของโมดูล Simulation</p></div>
      <div class="row"><a class="btn" href="/api/export/zw3d" download>${icon("csv")}rrs_zw3d.ini</a>
      <button class="btn ghost" data-cmd="export">${icon("export")}เขียนทั้งชุด</button>
      <a class="btn ghost" href="/api/zw3d/addon" download>${icon("plug")}add-on</a>
      <button class="btn ghost" data-cmd="zw3dreport">${icon("report")}นำเข้ารายงาน</button></div></div>
    ${ZW.error ? `<div class="failbar">สร้างแพ็กเกจไม่ได้: ${esc(ZW.error)}</div>` : ""}
    <div class="stats">
      <div class="stat"><b>${esc(P.assign || "—")}</b><small>วัสดุที่กำหนดให้ชิ้นงาน · ${P.materials.length} วัสดุในแพ็กเกจ</small></div>
      <div class="stat"><b>${nAuto} / ${nMan}</b><small>ขั้นที่ add-on ทำ / ขั้นที่ต้องคีย์เอง</small></div>
      <div class="stat ${zs.tag === "pass" ? "pass" : zs.tag === "fail" ? "fail" : "marginal"}"><b style="font-family:var(--sans);font-size:14px">${esc(zs.short)}</b><small>${esc(zs.text)}</small></div></div>

    <div class="pg-sec"><h3>ขั้นตอนใน ZW3D</h3>
      <div class="scroll"><table><thead><tr><th class="num">#</th><th>ขั้นตอน</th><th>ทำโดย</th><th>ค่า</th><th>วิธี</th><th>ผลตรวจ</th></tr></thead>
      <tbody>${rows}</tbody></table></div>
      <p class="note">ปุ่มคัดลอกคัดลอกเฉพาะตัวเลขสำหรับวางในช่องของ ZW3D · ค่าทั้งหมดอยู่ใน rrs_zw3d.ini หมวด [simulation] ด้วย</p></div>

    <div class="pg-sec"><h3>รายงานล่าสุดจาก ZW3D</h3>
      ${lastRow ? `<p class="note" style="margin:0 0 6px">${esc(lastRow.result.command || "")} · ไฟล์ ${esc(lastRow.zw3d_file || "-")}
        · add-on ${esc(lastRow.result.addon_version || "-")} · ${esc((lastRow.created_at || "").slice(0, 16).replace("T", " "))}</p>
        <div class="scroll"><table><thead><tr><th>รายการ</th><th>ผล</th><th>รายละเอียด</th></tr></thead><tbody>${chk}</tbody></table></div>`
      : `<div class="empty">ยังไม่มีรายงานของ ${esc(cur)} · รัน RRSMaterialSync ใน ZW3D แล้วนำเข้าไฟล์ rrs_zw3d_report.ini</div>`}</div>

    <div class="pg-sec" id="zw3d-install"><h3>ติดตั้งและใช้งาน add-on</h3>
      <ol style="margin:0;padding-left:20px;line-height:1.7">
        <li>ดาวน์โหลด add-on แล้วแตกไฟล์ ได้โฟลเดอร์ <code>RRSZW3D</code></li>
        <li>บนเครื่องที่มี ZW3D WuKong 2027 และ Visual Studio 2017/2019/2022 ติดตั้ง <code>ZW3DTemplateVSIXProject.vsix</code>
          จากโฟลเดอร์ <code>api</code> ของ ZW3D แล้วสร้างโปรเจกต์ชื่อ <code>RRSZW3D</code> จากเทมเพลต</li>
        <li>แทนไฟล์ .h .cpp .def ของโปรเจกต์ด้วยไฟล์ในโฟลเดอร์ เพิ่ม <code>rrs_ini.hpp</code> แล้ว build แบบ x64 Release ได้ <code>RRSZW3D.dll</code></li>
        <li>ใน ZW3D โหลดผ่าน Applications and Plugin Manager › Load DLL หรือวาง DLL ในโฟลเดอร์ <code>apilibs</code> ของผู้ใช้</li>
        <li>คลิกขวาที่ Ribbon › Custom… เพิ่มคำสั่ง <code>RRSMaterialSync</code> <code>RRSModelCheck</code> <code>RRSShowSetup</code> เป็นปุ่ม</li>
      </ol>
      <div class="scroll" style="margin-top:8px"><table><thead><tr><th>ลำดับใช้งาน</th><th>ที่ไหน</th><th>ทำอะไร</th></tr></thead><tbody>
        <tr><td>1</td><td>RRS CAE</td><td style="white-space:normal">เขียนทั้งชุด แล้ววางโฟลเดอร์ <code>${esc(cur)}</code> ไว้ข้างไฟล์ .Z3</td></tr>
        <tr><td>2</td><td>ZW3D</td><td style="white-space:normal">เปิด .Z3 พื้นกระบะ › <b>RRSMaterialSync</b> › เลือก rrs_zw3d.ini</td></tr>
        <tr><td>3</td><td>RRS CAE</td><td style="white-space:normal">นำเข้ารายงาน <code>rrs_zw3d_report.ini</code> ที่อยู่ข้าง rrs_zw3d.ini</td></tr>
        <tr><td>4</td><td>ZW3D</td><td style="white-space:normal"><b>RRSShowSetup</b> แล้วคีย์ Study · Shell · Constraint · Pressure · Gravity · Mesh ตามตารางข้างบน แล้วรัน</td></tr>
        <tr><td>5</td><td>RRS CAE</td><td style="white-space:normal">กรอกความเค้นสูงสุดและ FoS ที่หน้า Study ที่บันทึก</td></tr>
      </tbody></table></div></div>

    <div class="pg-sec"><h3>ไฟล์ rrs_zw3d.ini (ปัจจุบัน)</h3>
      ${ZW.ini ? `<pre class="code">${esc(ZW.ini)}</pre>` : `<div class="empty">ยังสร้างไม่ได้</div>`}</div>

    <div class="pg-sec"><h3>ประวัติรายงาน</h3>
      ${ZWREPORTS.length ? `<div class="scroll"><table><thead><tr><th>เวลา</th><th>Study</th><th>ไฟล์ .Z3</th><th>คำสั่ง</th><th>ผล</th><th></th></tr></thead>
        <tbody>${hist}</tbody></table></div>` : `<div class="empty">ยังไม่มีรายงาน</div>`}</div>`;
}

function wireDoc(pg) {
  FEA.wire(pg);
  $$("[data-help-go]", pg).forEach(a => a.onclick = e => { e.preventDefault(); openHelp(a.dataset.helpGo); });
  $$("[data-help-open]", pg).forEach(a => a.onclick = e => { e.preventDefault(); openHelp(a.dataset.helpOpen); });
  $$("[data-help-sys]", pg).forEach(b => b.onclick = () => Sys.open("version"));
  $$("[data-copy]", pg).forEach(b => b.onclick = async () => {
    try { await navigator.clipboard.writeText(b.dataset.copy); toast(`คัดลอก ${b.dataset.copy} แล้ว`); }
    catch (e) { toast(`คัดลอกไม่ได้ · ค่า: ${b.dataset.copy}`, 5000); }
  });
  $$("[data-delzw]", pg).forEach(b => b.onclick = async () => {
    if (!confirm("ลบรายงานนี้")) return;
    await del(`/api/zw3d/report?id=${b.dataset.delzw}`);
    await refresh("state"); await loadZw3d(); renderDocs();
  });
  $$("[data-cmd]", pg).forEach(b => b.onclick = () => openCmd(b.dataset.cmd, b.dataset.cmd === "cert" ? {} : undefined));
  $$("[data-heat]", pg).forEach(tr => tr.onclick = () => openCmd("cert", HEATS.find(h => h.id === +tr.dataset.heat)));
  $$("[data-mat]", pg).forEach(tr => tr.onclick = () => openCmd("material", { pick: +tr.dataset.mat }));
  $$("[data-cargo]", pg).forEach(tr => tr.onclick = async () => {
    await post("/api/body", { cargo_key: tr.dataset.cargo });
    await refresh("state");
    log(`เลือกกรณีบรรทุก ${S.load.selected.name} · ${f(S.load.selected.p_design, 5)} MPa`, "o");
  });
  $$("[data-pick]", pg).forEach(td => td.onclick = async () => {
    const [t, s] = td.dataset.pick.split("|").map(Number);
    await post("/api/body", { design_thk: t, design_span: s });
    await refresh("state");
    log(`เลือกแบบ t ${t} มม. คานทุก ${s} มม. — ${S.eval.label}`, S.eval.verdict === "pass" ? "o" : "w");
  });
  const patchNum = (attr, key) => $$(`[data-${attr}]`, pg).forEach(el => el.onchange = async () => {
    const n = parseFloat(el.value);
    await patch("/api/study", { id: +el.dataset[attr], [key]: isFinite(n) ? n : null });
    await refresh("studies");
  });
  patchNum("fos", "fos_actual");
  patchNum("stress", "stress_actual");
  $$("[data-delstudy]", pg).forEach(b => b.onclick = async () => {
    const s = STUDIES.find(x => x.id === +b.dataset.delstudy);
    if (!s || !confirm(`ลบ Study ${s.name}`)) return;
    await del(`/api/study?id=${s.id}`);
    log(`ลบ Study ${s.name}`, "w");
    await refresh("studies");
  });
}

/* ========================= Viewport / Status ========================= */
function setVp(o) { Viewport.set(o); store.set("vp", JSON.stringify(Viewport.opts)); renderHud(); renderRibbon(); }
function view(n) { openFloor(); Viewport.view(n); }

function renderHud() {
  const o = Viewport.opts;
  const B = (ic, tip, on, act) => `<button class="${on ? "on" : ""}" title="${tip}" data-hud="${act}">${icon(ic)}</button>`;
  $("#hud").innerHTML = B("fit", "Zoom All", false, "v:fit") + B("iso", "Isometric", false, "v:iso")
    + B("top", "Top", false, "v:top") + B("front", "Front", false, "v:front") + B("right", "Right", false, "v:right")
    + `<span class="sep"></span>`
    + B("shaded", "Shaded", o.display === "shaded", "d:shaded") + B("mesh", "Mesh", o.display === "mesh", "d:mesh")
    + B("wire", "Wireframe", o.display === "wire", "d:wire")
    + `<span class="sep"></span>`
    + B("stress", "Stress", o.result === "stress", "r:stress") + B("disp", "Displacement", o.result === "disp", "r:disp")
    + B("none", "รูปทรง", o.result === "none", "r:none")
    + `<span class="sep"></span>`
    + B("pressure", "แสดง Load", o.loads, "t:loads") + B("fixed", "แสดง Constraint", o.cons, "t:cons")
    + B("walls", "แสดงผนังกระบะ", o.walls, "t:walls");
  $$("#hud button").forEach(b => b.onclick = () => {
    const [k, v] = b.dataset.hud.split(":");
    if (k === "v") Viewport.view(v);
    else if (k === "d") setVp({ display: v });
    else if (k === "r") setVp({ result: v });
    else if (k === "t") setVp({ [v]: !Viewport.opts[v] });
  });
}

function renderViewport() {
  const ev = S.eval, b = S.body;
  Viewport.setModel({
    L: +b.len_mm, W: +b.wid_mm, H: +b.ht_mm, span: +ev.span, thk: +ev.thk,
    stressHi: ev.stress_hi, stressLo: ev.stress_lo, deflHi: ev.defl_hi, allow: ev.allow,
  });
  $("#resultBox").innerHTML = `<h4>${esc(studyName(ev.thk, ev.span))}</h4><dl>
      <dt>Pressure</dt><dd>${f(S.load.selected.p_design, 5)} MPa</dd>
      <dt>Stress</dt><dd>${fi(ev.stress_lo)}–${fi(ev.stress_hi)} MPa</dd>
      <dt>เกณฑ์</dt><dd>${fi(ev.allow)} MPa</dd>
      <dt>Displacement</dt><dd>${f(ev.defl_lo, 1)}–${f(ev.defl_hi, 1)} mm</dd>
      <dt>FoS</dt><dd>${f(ev.fos_lo, 2)}–${f(ev.fos_hi, 2)}</dd></dl>
    <div class="vd ${ev.verdict}">${esc(ev.label)}</div>`;
  $("#vpNote").textContent = "ภาพประมาณจากคำนวณมือ ไม่ใช่ผล FEA · ลากเพื่อหมุน · คลิกขวา/Shift+ลากเพื่อเลื่อน · ล้อเมาส์ซูม";
}

function renderStatus() {
  const ev = S.eval;
  const short = { pass: "ผ่านเกณฑ์", marginal: "ก้ำกึ่ง", fail: "เกินเกณฑ์" }[ev.verdict];
  const q = feaCtx() ? FEA.status() : null;
  // หน้า FEA: แถบสถานะเป็นของแบบ FEA บนจอ · ส่วน Simulation เดิม: ผลคำนวณมือ (บอกชัดว่าเป็นคำนวณมือ)
  if (q) $("#statusbar").innerHTML = `<span class="prompt">${esc(cmd ? cmdPrompt() : IDLE_PROMPT)}</span>
    <span class="cell hide-sm">${esc(q.kind)}</span>
    <span class="cell hide-sm">บรรทุก ${esc(q.payload)} กก.</span>
    ${q.sf ? `<span class="cell hide-sm">ค่าความปลอดภัยต่ำสุด ${esc(q.sf)}</span>` : ""}
    <span class="cell ${q.cls === "marginal" ? "marginal" : q.cls}">FEA: ${esc(q.label)}${q.pending ? ` · ยังตรวจไม่ครบ ${q.pending} ข้อ` : ""}</span>
    <span class="cell">mm-N-MPa</span>`;
  else $("#statusbar").innerHTML = `<span class="prompt">${esc(cmd ? cmdPrompt() : IDLE_PROMPT)}</span>
    <span class="cell hide-sm">Heat ${S.heat_count}${S.lowest ? ` · YS ต่ำสุด ${S.lowest.ys}` : ""}</span>
    <span class="cell hide-sm">P ${f(S.load.selected.p_design, 5)} MPa</span>
    <span class="cell hide-sm">t ${ev.thk} / @${ev.span}</span>
    <span class="cell ${ev.verdict}" title="ค่าประมาณจากสูตรคำนวณมือของแผ่นพื้น ไม่ใช่ผล FEA">คำนวณมือ: ${short}</span>
    <span class="cell hide-sm zw ${zwState().tag}" title="${esc(zwState().text)}">ZW3D ${esc(zwState().short)}</span>
    <span class="cell">mm-N-MPa</span>`;
  const fs = feaCtx() && FEA.st.spec;       // งาน FEA เปิดอยู่: แสดงชื่อแบบที่กำลังวิเคราะห์
  $("#docTitle").innerHTML = fs
    ? `<b>${esc(fs.name || "RRS FEA")}</b> <span>· วิเคราะห์โครงสร้าง · RRS CAE</span>`
    : `<b>${esc(studyName(ev.thk, ev.span))}</b> <span>· ${esc(S.body.name || "")} · RRS CAE Simulation</span>`;
  $("#dbState").textContent = `รุ่น ${S.version || "?"} · ฐานข้อมูลในเครื่อง · ${S.heat_count} Heat · ${STUDIES.length} Study`;
  $("#dbState").title = "คลิกเพื่อดูรุ่นโปรแกรม ที่เก็บข้อมูล และสำรองข้อมูล";
  $("#dbState").onclick = () => Sys.open("version");
  document.title = `${fs ? fs.name || "โครงสร้าง FEA" : studyName(ev.thk, ev.span)} — RRS CAE`;
}

function renderAll() {
  if (!S) return;
  renderRibbon();
  if (!cmd) renderManager();
  renderDocs();
  renderViewport();
  renderStatus();
}

/* ========================= หน้าต่าง / ธีม ========================= */
function theme() { return store.get("theme", "auto"); }
function setTheme(t) {
  store.set("theme", t);
  if (t === "auto") document.documentElement.removeAttribute("data-theme");
  else document.documentElement.setAttribute("data-theme", t);
  Viewport.redraw(); renderRibbon();
}
function toggleManager() {
  const m = $("#main");
  if (innerWidth <= 760) m.classList.toggle("mgr-open");
  else m.classList.toggle("no-mgr");
  setTimeout(() => Viewport.redraw(), 50);
}
function openDrawerOnMobile() { if (innerWidth <= 760) $("#main").classList.add("mgr-open"); }
function closeDrawerOnMobile() { if (innerWidth <= 760 && !cmd) $("#main").classList.remove("mgr-open"); }
function toggleOutput(remember = true) {
  const o = $("#output"); o.classList.toggle("min");
  $("#toggleOut").textContent = o.classList.contains("min") ? "▴" : "▾";
  if (remember !== false) store.set("outmin", o.classList.contains("min") ? "1" : "0");
  window.dispatchEvent(new Event("resize"));       // พื้นที่ภาพ 3 มิติเปลี่ยนขนาด ต้องวาดใหม่
}

/* กล่องถามแบบมีหลายคำตอบ: คืนค่าของปุ่มที่กด ("" = ยกเลิก / กด Esc) */
function ask({ title, text, buttons }) {
  return new Promise(res => {
    const d = document.createElement("dialog");
    d.className = "ask";
    d.innerHTML = `<h3>${esc(title)}</h3><p>${esc(text)}</p><div class="ask-btns">${buttons.map(([v, l, c]) =>
      `<button class="btn ${c === "primary" ? "" : "ghost"}" data-v="${esc(v)}">${esc(l)}</button>`).join("")}</div>`;
    document.body.appendChild(d);
    const done = v => { d.close(); d.remove(); res(v); };
    $$("button", d).forEach(b => b.onclick = () => done(b.dataset.v));
    d.addEventListener("cancel", e => { e.preventDefault(); done(""); });
    d.showModal();
  });
}

async function shutdown() {
  if (!confirm("ปิดโปรแกรม RRS CAE?\nข้อมูลที่บันทึกแล้วยังอยู่ครบ เปิดใหม่ได้จากไอคอนโปรแกรม")) return;
  try { await post("/api/shutdown"); } catch (e) { toast(e.message); return; }
  document.body.innerHTML = `<div class="closed"><h1>ปิดโปรแกรม RRS CAE แล้ว</h1>
    <p>ปิดแท็บนี้ได้เลย · เปิดใหม่ได้จากไอคอนโปรแกรม</p></div>`;
}

function fileMenu() {
  const m = $("#fileMenu"), r = $("#fileBtn").getBoundingClientRect();
  if (!m.hidden) { m.hidden = true; return; }
  const items = [
    ["study", "Study ใหม่", () => openCmd("study")],
    ["import", "นำเข้าใบเซอร์ PDF", () => openCmd("import")],
    ["add", "เพิ่มใบเซอร์ด้วยมือ", () => openCmd("cert", {})],
    ["export", "ส่งออกทั้งชุด", () => openCmd("export")],
    null,
    ["export", "ส่งออกงาน FEA เป็นไฟล์เดียว (ส่งให้เครื่องอื่น)", () => FEA.jobExport()],
    ["import", "นำเข้างาน FEA จากไฟล์", () => FEA.jobImportPick()],
    null,
    ["sheet", "ดาวน์โหลด study_setup.md", dl("/api/export/setup")],
    ["csv", "ดาวน์โหลด loadcase.json", dl("/api/export/loadcase")],
    ["csv", "ดาวน์โหลด material.csv", dl("/api/export/material")],
    ["csv", "ดาวน์โหลด traceability.csv", dl("/api/export/trace")],
    ["csv", "ดาวน์โหลด mill_certs.csv", dl("/api/export/certs")],
    null,
    ["refresh", "โหลดข้อมูลใหม่", () => refresh().then(() => log("โหลดข้อมูลใหม่แล้ว"))],
    null,
    ["export", "สำรองข้อมูล", () => Sys.open("backup")],
    ["import", "กู้คืนหรือย้ายข้อมูล", () => Sys.open("restore")],
    ["help", "รุ่นโปรแกรมและอัปเดต", () => Sys.open("version")],
    null,
    ["help", "คู่มือการใช้งาน", () => openHelp()],
    ["help", "เกี่ยวกับโปรแกรม", () => openHelp("about")],
    null,
    ["power", "ปิดโปรแกรม", shutdown],
  ];
  m.innerHTML = items.map((it, i) => it ? `<button data-i="${i}">${icon(it[0])}${esc(it[1])}</button>` : "<hr>").join("");
  m.style.left = r.left + "px"; m.style.top = r.bottom + "px"; m.hidden = false;
  $$("button", m).forEach(b => b.onclick = () => { m.hidden = true; items[+b.dataset.i][2](); });
}

function bindChrome() {
  $("#fileBtn").onclick = e => { e.stopPropagation(); fileMenu(); };
  document.addEventListener("click", e => { if (!e.target.closest("#fileMenu")) $("#fileMenu").hidden = true; });
  $("#qat").innerHTML = [
    ["menu", "Manager", toggleManager],
    ["study", "Study ใหม่", () => openCmd("study")],
    ["export", "ส่งออกทั้งชุด", () => openCmd("export")],
    ["refresh", "โหลดข้อมูลใหม่", () => refresh()],
    ["help", "คู่มือการใช้งาน (F1)", () => openHelp()],
  ].map(([ic, t], i) => `<button title="${t}" data-q="${i}">${icon(ic)}</button>`).join("");
  $("#qat button").title = "เปิด/ซ่อนแผงซ้าย";
  const qa = [toggleManager, () => openCmd("study"), () => openCmd("export"), () => refresh(), () => openHelp()];
  $$("#qat button").forEach(b => b.onclick = () => qa[+b.dataset.q]());
  $(".workspace").addEventListener("pointerdown", () => $("#main").classList.remove("mgr-open"));
  $("#clearLog").onclick = () => { $("#log").innerHTML = ""; };
  $("#toggleOut").onclick = () => toggleOutput();

  // ปรับความสูงช่องข้อความ: ลากแถบหัว "ข้อความ" ขึ้นลง · ลากลงสุดหรือดับเบิลคลิก = ย่อ · จำขนาดไว้ใช้ครั้งหน้า
  const oh = $(".output-head"), out = $("#output"), logBody = $("#log");
  const setOutH = h => document.documentElement.style.setProperty("--out-h", h + "px");
  const savedH = parseInt(store.get("outh", ""), 10);
  if (savedH >= 20) setOutH(Math.min(savedH, Math.round(innerHeight * 0.6)));
  // ผู้ใช้ยังไม่เคยเลือกเอง: จอเตี้ย (โน้ตบุ๊ก 1366×768) ย่อช่องข้อความไว้ก่อน ให้เห็นผลกับภาพ 3 มิติพร้อมกัน
  const om = store.get("outmin", "");
  if (om === "1" || (om === "" && innerHeight < 800)) toggleOutput(false);
  oh.title = "ลากขึ้นลงเพื่อปรับความสูง · ดับเบิลคลิกเพื่อย่อ/ขยาย";
  oh.addEventListener("pointerdown", e => {
    if (e.target.closest("button")) return;
    oh.setPointerCapture(e.pointerId);
    const y0 = e.clientY, h0 = out.classList.contains("min") ? 0 : logBody.offsetHeight;
    let moved = false;
    const move = ev => {
      if (Math.abs(ev.clientY - y0) > 3) moved = true;
      if (!moved) return;
      const h = Math.max(0, Math.min(innerHeight * 0.6, h0 + (y0 - ev.clientY)));
      if (h < 20) { if (!out.classList.contains("min")) toggleOutput(); return; }
      if (out.classList.contains("min")) toggleOutput();
      setOutH(Math.round(h));
    };
    const up = () => {
      oh.removeEventListener("pointermove", move); oh.removeEventListener("pointerup", up);
      if (!moved) return;
      if (!out.classList.contains("min")) store.set("outh", String(logBody.offsetHeight));
      window.dispatchEvent(new Event("resize"));
    };
    oh.addEventListener("pointermove", move); oh.addEventListener("pointerup", up);
  });
  oh.addEventListener("dblclick", e => { if (!e.target.closest("button")) toggleOutput(); });
  $("#toggleOut").title = "ย่อ/ขยายช่องข้อความ";

  // ปรับความกว้าง Manager
  const sp = $("#splitter");
  sp.addEventListener("pointerdown", e => {
    sp.setPointerCapture(e.pointerId);
    const move = ev => {
      const w = Math.max(220, Math.min(560, ev.clientX));
      document.documentElement.style.setProperty("--mgr-w", w + "px");
    };
    const up = () => { sp.removeEventListener("pointermove", move); sp.removeEventListener("pointerup", up); Viewport.redraw(); };
    sp.addEventListener("pointermove", move); sp.addEventListener("pointerup", up);
  });

  document.addEventListener("keydown", e => {
    if (e.key === "F1") { e.preventDefault(); openHelp(); return; }
    if (e.key === "Escape") {
      if (!$("#fileMenu").hidden) { $("#fileMenu").hidden = true; return; }
      if (document.querySelector("dialog[open]")) return;   // กล่องถามเปิดอยู่: Esc เป็นของกล่องนั้น
      // เปิดกล่องถามหลังจบเหตุการณ์ปุ่มนี้ — ถ้าเปิดทันที Esc ครั้งเดียวกันจะปิดกล่องที่เพิ่งเปิด (เท่ากับตอบ "กลับไปที่ฟอร์ม" โดยไม่เห็นกล่อง)
      if (cmd) { e.preventDefault(); setTimeout(closeCmdAsk, 0); }
      else $("#main").classList.remove("mgr-open");
    }
    if (e.target.matches("input,select,textarea")) return;
    // รุ่น 2.70: Ctrl+F (ค้นหาของเบราว์เซอร์) และ F ขณะอยู่หน้าอื่น ไม่พาไปหน้า 3D ชุดเก่า
    if ((e.key === "f" || e.key === "F") && !e.ctrlKey && !e.metaKey && !e.altKey && typeof activeDoc !== "undefined" && activeDoc === "3d" && floorOpen) view("fit");
  });
}

/* รุ่น 2.69: บอกเซิร์ฟเวอร์เป็นระยะว่าหน้านี้ยังเปิดอยู่ — เปิดโปรแกรมซ้ำจะไม่เปิดแท็บใหม่ซ้อน แต่ให้แท็บนี้บอกผู้ใช้ว่าอยู่ตรงไหน */
(function alive() {
  const tab = Math.random().toString(36).slice(2, 12), title0 = document.title;
  let seen = null, flash = null, miss = 0;
  const ping = () => fetch(`/api/alive?tab=${tab}`).then(r => r.json()).then(j => {
    if (seen != null && j.raise > seen) {
      try { window.focus(); } catch (e) { /* เบราว์เซอร์ไม่ยอม */ }
      toast("เปิดโปรแกรมซ้ำ — RRS CAE เปิดอยู่แล้วที่แท็บนี้ จึงไม่เปิดแท็บใหม่", 8000);
      clearTimeout(flash); document.title = "● " + title0.replace(/^● /, "");
      flash = setTimeout(() => { document.title = document.title.replace(/^● /, ""); }, 20000);
    }
    seen = j.raise;
    miss = 0;
    const off = document.getElementById("offbar");
    if (off) off.remove();
  }).catch(() => {
    // รุ่น 2.70: ติดต่อเซิร์ฟเวอร์ไม่ได้สองครั้งติด = บอกผู้ใช้ด้วยแถบค้างบนจอ (หายเองเมื่อกลับมาติดต่อได้)
    if (++miss < 2 || document.getElementById("offbar")) return;
    const d = document.createElement("div");
    d.id = "offbar"; d.className = "offbar"; d.setAttribute("role", "alert");
    d.textContent = "ขาดการเชื่อมต่อกับโปรแกรม RRS CAE — ค่าที่กรอกหลังจากนี้จะยังไม่ถูกบันทึก เปิดโปรแกรมใหม่จากไอคอน แล้วหน้านี้จะกลับมาใช้ได้เอง";
    document.body.appendChild(d);
  });
  ping(); setInterval(ping, 4000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) ping(); });
  window.addEventListener("pagehide", () => { try { navigator.sendBeacon(`/api/alive?tab=${tab}&bye=1`); } catch (e) { /* ไม่มี */ } });
})();

/* ============================ เริ่มทำงาน ============================ */
(function start() {
  const t = theme();
  if (t !== "auto") document.documentElement.setAttribute("data-theme", t);
  Viewport.init($("#vpCanvas"), { legend: $("#legend"), probe: $("#probe") });
  try { const o = JSON.parse(store.get("vp", "null")); if (o) Viewport.set(o); } catch (e) { /* ค่าเสีย */ }
  bindChrome();
  renderHud();
  prompt_(IDLE_PROMPT);
  refresh().then(() => FEA.init()).then(() => {
    feaReady = true;
    openDoc("fea");
    Sys.boot();
    if (!S.heat_count) log("ทะเบียนใบเซอร์ว่าง — ถ้ามีข้อมูลจากเครื่องอื่นหรือรุ่นเก่า ย้ายมาได้ที่เมนู ไฟล์ › กู้คืนหรือย้ายข้อมูล (การวิเคราะห์ FEA ใช้ได้ตามปกติ)", "w");
    log(`เชื่อมต่อฐานข้อมูลแล้ว · ${S.heat_count} Heat · ${STUDIES.length} Study`, "o");
    const bad = HEATS.filter(h => h.ce_check.ok === false || h.spec_check.ok === false);
    if (bad.length) log(`มี ${bad.length} Heat ที่ต้องตรวจ: ${bad.map(h => h.heat_no).join(", ")}`, "w");
  }).catch(e => {
    log(`เชื่อมต่อเซิร์ฟเวอร์ไม่ได้ — ${e.message} · ตรวจว่ารันโปรแกรมอยู่หรือไม่`, "e");
    prompt_("เชื่อมต่อเซิร์ฟเวอร์ไม่ได้");
  });
})();
