"use strict";
/* RRS FEA — หน้าจอวิเคราะห์โครงสร้างกระบะด้วยตัวแก้ของ RRS เอง
 *
 * กรอกค่าในฟอร์ม (Manager) → ✓ → เซิร์ฟเวอร์สร้าง Mesh แก้สมการ และตัดสินผล → แสดงภาพ 3 มิติกับตารางตรวจ
 * โหลดก่อน app.js: ตัวช่วย ($, esc, f, get, post, icon, fld, sec …) ถูกเรียกตอนใช้งาน จึงอ้างถึงได้
 */
const FEA = (() => {
  const st = {
    spec: null, res: null, id: null, models: [], mats: {}, vehicles: [], grades: ["SS400"], busy: false, dirty: false,
    cap: null, adv: null, ccx: null, ccxInfo: null, work: "", imp: null,
    view: { case: "__env", mode: "util", amp: 1, yaw: -0.65, el: 0.55, zf: 1, pan: [0, 0], xray: false, mesh: false,
            hide: {}, anim: false },
  };
  const ENV = "__env";
  const GL = { floor: "แผ่นพื้น", cross: "คานขวาง", rail: "คานยาว", edge: "คานขอบ", side: "ฝาข้าง", front: "หน้าโปร",
               top: "ขอบบนฝา", post: "เสาฝา", cyl: "คานรับกระบอก", drawbar: "คันลาก", spine: "คานกลาง", inner: "คานยาวคู่ใน", lower: "คานขวางล่าง", rib: "กระดูกพื้นตามยาว",
               box_skin: "แผ่นผนังตู้", box_post: "เสาผนังตู้", box_top: "ขอบบนผนังตู้" };
  const BOX_SHEAR = { skin: "เสา + ขอบบน + แผ่นผนัง (ตัดสินที่เสา + ขอบบน · แสดงขอบเขตแผ่นผนังช่วยรับ)",
                      frame: "เสา + ขอบบน อย่างเดียว (ไม่คิดแผ่นผนัง)", none: "คิดเป็นน้ำหนักอย่างเดียว (ผนังไม่ช่วยรับแรง)" };
  const KIND = { dump: "กระบะดั้มพ์", flat: "กระบะพื้นเรียบ", trailer: "หางลาก" };
  const STL = { pass: "ผ่าน", marginal: "ก้ำกึ่ง", fail: "ไม่ผ่าน", info: "ข้อมูล" };
  // สถานะงาน (2.20): ยังไม่ผลิต = แก้แบบได้ · ผลิตแล้ว = เสริมได้อย่างเดียว · ไม่มีค่า = ยังไม่ตอบ (โปรแกรมไม่เดาให้)
  const STAGE = { new: "งานใหม่ ยังไม่ผลิต", built: "คันที่ผลิตแล้ว" };
  const SUP = { rest: "นั่งบนเฟรมล่าง/จุดยึด", lift: "บานพับท้าย + หัวกระบอก", tow: "หัวลาก + ชุดเพลา" };
  const tagc = s => (s === "marginal" ? "warn" : s || "info");
  const tag = s => `<span class="tag ${tagc(s)}">${STL[s] || "ยังไม่วิเคราะห์"}</span>`;
  const n0 = v => (v == null || !isFinite(v) ? "—" : Math.round(v).toLocaleString("en-US"));
  // ค่าความปลอดภัยที่แสดง: ปัดลงเสมอ (ค่าที่ใช้ตัดสินไม่ปัดขึ้น) — เดิม 1.496 แสดงเป็น "1.50" ทั้งที่ไม่ผ่านเกณฑ์ 1.5
  const sf2 = v => (v == null || v === "" || !isFinite(v) ? "—" : (Math.floor(+v * 100 + 1e-9) / 100).toFixed(2));
  // น้ำหนักที่ยอมให้: ปัดลงทีละ 10 กก. เหมือนการ์ดสรุป (ค่าที่ยอมให้ไม่ปัดขึ้น)
  const fl10 = v => (v == null || !isFinite(v) ? "—" : (Math.floor(v / 10) * 10).toLocaleString("en-US"));
  const govTxt = g => (g === "defl" ? "พื้นยุบ" : "ความเค้นของแผ่นพื้น");
  // ร้อยละเทียบเกณฑ์ออกแบบ: ผ่าน/ก้ำกึ่งปัดลง เกินเกณฑ์ปัดขึ้น — 99.9 % ที่ผ่านไม่แสดงเป็น 100 % (ตรงกับ body.pct)
  const upct = u => (u > 1 ? Math.ceil(u * 100 - 1e-9) : Math.floor(u * 100 + 1e-9));
  // ระยะยุบที่จุดยุบมากสุด: แผ่นพื้นยุบมาก = ช่วง [ขอบแผ่นยึดแน่น, เลื่อนได้] · ปรับเทียบขอบแผ่นแล้ว = ค่าของขอบที่ปรับเทียบ
  const EDGE = { held: "ขอบแผ่นยึดแน่น", free: "ขอบแผ่นเลื่อนได้" };
  function dzTxt(rng, v, mode, judged) {
    if (!rng) return `${f(v, 2)} มม.`;
    const lo = Math.min(...rng), hi = Math.max(...rng);
    if (mode && EDGE[mode]) return `<b>คาด ${f(v, 1)} มม.</b><br><small>${EDGE[mode]} (ปรับเทียบแล้ว) · ช่วงทั้งสองแบบ ${f(lo, 1)}–${f(hi, 1)} มม.</small>`;
    return `<b>คาด ${f(lo, 1)}–${f(hi, 1)} มม.</b><br><small>ขอบแผ่นยึดแน่น–เลื่อนได้${judged ? ` · ใช้ตัดสินค่าบน ${f(v, 2)} มม.` : ""}</small>`;
  }
  // ส่วนที่ไม่อยู่ในโมเดล: วางที่ไหน ช่วง x และศูนย์ถ่วงจากใบชั่ง (ชื่อทั่วไปซ้ำกับหัวแถว จึงบอกที่วางแทน)
  const extraTxt = e => `${n0(e.kg)} กก. ${/ส่วนที่ไม่อยู่ในโมเดล/.test(e.label || "") ? (e.at_label || "") : e.label}`
    + `${e.x0 != null ? ` x ${n0(e.x0)}–${n0(e.x1)} มม.` : ""}${e.cx != null ? ` ศูนย์ถ่วง x=${n0(e.cx)} มม. (จากใบชั่ง)` : ""}`;
  const gp = (o, p) => p.split(".").reduce((a, k) => (a == null ? a : a[k]), o);
  function setp(o, p, v) {
    const ks = p.split(".");
    let a = o;
    ks.slice(0, -1).forEach(k => { if (typeof a[k] !== "object" || a[k] === null) a[k] = {}; a = a[k]; });
    a[ks[ks.length - 1]] = v;
  }
  // touched = มีค่าที่ผู้ใช้กรอก/นำเข้า/แก้ไว้ ซึ่งยังไม่ได้บันทึกลงทะเบียนแบบ (ใช้ถามก่อนเปิดแบบอื่นทับ)
  // รุ่น 2.71: แบบร่างแยกต่อแท็บ — เดิมทุกแท็บเขียนทับที่เก็บเดียวกัน เปิดสองแท็บแล้วโหลดหน้าใหม่ได้งานของอีกแท็บ
  // แต่ละแท็บมีรหัสของตัวเอง (จำไว้ใน sessionStorage จึงอยู่ข้ามการโหลดหน้าใหม่) และจองชื่อไว้ด้วย Web Locks ตลอดอายุหน้า
  // แบบร่างเก็บที่ rrs.fea.cur.<รหัสแท็บ> · แท็บใหม่รับช่วงแบบร่างล่าสุดที่ไม่มีแท็บไหนถืออยู่ (งานค้างจากแท็บ/ครั้งก่อน)
  const DRAFT = "rrs.fea.cur";
  const DRAFT_DAYS = 30;                                     // แบบร่างที่ไม่มีแท็บถือและเก่ากว่านี้ ลบทิ้ง
  const tab = { id: null, how: "" };
  const draftKey = () => (tab.id ? DRAFT + "." + tab.id : DRAFT);
  const lsGet = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* โหมดส่วนตัว */ } };
  const lsDel = k => { try { localStorage.removeItem(k); } catch (e) { /* ไม่มีที่เก็บ */ } };
  const draftKeys = () => { try { return Object.keys(localStorage).filter(k => k === DRAFT || k.startsWith(DRAFT + ".")); } catch (e) { return []; } };
  const draftAt = v => { try { const o = JSON.parse(v); return o && o.spec ? (+o.at || 1) : 0; } catch (e) { return 0; } };
  async function claimTab() {
    const L = navigator.locks, newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
    let sid = null;
    try { sid = sessionStorage.getItem("rrs.tab"); } catch (e) { /* ไม่มีที่เก็บ */ }
    const remember = () => { try { sessionStorage.setItem("rrs.tab", tab.id); } catch (e) { /* ไม่มีที่เก็บ */ } };
    const newest = keys => keys.map(k => [k, lsGet(k)]).map(([k, v]) => [k, v, draftAt(v)]).filter(x => x[2] > 0).sort((a, b) => b[2] - a[2])[0];
    if (!L || !L.request || !L.query) {                      // เบราว์เซอร์เก่า: รู้ไม่ได้ว่าแท็บไหนยังเปิด — แท็บใหม่เริ่มจากสำเนาของแบบร่างล่าสุด
      if (sid) { tab.id = sid; tab.how = "same"; return; }
      const top = newest(draftKeys());
      tab.id = newId(); remember();
      if (top) { lsSet(draftKey(), top[1]); tab.how = "copy"; }
      return;
    }
    // จองชื่อแท็บ: ได้ = ไม่มีหน้าอื่นใช้รหัสนี้อยู่ (ถือไว้จนปิดหน้า) · ไม่ได้ = มีแท็บอื่นถืออยู่
    const hold = id => new Promise(res => {
      L.request("rrs.tab." + id, { ifAvailable: true }, lock => { res(!!lock); return lock ? new Promise(() => {}) : undefined; }).catch(() => res(false));
    });
    let dup = null;
    if (sid) {
      let ok = false;
      for (let i = 0; i < 4 && !ok; i++) {                   // โหลดหน้าใหม่: หน้าก่อนอาจยังคืนชื่อไม่ทัน รอสั้น ๆ ก่อนสรุป
        ok = await hold(sid);
        if (!ok) await new Promise(r => setTimeout(r, 250));
      }
      if (ok) { tab.id = sid; tab.how = "same"; return; }
      dup = sid;                                             // แท็บนี้ทำซ้ำมาจากแท็บที่ยังเปิดอยู่
    }
    tab.id = newId();
    await hold(tab.id);
    remember();
    if (dup) {
      const v = lsGet(DRAFT + "." + dup);
      if (v) lsSet(draftKey(), v);
      tab.how = "dup";
      return;
    }
    await L.request("rrs.tab.adopt", async () => {           // ทีละแท็บ: ไม่ให้สองแท็บรับช่วงแบบร่างเดียวกัน
      const held = new Set(((await L.query()).held || []).map(l => l.name));
      const free = draftKeys().filter(k => k === DRAFT || !held.has("rrs.tab." + k.slice(DRAFT.length + 1)));
      const top = newest(free);
      if (top) { lsSet(draftKey(), top[1]); lsDel(top[0]); tab.how = "adopt"; }
      else tab.how = draftKeys().some(k => k !== draftKey()) ? "fresh" : "";
      const old = Date.now() - DRAFT_DAYS * 864e5;
      for (const k of free) {
        if (top && k === top[0]) continue;
        const at = draftAt(lsGet(k));
        if (at < old) lsDel(k);                              // อ่านไม่ได้ (0) หรือเก่าเกิน
      }
    });
  }
  const keep = () => lsSet(draftKey(), JSON.stringify({ id: st.id, spec: st.spec, touched: !!st.touched, at: Date.now(),
    name: st.id ? ((st.models || []).find(m => m.id === st.id) || {}).name ?? null : null }));

  /* ---------------------------- โหลดข้อมูล ---------------------------- */
  async function loadDefaults(kind, replace = true) {
    const r = await get(`/api/fea/defaults?kind=${kind}`);
    st.mats = r.materials; st.vehicles = r.vehicles; st.grades = r.stock_grades || st.grades;
    st.stockList = r.stock || st.stockList;
    if (replace) { st.spec = r.spec; st.id = null; st.res = null; st.dirty = true; st.touched = false; st.wo = st.cap = st.adv = st.ccx = st.meas = st.mount = null; keep(); unpick(); }
  }
  async function loadModels() {
    st.models = (await get("/api/fea/models")).models;
    st.revList = (await get("/api/fea/revs")).revs;          // ทุกฉบับของทุกแบบ (ย่อ) สำหรับรายการเลือกเทียบ
    st.revRows = {}; st.evRows = {}; st.cmp = null; st.cmpSel = null;
    if (st.revOpen && st.models.some(m => m.id === st.revOpen)) {      // ประวัติที่เปิดค้างอยู่: โหลดใหม่ด้วย ไม่ค้างที่ "กำลังโหลดประวัติ…" หลังบันทึกฉบับใหม่
      const id = st.revOpen;
      try { st.evRows[id] = (await get(`/api/fea/events?id=${id}`)).events; st.revRows[id] = (await get(`/api/fea/revs?id=${id}`)).revs; } catch (e) { /* กดเปิดประวัติอีกครั้งได้ */ }
    }
  }
  async function init() {
    let cur = null;
    try { await claimTab(); } catch (e) { /* จองชื่อแท็บไม่ได้: ใช้ที่เก็บแบบร่างร่วมเหมือนเดิม */ }
    try { cur = JSON.parse(lsGet(draftKey()) || "null"); } catch (e) { /* ค่าเสีย */ }
    if (cur && !(cur.spec && typeof cur.spec === "object" && KIND[cur.spec.kind] && cur.spec.floor && typeof cur.spec.floor === "object")) {
      if (cur.spec) log("ค่าแบบที่ค้างไว้ในเบราว์เซอร์อ่านไม่ได้ — เริ่มจากแบบตัวอย่างแทน", "w");
      cur = null; lsDel(draftKey());
    }
    if (tab.how === "dup") log("แท็บนี้ทำซ้ำมาจากแท็บที่ยังเปิดอยู่ — เริ่มจากสำเนาของแบบบนจอแท็บนั้น จากนี้แต่ละแท็บเก็บแบบร่างของตัวเอง แก้แยกกัน");
    else if (tab.how === "fresh") log("มีแท็บอื่นของโปรแกรมเปิดอยู่ — แท็บนี้เริ่มจากแบบตัวอย่าง แต่ละแท็บเก็บแบบร่างของตัวเอง ไม่ทับกัน (แบบที่บันทึกลงทะเบียนเห็นร่วมกันทุกแท็บ)");
    await loadDefaults((cur && cur.spec && cur.spec.kind) || "dump", !(cur && cur.spec));
    if (cur && cur.spec) { st.spec = cur.spec; st.id = cur.id || null; st.dirty = true; st.touched = cur.touched !== false; }
    await loadModels();
    // รุ่น 2.70: เลขแบบที่ค้างในเบราว์เซอร์อาจไม่ใช่แบบเดิมแล้ว (กู้คืนข้อมูลสำรอง ย้ายเครื่อง ลบแบบ) — ไม่ตรวจ = "บันทึกผล" เขียนฉบับใหม่ทับแบบของคนอื่น
    if (st.id) {
      const m = st.models.find(x => x.id === st.id);
      if (!m || m.kind !== st.spec.kind || (cur.name != null && m.name !== cur.name)) {
        st.id = null; st.touched = true; keep();
        log("แบบที่ค้างไว้จากครั้งก่อนไม่ตรงกับแบบในทะเบียนของเครื่องนี้แล้ว — เปิดต่อเป็นแบบที่ยังไม่ได้บันทึก (กดบันทึกผลจะได้แบบใหม่ ไม่ทับของเดิม)", "w");
      }
    }
    await loadLib();
  }
  // รุ่น 2.57: คลังชุดยกและคลังกระบอกของเครื่องนี้ (โหลดไม่ได้ = คลังว่าง ฟอร์มยังใช้ได้ตามปกติ)
  async function loadLib() {
    try { const r = await get("/api/fea/lib"); st.lib = { kits: r.kits || [], cyls: r.cyls || [] }; }
    catch (e) { st.lib = st.lib || { kits: [], cyls: [] }; }
  }
  /* ก่อนเปิดแบบอื่นทับแบบบนจอ: ถ้ามีค่าที่ยังไม่ได้บันทึก ต้องถามก่อน — คืน true = ไปต่อได้ */
  const working = () => !!(st.busy || st.work);
  const WAIT_TXT = "กำลังคำนวณอยู่ — รอให้เสร็จก่อน";
  // ฟอร์มกำหนดค่าที่เปิดอยู่มีค่าที่พิมพ์แล้วแต่ยังไม่ได้กด ✓ หรือไม่ (ช่องที่กรอกผิดนับว่ามี)
  function formTyped() {
    const fb = formBody();
    if (!fb || !st.spec) return false;
    try { const c = collect(fb); return c.errs.length > 0 || specSig(c.s) !== specSig(st.spec); }
    catch (e) { return true; }
  }
  async function leaveOk(what) {
    if (working()) { toast(WAIT_TXT, 4000); return false; }
    if (!st.spec || (!st.touched && !formTyped())) return true;
    const a = await ask({
      title: "แบบที่ทำอยู่ยังไม่ได้บันทึก",
      text: `"${st.spec.name || KIND[st.spec.kind]}" มีค่าที่กรอกหรือแก้ไว้ ซึ่งยังไม่ได้บันทึกลงทะเบียนแบบ — ถ้า${what} ค่าเหล่านี้จะหายไป`,
      buttons: [["save", "บันทึกก่อน แล้วไปต่อ", "primary"], ["drop", "ไม่บันทึก ไปต่อเลย"], ["", "ยกเลิก"]],
    });
    if (a === "save") return await go(true);
    return a === "drop";
  }
  async function newModel(kind) {
    if (!(await leaveOk(`เริ่ม${KIND[kind]}แบบใหม่`))) return;
    if (formBody()) closeCmd();
    await loadDefaults(kind);
    openDoc("fea"); openCmd("feaspec");
    log(`แบบใหม่: ${KIND[kind]} — แก้ค่าตามแบบจริงแล้วกด ✓ เพื่อวิเคราะห์`, "o");
  }
  async function openModel(id, rev = 0) {
    // รุ่น 2.70: ถามเสมอ — เดิมกด "เปิด" ที่แบบซึ่งเปิดอยู่แล้ว ฉบับที่บันทึกไว้ถูกโหลดทับค่าที่แก้ไว้โดยไม่ถาม
    if (!(await leaveOk(id === st.id && !rev ? "โหลดฉบับที่บันทึกไว้ทับค่าบนจอ" : "เปิดแบบอื่นจากทะเบียน"))) return;
    if (formBody()) closeCmd();
    const r = await get(`/api/fea/model?id=${id}${rev ? `&rev=${rev}` : ""}`);
    st.spec = r.spec; st.id = r.id; st.res = null; st.dirty = false; st.touched = !!r.opened_rev; st.wo = st.cap = st.adv = st.ccx = st.meas = st.mount = null; keep();
    unpick();
    if (r.opened_rev) log(`เปิดฉบับเก่า R${r.opened_rev} ของ "${r.name}" (ฉบับล่าสุดคือ R${r.rev}) — ถ้ากดบันทึกผล จะเป็นฉบับใหม่ R${r.rev + 1} โดยฉบับเดิมทุกฉบับยังอยู่ในประวัติ`, "w");
    openDoc("fea");
    await run(false);
  }
  // ทำสำเนา: ค่าทั้งแบบเหมือนเดิม แต่บันทึกเป็นแบบใหม่ในทะเบียน (ใช้ทำรุ่นย่อยหรือลองแก้โดยไม่แตะของเดิม)
  async function copyModel(id) {
    if (!(await leaveOk("ทำสำเนาแบบจากทะเบียน"))) return;
    if (formBody()) closeCmd();
    const r = await get(`/api/fea/model?id=${id}`);
    st.spec = { ...r.spec, name: `${r.spec.name || r.name} (สำเนา)` }; st.id = null; st.res = null; st.dirty = true; st.touched = true;
    st.wo = st.cap = st.adv = st.ccx = st.meas = st.mount = null; keep(); unpick();
    log(`ทำสำเนาจาก "${r.name}" — แก้ชื่อและค่าในฟอร์ม แล้วกด ✓ จากนั้นกด "บันทึกผล" เพื่อเก็บเป็นแบบใหม่`, "o");
    openDoc("fea"); openCmd("feaspec");
  }
  async function saveCopy() {
    if (!st.spec || st.busy || !(await takeForm())) return;
    if (!st.id) { await go(true); return; }
    const nm = st.spec.name || KIND[st.spec.kind];
    const a = await ask({ title: "บันทึกเป็นแบบใหม่ (สำเนา)",
      text: `แบบ "${nm}" ในทะเบียนจะคงอยู่ตามเดิม ค่าบนจอจะบันทึกเป็นแบบใหม่ชื่อ "${nm} (สำเนา)" — เปลี่ยนชื่อได้ภายหลังในฟอร์ม "ขนาดและโครง"`,
      buttons: [["ok", "บันทึกเป็นแบบใหม่", "primary"], ["", "ยกเลิก"]] });
    if (a !== "ok") return;
    if (formBody()) closeCmd();
    st.spec.name = `${nm} (สำเนา)`; st.id = null; st.dirty = true; keep();
    await run(true);
  }
  async function removeModel(id) {
    const m = st.models.find(x => x.id === id);
    if (!m) return;
    if (m.approval) { toast(`แบบ "${m.name}" มีฉบับที่รับรองแล้ว (R${m.approval.rev}) จึงลบไม่ได้ — ถ้าต้องลบจริง ให้เปิดแบบแล้วถอนการรับรองก่อน`, 8000); return; }
    if (!confirm(`ลบแบบ "${m.name}" ออกจากทะเบียน`)) return;
    try { await del(`/api/fea/model?id=${id}`); } catch (e) { toast(e.message, 8000); await loadModels(); renderDocs(); return; }
    if (st.id === id) { st.id = null; keep(); }
    await loadModels(); renderDocs();
    log(`ลบแบบ ${m.name}`, "w");
  }

  /* ฟอร์มที่เปิดค้างอยู่ = ค่าที่ผู้ใช้เห็นบนจอ ทุกคำสั่งที่คำนวณต้องใช้ค่านั้น ไม่ใช่ค่าก่อนเปิดฟอร์ม */
  const formBody = () => (typeof cmd !== "undefined" && cmd && cmd.id === "feaspec" ? $("#cmdBody") : null);
  async function takeForm() {
    const body = formBody();
    if (!body) return true;
    try { await commit(body); return true; }
    catch (e) { toast(e.message, 6000); log(`${KIND[st.spec.kind]}: ${e.message}`, "e"); return false; }
  }
  // วิเคราะห์จากปุ่มบนแถบหรือหน้าเอกสาร: รับค่าจากฟอร์มก่อน สำเร็จแล้วปิดฟอร์มเหมือนกด ✓
  async function go(save) {
    if (!st.spec || st.busy) return false;
    const open = !!formBody();
    if (!(await takeForm())) return false;
    if (save && st.id && st.res && st.res.saved && st.res.id === st.id && !st.dirty && !st.wo) {
      const v = await ask({ title: "ฉบับล่าสุดในทะเบียนตรงกับค่าบนจออยู่แล้ว", text: `${st.res.report_no || "ฉบับล่าสุด"} เก็บค่าและผลชุดนี้ไว้แล้ว — ไม่จำเป็นต้องบันทึกซ้ำ ถ้าบันทึกอีกจะได้ฉบับใหม่ที่เหมือนเดิมทุกค่า`,
        buttons: [["", "ไม่บันทึกซ้ำ", "primary"], ["go", "บันทึกเป็นฉบับใหม่อยู่ดี"]] });
      if (v !== "go") return false;
    }
    if (save && !(await saveOverOk())) return false;
    const good = await run(save);
    if (good && open && formBody()) closeCmd();
    return good;
  }
  // รุ่น 2.61: แบบที่ฉบับล่าสุดรับรองแล้ว — การบันทึกครั้งใหม่ได้ฉบับใหม่ที่ยังไม่ได้รับรอง จึงถามก่อน
  const apprOf = () => (st.id && ((st.res && st.res.id === st.id && st.res.approval) || ((st.models || []).find(m => m.id === st.id) || {}).approval)) || null;
  async function saveOverOk() {
    const ap = apprOf(), m = (st.models || []).find(x => x.id === st.id);
    if (!ap || !m || ap.rev !== m.rev) return true;
    const v = await ask({ title: `แบบนี้รับรองไว้ที่ฉบับ R${ap.rev}`,
      text: `บันทึกครั้งนี้จะได้ฉบับใหม่ R${m.rev + 1} ที่ยังไม่ได้รับรอง · บันทึกการรับรองของ R${ap.rev} (โดย ${ap.by}) ยังอยู่ แต่เอกสารส่งฝ่ายผลิตของ R${ap.rev} จะขึ้นว่าไม่ใช่ฉบับล่าสุด จนกว่าจะรับรองฉบับใหม่`,
      buttons: [["", "ยกเลิก"], ["go", `บันทึกเป็นฉบับใหม่ R${m.rev + 1}`, "primary"]] });
    return v === "go";
  }
  // ผู้ช่วยทุกตัวต้องทำงานกับแบบที่วิเคราะห์แล้วและตรงกับค่าบนจอ
  async function fresh() {
    const open = !!formBody();
    if (!(await takeForm())) return false;
    if (!st.res || st.dirty) { if (!(await run(false, true))) return false; }
    if (open && formBody()) closeCmd();
    return true;
  }
  /* ---------- หน้าต่างสถานะการคำนวณ (รุ่น 2.16): เด้งทันทีที่กดปุ่ม บอกขั้นตอน ร้อยละ และเวลา ---------- */
  const SW_TAU = 6;      // วินาที — ระหว่างรอขั้นที่ใช้เวลานาน แถบขยับเข้าหาร้อยละเมื่อจบขั้นนั้น (ไม่ถึง จนกว่าเครื่องจะแจ้ง)
  const SW_RUN = [["ตรวจค่าแบบและสร้าง Mesh", 0], ["แก้สมการไฟไนต์เอลิเมนต์", 5], ["ตรวจเกณฑ์ทุกกรณีโหลด", 72], ["สรุปผลและเตรียมภาพ", 95]];
  const SW_CAP = [["คำนวณที่น้ำหนักบรรทุกปัจจุบันและครึ่งหนึ่ง", 0], ["ประมาณและปรับน้ำหนักบรรทุกสูงสุด", 38], ["คำนวณยืนยันที่น้ำหนักสูงสุด", 57]];
  const SW_PROP = [["คำนวณที่น้ำหนักบรรทุกพิกัด", 0], ["หาน้ำหนักบรรทุกที่ผ่าน", 12], ["คำนวณยืนยันทุกทางเลือกและตารางเทียบ", 60]];
  const SW_CCX = [["สร้าง Mesh และแก้ด้วย RRS FEA", 0], ["CalculiX แก้โมเดลเดียวกัน", 45], ["เทียบผลสองโปรแกรม", 90]];
  const SW_MEAS = [["คำนวณโมเดลตามการทดสอบ", 0], ["เทียบค่าที่วัดกับค่าของโมเดล", 96]];
  const SW_CAL = [["ปรับค่าแล้วคำนวณซ้ำจนตรงผลวัด", 0], ["สรุปค่าที่ปรับเทียบ", 96]];
  const SW_IMP = [["ส่งไฟล์เข้าโปรแกรม", 0], ["อ่านชิ้นงานจากไฟล์ STEP", 10], ["จำแนกพื้น คาน หน้าตัด และเตรียมภาพ", 70]];
  // Mesh นอกช่วง 20–200 โปรแกรมปรับเข้าช่วง (2.70): หน้าต่างสถานะบอกทั้งค่าที่กรอกและค่าที่ใช้จริง
  const swMesh = m => { const v = +m, u = Math.min(Math.max(v, 20), 200); return isFinite(v) && v >= 1 && u !== v ? `${f(v, 0)} → ${f(u, 0)}` : f(m, 0); };
  const swSub = () => (st.spec ? `${st.spec.name || KIND[st.spec.kind] || ""} · พื้น ${n0(st.spec.L)} × ${n0(st.spec.W)} มม. · Mesh ${swMesh(st.spec.mesh)} มม.` : "");
  function swPct(w) {
    if (w.done) return 100;
    if (w.err) return w.shown || 0;
    const dt = (Date.now() - w.at) / 1000;
    const est = w.pct + Math.max(0, w.to - w.pct) * 0.9 * (1 - Math.exp(-dt / SW_TAU));
    w.shown = Math.max(w.shown || 0, Math.min(99, est));
    return w.shown;
  }
  const swStep = w => (w.done ? w.steps.length : w.steps.reduce((k, s, i) => (w.pct >= s[1] ? i : k), 0));
  function swOpen(o) {
    clearTimeout(swOpen.t);
    const now = Date.now();
    st.sw = { title: o.title, sub: o.sub || "", icon: o.icon || "study", steps: o.steps || [], note: o.note || "", pct: 0, to: 3, at: now, t0: now,
              text: o.text || "เริ่มคำนวณ", shown: 0, hidden: false, done: false, err: "", res: "", job: null, cancel: false };
    let d = $("#swDlg");
    if (!d) {
      d = document.createElement("div");
      d.id = "swDlg"; d.className = "dlg-back";
      d.innerHTML = `<div class="dlg sw" role="dialog" aria-modal="true" aria-labelledby="swT" tabindex="-1"></div>`;
      document.body.appendChild(d);
      d.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); swHide(); } }, true);
      d.addEventListener("click", e => { const b = e.target.closest("[data-sw]");
        if (st.sw && st.sw.done) swClose(); else if (b && b.dataset.sw === "cancel") jobCancel(); else if (b) swHide(); });
    }
    if (d.hidden) swOpen.back = document.activeElement;
    d.hidden = false;
    swRender();
    clearInterval(swOpen.tick);
    swOpen.tick = setInterval(swTick, 200);
    $(".dlg", d).focus();
  }
  function swRender() {
    const d = $("#swDlg"), w = st.sw;
    if (!d || !w) return;
    const box = $(".dlg", d);
    box.className = `dlg sw${w.err ? " bad" : w.done ? " ok" : ""}`;
    box.innerHTML = `<div class="dlg-head">${icon(w.icon)}<div><h2 id="swT">${esc(w.title)}</h2><small>${esc(w.sub)}</small></div>
        <button class="okx x" data-sw="hide" title="${w.err || w.done ? "ปิด" : "ซ่อนหน้าต่าง — โปรแกรมยังคำนวณต่อ"} (Esc)" aria-label="ปิด">✕</button></div>
      <div class="sw-body">
        <div class="sw-top"><b class="sw-pct" id="swPct">0<small>%</small></b><span class="sw-state" id="swState"></span><span class="sw-sec" id="swSec"></span></div>
        <div class="pbar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" aria-labelledby="swT" id="swBarBox"><i id="swBar" style="width:0%"></i></div>
        <p class="sw-now" id="swNow" aria-live="polite"></p>
        ${w.steps.length ? `<ol class="sw-steps" id="swSteps">${w.steps.map((s, i) => `<li><span>${i + 1}</span>${esc(s[0])}</li>`).join("")}</ol>` : ""}
        ${w.note ? `<p class="sw-note">${esc(w.note)}</p>` : ""}
      </div>
      <div class="dlg-foot"><button class="btn ghost" data-sw="cancel" id="swCancel" hidden title="หยุดงานนี้ — แบบและผลที่มีอยู่เดิมไม่ถูกแตะ ไม่มีอะไรถูกบันทึก"></button><button class="btn ghost" data-sw="hide" id="swBtn"></button></div>`;
    swTick();
  }
  function swTick() {
    const w = st.sw, d = $("#swDlg");
    if (!w || !d || d.hidden) { clearInterval(swOpen.tick); return; }
    const pc = swPct(w), k = swStep(w), box = $(".dlg", d);
    box.className = `dlg sw${w.err ? " bad" : w.done ? " ok" : ""}`;
    $("#swPct").innerHTML = `${Math.floor(pc + 1e-6)}<small>%</small>`;
    $("#swBar").style.width = `${pc.toFixed(1)}%`;
    $("#swBarBox").setAttribute("aria-valuenow", Math.floor(pc));
    $("#swState").textContent = w.err ? "หยุดทำงาน" : w.done ? "เสร็จแล้ว" : w.cancel ? "กำลังยกเลิก" : "กำลังทำงาน";
    const head = w.err ? `${w.title.replace(/^กำลัง/, "")} — ไม่สำเร็จ` : w.done ? `${w.title.replace(/^กำลัง/, "")} — เสร็จแล้ว` : w.title;
    if ($("#swT").textContent !== head) $("#swT").textContent = head;
    $("#swSec").textContent = `เวลาที่ใช้ ${f(((w.end || Date.now()) - w.t0) / 1000, 0)} วินาที`;
    const now = w.err ? `<span class="sw-x">✕</span><span><b>ทำไม่สำเร็จ</b><br>${esc(w.err)}</span>`
      : w.done ? `<span class="sw-v">✓</span><span>${w.res || "เสร็จแล้ว"}</span>`
      : w.cancel ? `<span class="spin"></span><span>กำลังยกเลิก — รอให้ขั้นที่ทำอยู่จบ (ปกติไม่กี่วินาที)</span>` : `<span class="spin"></span><span>${esc(w.text || "กำลังคำนวณ")}</span>`;
    const el = $("#swNow");
    if (el.dataset.k !== now) { el.innerHTML = now; el.dataset.k = now; }
    $$("#swSteps li", d).forEach((li, i) => {
      const c = w.err ? (i < k ? "done" : i === k ? "stop" : "") : i < k ? "done" : i === k ? "now" : "";
      if (li.className !== c) { li.className = c; $("span", li).textContent = c === "done" ? "✓" : c === "stop" ? "✕" : i + 1; }
    });
    $("#swBtn").textContent = w.err || w.done ? "ปิด" : "ซ่อนหน้าต่าง (คำนวณต่อเบื้องหลัง)";
    const cb = $("#swCancel");                 // ยกเลิกได้เฉพาะงานคำนวณที่เครื่องรับเป็นงานเบื้องหลังแล้ว (2.73)
    cb.hidden = !(w.job && !w.err && !w.done);
    cb.disabled = !!w.cancel;
    cb.textContent = w.cancel ? "กำลังยกเลิก…" : "ยกเลิกงานนี้";
    if (w.err || w.done) clearInterval(swOpen.tick);
  }
  // ความคืบหน้าจากเครื่อง: ร้อยละไม่ถอยหลัง · to = ร้อยละเมื่อจบขั้นที่กำลังทำ
  function swSet(p) {
    const w = st.sw;
    if (!w || w.done || w.err) return;
    if (p.pct != null && p.pct > w.pct) { w.pct = p.pct; w.at = Date.now(); w.shown = Math.max(w.shown, Math.min(99, p.pct)); }
    if (p.to != null) w.to = Math.max(w.pct, p.to);
    if (p.text) w.text = p.text;
  }
  function swClose() {
    clearTimeout(swOpen.t); clearInterval(swOpen.tick);
    const d = $("#swDlg");
    if (d && !d.hidden) { d.hidden = true; const b = swOpen.back; if (b && b.isConnected && b.focus) b.focus(); }
    st.sw = null;
  }
  // ซ่อนระหว่างคำนวณ: งานยังเดินต่อ ผลขึ้นบนหน้าเอกสารตามปกติ
  function swHide() { const w = st.sw; if (w && !w.done && !w.err) { w.hidden = true; $("#swDlg").hidden = true; clearInterval(swOpen.tick); const b = swOpen.back; if (b && b.isConnected && b.focus) b.focus(); } else swClose(); }
  // เสร็จ: ค้าง 100 % ให้เห็นผลครู่หนึ่งแล้วปิดเอง (คลิกเพื่อปิดทันที) · quick = ปิดทันที (มีหน้าต่างถัดไปรออยู่)
  function swDone(html, quick) {
    const w = st.sw;
    if (!w) return;
    if (w.hidden || quick) { swClose(); return; }
    w.done = true; w.end = Date.now(); w.res = html || "";
    swTick();
    swOpen.t = setTimeout(swClose, 1100);
  }
  // ผิดพลาด: แสดงในหน้าต่างและรอให้ผู้ใช้ปิด — คืน false ถ้าหน้าต่างถูกซ่อนไปแล้ว (ให้ผู้เรียกแจ้งด้วยแถบข้อความแทน)
  function swFail(msg) {
    const w = st.sw;
    if (!w || w.hidden || w.done) { if (!w || w.hidden) swClose(); return false; }
    w.err = msg; w.end = Date.now();
    swTick();
    return true;
  }
  // ยกเลิกงานคำนวณที่กำลังรัน (2.73): เครื่องหยุดงานที่จุดพักถัดไป แล้วงานจบด้วย cancelled — หน้าจอกลับสู่สภาพก่อนกด
  // ไม่มีอะไรถูกบันทึก · งานที่เสร็จไปก่อนคำสั่งมีผลจะจบตามปกติพร้อมผล
  function jobCancel() {
    const id = st.jobId;
    if (!id || st.jobStop) return;
    st.jobStop = true;
    if (st.sw) { st.sw.cancel = true; swTick(); }
    if (st.dlg) dlgRender();
    renderDocs();
    post("/api/fea/job/cancel", { id }).catch(() => { /* งานจบไปแล้ว หรือยังติดต่อไม่ได้ — รอบถามผลถัดไปจะบอกเอง */ });
  }
  const jobBegin = id => { st.jobId = id; st.jobStop = false; if (st.sw) st.sw.job = id; renderDocs(); };      // วาดใหม่: ปุ่มยกเลิกบนหน้าเอกสารขึ้นเมื่อเครื่องรับงานแล้ว
  const jobEnd = () => { st.jobId = null; st.jobStop = false; };
  const stopped = () => { const e = new Error("ยกเลิกงานคำนวณแล้ว"); e.cancel = true; return e; };
  const CANCEL_TXT = "ยกเลิกงานคำนวณแล้ว — แบบและผลเดิมยังอยู่ครบ ไม่มีอะไรถูกบันทึก";
  // สั่งงานคำนวณแบบเบื้องหลังแล้วตามความคืบหน้าในหน้าต่างสถานะ — คืนผลของงาน
  async function jobRun(url, body, o) {
    swOpen(o);
    try {
      const { job } = await post(url, { ...body, job: true });
      jobBegin(job);
      for (let miss = 0; ;) {
        await sleep(220);
        let j;
        try { j = await get(`/api/fea/job?id=${job}`); miss = 0; }
        catch (e) {
          if (!e.net || ++miss > 12) {
            if (e.net) e.message = "ติดต่อโปรแกรมไม่ได้ระหว่างรอผล — งานอาจเสร็จไปแล้ว ตรวจทะเบียนแบบก่อนสั่งบันทึกซ้ำ";
            throw e;
          }
          await sleep(Math.min(250 * miss, 2000));
          continue;
        }
        swSet(j.progress || {});
        if (!j.done) continue;
        if (j.cancelled) throw stopped();
        if (j.error) throw new Error(j.error);
        return j.result;
      }
    } catch (e) {
      if (e.cancel) { swClose(); e.shown = true; toast(CANCEL_TXT, 5000); throw e; }
      e.shown = swFail(e.message); if (e.net) { try { await loadModels(); } catch (x) { /* ยังติดต่อไม่ได้ */ } } throw e;
    } finally { jobEnd(); }
  }
  // แจ้งข้อผิดพลาดครั้งเดียว: ในหน้าต่างสถานะถ้ายังเปิดอยู่ ไม่เช่นนั้นเป็นแถบข้อความ
  const oops = (e, ms = 6000) => { if (e.cancel) return; if (e.shown === undefined) e.shown = swFail(e.message); if (!e.shown) toast(e.message, ms); };
  async function run(save, quick) {
    if (!st.spec || st.busy) return false;
    if (st.work) { toast(WAIT_TXT, 4000); return false; }
    let good = false;
    st.busy = true; openDoc("fea");
    prompt_("กำลังสร้าง Mesh และแก้สมการ…");
    delete st.spec.mesh_asked;             // 2.70: ค่าที่เซิร์ฟเวอร์จดไว้ว่า Mesh ถูกปรับเข้าช่วง — ให้เซิร์ฟเวอร์ดูจากค่าที่ส่งรอบนี้
    try {
      const r = await jobRun("/api/fea/run", { id: st.id, spec: st.spec, save: !!save, ...(save && st.wo ? { workorder: st.wo } : {}) },
        { title: save ? "กำลังวิเคราะห์และบันทึกผล" : "กำลังวิเคราะห์โครงสร้าง", sub: swSub(), steps: SW_RUN, text: "ส่งค่าแบบให้ตัวคำนวณ" });
      st.res = r; st.spec = r.spec; st.dirty = false; repick(r.mesh);
      if (save && r.saved) { swSet({ pct: 99, to: 99.5, text: "บันทึกภาพผลลงทะเบียนแบบ" }); st.touched = false; await saveShots(r); }
      if (save && r.saved && st.wo) {       // ใบสั่งงานช่างของผู้ช่วย: เก็บกับฉบับนี้แล้ว (หรือเก็บไม่ได้พร้อมเหตุ) — ไม่ส่งซ้ำกับฉบับถัดไป
        if (r.workorder) log(`เก็บใบสั่งงานช่างกับฉบับ ${r.report_no} แล้ว (${r.workorder.n} ข้อ · รายการตัดเหล็ก ${r.workorder.rows} รายการ) — พิมพ์ซ้ำได้จาก “เอกสารส่งผลิต”`, "o");
        else if (r.workorder_err) log(`ไม่ได้เก็บใบสั่งงานช่างกับฉบับนี้: ${r.workorder_err}`, "w");
        st.wo = null;
      }
      st.id = r.id || null;                 // เลขที่เก็บจริงในทะเบียน (แบบถูกลบไปแล้ว = ไม่มี)
      if (save) await loadModels();
      keep();
      const keys = r.cases.map(c => c.key);
      if (!keys.includes(st.view.case)) st.view.case = ENV;
      if (st.palShow) { st.palShow = false; const pk = keys.find(q => q.startsWith("pallet")); if (pk) st.view.case = pk; }
      st.view.hide = {}; st.cap = st.ccx = null;
      if (r.spec.cad) st.view.cad = !r.cad_changed;        // แก้แบบหลังนำเข้า: ภาพจากไฟล์ไม่ตรงกับที่คำนวณแล้ว
      const w = r.worst;
      const tm = r.timing ? ` (สร้าง ${r.timing.build} · แก้สมการ ${r.timing.solve} · สรุป ${r.timing.post})` : "";
      log(`FEA ${r.name}: ${STL[r.status]} · ${n0(r.model.dof)} องศาอิสระ · ${r.seconds} วินาที${tm}`
        + (w ? ` · ใกล้เกณฑ์สุด ${w.label} ${w.what} ${upct(w.util)} %` : "")
        + (save ? ` · บันทึกเป็น ${r.report_no}` : ""), r.status === "pass" ? "o" : r.status === "fail" ? "e" : "w");
      good = true;
      swDone(`<b>วิเคราะห์เสร็จ</b> · ผลรวม ${tag(r.status)}${w ? `<br><small>ใกล้เกณฑ์สุด: ${esc(w.label)} — ${esc(w.what)} ${upct(w.util)} % ของเกณฑ์</small>` : ""}`
        + (save && r.saved ? `<br><small>บันทึกเป็น ${esc(r.report_no)}</small>` : ""), quick);
    } catch (e) {
      oops(e); log(e.cancel ? "ยกเลิกการวิเคราะห์แล้ว — ผลบนหน้าจอยังเป็นผลเดิม" : `FEA: ${e.message}`, e.cancel ? "w" : "e");
    } finally {
      st.busy = false; prompt_(IDLE_PROMPT); renderDocs();
    }
    return good;
  }
  /* ---------------------------- ผู้ช่วย ---------------------------- */
  const worstCase = () => { const r = st.res; return (r && r.worst && r.cases.some(c => c.key === r.worst.case)) ? r.worst.case : r.cases[0].key; };
  const curCase = () => (st.view.case === ENV ? worstCase() : st.view.case);
  async function assist(label, fn) {
    if (!st.spec || st.busy || st.work) return;
    if (!(await fresh())) return;
    st.work = label; openDoc("fea"); prompt_(label);
    try { await fn(); } catch (e) { oops(e, 7000); log(e.cancel ? `ยกเลิกแล้ว: ${label.replace(/^กำลัง/, "").replace(/…$/, "")}` : `${label} ${e.message}`, e.cancel ? "w" : "e"); }
    finally { st.work = ""; st.prog = null; prompt_(IDLE_PROMPT); renderDocs(); showView(".assist"); }
  }
  const capacity = () => assist("กำลังหาน้ำหนักบรรทุกสูงสุด…", async () => {
    st.cap = await jobRun("/api/fea/capacity", { spec: st.spec },
      { title: "กำลังหาน้ำหนักบรรทุกสูงสุด", sub: swSub(), steps: SW_CAP, icon: "help", note: "คำนวณไฟไนต์เอลิเมนต์ซ้ำหลายรอบที่น้ำหนักบรรทุกต่างกัน แล้วยืนยันคำตอบด้วยการคำนวณจริง" });
    swDone(`<b>น้ำหนักบรรทุกสูงสุด ≈ ${n0(st.cap.payload_max)} กก.</b>${st.cap.governed ? `<br><small>จำกัดโดย ${esc(st.cap.governed.label)} — ${esc(st.cap.governed.what)}</small>` : ""}`);
    log(`น้ำหนักบรรทุกสูงสุดของแบบนี้ ≈ ${n0(st.cap.payload_max)} กก.` + (st.cap.governed ? ` · จำกัดโดย ${st.cap.governed.label} ${st.cap.governed.what}` : "")
      + ` · คำนวณยืนยันแล้ว: ${STL[st.cap.status_at_max] || "—"}`, st.cap.status_at_max === "fail" ? "w" : "o");
  });
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const KG_RULE = new Set(["tare", "gross", "gvm", "gawr_f", "gawr_r"]);      // ข้อกำหนดน้ำหนัก (กก.) — ผู้ช่วยความแข็งแรงไม่ตรวจ
  const MODE_TH = { redesign: "ยังไม่ผลิต เปลี่ยนขนาดได้", retrofit: "ผลิตแล้ว เสริมเหล็ก · ย้ายเพลาได้" };
  // แก้แบบด้วยเหล็กในสต็อก: งานรันเบื้องหลังที่เครื่อง แล้วถามความคืบหน้าเป็นระยะ
  // ผู้ช่วยความแข็งแรง (รุ่น 2.27): ระบบแยก — แก้ให้ความแข็งแรงผ่านโดยน้ำหนักโครงและน้ำหนักบรรทุกไม่มีเกณฑ์ตัดสิน
  // ใช้วิธีทำงานตามสถานะงาน: คันที่ผลิตแล้ว = เสริมเหล็ก · นอกนั้น = เปลี่ยนขนาดชิ้นส่วนได้
  // รุ่น 2.28: สองแบบ — ball "fix" ย้ายชุดเพลาให้แรงกดลูกบอลอยู่ในช่วงด้วย · ball "info" (หางลาก) คงตำแหน่งชุดเพลา แรงกดลูกบอลเป็นข้อมูล
  const adviseStrength = (ball = "fix") => advise(stageOf() === "built" ? "retrofit" : "redesign", "strength", ball);
  const advise = (mode = "redesign", focus = "all", ball = "fix") => assist(focus === "strength" ? "ผู้ช่วยความแข็งแรงกำลังคำนวณ…" : "กำลังแก้แบบด้วยเหล็กในสต็อก…", async () => {
    // หน้าต่างผู้ช่วย: เปิดทันทีที่กด บอกสถานะระหว่างคำนวณ แล้วสรุปผลกับทางแก้ในหน้าต่างเดียวกัน
    st.adv = null; st.advRun = { mode, focus, ball, log: [], err: "", start: issues(st.res).filter(k => focus !== "strength" || !(KG_RULE.has(k.key) || (ball === "info" && String(k.key || "").startsWith("ball_")))) }; st.prog = { text: "เริ่มคำนวณ", runs: 0 };
    const sig0 = propSig();        // แบบที่ส่งให้ผู้ช่วย — ปุ่ม "ข้อเสนอทางเลือก" ใช้ผลนี้ต่อได้เฉพาะเมื่อแบบบนจอยังเป็นแบบเดิม
    dlgOpen(); renderDocs();
    try {
      const { job } = await post("/api/fea/advise", { spec: st.spec, mode, focus, ball });
      jobBegin(job);
      for (;;) {
        await sleep(700);
        const j = await get(`/api/fea/job?id=${job}`);
        st.prog = { ...j.progress, seconds: j.seconds };
        const t = st.prog.text, lg = st.advRun.log;
        if (t && lg[lg.length - 1] !== t) lg.push(t);
        const el = $("#feaProg");
        if (el) el.innerHTML = progHtml(); else renderDocs();
        dlgRender();
        if (!j.done) continue;
        st.prog = null;
        if (j.cancelled) throw stopped();
        if (j.error) throw new Error(j.error);
        st.adv = st.advBase = j.result; st.advSig = sig0;
        break;
      }
    } catch (e) {
      st.prog = null;
      if (e.cancel) { st.advRun = null; dlgClose(); toast(CANCEL_TXT, 5000); throw e; }      // ยกเลิก: ปิดหน้าต่าง กลับสู่หน้าผลเดิม
      st.advRun.err = e.message; dlgRender(); throw e;
    } finally { jobEnd(); }
    dlgRender();
    const a = st.adv;
    log(a.changes.length ? `ผู้ช่วยแก้แบบ (${MODE_TH[a.mode]}): ${a.changes.length} รายการ → ${STL[a.after.status]} · น้ำหนักโครง ${n0(a.before.body_kg)} → ${n0(a.after.body_kg)} กก. · คำนวณ ${a.runs} รอบ ${a.seconds} วินาที`
      : (a.before.status === "fail" ? "ผู้ช่วยแก้แบบ: ไม่มีทางแก้จากเหล็กในสต็อก" : "ผู้ช่วยแก้แบบ: แบบนี้ผ่านอยู่แล้ว"), a.after.status === "fail" ? "w" : "o");
  });
  // ปุ่มยกเลิกบนหน้าเอกสาร — ใช้เมื่อซ่อนหน้าต่างสถานะ/หน้าต่างผู้ช่วยไปแล้ว (2.73)
  const jobStopBtn = () => (st.jobId ? `<button class="btn ghost sm" data-fea="jobcancel" ${st.jobStop ? "disabled" : ""} title="หยุดงานคำนวณที่กำลังรัน — แบบและผลเดิมไม่ถูกแตะ">${st.jobStop ? "กำลังยกเลิก…" : "ยกเลิก"}</button>` : "");
  function progHtml() {
    const p = st.prog;
    if (!p) return "";
    return `<span class="working">${esc(p.text || "กำลังคำนวณ")}</span>
      <small>คำนวณแล้ว ${p.runs || 0} รอบ · ${f(p.seconds || 0, 0)} วินาที${p.fails != null ? ` · เหลือรายการไม่ผ่าน ${p.fails}` : ""}${p.worst ? ` (สูงสุด ${Math.round(p.worst * 100)} %)` : ""}</small>`;
  }
  /* ---------- หน้าต่างผู้ช่วย: สถานะ → ผลลัพธ์ → ทางแก้ทีละชิ้น → ทางเลือกเมื่อแก้ไม่ได้ครบ ---------- */
  // รายการที่ไม่ผ่าน/ก้ำกึ่งของผลวิเคราะห์ล่าสุด (กรณีที่หนักสุดของแต่ละรายการ) — แสดงระหว่างรอผู้ช่วยคำนวณ
  function issues(r) {
    if (!r) return [];
    const m = new Map();
    [...r.cases.flatMap(c => c.checks), ...(r.rules || [])].filter(k => k.status === "fail" || k.status === "marginal").forEach(k => {
      const id = `${k.part}|${k.key || k.what}`;
      if (!m.has(id) || k.util > m.get(id).util) m.set(id, k);
    });
    return [...m.values()].sort((a, b) => (a.status === b.status ? b.util - a.util : a.status === "fail" ? -1 : 1));
  }
  const DLG_STEPS = ["ตรวจแบบปัจจุบัน", "หาทางแก้ด้วยเหล็กในสต็อก", "ยืนยันผลด้วยการคำนวณ", "สรุปผลและข้อเสนอ"];
  function dlgStep() {
    if (st.adv) return 4;
    const t = (st.prog && st.prog.text) || "";
    if (/ยืนยัน|หาน้ำหนักบรรทุก|สรุป/.test(t)) return 3;
    if (/^ลอง|ลดน้ำหนัก/.test(t)) return 2;
    return 1;
  }
  const caseName = k => (k.case === "rules" ? "ข้อกำหนด" : ((st.res && st.res.cases.find(c => c.key === k.case)) || {}).title || k.case_title || k.case);
  // ค่าเทียบเกณฑ์: แรงกดลูกบอลเป็นช่วง ต่ำสุด–สูงสุด · อื่น ๆ ค่า / เกณฑ์
  function valTxt(k) {
    if (!k) return "—";
    const d = k.unit === "มม." ? 1 : k.unit === "%" ? 1 : 0;
    const lim = k.lower != null ? `ช่วง ${f(k.lower, 0)}–${f(k.limit, 0)} ${k.unit}` : `เกณฑ์ ${f(k.limit, d)} ${k.unit}`;
    return `<b>${f(k.value, d)} ${esc(k.unit)}</b> <small>${lim}</small>`;
  }
  function utilBar(k) {
    if (!k) return `<span class="ubar none">—</span>`;
    const u = k.util, w = Math.min(100, u / 1.5 * 100);
    return `<span class="ubar ${tagc(k.status)}" title="ใช้กำลัง ${upct(u)} % ของเกณฑ์"><i style="width:${w.toFixed(1)}%"></i><em style="left:${(100 / 1.5).toFixed(1)}%"></em></span>
      <span class="upct">${k.lower != null ? "" : `${upct(u)} %`}</span> ${tag(k.status)}`;
  }
  /* รุ่น 2.43: ภาพจำลอง 3 มิติของการยกดั้มพ์ (ชุดยกแบบกรรไกร) — วาดจากท่าของกลไกที่ตัวแก้คำนวณไว้ (res.hoist.poses · body.hoist_sim)
   * ตำแหน่งสลัก ความยาวกระบอก และขนาดกระบะ (ยาว กว้าง ความสูงฝา ตำแหน่งคานขวาง ขนาดคาน ขนาดลูกสูบ) ตรงตามค่าที่กรอก
   * ส่วนที่ไม่ได้กรอก (รูปแผ่นแขน แขนล่าง หูยึด เฟรมล่าง ก้านกระบอก ฝาหัว-ท้ายกระบอก) วาดตามสัดส่วนทั่วไป — เป็นภาพแผนผัง ไม่ใช่รูปจริง
   * รุ่น 2.44: จัดชุดยกตามแบบชุดยกกรรไกรของกระบะดั้มพ์ปิกอัพ — กระบอกอยู่กลาง แผ่นแขนบนเป็นคู่ประกบกระบอก (มีปีกพับ ท่อค้ำ ท่อหัวก้าน)
   * แขนล่างเป็นเหล็กกล่องอยู่นอกแผ่นแขน โคนกระบอกและโคนแขนล่างหมุนรอบท่อขวางบนเฟรมล่าง เพลาหูยกยาวตลอดระหว่างหูยกสองข้าง เฟรมล่างอยู่นอกชุดยก
   * และกระบะแบบฝาเปิดข้าง: เสามุม ฝาลอนนอน บานพับฝา คอกตะแกรงเหนือฝา แผงหน้า + บังแค็บ ฝาท้าย · โครงใต้พื้นรายตัวตามค่าแบบ (คานขวางตามช่วง กระดูกพื้น คานขอบ)
   * วาดด้วย WebGL (แสงเงาและการบังกันถูกต้องทุกจุด) · เครื่องที่ไม่มี WebGL วาดด้วยผืนวาด 2 มิติแบบเรียงหน้า-หลังแทน
   * hoistSim(host, H) → { set(deg), play(on), stop(), ink(), mode, state } · host = กล่องที่มี canvas[data-hs-cv] canvas[data-hs-ov] และตัวควบคุม data-hs-* */
  function hoistSim(host, H) {
    const cv = host.querySelector("[data-hs-cv]"), ov = host.querySelector("[data-hs-ov]");
    const q = s => host.querySelector(s);
    const P = H.poses, DMAX = H.end_deg, rad = d => d * Math.PI / 180, TAU = 2 * Math.PI;
    const vs = { deg: 0, yaw: 0.62, el: 0.16, zoom: 1, px: 0, py: 0, play: false, dir: 1, t: 0, raf: 0, hold: 0, fit: null };   // px, py = เลื่อนภาพ (จุดบนจอ)
    // ---- ขนาดที่ใช้วาด (มม.) · z = 0 ที่ท้องพื้นกระบะตอนวางราบ
    const pos = (v, d) => (v > 0 ? v : d), hbOf = (v, dh, db) => (v && v[0] > 0 ? [v[0], pos(v[1], db)] : [dh, db]);
    const CH = pos(H.cross_h, 60), RH = pos(H.rail_h, 100), RB = pos(H.rail_b, 50), FT = 8, stacked = H.stacked !== false;
    const zr1 = stacked ? -CH : 0, zr0 = zr1 - RH;                                               // คานยาวใต้กระบะ
    const ry = H.rail_y > 0 ? Math.min(H.rail_y, H.W / 2 - 40) : H.W * 0.25;
    const sh = pos(H.side_h, 400), fh = pos(H.front_h, sh), th = pos(H.tail_h, sh);
    const PW = Math.min(190, H.L * 0.09), PT = Math.min(100, H.W * 0.06);                        // เสามุมกระบะ: กว้างตามยาว · หนาตามขวาง
    const bore = pos(H.bore, 90), nC = Math.max(1, H.cyl_n | 0), Ro = bore * 0.575, Rr = bore * 0.3, Rc = bore * 0.36, Rb = Math.max(42, Ro * 0.8);
    // รุ่น 2.44 — ชุดยกตามแนวขวางแบบชุดยกจริง: กระบอกอยู่กลาง · แผ่นแขนบนเป็นคู่ประกบกระบอก (±yp) · แขนล่างอยู่นอกแผ่นแขน (±ya)
    // · หูยกของกระบะอยู่นอกสุดของชุดแขน (±yb) · เฟรมล่างอยู่นอกชุดยก (±yS) — ไม่ได้อยู่แนวเดียวกับคานยาวของกระบะ
    const ysS = (H.ys && H.ys.length ? H.ys : [0]).slice().sort((a, b) => a - b), two = ysS.length > 1;
    const ym = (ysS[0] + ysS[ysS.length - 1]) / 2, cw = Ro + (nC - 1) * Ro * 1.25;
    let yp = cw + 70, Yl = two ? (ysS[ysS.length - 1] - ysS[0]) / 2 : 0;
    if (two && Yl < yp + 60) yp = Math.max(cw + 24, Yl - 60);
    Yl = Math.max(Yl, yp + 47);
    const ya = yp + 42, yb = Yl - 31, SW = 46, SH = 76, yS = Math.max(ya + 48, Math.min(Math.max(Yl + 32, ya + 48), H.W / 2 - 40));
    const cylY = Array.from({ length: nC }, (_, i) => ym + (i - (nC - 1) / 2) * Ro * 2.5);
    const LBd = Math.min(120, Math.max(60, 65 - H.lug[1])), lapR = Math.abs(yS - ry) < RB / 2 + SW / 2 + 6;   // เฟรมล่างอยู่ใต้คานยาวของกระบะพอดี
    const zs1 = Math.min(Math.max(H.base[1], H.hinge[1]) + 30, -CH - 6, -LBd - 6, lapR ? zr0 - 6 : 0), zs0 = zs1 - SH;   // เฟรมล่าง: สลักฐานและบานพับอยู่ในความลึกของคาน
    const sx0 = H.sub_x0 != null ? H.sub_x0 : Math.min(0, H.base[0] - 200), sx1 = H.sub_x1 != null ? Math.max(H.sub_x1, H.hinge[0] + 60) : H.hinge[0] + 110;
    const hiOn = () => { const el = q("[data-hs-rack]"); return !el || el.checked; };                // คอกสูง: คอกตะแกรงเหนือฝา เสามุมสูง แผงหน้าสูงพร้อมบังแค็บ
    const COL = { floor: [134, 142, 152], wall: [190, 196, 202], post: [172, 178, 186], rib: [204, 209, 214], mesh: [70, 78, 88], under: [106, 114, 124], sub: [58, 64, 72],
      arm: [224, 98, 40], link: [200, 78, 34], barrel: [40, 44, 50], cap: [78, 84, 92], ram: [214, 220, 226], pin: [156, 162, 170], lug: [112, 120, 130] };
    // ---- ท่าของกลไกที่มุม deg (สอดแทรกเชิงเส้นจากตาราง)
    function pose(deg) {
      const k = Math.min(P.length - 2, Math.max(0, Math.floor(deg / H.step))), a = P[k], b = P[k + 1] || a;
      const f = b === a ? 0 : Math.min(1, Math.max(0, (deg - a[0]) / (b[0] - a[0]))), m = i => a[i] + (b[i] - a[i]) * f;
      return { A: [m(1), m(2)], B: [m(3), m(4)], len: m(5) };
    }
    const sg = H.lug[0] < H.hinge[0] ? -1 : 1;
    const rot = (p, deg) => {                   // จุดบนกระบะ (x, z) → หลังกระบะหมุนรอบบานพับ
      const t = sg * rad(deg), c = Math.cos(t), s = Math.sin(t), dx = p[0] - H.hinge[0], dz = p[1] - H.hinge[1];
      return [H.hinge[0] + c * dx - s * dz, H.hinge[1] + s * dx + c * dz];
    };
    // ---- WebGL (ถ้ามี)
    let gl = null, prog = null, glBuf = null, arr = null, loc = null;
    try { gl = cv.getContext("webgl", { antialias: true, alpha: false, preserveDrawingBuffer: true }); } catch (_) { gl = null; }
    if (gl) {
      const sh1 = (t, src) => { const s = gl.createShader(t); gl.shaderSource(s, src); gl.compileShader(s); return gl.getShaderParameter(s, gl.COMPILE_STATUS) ? s : null; };
      const v = sh1(gl.VERTEX_SHADER, `attribute vec3 aP; attribute vec3 aN; attribute vec4 aC; attribute float aM;
        uniform mat4 uM; uniform mat3 uR; varying vec3 vN; varying vec3 vW; varying vec4 vC; varying float vM;
        void main() { gl_Position = uM * vec4(aP, 1.0); vN = uR * aN; vW = aN; vC = aC; vM = aM; }`);
      const f = sh1(gl.FRAGMENT_SHADER, `precision mediump float; varying vec3 vN; varying vec3 vW; varying vec4 vC; varying float vM;
        void main() {
          vec3 n = normalize(vN); float sgn = n.z > 0.0 ? -1.0 : 1.0; n *= sgn; vec3 w = normalize(vW) * sgn;
          float key = max(dot(w, normalize(vec3(-0.35, -0.45, 0.82))), 0.0);
          vec3 lv = normalize(vec3(-0.3, 0.5, -0.8));
          float fill = max(dot(n, lv), 0.0), amb = 0.40 + 0.06 * w.z;
          float bounce = 0.24 * max(dot(w, normalize(vec3(0.25, 0.3, -0.9))), 0.0);
          vec3 h = normalize(lv + vec3(0.0, 0.0, -1.0));
          float sp = pow(max(dot(n, h), 0.0), vM > 1.5 ? 60.0 : 22.0) * (vM > 1.5 ? 0.85 : vM > 0.5 ? 0.3 : 0.05);
          vec3 c = vC.rgb * (amb + 0.48 * key + 0.26 * fill + bounce) + vec3(sp);
          if (vM > 1.5) c += vC.rgb * 0.16 * sin(n.y * 7.0);
          gl_FragColor = vec4(min(c, vec3(1.0)), vC.a);
        }`);
      prog = v && f ? gl.createProgram() : null;
      if (prog) { gl.attachShader(prog, v); gl.attachShader(prog, f); gl.linkProgram(prog); if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) prog = null; }
      if (prog) {
        glBuf = gl.createBuffer();
        loc = { P: gl.getAttribLocation(prog, "aP"), N: gl.getAttribLocation(prog, "aN"), C: gl.getAttribLocation(prog, "aC"), M: gl.getAttribLocation(prog, "aM"),
          uM: gl.getUniformLocation(prog, "uM"), uR: gl.getUniformLocation(prog, "uR") };
      } else gl = null;
    }
    const g2 = gl ? null : cv.getContext("2d");
    // ---- ชิ้นส่วนเป็นรูปหลายเหลี่ยมนูนในพิกัดจริง [x, y, z] · n = ทิศผิวรายจุด (ผิวโค้ง) · m = ผิว: 0 ด้าน · 1 สีเงา · 2 โครเมียม
    let F;
    const face = (p, c, a, m, n, ns) => F.push({ p, c, a: a == null ? 1 : a, m: m || 0, n: n || null, ns: !!ns });
    // ท่อกลมตามแนว p0→p1 ในระนาบ x–z ที่ระยะข้าง y (รัศมี r0 → r1) · caps: 1 = ปิดปลาย p0 · 2 = ปิดปลาย p1
    function tube(p0, p1, y, r0, r1, c, m, n = 22, caps = 3) {
      const dx = p1[0] - p0[0], dz = p1[1] - p0[1], l = Math.hypot(dx, dz) || 1, ux = dx / l, uz = dz / l, a = [], b = [], N = [];
      for (let i = 0; i < n; i++) {
        const t = TAU * i / n, ca = Math.cos(t), sa = Math.sin(t), d = [-uz * ca, sa, ux * ca];
        N.push(d); a.push([p0[0] + r0 * d[0], y + r0 * d[1], p0[1] + r0 * d[2]]); b.push([p1[0] + r1 * d[0], y + r1 * d[1], p1[1] + r1 * d[2]]);
      }
      for (let i = 0; i < n; i++) { const j = (i + 1) % n; face([a[i], a[j], b[j], b[i]], c, 1, m, [N[i], N[j], N[j], N[i]]); }
      if (caps & 1) face(a, c, 1, m, a.map(() => [-ux, 0, -uz]));
      if (caps & 2) face(b, c, 1, m, b.map(() => [ux, 0, uz]));
    }
    // เพลา/ปลอกกลมตามแนวขวาง (แกน y) รอบจุด p จาก y0 ถึง y1
    function shaft(p, y0, y1, r, c, m, n = 18) {
      const a = [], b = [], N = [];
      for (let i = 0; i < n; i++) { const t = TAU * i / n, d = [Math.cos(t), 0, Math.sin(t)]; N.push(d); a.push([p[0] + r * d[0], y0, p[1] + r * d[2]]); b.push([p[0] + r * d[0], y1, p[1] + r * d[2]]); }
      for (let i = 0; i < n; i++) { const j = (i + 1) % n; face([a[i], a[j], b[j], b[i]], c, 1, m, [N[i], N[j], N[j], N[i]]); }
      face(a, c, 1, m, a.map(() => [0, -1, 0])); face(b, c, 1, m, b.map(() => [0, 1, 0]));
    }
    // เปลือกนูนรอบวงกลมหลายวง [x, z, r] (r = 0 → จุด) → รูปแผ่นแขน แขนล่าง หูยึด
    function blob(cs, k = 16) {
      const pts = [];
      cs.forEach(([x, z, r]) => { if (r > 0) for (let i = 0; i < k; i++) pts.push([x + r * Math.cos(TAU * i / k), z + r * Math.sin(TAU * i / k)]); else pts.push([x, z]); });
      pts.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      const cr = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]), lo = [], up = [];
      for (const v of pts) { while (lo.length > 1 && cr(lo[lo.length - 2], lo[lo.length - 1], v) <= 0) lo.pop(); lo.push(v); }
      for (let i = pts.length - 1; i >= 0; i--) { const v = pts[i]; while (up.length > 1 && cr(up[up.length - 2], up[up.length - 1], v) <= 0) up.pop(); up.push(v); }
      lo.pop(); up.pop();
      return lo.concat(up);
    }
    // แผ่นในระนาบ x–z (รูปหลายเหลี่ยมนูน) หนา t ที่ระยะข้าง y · T = แปลงจุด (หมุนตามกระบะ)
    function plate(pts, y, t, c, m, T, al = 1) {
      const w = T ? pts.map(T) : pts, a = w.map(p => [p[0], y - t / 2, p[1]]), b = w.map(p => [p[0], y + t / 2, p[1]]), n = w.length;
      for (let i = 0; i < n; i++) { const j = (i + 1) % n; face([a[i], a[j], b[j], b[i]], c, al, m); }
      face(a, c, al, m, a.map(() => [0, -1, 0])); face(b, c, al, m, b.map(() => [0, 1, 0]));
    }
    // กล่อง x0..x1 · y0..y1 · z0..z1 (พิกัดตอนวางราบ) · T = หมุนตามกระบะ · ผืนวาด 2 มิติ: แบ่งชิ้นใหญ่เป็นช่อง ให้เรียงหน้า-หลังถูก
    function box(x0, x1, y0, y1, z0, z1, c, a, T, m) {
      const nx = gl ? 1 : Math.max(1, Math.ceil((x1 - x0) / 340)), ny = gl ? 1 : Math.max(1, Math.ceil((y1 - y0) / 340)), ns = nx * ny > 1;
      const pt = (x, y, z) => { const r = T ? T([x, z]) : [x, z]; return [r[0], y, r[1]]; };
      for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) {
        const xa = x0 + (x1 - x0) * i / nx, xb = x0 + (x1 - x0) * (i + 1) / nx, ya = y0 + (y1 - y0) * j / ny, yb = y0 + (y1 - y0) * (j + 1) / ny;
        const p = [pt(xa, ya, z0), pt(xb, ya, z0), pt(xb, yb, z0), pt(xa, yb, z0), pt(xa, ya, z1), pt(xb, ya, z1), pt(xb, yb, z1), pt(xa, yb, z1)];
        face([p[0], p[3], p[2], p[1]], c, a, m, null, ns); face([p[4], p[5], p[6], p[7]], c, a, m, null, ns);
        if (j === 0) face([p[0], p[1], p[5], p[4]], c, a, m, null, ns);
        if (j === ny - 1) face([p[3], p[7], p[6], p[2]], c, a, m, null, ns);
        if (i === 0) face([p[0], p[4], p[7], p[3]], c, a, m, null, ns);
        if (i === nx - 1) face([p[1], p[2], p[6], p[5]], c, a, m, null, ns);
      }
    }
    // แท่งหน้าตัดสี่เหลี่ยมตามแนว p0→p1 ในระนาบ x–z: กว้าง wy (ตามขวาง) สูง hz (ตั้งฉากกับแนวแท่ง)
    function bar(p0, p1, y, wy, hz, c, m) {
      const dx = p1[0] - p0[0], dz = p1[1] - p0[1], l = Math.hypot(dx, dz) || 1, nx = -dz / l * hz / 2, nz = dx / l * hz / 2;
      plate([[p0[0] + nx, p0[1] + nz], [p1[0] + nx, p1[1] + nz], [p1[0] - nx, p1[1] - nz], [p0[0] - nx, p0[1] - nz]], y, wy, c, m);
    }
    // ปีกพับของแผ่นแขน: แถบแบนบนเส้นสัมผัสด้านนอกของวงกลมสองวง (p0, r0)–(p1, r1) ฝั่งตรงข้ามจุด third · ช่วง f0..f1 ของขอบ · y0..y1 ตามขวาง
    function lip(p0, r0, p1, r1, third, y0, y1, f0, f1, c) {
      const dx = p1[0] - p0[0], dz = p1[1] - p0[1], l = Math.hypot(dx, dz) || 1, ux = dx / l, uz = dz / l;
      let ex = -uz, ez = ux; if (ex * (third[0] - p0[0]) + ez * (third[1] - p0[1]) > 0) { ex = -ex; ez = -ez; }
      const k = Math.max(-0.95, Math.min(0.95, (r0 - r1) / l)), w = Math.sqrt(1 - k * k), nx = ux * k + ex * w, nz = uz * k + ez * w, t = 6;
      const a = [p0[0] + r0 * nx, p0[1] + r0 * nz], b = [p1[0] + r1 * nx, p1[1] + r1 * nz], at = f => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f], s = at(f0), e = at(f1);
      plate([s, e, [e[0] + nx * t, e[1] + nz * t], [s[0] + nx * t, s[1] + nz * t]], (y0 + y1) / 2, Math.abs(y1 - y0), c, 1);
    }
    const spT = (() => {                         // ตำแหน่งท่อค้ำบนแนวหัวเข่า–หูยก (สัดส่วนจากหัวเข่า) ที่ห่างแกนกระบอกพอทุกท่า · ไม่มี = ไม่วาด
      const dseg = (p, a, b) => { const ex = b[0] - a[0], ez = b[1] - a[1], l2 = ex * ex + ez * ez || 1, u = Math.min(1, Math.max(0, ((p[0] - a[0]) * ex + (p[1] - a[1]) * ez) / l2));
        return Math.hypot(p[0] - a[0] - u * ex, p[1] - a[1] - u * ez); };
      return [0.45, 0.6, 0.3, 0.75, 0.18].find(f => P.every(r => { const C = rot(H.lug, r[0]);
        return dseg([r[1] + (C[0] - r[1]) * f, r[2] + (C[1] - r[2]) * f], H.base, [r[3], r[4]]) > Ro + 28 + 12; })) ?? null;
    })();
    const hitsAt = deg => ((H.clash && H.clash.hits) || []).filter(h => deg >= h.deg0 - 1e-6 && deg <= h.deg1 + 1e-6);
    function build(deg) {
      F = [];
      const ps = pose(deg), T = p => rot(p, deg), C = T(H.lug), D = H.base, Hg = H.hinge, A = ps.A, B = ps.B;
      const xl = q("[data-hs-xray]"), xa = xl && xl.checked ? 0.2 : 1, xu = xa < 1 ? 0.3 : 1, hi = hiOn();              // กระบะโปร่ง: เห็นกลไกจากด้านบน
      const sy = (p, a, b, r, c, m, n) => shaft(p, ym + Math.min(a, b), ym + Math.max(a, b), r, c, m, n);      // เพลาตามขวาง วัดจากกึ่งกลางชุดยก
      const pair = fn => [-1, 1].forEach(fn);
      // รุ่น 2.46: ชิ้นที่ผลตรวจการชน (H.clash.hits) บอกว่าทับชิ้นอื่นที่มุมนี้ วาดเป็นสีแดง
      const hitP = k => hitsAt(deg).some(h => h.part === k), RED = [236, 24, 72];
      const K = { arm: hitP("plate") ? RED : COL.arm, link: hitP("arm") ? RED : COL.link, barrel: hitP("cyl") ? RED : COL.barrel, ram: hitP("cyl") ? RED : COL.ram };
      // ---- เฟรมล่าง (อยู่กับที่): คานยาวสองข้างนอกชุดยก คานขวาง ท่อขวางที่จุดหมุนของชุดยกพร้อมแผ่นประกบคาน และหูบานพับ
      pair(s => {
        const y = ym + s * yS;
        box(sx0, sx1, y - SW / 2, y + SW / 2, zs0, zs1, COL.sub);
        const bk = blob([[D[0], D[1], 39], [D[0] - 67, zs1 + 11, 0], [D[0] + 67, zs1 + 11, 0]]);
        [y - SW / 2 - 6, y + SW / 2 + 6].forEach(v => plate(bk, v, 10, COL.sub));
        box(D[0] - 67, D[0] + 67, y - SW / 2 - 11, y + SW / 2 + 11, zs1 + 3, zs1 + 11, COL.sub);
        plate(blob([[Hg[0], Hg[1], 34], [Hg[0] - 80, zs1 - 4, 0], [Hg[0] + 60, zs1 - 4, 0], [Hg[0] - 80, zs0 + 4, 0], [Hg[0] + 60, zs0 + 4, 0]]), y - s * (SW / 2 + 7), 12, COL.sub);
      });
      [sx0 + 30, (D[0] + Hg[0]) / 2, sx1 - 30].filter(x => Math.abs(x - D[0]) > 130).forEach(x => box(x - 25, x + 25, ym - yS + SW / 2, ym + yS - SW / 2, zs0 + 8, zs1 - 8, COL.sub));
      sy(D, -(yS - SW / 2), yS - SW / 2, 31, COL.sub, 1, 22);                                        // ท่อขวางที่จุดหมุนของชุดยก: โคนกระบอกและโคนแขนล่างหมุนรอบท่อนี้
      sy(D, -(yS + SW / 2 + 16), yS + SW / 2 + 16, 15, COL.pin, 1);
      pair(s => { sy(D, s * (yS + SW / 2 + 16), s * (yS + SW / 2 + 21), 24, COL.pin, 1); sy(Hg, s * (yS + SW / 2 + 22), s * (yS + SW / 2 + 27), 26, COL.pin, 1); });
      sy(Hg, -(yS + SW / 2 + 22), yS + SW / 2 + 22, 17, COL.pin, 1);
      // ---- กระบอก: ปลอกโคนรอบท่อขวาง ฝาท้าย ตัวกระบอก ฝาหัว ก้านโครเมียม และท่อหัวก้านที่สลักระหว่างแผ่นแขนคู่
      const cl = Math.hypot(B[0] - D[0], B[1] - D[1]) || 1, ux = (B[0] - D[0]) / cl, uz = (B[1] - D[1]) / cl, at = s => [D[0] + ux * s, D[1] + uz * s];
      const closed = H.cyl_min > 0 ? Math.min(H.cyl_min, H.flat) : H.flat, bl = Math.max(Rb + 100, Math.min(closed - 70, cl - Rc - 30));
      const up = ux >= 0 ? 1 : -1, nx = -uz * up, nz = ux * up, off = (s, r) => [D[0] + ux * s + nx * r, D[1] + uz * s + nz * r];   // ด้านบนของกระบอก (ช่องน้ำมัน)
      cylY.forEach(y => {
        shaft(D, y - Ro * 0.75, y + Ro * 0.75, Rb, COL.cap, 0, 22);
        tube(at(Rb * 0.55), at(Rb + 10), y, Ro * 0.7, Ro * 0.98, COL.cap, 0, 22, 0);
        tube(at(Rb + 10), at(Rb + 30), y, Ro * 1.05, Ro * 1.05, COL.cap, 1);
        tube(at(Rb + 30), at(bl - 55), y, Ro, Ro, K.barrel, 1, 30, 0);
        tube(at(bl - 55), at(bl), y, Ro * 1.07, Ro * 1.07, COL.cap, 1);
        tube(at(bl), at(bl + 12), y, Rr * 1.5, Rr * 1.5, COL.cap, 0);
        tube(at(bl + 12), at(cl - Rc * 0.7), y, Rr, Rr, K.ram, 2, 22, 0);
        tube(at(cl - Rc - 22), at(cl - Rc * 0.7), y, Rr * 1.3, Rr * 1.3, COL.cap, 0);
        [Rb + 58, bl - 82].forEach(s => { tube(off(s, Ro * 0.9), off(s, Ro + 16), y, 12, 12, COL.pin, 1, 10); tube(off(s, Ro + 16), off(s, Ro + 26), y, 8, 8, COL.cap, 0, 10); });
      });
      sy(B, -(yp - 45), yp - 45, Rc, COL.cap, 1, 22);                                                // ท่อหัวก้าน
      sy(B, -(yp + 24), yp + 24, 16, COL.pin, 1);
      // ---- แผ่นแขนบน (หูยก–ปลายก้าน–หัวเข่า): คู่ประกบกระบอก มีปีกพับตามขอบบนและขอบหน้า ปลอกรอบรูสลัก และท่อค้ำระหว่างแผ่น
      const armShape = blob([[C[0], C[1], 38], [B[0], B[1], 41], [A[0], A[1], 38]], 22);
      pair(s => {
        const y = ym + s * yp;
        plate(armShape, y, 10, K.arm, 1);
        lip(B, 41, C, 38, A, y - s * 10, y + s * 19, 0.02, 0.98, K.arm);
        lip(A, 38, B, 41, C, y - s * 10, y + s * 19, 0.12, 0.95, K.arm);
        [[C, 30], [A, 30], [B, 36]].forEach(([p, r]) => sy(p, s * (yp + 5), s * (yp + 17), r, K.link, 1));
        sy(B, s * (yp - 45), s * (yp - 5), 32, COL.cap, 1);
        sy(B, s * (yp + 24), s * (yp + 29), 24, COL.pin, 1);
      });
      // ท่อค้ำระหว่างแผ่นแขนคู่ (2.46): อยู่บนแนวหัวเข่า–หูยก ตรงที่พ้นแนวกระบอกทุกมุมยก — เดิมอยู่ริมขอบหน้า กระบอกทะลุผ่านตอนยกสุด
      if (spT != null) sy([A[0] + (C[0] - A[0]) * spT, A[1] + (C[1] - A[1]) * spT], -(yp - 5), yp - 5, 28, K.arm, 1, 20);
      // ---- แขนล่าง/เหล็กดึง (จุดหมุนบนเฟรมล่าง–หัวเข่า): เหล็กกล่องนอกแผ่นแขน ปลอกหัว-ท้าย แผ่นเสริม และเพลาหัวเข่า
      const al = Math.hypot(A[0] - D[0], A[1] - D[1]) || 1, vx = (A[0] - D[0]) / al, vz = (A[1] - D[1]) / al, av = (s, r) => [D[0] + vx * s - vz * r, D[1] + vz * s + vx * r];
      pair(s => {
        const y = ym + s * ya;
        shaft(D, y - 18, y + 18, 38, K.link, 1); shaft(A, y - 18, y + 18, 33, K.link, 1);
        bar(av(30, 0), av(al - 26, 0), y, 33, 45, K.link, 1);
        const g = Math.min(110, al * 0.3);
        [y - 19, y + 19].forEach(v => {
          plate(blob([[D[0], D[1], 33], [...av(g, 22), 0], [...av(g, -22), 0]]), v, 5, K.link, 1);
          plate(blob([[A[0], A[1], 29], [...av(al - g, 22), 0], [...av(al - g, -22), 0]]), v, 5, K.link, 1);
        });
        sy(A, s * (ya + 24), s * (ya + 29), 28, COL.pin, 1);
      });
      if (H.knee_through === "yes") sy(A, -(ya + 24), ya + 24, 22, COL.pin, 1);                      // เพลาหัวเข่ายาวพาดข้าม (กรอก/อ่านจากแบบว่าเป็นแบบนี้ — 2.47: ภาพหยุดที่มุมที่กระบอกแตะเพลา)
      else pair(s => sy(A, s * (yp - 8), s * (ya + 24), 22, COL.pin, 1));                            // ไม่รู้/ไม่ใช่: สลักสั้นข้างละตัว (2.46)
      // ---- ใต้พื้นกระบะ (หมุนรอบบานพับ): พื้น คานขอบ คานขวางรายตัว คานยาว กระดูกพื้นตามยาว คานรับหูยก หูยก หูบานพับ
      const by = (x0, x1, ya_, yb_, z0, z1, c, a) => box(x0, x1, Math.min(ya_, yb_), Math.max(ya_, yb_), z0, z1, c, a == null ? 1 : a, T);
      // ลอนนอนของฝา: แถบสีอ่อนผิวเดียว ลอยจากแผ่นฝา 3 มม. — ไม่วาดขอบลอนเป็นผิวแคบ (ผิวแคบกว่าหนึ่งจุดภาพทำให้ภาพวูบวาบตอนกระบะขยับ)
      const band = (P, a) => { if (gl) face(P.map(([x, y, z]) => { const r = T([x, z]); return [r[0], y, r[1]]; }), COL.rib, a == null ? 1 : a, 0); };
      const hw = H.W / 2, eg = H.edge || {}, eF = hbOf(eg.front, 75, 40), eR = hbOf(eg.rear, 75, 40), eS = hbOf(eg.side, 75, 40);
      by(0, H.L, -hw, hw, 0, FT, COL.floor, xa);
      by(0, eF[1], -hw, hw, -eF[0], 1, COL.under, xu); by(H.L - eR[1], H.L, -hw, hw, -eR[0], 1, COL.under, xu);
      pair(s => by(eF[1], H.L - eR[1], s * hw, s * (hw - eS[1]), -eS[0], 1, COL.under, xu));
      const crs = H.cross && H.cross.length ? H.cross : (H.cross_x && H.cross_x.length ? H.cross_x : [H.L * 0.1, H.L * 0.5, H.L * 0.9]).map(x => ({ x, span: "full" }));
      crs.forEach(c => {
        const [h, b] = hbOf(c.hb, CH, 50), yo = hw - eS[1];
        if (c.span === "out") pair(s => by(c.x - b / 2, c.x + b / 2, s * (ry + RB / 2), s * yo, -h, 1, COL.under, xu));
        else by(c.x - b / 2, c.x + b / 2, c.span === "in" ? -ry : -yo, c.span === "in" ? ry : yo, -h, 1, COL.under, xu);
      });
      const rx0 = H.rail_x0 != null ? H.rail_x0 : 0, rx1 = H.rail_x1 != null ? H.rail_x1 : H.L;
      pair(s => by(rx0, rx1, s * ry - RB / 2, s * ry + RB / 2, zr0, zr1 + 1, COL.under, xu));
      const ribs = H.ribs || [], near = (y, x, tol) => ribs.some(r => Math.abs(Math.abs(r.y) - y) < tol && r.x0 <= x && x <= r.x1);
      ribs.forEach(r => { const [h, b] = hbOf(r.hb, 40, 45); (r.y > 0.5 ? [-1, 1] : [1]).forEach(s => by(r.x0, r.x1, s * r.y - b / 2, s * r.y + b / 2, -h, 1, COL.under, xu)); });
      const lug = H.lug, lb = hbOf(H.lug_beam, 60, 50);
      if (!near(Yl, lug[0], 45)) {                                                               // ไม่มีกระดูกพื้นแนวหูยก: วาดคานรับหูยก (ตามหน้าตัดที่กรอก หรือขนาดทั่วไป)
        const wy = Math.max(ry, Yl + 40), h = Math.min(lb[0], 100);
        by(lug[0] - lb[1] / 2 - 15, lug[0] + lb[1] / 2 + 15, ym - wy, ym + wy, -h, 1, COL.under);
      }
      const lugShape = blob([[lug[0], lug[1], 40], [lug[0] - 68, 0, 0], [lug[0] + 68, 0, 0], [lug[0] - 68, -22, 0], [lug[0] + 68, -22, 0]]);
      pair(s => { plate(lugShape, ym + s * yb, 12, COL.lug, 0, T); sy(C, s * (yb - 28), s * (yb - 6), 30, COL.lug, 1); sy(C, s * (yb + 8), s * (yb + 13), 28, COL.pin, 1); });
      sy(C, -(yb + 8), yb + 8, 22, COL.pin, 1);                                                      // เพลาหูยก: ยาวตลอดระหว่างหูยกสองข้าง ผ่านแผ่นแขนคู่
      const yh = yS + SW / 2 + 8, zh = lapR ? zr0 + 4 : -2;
      if (!lapR && !near(yh, Hg[0], 60)) by(Hg[0] - 30, Hg[0] + 30, ym - Math.max(ry, yh + 25), ym + Math.max(ry, yh + 25), -60, 1, COL.under);   // คานขวางรับหูบานพับ
      const hgShape = blob([[Hg[0], Hg[1], 32], [Hg[0] - 85, zh, 0], [Hg[0] + 65, zh, 0], [Hg[0] - 85, zh - 24, 0], [Hg[0] + 65, zh - 24, 0]]);
      pair(s => plate(hgShape, ym + s * yh, 12, COL.lug, 0, T));
      // ---- ตัวกระบะแบบฝาเปิดข้าง: เสามุม ฝาข้างลอนนอนพร้อมบานพับ คอกตะแกรงเหนือฝา แผงหน้า + บังแค็บ ฝาท้าย (ส่วนที่ไม่ได้กรอก = สัดส่วนทั่วไป)
      const hF = hi ? Math.max(2 * sh, H.front_h > 0 ? H.front_h : 0) : fh, zF = FT + hF, zPf = Math.max(zF, FT + sh) + 4, zR = FT + 2 * sh, zPr = (hi ? zR : FT + Math.max(sh, th)) + 4;
      const ma = 0.42 * (xa < 1 ? 0.4 : 1);                                                         // ตะแกรง: โปร่งแสง
      pair(s => {
        const yo = s * hw;
        by(-2, PW, yo + s * 2, yo - s * PT, -70, zPf, COL.post, xa); by(H.L - PW, H.L + 40, yo + s * 2, yo - s * PT, -70, zPr, COL.post, xa);   // ยื่นพ้นขอบพื้น 2 มม. ไม่ให้ผิวซ้อนระนาบเดียวกับคานขอบ
        const a = PW + 14, b = H.L - PW - 14, zb = FT - 4, zt = FT + sh - 5;                          // ฝาข้าง (เปิดลงได้): กรอบ แผ่นฝา ลอนนอน
        by(a, b, yo, yo - s * 50, zt - 50, zt, COL.wall, xa); by(a, b, yo, yo - s * 50, zb, zb + 36, COL.wall, xa);
        by(a, a + 25, yo, yo - s * 50, zb + 36, zt - 50, COL.wall, xa); by(b - 25, b, yo, yo - s * 50, zb + 36, zt - 50, COL.wall, xa);
        by(a + 25, b - 25, yo - s * 16, yo - s * 40, zb + 36, zt - 50, COL.wall, xa);
        const ph = zt - 50 - (zb + 36);
        [[0.12, 0.3], [0.44, 0.62], [0.76, 0.92]].forEach(([f0, f1]) => { const z0 = zb + 36 + ph * f0, z1 = zb + 36 + ph * f1, y = yo - s * 10; band([[a + 25, y, z0], [b - 25, y, z0], [b - 25, y, z1], [a + 25, y, z1]], xa); });
        [0.08, 0.5, 0.92].forEach(f => { const x = a + (b - a) * f; by(x - 32, x + 32, yo, yo + s * 9, -48, zb + 60, COL.post, xa); });
        if (hi) {                                                                                 // คอกตะแกรงเหนือฝาข้าง: กรอบท่อ 2 แถว 3 ช่อง
          const z0 = FT + sh + 18, zm = (z0 + zR) / 2, yi = yo - s * 9, yj = yo - s * 45;
          [z0, zm - 15, zR - 30].forEach(z => by(a, b, yi, yj, z, z + 30, COL.wall, xa));
          [a, a + (b - a) / 3 - 15, a + (b - a) * 2 / 3 - 15, b - 36].forEach((x, i) => by(x, x + (i % 3 ? 30 : 36), yi, yj, z0 + 30, zR - 30, COL.wall, xa));
          by(a + 36, b - 36, yo - s * 25, yo - s * 29, z0 + 30, zR - 30, COL.mesh, ma);
          shaft(T([H.L + 14, zPr + 14]), Math.min(yo - s * PT, yo - s * 6), Math.max(yo - s * PT, yo - s * 6), 42, COL.post, 0, 20);                 // หูแขวนฝาท้ายบนหัวเสาท้าย
        }
      });
      // แผงหน้า: แผ่นลอนนอนระหว่างเสาหน้า ราวบน และบังแค็บ (ชั้นยื่นไปหน้ารถ + แผ่นข้าง + ท่อราว)
      const yq = hw - PT, nr = Math.max(2, Math.round(hF / 135));
      by(0, 26, -yq, yq, FT, zF, COL.wall, xa);
      for (let i = 0; i < nr; i++) { const z0 = FT + (hF - 40) * (i + 0.28) / nr, z1 = z0 + (hF - 40) / nr * 0.46; [-6, 32].forEach(x => band([[x, -yq, z0], [x, yq, z0], [x, yq, z1], [x, -yq, z1]], xa)); }
      by(-20, 31, -yq - 6, yq + 6, zF - 2, zF + 34, COL.post, xa);
      if (hi) {
        by(-320, -24, -hw + 12, hw - 12, zF + 58, zF + 90, COL.post, xa);
        const ck = blob([[-320, zF + 90, 0], [-320, zF + 58, 0], [-26, zF - 300, 0], [8, zF - 300, 0], [PW + 45, zF + 2, 0], [PW - 10, zF + 90, 0]]);
        pair(s => plate(ck, s * (hw - 6), 8, COL.post, 0, T, xa));
        shaft(T([2, zF + 72]), -(hw - 130), hw - 130, 24, COL.post, 1, 16);
      }
      // ฝาท้าย: กรอบ แผ่นฝา ลอนนอน · คอกสูง = ตะแกรงเหนือฝาท้าย แขวนจากหัวเสาท้าย
      const yt = hw - PT + 22, zb2 = FT - 2, zt2 = FT + th - 2, x0t = H.L - 6, ph2 = zt2 - 50 - (zb2 + 36);
      by(x0t, x0t + 48, -yt, yt, zt2 - 50, zt2, COL.wall, xa); by(x0t, x0t + 48, -yt, yt, zb2, zb2 + 36, COL.wall, xa);
      pair(s => by(x0t, x0t + 48, s * yt, s * (yt - 25), zb2 + 36, zt2 - 50, COL.wall, xa));
      by(x0t + 10, x0t + 32, -yt + 25, yt - 25, zb2 + 36, zt2 - 50, COL.wall, xa);
      [[0.12, 0.3], [0.44, 0.62], [0.76, 0.92]].forEach(([f0, f1]) => { const z0 = zb2 + 36 + ph2 * f0, z1 = zb2 + 36 + ph2 * f1, x = x0t + 38; band([[x, -yt + 25, z0], [x, yt - 25, z0], [x, yt - 25, z1], [x, -yt + 25, z1]], xa); });
      if (hi && zR - (zt2 + 20) > 90) {
        const z0 = zt2 + 20, zm = (z0 + zR) / 2;
        [z0, zm - 15, zR - 30].forEach(z => by(x0t + 8, x0t + 44, -yt, yt, z, z + 30, COL.wall, xa));
        [-yt, -15, yt - 40].forEach((y, i) => by(x0t + 8, x0t + 44, y, y + (i === 1 ? 30 : 40), z0 + 30, zR - 30, COL.wall, xa));
        by(x0t + 24, x0t + 28, -yt + 40, yt - 40, z0 + 30, zR - 30, COL.mesh, ma);
      }
      ps.C = C;
      return ps;
    }
    // ---- มุมมอง: ฉายขนาน · raw = [ขวา, ลง, ลึก (ไกลผู้ดู = มาก)] ในหน่วย มม.
    function view(w, h) {
      const cy = Math.cos(vs.yaw), sy = Math.sin(vs.yaw), ce = Math.cos(vs.el), se = Math.sin(vs.el);
      const raw = p => { const xr = p[0] * cy - p[1] * sy, yr = p[0] * sy + p[1] * cy; return [xr, -(yr * se + p[2] * ce), yr * ce - p[2] * se]; };
      if (!vs.fit || vs.fit.k !== w + "x" + h) {              // จัดภาพให้พอดี: กรอบของทั้งการเคลื่อนที่ (วางราบถึงยกสุด) ในมุมมองนี้
        const hi = hiOn(), top = FT + (hi ? Math.max(2 * sh, H.front_h > 0 ? H.front_h : 0) + 96 : Math.max(sh, fh, th) + 40), xf = hi ? -325 : -25, pts = [];
        [0, DMAX / 2, DMAX].forEach(d => [[xf, zr0], [H.L + 45, zr0], [xf, top], [H.L + 45, top]].forEach(c => { const r = rot(c, d); [-1, 1].forEach(sd => pts.push(raw([r[0], sd * H.W / 2, r[1]]))); }));
        const zlo = Math.min(zs0, H.base[1] - 45, P[0][2] - 45);
        [sx0, sx1].forEach(x => [-1, 1].forEach(sd => pts.push(raw([x, sd * H.W / 2, zlo]))));
        const us = pts.map(v => v[0]), vv = pts.map(v => v[1]), u0 = Math.min(...us), u1 = Math.max(...us), v0 = Math.min(...vv), v1 = Math.max(...vv);
        vs.fit = { k: w + "x" + h, u: (u0 + u1) / 2, v: (v0 + v1) / 2, sc: Math.min(w / ((u1 - u0) * 1.08 || 1), h / ((v1 - v0) * 1.1 || 1)) };
      }
      const sc = vs.fit.sc * vs.zoom;
      return { cy, sy, ce, se, sc, raw, pr: p => { const r = raw(p); return [w / 2 + (r[0] - vs.fit.u) * sc + vs.px, h / 2 + (r[1] - vs.fit.v) * sc + vs.py, r[2]]; } };
    }
    const bgOf = () => (getComputedStyle(cv).backgroundColor.match(/[\d.]+/g) || [244, 246, 248]).slice(0, 3).map(Number);
    function drawGL(V, w, h, bg) {
      let nv = 0; for (const f of F) nv += (f.p.length - 2) * 3;
      if (!arr || arr.length < nv * 11) arr = new Float32Array(Math.ceil(nv * 11 * 1.25));
      let o = 0, nOp = 0;
      for (let pass = 0; pass < 2; pass++) {
        for (const f of F) {
          if ((f.a < 1) !== (pass === 1)) continue;
          const p = f.p, c = f.c; let fn = null;
          if (!f.n) {
            let ax = 0, ay = 0, az = 0;
            for (let i = 0; i < p.length; i++) { const a = p[i], b = p[(i + 1) % p.length]; ax += (a[1] - b[1]) * (a[2] + b[2]); ay += (a[2] - b[2]) * (a[0] + b[0]); az += (a[0] - b[0]) * (a[1] + b[1]); }
            const l = Math.hypot(ax, ay, az) || 1; fn = [ax / l, ay / l, az / l];
          }
          for (let i = 1; i < p.length - 1; i++) for (const k of [0, i, i + 1]) {
            const v = p[k], n = f.n ? f.n[k] : fn;
            arr[o++] = v[0]; arr[o++] = v[1]; arr[o++] = v[2]; arr[o++] = n[0]; arr[o++] = n[1]; arr[o++] = n[2];
            arr[o++] = c[0] / 255; arr[o++] = c[1] / 255; arr[o++] = c[2] / 255; arr[o++] = f.a; arr[o++] = f.m;
          }
        }
        if (pass === 0) nOp = o / 11;
      }
      const { cy, sy, ce, se, sc } = V, kx = sc * 2 / w, ky = sc * 2 / h, R = H.L + H.W + 1200;       // ช่วงความลึกพอดีกับตัวกระบะ: แยกผิวที่ห่างกันไม่กี่ มม. ได้แม้บัฟเฟอร์ความลึก 16 บิต
      gl.viewport(0, 0, cv.width, cv.height);
      gl.clearColor(bg[0] / 255, bg[1] / 255, bg[2] / 255, 1); gl.clearDepth(1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.useProgram(prog); gl.bindBuffer(gl.ARRAY_BUFFER, glBuf); gl.bufferData(gl.ARRAY_BUFFER, arr.subarray(0, o), gl.DYNAMIC_DRAW);
      [[loc.P, 3, 0], [loc.N, 3, 12], [loc.C, 4, 24], [loc.M, 1, 40]].forEach(([l, n, off]) => { if (l >= 0) { gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, n, gl.FLOAT, false, 44, off); } });
      gl.uniformMatrix4fv(loc.uM, false, new Float32Array([cy * kx, sy * se * ky, sy * ce / R, 0, -sy * kx, cy * se * ky, cy * ce / R, 0, 0, ce * ky, -se / R, 0, -vs.fit.u * kx + vs.px * 2 / w, vs.fit.v * ky - vs.py * 2 / h, 0, 1]));
      gl.uniformMatrix3fv(loc.uR, false, new Float32Array([cy, sy * se, sy * ce, -sy, cy * se, cy * ce, 0, ce, -se]));
      gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); gl.disable(gl.BLEND); gl.depthMask(true);
      gl.drawArrays(gl.TRIANGLES, 0, nOp);
      if (o / 11 > nOp) {
        gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.depthMask(false);
        gl.drawArrays(gl.TRIANGLES, nOp, o / 11 - nOp);
        gl.depthMask(true); gl.disable(gl.BLEND);
      }
    }
    function draw2D(V, w, h, dpr, bg, dark) {              // ไม่มี WebGL: เรียงจากไกลไปใกล้ ลงเงาตามทิศผิว
      const g = g2;
      g.setTransform(dpr, 0, 0, dpr, 0, 0); g.fillStyle = `rgb(${bg.join(",")})`; g.fillRect(0, 0, w, h);
      const out = F.map(f => {
        const s = f.p.map(V.pr); let d = 0; s.forEach(v => { d += v[2]; });
        const a = f.p[0], b = f.p[1], c = f.p[2], ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2], vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
        let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx; const nl = Math.hypot(nx, ny, nz) || 1; nx /= nl; ny /= nl; nz /= nl;
        return { s, d: d / s.length, f, lit: 0.6 + 0.4 * Math.abs(nx * 0.35 + ny * -0.45 + nz * 0.82) };
      }).sort((p1, p2) => p2.d - p1.d);
      g.lineJoin = "round";
      for (const o of out) {
        const c = o.f.c.map(v => Math.round(v * o.lit));
        g.globalAlpha = o.f.a; g.fillStyle = `rgb(${c[0]},${c[1]},${c[2]})`;
        g.strokeStyle = o.f.ns || o.f.n ? g.fillStyle : o.f.a < 1 ? (dark ? "rgba(200,215,230,.55)" : "rgba(60,80,100,.55)") : `rgb(${c.map(v => Math.round(v * 0.72)).join(",")})`;
        g.lineWidth = o.f.a < 1 ? 0.9 : 0.6;
        g.beginPath(); o.s.forEach((v, i) => (i ? g.lineTo(v[0], v[1]) : g.moveTo(v[0], v[1]))); g.closePath(); g.fill(); g.stroke();
      }
      g.globalAlpha = 1;
    }
    function draw() {
      const dpr = Math.min(2, window.devicePixelRatio || 1), w = cv.clientWidth, h = cv.clientHeight;
      if (!w || !h) return;
      [cv, ov].forEach(c => { if (c && c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); } });
      const ps = build(vs.deg), V = view(w, h), bg = bgOf(), dark = bg[0] * 0.3 + bg[1] * 0.59 + bg[2] * 0.11 < 110;
      if (gl) drawGL(V, w, h, bg); else draw2D(V, w, h, dpr, bg, dark);
      const g = ov ? ov.getContext("2d") : g2, lb = q("[data-hs-lab]");
      if (ov) { g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h); }
      if (g && (!lb || lb.checked)) {                         // ชื่อสลัก: จุดกับป้าย ที่ตำแหน่งสลักบนระนาบกลางของชุดยก
        g.font = "12px sans-serif"; g.textBaseline = "middle"; g.lineWidth = 3; g.lineJoin = "round";
        const lf = (ps.B[0] < ps.C[0]) === (V.pr([1, 0, 0])[0] > V.pr([0, 0, 0])[0]);          // ปลายก้านอยู่ซ้ายของหูยกบนจอ = ป้ายปลายก้านชิดซ้ายของจุด (ไม่ทับป้ายหูยก)
        [[ps.C, "หูยก", -1, lf ? 1 : -1], [ps.A, "หัวเข่า", 1, 1], [ps.B, "ปลายก้านกระบอก", -1, lf ? -1 : 1], [H.base, "จุดหมุนบนเฟรมล่าง", 1, 1], [H.hinge, "บานพับท้าย", 1, 1]].forEach(([p, t, up, sd]) => {
          const v = V.pr([p[0], ym, p[1]]), tx = v[0] + sd * 9, ty = v[1] + up * 15;
          g.textAlign = sd < 0 ? "right" : "left";
          g.fillStyle = dark ? "#fff" : "#10161d"; g.beginPath(); g.arc(v[0], v[1], 3, 0, TAU); g.fill();
          g.globalAlpha = 0.38;                             // รุ่น 2.52–2.53: ชื่อสลักโปร่ง ไม่บังโมเดล (จุดสลักยังทึบ)
          g.strokeStyle = dark ? "rgba(16,22,29,.3)" : "rgba(255,255,255,.3)"; g.strokeText(t, tx, ty); g.fillText(t, tx, ty);
          g.globalAlpha = 1;
        });
      }
      const vb = q("[data-hs-val]");
      if (g && (!vb || vb.checked)) {                         // รุ่น 2.49: ค่าตัวเลขบนภาพ — กล่องข้างกระบอก (ความยาว ระยะชัก น้ำมัน) และมุมยกที่บานพับ
        const f0 = v => Math.round(v).toLocaleString("en-US"), f1 = v => (Math.round(v * 10) / 10).toLocaleString("en-US", { minimumFractionDigits: 1 });
        const hasMin = H.cyl_min > 0 && H.cyl_min <= H.flat + 3, ref = hasMin ? H.cyl_min : H.flat;
        const rows = [["กระบอกยาว", `${f0(ps.len)} มม.`], [hasMin ? "ระยะชักที่ใช้" : "ยืดจากวางราบ", `${f0(Math.max(0, ps.len - ref))} มม.`
          + (hasMin && H.cyl_max > H.cyl_min ? ` (${Math.round(100 * Math.max(0, ps.len - ref) / (H.cyl_max - H.cyl_min))} %)` : "")]];
        if (H.cyl_max > 0) rows.push(["ระยะชักที่เหลือ", `${f0(Math.max(0, H.cyl_max - ps.len))} มม.`]);
        if (H.bore > 0) rows.push(["น้ำมันที่จ่ายแล้ว", `${f1(H.cyl_n * Math.PI / 4 * H.bore * H.bore * Math.max(0, ps.len - H.flat) / 1e6)} ลิตร`]);
        // กล่องค่าชิดขอบภาพ (ไม่ทับโมเดล) พื้นโปร่ง สีฟ้า ไม่มีเส้นชี้ (รุ่น 2.51) — สีแดงสงวนไว้ให้ชิ้นที่ตรวจพบว่าทับกัน
        const KC = dark ? "#7dd3fc" : "#0369a1";
        const box = (anchor, sd, title, rs) => {
          g.font = "600 12px sans-serif";
          const lw = Math.max(...rs.map(r => g.measureText(r[0]).width), 0), vw = Math.max(...rs.map(r => g.measureText(r[1]).width), 0);
          const bw = Math.max(lw + vw + 30, g.measureText(title).width + 20), bh = 24 + rs.length * 17 + 4;
          const x = sd < 0 ? 10 : w - bw - 10, y = Math.max(10, Math.min(h - bh - 10, anchor[1] - bh / 2));
          g.fillStyle = dark ? "rgba(16,22,29,.62)" : "rgba(255,255,255,.72)"; g.strokeStyle = KC; g.lineWidth = 1;
          g.beginPath(); g.rect(x, y, bw, bh); g.fill(); g.stroke();
          g.textBaseline = "middle"; g.textAlign = "left"; g.fillStyle = KC; g.fillText(title, x + 10, y + 13);
          rs.forEach((r, i) => {
            const yy = y + 32 + i * 17;
            g.font = "12px sans-serif"; g.textAlign = "left"; g.fillStyle = dark ? "#c9d3de" : "#46525f"; g.fillText(r[0], x + 10, yy);
            g.font = "600 12px sans-serif"; g.textAlign = "right"; g.fillStyle = dark ? "#fff" : "#10161d"; g.fillText(r[1], x + bw - 10, yy);
          });
        };
        const bs = H.base, mid = V.pr([(bs[0] + ps.B[0]) / 2, ym, (bs[1] + ps.B[1]) / 2]), hv = V.pr([H.hinge[0], ym, H.hinge[1]]);
        if (H.cyl_min > 0 || H.cyl_max > 0) rows.unshift(["กระบอกที่กรอก", `${H.cyl_min > 0 ? f0(H.cyl_min) : "?"}–${H.cyl_max > 0 ? f0(H.cyl_max) : "?"} มม.`]);
        box(mid, mid[0] <= hv[0] ? -1 : 1, `กระบอกไฮดรอลิก${H.bore > 0 ? " Ø" + f0(H.bore) : ""}`, rows);
        // รุ่น 2.56: ไม่รู้มุมยกสุด = บอกบนภาพว่ามุมปลายทางเป็นแค่ตัวอย่าง ไม่ใช่ขีดจำกัด
        const demo = !H.by;
        box(hv, mid[0] <= hv[0] ? 1 : -1, `มุมยก ${f1(vs.deg)}°`, demo ? [["ภาพยกถึง", `${f0(DMAX)}° (ตัวอย่าง)`], ["มุมยกสุดจริง", "ยังหาไม่ได้"]] : []);
        vals = { deg: vs.deg, rows, demo };
      } else vals = null;
      readout(ps);
    }
    let hkRows = [];
    let vals = null;                                        // ค่าตัวเลขที่วาดบนภาพครั้งล่าสุด (ให้ชุดทดสอบหน้าจอถามได้)
    function readout(ps) {
      const n1 = v => (Math.round(v * 10) / 10).toLocaleString("en-US", { minimumFractionDigits: 1 }), n0 = v => Math.round(v).toLocaleString("en-US");
      const set = (k, t) => { const el = q(`[data-hs-o="${k}"]`); if (el) el.textContent = t; };
      set("deg", `${n1(vs.deg)}°`);
      set("len", `${n0(ps.len)} มม.`);
      set("ext", H.cyl_min > 0 ? `${n0(Math.max(0, ps.len - H.cyl_min))} มม.` : `${n0(ps.len - H.flat)} มม. (จากตอนวางราบ)`);
      set("use", H.cyl_min > 0 && H.cyl_max > H.cyl_min ? `${Math.round(100 * Math.max(0, ps.len - H.cyl_min) / (H.cyl_max - H.cyl_min))} %` : "—");
      set("left", H.cyl_max > 0 ? `${n0(Math.max(0, H.cyl_max - ps.len))} มม.` : "—");
      const lc = st.res && st.res.lift_through && st.res.lift_through.force && st.res.lift_through.force.curve;   // รุ่น 2.59: แรงกระบอก ณ มุมนี้
      if (lc) {
        let j = 0; while (j + 1 < lc.length && lc[j + 1][0] <= vs.deg) j++;
        const a = lc[j], b = lc[Math.min(j + 1, lc.length - 1)], f = b[0] > a[0] ? Math.min(1, Math.max(0, (vs.deg - a[0]) / (b[0] - a[0]))) : 0;
        const kg = a[1] + (b[1] - a[1]) * f;
        set("thrust", vs.deg > lc[lc.length - 1][0] + 0.5 ? "—" : `${kg < 0 ? "รั้ง " : ""}${n0(Math.abs(kg))} กก.`);
      }
      let now = null;                                       // รุ่น 2.49: เน้นแถวของตารางระยะชักที่ตรงกับมุมที่ภาพแสดง
      hkRows.forEach(tr => { if (Number(tr.dataset.hkDeg) <= vs.deg + 0.05) now = tr; });
      hkRows.forEach(tr => tr.classList.toggle("now", tr === now));
      const sl = q("[data-hs-deg]"); if (sl && document.activeElement !== sl) sl.value = vs.deg;
      const end = q("[data-hs-end]"); if (end) end.hidden = vs.deg < DMAX - 0.05;
      const ce = q("[data-hs-o=\"clash\"]");
      if (ce) {
        const hh = hitsAt(vs.deg);
        ce.textContent = !H.clash ? "—" : hh.length ? hh.map(h => `${h.a} ทับ ${h.b}`).join(" · ") : "ไม่พบชิ้นส่วนทับกันที่มุมนี้";
        ce.classList.toggle("hit", hh.length > 0);
      }
    }
    // จำนวนจุดบนผืนวาดที่มีภาพ (สีต่างจากพื้นหลัง) — ใช้ตรวจว่าภาพวาดขึ้นจริง
    function ink() {
      draw();
      const w = cv.width, h = cv.height, bg = bgOf(); let px, n = 0;
      if (gl) { px = new Uint8Array(w * h * 4); gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px); } else px = g2.getImageData(0, 0, w, h).data;
      for (let i = 0; i < px.length; i += 16) if (Math.abs(px[i] - bg[0]) + Math.abs(px[i + 1] - bg[1]) + Math.abs(px[i + 2] - bg[2]) > 24) n++;
      return n;
    }
    // ---- เล่นภาพ: ยกขึ้นจนสุด ค้างครู่หนึ่ง แล้ววางลง วนไป
    // รุ่น 2.65: ความเร็วตามกระบอก — ปั๊มจ่ายน้ำมันคงที่ กระบอกจึงยืดด้วยอัตราคงที่ มุมยกไม่ได้เปลี่ยนสม่ำเสมอ (เร่งเวลาจากของจริง)
    const SN = 240, SL = (() => {
      try {
        const a = []; for (let i = 0; i <= SN; i++) a.push(pose(DMAX * i / SN).len);
        for (let i = 1; i <= SN; i++) if (!(a[i] > a[i - 1])) return null;
        return a;
      } catch (_) { return null; }
    })();
    const lenAt = d => { const x = Math.max(0, Math.min(SN, d / DMAX * SN)), i = Math.min(SN - 1, Math.floor(x)); return SL[i] + (SL[i + 1] - SL[i]) * (x - i); };
    const degAt = L => {
      if (L <= SL[0]) return 0;
      if (L >= SL[SN]) return DMAX;
      let lo = 0, hi = SN;
      while (hi - lo > 1) { const m = (lo + hi) >> 1; if (SL[m] <= L) lo = m; else hi = m; }
      return DMAX * (lo + (L - SL[lo]) / (SL[hi] - SL[lo])) / SN;
    };
    vs.speed = SL ? "stroke" : "angle";
    const T_UP = 5.5, T_DOWN = 4.0;              // วินาทีของภาพ: ยกจนสุด · วางลง (ของจริงช้ากว่านี้หลายเท่า)
    function tick(now) {
      if (!vs.play) return;
      const dt = Math.min(0.05, (now - (vs.t || now)) / 1000); vs.t = now;
      if (vs.hold > 0) vs.hold -= dt;
      else {
        if (SL) vs.deg = degAt(lenAt(vs.deg) + vs.dir * dt * (SL[SN] - SL[0]) / (vs.dir > 0 ? T_UP : T_DOWN));
        else vs.deg += vs.dir * dt * DMAX / 4.5;
        if (vs.deg >= DMAX) { vs.deg = DMAX; vs.dir = -1; vs.hold = 0.9; }
        if (vs.deg <= 0) { vs.deg = 0; vs.dir = 1; vs.hold = 0.6; }
      }
      draw(); vs.raf = requestAnimationFrame(tick);
    }
    function play(on) {
      vs.play = on; vs.t = 0; cancelAnimationFrame(vs.raf);
      const b = q("[data-hs-play]"); if (b) { b.textContent = on ? "■ หยุด" : "▶ เล่น"; b.classList.toggle("on", on); }
      if (on) { if (vs.deg >= DMAX) vs.dir = -1; vs.raf = requestAnimationFrame(tick); }
    }
    hkRows = [...host.querySelectorAll("[data-hk-deg]")];
    hkRows.forEach(tr => { tr.onclick = () => { play(false); vs.deg = Math.min(DMAX, Number(tr.dataset.hkDeg)); draw(); }; });
    const sl = q("[data-hs-deg]");
    if (sl) { sl.min = 0; sl.max = DMAX; sl.step = 0.1; sl.value = 0; sl.oninput = () => { play(false); const v = Number(sl.value); vs.deg = v > DMAX - 0.1 ? DMAX : v; draw(); }; }   // ขั้นสุดท้ายของแถบ = มุมยกสุดพอดี
    const pb = q("[data-hs-play]"); if (pb) pb.onclick = () => play(!vs.play);
    ["[data-hs-lab]", "[data-hs-val]", "[data-hs-xray]", "[data-hs-rack]"].forEach(s => { const el = q(s); if (el) el.onchange = () => { if (s === "[data-hs-rack]") vs.fit = null; if (!vs.play) draw(); }; });
    const VIEW = { side: [0, 0.02], iso: [0.62, 0.16], front: [1.22, 0.1], under: [0.5, -0.3] };   // หน้า = มองจากหัวรถ เห็นใต้ท้องกระบะตอนยก
    host.querySelectorAll("[data-hs-view]").forEach(b => { b.onclick = () => { [vs.yaw, vs.el] = VIEW[b.dataset.hsView]; vs.zoom = 1; vs.px = vs.py = 0; vs.fit = null; draw(); }; });
    // ลาก = หมุนมุมมอง · Shift+ลาก หรือปุ่มขวา/ปุ่มกลางลาก = เลื่อนภาพ · ล้อเมาส์ = ซูมเข้าหาจุดที่ชี้ · ดับเบิลคลิก = จัดภาพพอดี
    let dragp = null;
    cv.addEventListener("pointerdown", e => { dragp = { x: e.clientX, y: e.clientY, yaw: vs.yaw, el: vs.el, px: vs.px, py: vs.py, pan: e.shiftKey || e.button === 1 || e.button === 2 }; try { cv.setPointerCapture(e.pointerId); } catch (_) { /* ไม่จำเป็น */ } });
    cv.addEventListener("pointermove", e => {
      if (!dragp) return;
      const dx = e.clientX - dragp.x, dy = e.clientY - dragp.y;
      if (dragp.pan) { vs.px = dragp.px + dx; vs.py = dragp.py + dy; } else { vs.yaw = dragp.yaw - dx * 0.008; vs.el = Math.max(-1.2, Math.min(1.45, dragp.el + dy * 0.008)); }
      if (!vs.play) draw();
    });
    ["pointerup", "pointercancel"].forEach(ev => cv.addEventListener(ev, () => { dragp = null; }));
    cv.addEventListener("contextmenu", e => e.preventDefault());
    cv.addEventListener("dblclick", () => { vs.zoom = 1; vs.px = vs.py = 0; vs.fit = null; if (!vs.play) draw(); });
    cv.addEventListener("wheel", e => {
      e.preventDefault();
      const r = cv.getBoundingClientRect(), mx = e.clientX - r.left - r.width / 2, my = e.clientY - r.top - r.height / 2;
      const z = Math.max(0.5, Math.min(12, vs.zoom * (e.deltaY < 0 ? 1.12 : 1 / 1.12))), k = z / vs.zoom;
      vs.px = mx - k * (mx - vs.px); vs.py = my - k * (my - vs.py); vs.zoom = z;
      if (!vs.play) draw();
    }, { passive: false });
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => { if (!vs.play) draw(); }) : null;
    if (ro) ro.observe(cv);
    draw();
    return { set(deg) { play(false); vs.deg = Math.max(0, Math.min(DMAX, deg)); draw(); }, play, stop() { play(false); if (ro) ro.disconnect(); }, ink, mode: gl ? "gl" : "2d", state: vs, vals: () => vals };
  }
  // กล่องภาพจำลองการยก (2.43): เปิดจากปุ่ม "▶ จำลองการยก" บนแถบเครื่องมือของภาพ 3 มิติ — ใช้ผลวิเคราะห์ล่าสุด (st.res.hoist)
  let hsSim = null;
  function hsClose() {
    const d = $("#hsDlg");
    if (hsSim) { hsSim.stop(); hsSim = null; }
    if (d) { d.hidden = true; $(".dlg", d).innerHTML = ""; }
  }
  // รุ่น 2.46: สรุปผลตรวจการชนระหว่างยก (res.hoist.clash) ในกล่องภาพจำลอง
    // รุ่น 2.48: วิเคราะห์ระยะชักของกระบอก (ชุดยกแบบกรรไกร) — ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน
  // sim = อยู่ในกล่องภาพจำลองการยก (รุ่น 2.49): เปิดไว้เสมอ แถวของมุมปัจจุบันถูกเน้น และคลิกแถวเพื่อไปที่มุมนั้น
  /* รุ่น 2.59: แรงของชุดยกตลอดช่วงยก · น้ำหนักลงเพลาและเสถียรภาพตอนเท (ผลจากฝั่งคำนวณ r.lift_through)
   * ข้อมูลและคำเตือน ไม่ใช่แถวเกณฑ์ · กราฟ: แรงกระบอกที่ต้องใช้ตามมุมยก (เส้นเดียว แกนเดียว) + เส้นอ้างอิงแรงดันของกระบอก */
  function liftChart(fo) {
    // แผงผลกว้างราว 400 px: วาดที่ขนาดจริง (ตัวหนังสือไม่ถูกย่อ) · ค่าที่จุดสำคัญอยู่ในบรรทัดใต้กราฟ ไม่วางป้ายทับเส้น
    const W = 400, H = 196, ml = 50, mr = 12, mt = 22, mb = 36, c = fo.curve;
    const xmax = Math.max(c[c.length - 1][0], 1), ys = c.map(p => p[1]);
    const ymax = Math.max(...ys, fo.cap || 0) * 1.1, ymin = Math.min(0, ...ys) * 1.1;
    const X = d => ml + (W - ml - mr) * d / xmax, Y = v => mt + (H - mt - mb) * (ymax - v) / (ymax - ymin || 1), r1 = v => Math.round(v * 10) / 10;
    const raw = (ymax - ymin) / 4, mag = Math.pow(10, Math.floor(Math.log10(raw || 1))), stp = [1, 2, 5, 10].map(m => m * mag).find(m => m >= raw) || raw;
    let g = "";
    for (let v = Math.ceil(ymin / stp) * stp; v <= ymax + 1e-9; v += stp)
      g += `<line class="lc-grid${Math.abs(v) < 1e-9 ? " lc-zero" : ""}" x1="${ml}" x2="${W - mr}" y1="${r1(Y(v))}" y2="${r1(Y(v))}"/><text class="lc-tick" x="${ml - 6}" y="${r1(Y(v) + 4)}" text-anchor="end">${n0(v)}</text>`;
    for (let d = 0; d <= xmax + 1e-9; d += xmax > 50 ? 10 : 5)
      g += `<text class="lc-tick" x="${r1(X(d))}" y="${H - mb + 14}" text-anchor="middle">${d}°</text>`;
    const pts = c.map(p => `${r1(X(p[0]))},${r1(Y(p[1]))}`).join(" ");
    const dot = q => `<circle class="lc-dot" cx="${r1(X(q.deg))}" cy="${r1(Y(q.thrust))}" r="4"/>`;
    const pkLate = fo.peak.deg > 1 && fo.peak.thrust > fo.start.thrust * 1.02, last = fo.tab[fo.tab.length - 1];
    const d1 = v => Math.round(v * 10) / 10, kg = q => `${q.thrust < 0 ? "รั้ง " : ""}${n0(Math.abs(q.thrust))} กก.`;
    return `<div class="lc-wrap" data-lift-chart><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="กราฟแรงกระบอกที่ต้องใช้ตามมุมยก">
        <text class="lc-tick" x="2" y="11">แรงกระบอกที่ต้องใช้ (กก. รวมทุกตัว)</text><text class="lc-tick" x="${r1((ml + W - mr) / 2)}" y="${H - 5}" text-anchor="middle">มุมยกของกระบะ</text>${g}
        ${fo.cap ? `<line class="lc-cap" x1="${ml}" x2="${W - mr}" y1="${r1(Y(fo.cap))}" y2="${r1(Y(fo.cap))}"/>` : ""}
        <polyline class="lc-line" points="${pts}"/>${dot(fo.start)}${pkLate ? dot(fo.peak) : ""}${dot(last)}
        <line class="lc-cross" data-lc-x y1="${mt}" y2="${H - mb}" hidden/><circle class="lc-dot" data-lc-dot r="4" hidden/>
        <rect data-lc-hit x="${ml}" y="${mt}" width="${W - ml - mr}" height="${H - mt - mb}" fill="transparent"/></svg><div class="lc-tip" data-lc-tip hidden></div>
        <p class="lc-key"><span><i class="lc-k-line"></i>แรงที่ต้องใช้: เริ่มยก <b>${kg(fo.start)}</b>${pkLate ? ` · สูงสุด <b>${kg(fo.peak)}</b> ที่ ${d1(fo.peak.deg)}°` : ""} · ยกสุด (${d1(last.deg)}°) <b>${kg(last)}</b></span>
          ${fo.cap ? `<span><i class="lc-k-cap"></i>กระบอกดันได้ <b>${n0(fo.cap)} กก.</b> ที่ ${n0(fo.pressure)} บาร์</span>` : ""}</p></div>`;
  }
  function liftWire(root) {
    $$("[data-lift-chart]", root).forEach(w => {
      const r = st.res, fo = r && r.lift_through && r.lift_through.force;
      const hit = $("[data-lc-hit]", w), tip = $("[data-lc-tip]", w), cx = $("[data-lc-x]", w), dot = $("[data-lc-dot]", w), svg = $("svg", w);
      if (!fo || !hit) return;
      const c = fo.curve, xmax = Math.max(c[c.length - 1][0], 1), area = fo.bore ? fo.cyl_n * Math.PI / 4 * fo.bore * fo.bore : 0;
      const x0 = +hit.getAttribute("x"), wd = +hit.getAttribute("width");
      const ys = c.map(p => p[1]), ymax = Math.max(...ys, fo.cap || 0) * 1.1, ymin = Math.min(0, ...ys) * 1.1, y0 = +hit.getAttribute("y"), hh = +hit.getAttribute("height");
      const off = () => { tip.hidden = true; cx.setAttribute("hidden", ""); dot.setAttribute("hidden", ""); };
      hit.addEventListener("mousemove", ev => {
        const bb = svg.getBoundingClientRect(), sx = svg.viewBox.baseVal.width / bb.width, px = (ev.clientX - bb.left) * sx;
        const d = Math.min(xmax, Math.max(0, (px - x0) / wd * xmax));
        let j = 0; for (let i = 1; i < c.length; i++) if (Math.abs(c[i][0] - d) < Math.abs(c[j][0] - d)) j = i;
        const [deg, kg] = c[j], gx = x0 + wd * deg / xmax, gy = y0 + hh * (ymax - kg) / (ymax - ymin || 1);
        cx.removeAttribute("hidden"); cx.setAttribute("x1", gx); cx.setAttribute("x2", gx);
        dot.removeAttribute("hidden"); dot.setAttribute("cx", gx); dot.setAttribute("cy", gy);
        tip.hidden = false;
        tip.innerHTML = `<b>มุมยก ${Math.round(deg * 10) / 10}°</b><br>${kg < 0 ? "กระบอกต้องรั้ง" : "แรงกระบอก"} ${n0(Math.abs(kg))} กก.`
          + (area ? `<br>ความดัน ${n0(Math.abs(kg) * 9.81 / area * 10)} บาร์` : "") + (fo.cap ? `<br>${Math.round(100 * kg / fo.cap)} % ของแรงดันกระบอก` : "");
        const left = gx / sx; tip.style.left = `${Math.min(Math.max(left + 10, 0), bb.width - 150)}px`; tip.style.top = `${Math.max(gy / sx - 56, 0)}px`;
      });
      hit.addEventListener("mouseleave", off);
    });
  }
  function liftHtml(r, sim) {
    const k = r.lift_through;
    if (!k) return "";
    const f1 = v => (Math.round(v * 10) / 10).toLocaleString("th-TH", { maximumFractionDigits: 1 });
    const fo = k.force, ax = k.axle, sd = k.side, li = [];
    const endTxt = { stroke: "กระบอกสุดระยะชัก", stop: "ตัวหยุดมุมยก", linkage: "ชุดแขนถึงขีด", want: "มุมยกที่ต้องการ — ยังไม่รู้มุมยกสุดจริง" }[k.end_by] || "มุมตัวอย่างของโปรแกรม — ยังไม่รู้มุมยกสุดจริง";
    const src = { given: "ค่าที่กรอก", sides: "ครึ่งความสูงฝาข้าง — ของเต็มเสมอขอบ", floor: "ไม่มีฝาข้าง — ถือว่าอยู่ที่ระดับพื้น" }[k.load.src];
    li.push(`<b>กรณีที่คิด:</b> ${esc(k.case)} · ไล่ถึงมุมยก <b>${f1(k.end)}°</b> (${endTxt}) · ของบรรทุก ${n0(k.load.kg)} กก. จุดศูนย์ถ่วงห่างจากหน้ากระบะ ${n0(k.load.x)} มม.
      สูงเหนือพื้น <b>${n0(k.load.cg_h)} มม.</b> (${src}) · <b>คิดแบบของยังอยู่ครบไม่ไหลออก</b>`);
    const bar = q => q.bar != null ? ` = ${n0(q.bar)} บาร์` : "";
    if (fo) {
      li.push(`แรงกระบอกตอนเริ่มยก <b>${n0(fo.start.thrust)} กก.</b>${bar(fo.start)} · สูงสุดตลอดช่วงยก <b>${n0(fo.peak.thrust)} กก.</b>${bar(fo.peak)} ที่ ${f1(fo.peak.deg)}°`
        + (fo.cap ? ` · กระบอกดันได้ ${n0(fo.cap)} กก. ที่ ${n0(fo.pressure)} บาร์` : " · ใส่ขนาดลูกสูบและความดันเพื่อเทียบกับแรงที่กระบอกดันได้"));
      li.push(`แรงที่บานพับท้ายสูงสุด <b>${n0(fo.hinge_peak.hinge)} กก.</b> ที่ ${f1(fo.hinge_peak.deg)}° (แนวนอน ${n0(Math.abs(fo.hinge_peak.hx))} · แนวดิ่ง ${n0(Math.abs(fo.hinge_peak.hz))} กก. รวมสองข้าง)
        · แรงที่สลักหูยกสูงสุด ${n0(fo.top_peak.top)} กก. ที่ ${f1(fo.top_peak.deg)}° — กำลังของสลัก/หูบานพับและจุดหมุนบนเฟรมล่างจากแรงนี้ ดูแถวข้อมูลในตารางข้อกำหนด (สูตรมืออย่างง่าย ไม่รวมในผลตัดสิน)`);
    } else li.push("ชุดยกนี้ยังไม่ได้กรอกตำแหน่งสลักของกลไกแบบกรรไกร จึงไม่มีแรงของชุดยกตามมุม (มีเฉพาะน้ำหนักลงเพลา)");
    if (ax) {
      li.push((ax.liftoff != null
        ? `น้ำหนักลงเพลาหน้า: วางราบ ${n0(ax.front0)} กก. → <b>เป็นศูนย์ที่ ${f1(ax.liftoff)}° (หน้ารถลอย)</b> น้ำหนักทั้งคัน ${n0(ax.total)} กก. ลงเพลาหลัง — เลยมุมนี้รถไม่อยู่ในสมดุลแล้ว จึงไม่มีค่าในตาราง`
        : `น้ำหนักลงเพลาหน้า: วางราบ ${n0(ax.front0)} กก. → ต่ำสุด <b>${n0(ax.front_min.front)} กก.</b> ที่ ${f1(ax.front_min.deg)}° · เพลาหลังสูงสุด <b>${n0(ax.rear_max.rear)} กก.</b> ที่ ${f1(ax.rear_max.deg)}° (น้ำหนักรวม ${n0(ax.total)} กก.)`)
        + (ax.gawr_r ? ` · พิกัดเพลาหลังที่กรอก ${n0(ax.gawr_r)} กก.` : ""));
      if (ax.back && ax.liftoff == null) li.push(ax.back.in_bed
        ? `ที่มุมยกสุด หน้ารถจะลอยเมื่อของบรรทุกทั้งหมดไปอยู่หลังตำแหน่ง <b>${n0(ax.back.x)} มม.</b> จากหน้ากระบะ (ท้ายกระบะอยู่ที่ ${n0(ax.L)} มม.)`
        : "ที่มุมยกสุด ต่อให้ของบรรทุกทั้งหมดไปอยู่ท้ายสุดของกระบะ น้ำหนักลงเพลาหน้ายังไม่เป็นศูนย์ (คิดแบบสถิต)");
    }
    if (sd) li.push(`ความสูงจุดศูนย์ถ่วงรวมจากพื้นดิน ${n0(sd.start.cg_h)} → <b>${n0(sd.end.cg_h)} มม.</b> · มุมเอียงข้างที่รถเริ่มล้ม (คิดแบบรถแข็ง) ${f1(sd.start.tip_deg)}° → <b>${f1(sd.end.tip_deg)}°</b>
      (ล้อห่าง ${n0(sd.track)} มม. · จุดศูนย์ถ่วงรถเปล่าสูง ${n0(sd.kerb_cg_h)} มม. ${sd.kerb_cg_src === "given" ? "ค่าที่กรอก" : "<b>ค่าสมมติของโปรแกรม</b> ไม่ใช่ข้อมูลผู้ผลิต"}) — รถจริงล้มที่มุมน้อยกว่านี้ ใช้เทียบระหว่างแบบเท่านั้น`);
    // รุ่น 2.64: เฟรมล่างตอนยก · พื้นเอียงข้าง/ของเยื้องข้าง
    const sb = k.sub, la = k.lateral;
    if (sb) li.push(`<span data-lift-sub>เฟรมล่างตอนยก (${esc(sb.sec)} × ${sb.n_rail}): แรงดัด + แรงตามแนวสูงสุด <b>${n0(sb.stress.value)} MPa</b> = ${n0(sb.u * 100)} % ของค่าที่ยอมให้ ${n0(sb.allow)} MPa
      ที่ ${n0(sb.stress.x)} มม. จากหน้ากระบะ มุมยก ${f1(sb.stress.deg)}° · จุดยึดกับแชสซีรับแรงกดสูงสุด <b>${n0(sb.down.down)} กก.</b> ที่ ${n0(sb.down.x)} มม.`
      + (sb.up.up > 0.5 ? ` · <b>ถูกดึงขึ้นสูงสุด ${n0(sb.up.up)} กก.</b> ที่ ${n0(sb.up.x)} มม.` : " · ไม่มีจุดยึดที่ถูกดึงขึ้น") + ` (รวมสองข้าง) — คิดแบบถ่ายแรงที่จุดยึดเท่านั้น (ขอบบน)</span>`);
    if (la) {
      const cond = `พื้นเอียงข้าง <b>${f1(la.slope)}°</b>${la.slope_src === "example" ? " (มุมตัวอย่างของโปรแกรม ไม่ใช่เกณฑ์)" : ""}${la.off_y ? ` · ของเยื้องข้าง ${n0(la.off_y)} มม.` : ""}`;
      li.push(`<span data-lift-lat>${cond}`
        + (la.hinge ? `: บานพับข้างต่ำรับสูงสุด <b>${n0(la.hinge.heavy)} กก.</b> ที่ ${f1(la.hinge.deg)}° = <b>${(Math.round(la.hinge.ratio * 100) / 100).toLocaleString("th-TH")} เท่า</b>ของตอนแบ่งแรงเท่ากัน
          (บานพับห่างกัน ${n0(la.span)} มม.${la.span_src === "rails" ? " — ยังไม่ได้กรอก ใช้ระยะห่างคานยาว" : ""})${la.uplift_deg != null ? ` · บานพับข้างสูงถูกดึงขึ้นตั้งแต่ ${f1(la.uplift_deg)}°` : ""}` : "")
        + (la.low ? ` · น้ำหนักลงล้อข้างต่ำสูงสุด <b>${n0(la.low.low_pct)} %</b> ของทั้งคัน ที่ ${f1(la.low.deg)}° (คิดแบบรถแข็ง — รถจริงมากกว่านี้)` : " · กรอกระยะล้อและความสูงท้องพื้นเพื่อคิดน้ำหนักลงล้อข้างต่ำ") + `</span>`);
    }
    const lat = la ? `<p class="lc-cap-t"><b>เทบนพื้นเอียงข้าง ${f1(la.slope)}°${la.off_y ? ` · ของเยื้องข้าง ${n0(la.off_y)} มม.` : ""}</b> — บานพับ = แรงลัพธ์ต่อชุด (กก.) · ล้อข้างต่ำ = ส่วนของน้ำหนักทั้งคันที่ลงล้อข้างต่ำ · ล้มข้าง = มุมเอียงข้างที่รถแข็งเริ่มล้ม</p>
        <div class="scroll"><table class="fea-tbl lc-tbl" data-lift-lateral><thead><tr><th class="r">มุมยก</th>${la.hinge ? `<th class="r">บานพับ แบ่งเท่ากัน</th><th class="r">บานพับข้างต่ำ</th><th class="r">เท่า</th>` : ""}
        ${la.low ? `<th class="r">ล้อข้างต่ำ %</th><th class="r">ล้มข้าง</th>` : ""}</tr></thead><tbody>${la.rows.map((q, i) =>
      `<tr${i === la.rows.length - 1 ? ' class="hk-end"' : ""}><td class="r mono">${f1(q.deg)}°</td>${la.hinge ? `<td class="r mono">${n0(q.each)}</td><td class="r mono">${n0(q.heavy)}${q.uplift ? " ↑" : ""}</td><td class="r mono">${q.ratio == null ? "—" : f1(q.ratio)}</td>` : ""}
        ${la.low ? `<td class="r mono">${q.low_pct >= 100 ? "ล้ม" : n0(q.low_pct)}</td><td class="r mono">${f1(q.tip_deg)}°</td>` : ""}</tr>`).join("")}</tbody></table></div>
        ${la.hinge ? `<p class="note">↑ = บานพับข้างสูงถูกดึงขึ้น (แรงกลับทิศ) · คิดแบบชุดยกไม่ช่วยต้านการเอียงข้าง โมเมนต์เอียงทั้งหมดลงที่บานพับ (ขอบบน)</p>` : ""}` : "";
    const warn = (k.warn || []).map(w => `<div class="warnbar" data-lift-warn="${esc(w.k)}"><b>ตอนยก/เท:</b> ${esc(w.t)}</div>`).join("");
    const need = (k.need || []).map(q => `<p data-lift-need="${esc(q.k)}"><button class="btn sm" data-fea-fix="${esc(q.p)}">${esc(q.btn || "กรอกข้อมูลรถ ▶")}</button> <small>${esc(q.t)}</small></p>`).join("");
    const ft = fo ? `<p class="lc-cap-t"><b>แรงของชุดยกตามมุมยก</b> (กก. รวมสองข้าง) — % = แรงที่ต้องใช้เทียบกับแรงที่กระบอกดันได้ · หูยก/บานพับ = แรงลัพธ์ที่สลัก</p>
        <div class="scroll"><table class="fea-tbl lc-tbl" data-lift-force><thead><tr><th class="r">มุมยก</th><th class="r">กระบอก</th><th class="r">บาร์</th><th class="r">%</th>
        <th class="r">แขนล่าง</th><th class="r">หูยก</th><th class="r">บานพับ</th></tr></thead><tbody>${fo.tab.map(q =>
      `<tr${q.end ? ' class="hk-end"' : ""}><td class="r mono">${f1(q.deg)}°${q.end ? " (ยกสุด)" : ""}</td><td class="r mono">${n0(q.thrust)}</td><td class="r mono">${q.bar == null ? "—" : n0(q.bar)}</td>
        <td class="r mono">${q.pct == null ? "—" : n0(q.pct)}</td><td class="r mono">${n0(Math.abs(q.arm))} ${q.arm > 0 ? "อัด" : "ดึง"}</td><td class="r mono">${n0(q.top)}</td><td class="r mono">${n0(q.hinge)}</td></tr>`).join("")}</tbody></table></div>` : "";
    const at = ax ? `<p class="lc-cap-t"><b>น้ำหนักลงเพลาตามมุมยก</b> (กก.) — % = เพลาหน้าเทียบกับน้ำหนักรวม${sd ? " · จุดศูนย์ถ่วง = ความสูงของจุดศูนย์ถ่วงรวมจากพื้นดิน (มม.) · ล้มข้าง = มุมเอียงข้างที่รถเริ่มล้ม คิดแบบรถแข็ง" : ""}</p>
        <div class="scroll"><table class="fea-tbl lc-tbl" data-lift-axle><thead><tr><th class="r">มุมยก</th><th class="r">เพลาหน้า</th><th class="r">%</th><th class="r">เพลาหลัง</th>
        ${sd ? `<th class="r">จุดศูนย์ถ่วง</th><th class="r">ล้มข้าง</th>` : ""}</tr></thead><tbody>${ax.tab.map((q, i) =>
      `<tr${i === ax.tab.length - 1 ? ' class="hk-end"' : ""}><td class="r mono">${f1(q.deg)}°</td>${q.front > 0 ? `<td class="r mono">${n0(q.front)}</td><td class="r mono">${n0(q.front_pct)}</td><td class="r mono">${n0(q.rear)}</td>` : `<td class="r" colspan="3">หน้ารถลอยแล้ว</td>`}
        ${sd ? `<td class="r mono">${n0(sd.rows[i].cg_h)}</td><td class="r mono">${f1(sd.rows[i].tip_deg)}°</td>` : ""}</tr>`).join("")}</tbody></table></div>` : "";
    const sum = [fo ? `แรงกระบอกสูงสุด ${n0(fo.peak.thrust)} กก. ที่ ${f1(fo.peak.deg)}°` : "", ax ? (ax.liftoff != null ? `หน้ารถลอยที่ ${f1(ax.liftoff)}°` : `เพลาหน้าต่ำสุด ${n0(ax.front_min.front)} กก.`) : "ยังไม่ได้กรอกข้อมูลรถ",
      (k.warn || []).length ? `มีคำเตือน ${k.warn.length} ข้อ` : ""].filter(Boolean).join(" · ");
    return `<details class="hk${sim ? " hk-sim" : ""}" data-lift-through="${(k.warn || []).map(w => w.k).join(",")}" ${!sim && (k.warn || []).length ? "open" : ""}><summary><b>แรงตลอดช่วงยก · น้ำหนักลงเพลาตอนเท</b> — ${sum}</summary>
        ${warn}<ul>${li.map(x => `<li>${x}</li>`).join("")}</ul>${fo ? liftChart(fo) : ""}${ft}${at}${lat}${need}
        <p><button class="btn sm" data-fea-fix="lift.load_cg_h">แก้ความสูงของของบรรทุก ▶</button> <small>ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้น · ระยะล้อและความสูงท้องพื้นอยู่ในหัวข้อ "รถที่ติดตั้ง"</small></p>
        <p class="note">คิดแบบสถิต รถจอดบนพื้นราบและแน่น <b>ของบรรทุกยังอยู่ครบไม่ไหลออกตลอดช่วงยก</b> (ค่าสูงสุดที่เป็นไปได้ของช่วงปลาย — เมื่อของเริ่มไหลแรงจะลดเร็วกว่านี้)
          · แรงทุกค่ารวมสองข้างและคูณตัวคูณตอนยกแล้ว ค่าที่ 0° ตรงกับแถว "แรงกระบอกที่ต้องใช้ตอนเริ่มยก" · น้ำหนักลงเพลาไม่คูณตัวคูณ
          · ไม่คิดแรงเสียดทานของสลัก น้ำหนักของชุดยกเอง แรงกระแทกตอนของหลุดจากกระบะ ลม และการยุบของแหนบ/ยาง · พื้นเอียงข้างและของเยื้องข้างคิดแยกในตาราง "เทบนพื้นเอียงข้าง" (ตารางอื่นคิดบนพื้นราบ ของอยู่แนวกลาง)
          · เป็น<b>ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน</b> และไม่ใช่การรับรองว่าเทบนพื้นเอียงได้ — เทบนพื้นราบและแน่นเสมอ</p></details>`;
  }
  // รุ่น 2.58: ทางเลือกให้ได้มุมยกที่ต้องการพอดี (จากฝั่งคำนวณ) — ข้อมูลช่วยตัดสินใจ มีปุ่มเติมค่าลงฟอร์ม
  function fitHtml(ft) {
    if (!ft || !ft.lines || !ft.lines.length) return "";
    const opt = ft.lines.some(l => ["cyl", "stop", "move", "stoplow"].includes(l.k));
    return `<div class="hk-fit" data-hk-fit="${ft.lines.map(l => l.k).join(",")}"><b>ตัวช่วยมุมยกที่ต้องการ ${ft.want}°${opt ? " — ทางเลือกให้ได้มุมนี้พอดี" : ""}</b>
      <ol>${ft.lines.map((l, i) => `<li>${esc(l.t)}${l.act ? ` <button class="btn sm ghost" data-fit="${i}">${esc(l.btn)} ▶</button>` : ""}</li>`).join("")}</ol>
      ${opt ? `<small>ข้อมูลช่วยตัดสินใจ คิดจากตำแหน่งสลักในภาพด้านข้างเท่านั้น — ยังไม่ได้ตรวจการชน ที่ยึดบนเฟรมล่าง และกำลังของชิ้นส่วนที่ตำแหน่งใหม่
        · กดปุ่มเติมลงฟอร์มแล้วกด ✓ เพื่อวิเคราะห์ใหม่</small>` : ""}</div>`;
  }
  function fitApply(i) {
    const ft = st.res && st.res.hoist_stroke && st.res.hoist_stroke.fit, ln = ft && ft.lines[i];
    if (!ln || !ln.act) return;
    const ks = Object.keys(ln.act);
    editAt(ks[0]);
    const body = $("#cmdBody");
    ks.forEach(k => {
      const el = body && $(`[data-p="${k}"]`, body);
      if (!el || el.readOnly) return;                     // ช่องที่ล็อก (ใช้ชุดยกจากคลัง): โปรแกรมคิดสลักนั้นจากตำแหน่งติดตั้งเอง
      el.value = String(Math.round(ln.act[k] * 100) / 100); fldMsg(el, "");
      el.dispatchEvent(new Event("input", { bubbles: true }));
      const b = el.closest(".fld"), d = el.closest("details");
      if (b) { b.classList.add("assume"); b.title = "เติมจากตัวช่วยมุมยก — กด ✓ เพื่อวิเคราะห์ใหม่ แล้วตรวจการชนและที่ยึดของตำแหน่งใหม่"; }
      if (d) d.open = true;
    });
    toast("เติมค่าจากตัวช่วยมุมยกลงฟอร์มแล้ว (ช่องพื้นเหลือง) — กด ✓ เพื่อวิเคราะห์ใหม่", 7000);
  }
  function strokeHtml(r, sim) {
      const k = r.hoist_stroke;
      if (!k) return "";
      const f1 = v => (Math.round(v * 10) / 10).toLocaleString("th-TH", { maximumFractionDigits: 1 });
      const ref = k.from_min ? "จากหดสุด" : "จากตอนวางราบ";
      const why = k.by === "stroke" ? "กระบอกสุดระยะชัก" : k.by === "stop" ? "ตัวหยุดมุมยก" : k.lim_by === "contact" ? "กระบอกแตะเพลาหัวเข่า"
        : k.lim_deg != null ? "ชุดแขนถึงขีด" : "สุดช่วงที่โปรแกรมไล่มุม";
      const li = [];
      const cylTxt = [k.bore ? `Ø${n0(k.bore)}` : "", k.rod ? `ก้าน Ø${n0(k.rod)}` : "", k.min != null ? `หดสุด ${n0(k.min)}` : "", k.stroke != null ? `ระยะชัก ${n0(k.stroke)}` : "",
        k.max != null ? `ยืดสุด ${n0(k.max)} มม.` : ""].filter(Boolean).join(" · ");
      li.push(`<b>กระบอกที่ใช้คิด:</b> ${k.cyl_name ? `<b data-hk-cyl>${esc(k.cyl_name)}</b> — ` : ""}${cylTxt || "ยังไม่ได้กรอกข้อมูลกระบอก"}`
        + (k.kit_name ? ` · <b>ชุดยก:</b> <span data-hk-kit>${esc(k.kit_name)}</span> (จากคลัง · สลักหัวเข่าและปลายก้านคิดจากตำแหน่งติดตั้งของคันนี้)` : ""));
      if (k.verdict) li.push(`<span data-hk-verdict="${k.limit}"><b>${k.limit === "stroke" || k.limit === "none" ? "" : "สำคัญ: "}</b>${k.verdict}</span>`);
      li.push(`ระยะสลักของกระบอกตอนกระบะวางราบ <b>${n0(k.flat)} มม.</b>` + (k.min != null ? (k.pre >= -3
        ? ` — กระบอกหดสุด ${n0(k.min)} มม. ใส่ได้ ก้านยืดอยู่แล้ว ${n0(Math.max(0, k.pre))} มม.` : ` — กระบอกหดสุด ${n0(k.min)} มม. <b>ยาวเกิน ${n0(-k.pre)} มม. ใส่ไม่ได้</b>`)
        : ` — กระบอกที่ใช้ต้องหดสุดไม่เกินค่านี้`));
      li.push(`มุมยกสุด <b>${f1(k.end)}°</b> (${why}) · กระบอกยาว ${n0(k.end_len)} มม. · <b>ระยะชักที่ใช้ ${n0(k.used)} มม.</b> ${ref}`
        + (k.stroke != null ? ` จากระยะชักของกระบอก ${n0(k.stroke)} มม.` + (k.pct != null ? ` (ใช้ ${Math.round(k.pct)} %)` : "")
          + (k.left != null ? ` · <b>เหลือ ${n0(k.left)} มม.</b>` : "") : ""));
      if (k.stroke == null) li.push(`ยังไม่ได้กรอกความยาวกระบอก: ถ้าจะยกถึง ${f1(k.end)}° ต้องใช้กระบอกที่หดสุดไม่เกิน ${n0(k.flat)} มม. และยืดสุดอย่างน้อย ${n0(k.end_len)} มม. (ระยะชักอย่างน้อย ${n0(k.end_len - k.flat)} มม.)`);
      const w = k.want;
      if (w) li.push(w.why === "linkage" ? `มุมยกที่ต้องการ ${w.deg}°: <b>ชุดแขนไปไม่ถึง</b>`
        : `มุมยกที่ต้องการ ${w.deg}°: กระบอกต้องยืดถึง <b>${n0(w.len)} มม.</b> = ระยะชัก <b>${n0(w.stroke)} มม.</b> ${ref} — `
          + (w.ok === true ? "กระบอกนี้ยกถึง" : w.why === "stroke" ? `<b>กระบอกนี้ยกไม่ถึง ขาด ${n0(w.short)} มม.</b>` : w.why === "short" ? `<b>กระบอกที่กรอกสั้นเกิน ใส่ไม่ถึงตั้งแต่ตอนกระบะวางราบ (ขาด ${n0(w.short)} มม.)</b>` : w.why === "stop" ? "<b>ตัวหยุดมุมยกหยุดก่อน</b>" : "กรอกความยาวกระบอกเพื่อเทียบ"));
      if (k.push_kg) li.push(`แรงดันของกระบอกที่ ${n0(k.bar)} บาร์: <b>${n0(k.push_kg)} กก.</b>` + (k.pull_kg ? ` · แรงดึงกลับ ${n0(k.pull_kg)} กก.` : "") + ` (Ø${n0(k.bore)}${k.rod ? " / ก้าน Ø" + n0(k.rod) : ""} มม. ${k.cyl_n} ตัว)`);
      if (k.vol_l != null) li.push(`น้ำมันที่ใช้ยกถึงมุมยกสุด <b>${f1(k.vol_l)} ลิตร</b>` + (k.tank_l != null ? ` · ระดับน้ำมันในถังลดลง ${f1(k.tank_l)} ลิตร (ปริมาตรก้านที่ยืดออก)` : "")
        + (k.up_s != null ? ` · เวลายกประมาณ <b>${f1(k.up_s)} วินาที</b> ที่ปั๊ม ${f1(k.pump_lpm)} ลิตร/นาที` : "") + " — ไม่รวมสายและวาล์ว");
      if (k.rod_chk) li.push(`การโก่งของก้านตอนยืดถึง ${n0(k.rod_chk.L)} มม. (ประมาณ): แรงโก่ง ${n0(k.rod_chk.pcr_kg)} กก. = <b>${f1(k.rod_chk.sf)} เท่า</b>ของแรงดันกระบอก 1 ตัว (โปรแกรมใช้ ${k.rod_chk.need} เท่าเป็นเกณฑ์เตือน)`);
      const tb = k.tab.map(q => `<tr${q.end ? ' class="hk-end"' : ""} data-hk-deg="${q.deg}"><td class="r mono">${f1(q.deg)}°${q.end ? " (ยกสุด)" : ""}</td><td class="r mono">${n0(q.len)}</td><td class="r mono">${n0(q.ext)}</td><td class="r mono">${f1(q.rate)}</td></tr>`).join("");
      return `<details class="hk${sim ? " hk-sim" : ""}" ${sim ? "data-hs-stroke open" : `data-hoist-stroke ${k.warn.length || w ? "open" : ""}`}><summary><b>วิเคราะห์ระยะชักของกระบอก (Stroke)</b> — ${k.limit === "none" ? `ยังไม่ได้กรอกความยาวกระบอก (ชุดแขนไปได้ถึง ${f1(k.end)}°)` : k.limit === "nolimit" ? "หามุมยกสุดไม่ได้ — ดูข้อสำคัญข้างใน"
        : k.limit === "short" ? "กระบอกที่กรอกสั้นเกิน ใส่ไม่ถึง — ดูข้อสำคัญข้างใน"
        : `ยกสุด ${f1(k.end)}° ใช้ระยะชัก ${n0(k.used)} มม.${k.left != null ? ` เหลือ ${n0(k.left)} มม.` : ""} · จำกัดโดย${k.limit === "stroke" ? "ระยะชักของกระบอก" : k.limit === "stop" ? "ตัวหยุดมุมยก" : "ชุดแขน"}`}</summary>
        <ul>${li.map(x => `<li>${x}</li>`).join("")}</ul>${fitHtml(k.fit)}
        <p><button class="btn sm" data-fea-fix="lift.cyl_min" data-hk-edit>กรอก/แก้ข้อมูลกระบอกของคันนี้ ▶</button>
          <small> เปิดช่องกรอก Ø ลูกสูบ · Ø ก้าน · หดสุด · ระยะชัก · ยืดสุด · ความดัน · มุมยกที่ต้องการ</small></p>
        <div class="scroll"><table class="fea-tbl"><thead><tr><th class="r">มุมยก</th><th class="r">กระบอกยาว (มม.)</th><th class="r">ระยะชักที่ใช้ (มม.)</th><th class="r">ยืดต่อ 1° (มม.)</th></tr></thead><tbody>${tb}</tbody></table></div>
        <p class="note">${sim ? "<b>แถวที่เน้น = มุมที่ภาพกำลังแสดง · คลิกแถวเพื่อดูท่าที่มุมนั้น</b> · " : ""}กระบอกยาว = ระยะศูนย์สลักโคนกระบอกถึงศูนย์สลักปลายก้าน · ระยะชักที่ใช้นับ${ref} · คิดจากตำแหน่งสลักที่กรอก ชิ้นส่วนถือว่าแข็ง ไม่คิดระยะคลอนของสลัก — เป็นข้อมูลให้เทียบกับของจริง ไม่รวมในผลตัดสินผ่าน/ไม่ผ่าน · แก้ข้อมูลกระบอกได้ในแก้แบบ หัวข้อ "กระบอกไฮดรอลิกของคันนี้"</p></details>`;
    }
  function hsClashHtml(H, r) {
    const c = H.clash;
    if (!c) return "";
    const n0 = v => Math.round(v).toLocaleString("en-US"), g = v => String(Math.round(v * 10) / 10);
    const hit = c.hits.map(h => `<li><b>${esc(h.a)}</b> ทับ <b>${esc(h.b)}</b> ลึกสุด ${n0(-h.gap)} มม. ที่ ${g(h.deg)}° (ช่วง ${g(h.deg0)}–${g(h.deg1)}°)</li>`).join("");
    const near = c.near.map(h => `<li>${esc(h.a)} กับ ${esc(h.b)}: ${h.gap < 0 ? `ทับกัน ${g(-h.gap)}` : `ห่าง ${g(h.gap)}`} มม. ที่ ${g(h.deg)}°</li>`).join("");
    const todo = (r.hoist_todo || []).map(q => esc(q.label)).join(" / ");
    return `<div class="${c.hits.length ? "failbar" : "infobar"} hs-clash" data-hs-clash="${c.hits.length}">
        <b>ตรวจการชนระหว่างยก</b> (ภาพด้านข้าง ทุก ${g(H.step)}° · ชุดยกกว้าง ${n0(c.width)} มม. · เทียบ ${c.n_obs} ชิ้นใต้พื้น${c.sub_cross ? "และเฟรมล่าง" : " · ยังไม่ได้กรอกคานขวางของเฟรมล่าง"}):
        ${c.hits.length ? `พบชิ้นส่วนทับกัน ${c.hits.length} คู่ (ทับลึกเกิน ${g(c.pen)} มม.) — ชิ้นที่ทับวาดเป็นสีแดงตอนเลื่อนถึงมุมนั้น<ul>${hit}</ul>` : "ไม่พบชิ้นส่วนทับกัน"}
        ${near ? `<div>ชิดกันไม่ถึง ${g(c.near_mm)} มม.:<ul>${near}</ul></div>` : (!c.hits.length && c.min ? ` · ชิดที่สุด: ${esc(c.min.a)} กับ ${esc(c.min.b)} ห่าง ${g(c.min.gap)} มม. ที่ ${g(c.min.deg)}°` : "")}
        <div>ที่มุมนี้: <b data-hs-o="clash">—</b></div>
        ${todo ? `<div><small>ยังใช้ค่าตั้งต้นของโปรแกรม: ${todo} — กรอกค่าจริงในฟอร์ม หัวข้อ "ขนาดชิ้นส่วนของชุดยก" แล้ววิเคราะห์ใหม่</small></div>` : ""}
      </div>`;
  }
  function hsOpen() {
    const r = st.res, H = r && r.hoist;
    if (!H) return;
    let d = $("#hsDlg");
    if (!d) {
      d = document.createElement("div");
      d.id = "hsDlg"; d.className = "dlg-back";
      d.innerHTML = `<div class="dlg hs-dlg" role="dialog" aria-modal="true" aria-labelledby="hsDlgT" tabindex="-1"></div>`;
      document.body.appendChild(d);
      d.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); hsClose(); } }, true);
      d.addEventListener("mousedown", e => { if (e.target === d) hsClose(); });
    }
    const n1 = v => (Math.round(v * 10) / 10).toLocaleString("en-US", { minimumFractionDigits: 1 }), n0 = v => Math.round(v).toLocaleString("en-US");
    const end = H.by === "stroke" ? `กระบอกสุดระยะชัก (ยืดสุด ${n0(H.cyl_max)} มม.)`
      : H.by === "stop" ? "ถึงตัวหยุดมุมยกที่กรอกไว้"
        : H.by === "linkage" ? `ชุดแขนถึงขีด (${H.lim_by === "straight" ? "แขนล่างกับแผ่นแขนบนเหยียดเป็นเส้นตรง" : H.lim_by === "contact" ? "กระบอกแตะเพลาหัวเข่าที่พาดข้ามแนวกระบอก" : "กระบอกดันต่อแล้วกระบะไม่ยกขึ้นอีก"})`
          : (r.hoist_stroke || {}).limit === "nolimit" ? "หามุมยกสุดไม่ได้ — กระบอกที่กรอกยาวกว่าที่ชุดแขนใช้ และชุดแขนไม่ถึงขีด (ดูข้อสำคัญในหัวข้อวิเคราะห์ระยะชักด้านล่าง) ภาพจึงยกถึงมุมนี้เป็นตัวอย่าง"
          : "ยังไม่รู้มุมยกสุดจริง — ยังไม่ได้กรอกความยาวกระบอกยืดสุดหรือมุมของตัวหยุด ภาพจึงยกถึงมุมนี้เป็นตัวอย่าง";
    const box = $(".dlg", d);
    box.innerHTML = `<div class="dlg-head">${icon("body")}<div><h2 id="hsDlgT">ภาพจำลองการยกดั้มพ์ — ชุดยกแบบกรรไกร</h2>
        <small>กระบะหมุนรอบบานพับท้าย แขนกาง กระบอกยืด ตามตำแหน่งสลักที่กรอก${r.spec && r.spec.name ? ` · ${esc(r.spec.name)}` : ""}</small></div>
        <button class="okx x" data-hs-close title="ปิด (Esc)" aria-label="ปิด">✕</button></div>
      <div class="dlg-body hs-body">
        <div class="hs-stage"><canvas class="hs-cv" data-hs-cv></canvas><canvas class="hs-ov" data-hs-ov></canvas></div>
        <div class="hs-bar">
          <button class="btn" data-hs-play>▶ เล่น</button>
          <input type="range" data-hs-deg aria-label="มุมยก (องศา)">
          <span class="seg">${[["side", "ข้าง"], ["iso", "เฉียง"], ["front", "หน้า"], ["under", "ใต้ท้อง"]].map(([k, l]) => `<button data-hs-view="${k}">${l}</button>`).join("")}</span>
          <label class="chk"><input type="checkbox" data-hs-lab checked> ชื่อสลัก</label>
          <label class="chk" title="แสดงค่าบนภาพ: ความยาวกระบอก ระยะชักที่ใช้และที่เหลือ น้ำมันที่จ่ายแล้ว และมุมยก — ค่าเปลี่ยนตามมุมที่ภาพแสดง"><input type="checkbox" data-hs-val checked> ค่าบนภาพ</label>
          <label class="chk" title="ทำพื้นและฝากระบะให้โปร่ง เพื่อมองเห็นชุดยกจากด้านบน"><input type="checkbox" data-hs-xray> กระบะโปร่ง</label>
          <label class="chk" title="วาดคอกตะแกรงเหนือฝาข้าง-ฝาท้าย เสามุมสูง และแผงหน้าสูงพร้อมบังแค็บ (สัดส่วนทั่วไป ไม่ได้มาจากค่าที่กรอก) — เอาออก = วาดเฉพาะฝาตามความสูงที่กรอก"><input type="checkbox" data-hs-rack checked> คอกสูง</label>
        </div>
        <div class="hs-out">
          <div><small>มุมยกของกระบะ</small><b data-hs-o="deg">—</b></div>
          <div><small>ความยาวกระบอก (สลักถึงสลัก)</small><b data-hs-o="len">—</b></div>
          <div><small>ก้านกระบอกโผล่</small><b data-hs-o="ext">—</b></div>
          <div><small>ใช้ระยะชักไปแล้ว</small><b data-hs-o="use">—</b></div>
          <div><small>ระยะชักที่เหลือ</small><b data-hs-o="left">—</b></div>
          ${r.lift_through && r.lift_through.force ? `<div title="แรงกระบอกที่ต้องใช้ ณ มุมนี้ รวมทุกตัว คิดแบบของบรรทุกยังอยู่ครบ (ดูหัวข้อ แรงตลอดช่วงยก)"><small>แรงกระบอกที่ต้องใช้ (ของยังอยู่ครบ)</small><b data-hs-o="thrust">—</b></div>` : ""}
        </div>
        <p class="hs-max" data-hs-max="${H.by ? "real" : "demo"}"><b>${H.by ? `มุมยกสุดในภาพ ${n1(H.end_deg)}°:` : `ภาพยกถึง ${n1(H.end_deg)}° เป็นตัวอย่างเท่านั้น (ไม่ใช่ขีดจำกัดของกระบะ):`}</b> ${end}${H.by ? "" : " · อยากให้ภาพยกถึงมุมจริง ให้กรอก “มุมยกที่ตัวหยุดจำกัดไว้” หรือความยาวกระบอกยืดสุดของกระบอกที่ติดตั้ง"} <span class="hs-end" data-hs-end hidden>${H.by ? "ถึงมุมยกสุดแล้ว" : "สุดมุมตัวอย่างแล้ว"}</span></p>
        ${strokeHtml(r, true)}
        ${liftHtml(r, true)}
        ${hsClashHtml(H, r)}
        ${(r.hoist_warn || []).concat((r.hoist_check || []).filter(w => w.k !== "clash")).map(w => `<div class="warnbar"><b>ชุดยก:</b> ${esc(w.t)}</div>`).join("")}
        <p class="hs-note">ลากบนภาพ = หมุนมุมมอง · Shift+ลาก หรือคลิกขวาลาก = เลื่อนภาพ · ล้อเมาส์ = ซูมเข้าหาจุดที่ชี้ · ดับเบิลคลิก = จัดภาพพอดี · เลื่อนแถบ = ดูทีละมุม · ▶ เล่น = กระบอกยืดด้วยอัตราคงที่แบบปั๊มจ่ายน้ำมันคงที่ (เร่งเวลาจากของจริง)<br>
          ภาพนี้เป็น<b>ภาพแผนผังของการเคลื่อนที่</b>: ตำแหน่งสลัก ความยาวกระบอก และขนาดกระบะ (ยาว กว้าง ความสูงฝา คานขวางใต้พื้นรายตัว กระดูกพื้นตามยาว คานยาว คานขอบ ช่วงเฟรมล่าง ขนาดลูกสูบ) ตรงตามค่าที่กรอก
          ส่วนที่ไม่ได้กรอกวาดตามสัดส่วนทั่วไปของชุดยกกรรไกรและกระบะดั้มพ์ฝาเปิดข้าง ไม่ใช่รูปจริงของงานนี้: รูปและความหนาของแผ่นแขน ปีกพับ ท่อค้ำ แขนล่าง หูยึด ระยะตามขวางของชุดยกและเฟรมล่าง ก้านและฝาของกระบอก เสามุม ลอนฝา บานพับฝา และ "คอกสูง" (คอกตะแกรงเหนือฝา แผงหน้าสูง บังแค็บ — เอาเครื่องหมายออกได้ถ้างานนี้ไม่มี)
          · <b>การตรวจการชน</b>ข้างบนคิดในภาพด้านข้างด้วยรูปชิ้นส่วนทั่วไป (ไม่ใช่รูปที่วาดในภาพนี้ และไม่ใช่รูปจริง) เป็นคำเตือนให้ไปตรวจกับของจริง · แรงในชุดยกระหว่างยกเป็นข้อมูลในหัวข้อ “แรงตลอดช่วงยก” (แถวเกณฑ์และการตรวจกำลังของชิ้นส่วนยังคิดเฉพาะตอนเริ่มยก) — ตรวจระยะหลบของจริงกับแบบ 3 มิติหรือของจริงเสมอ</p>
      </div>`;
    d.hidden = false;
    $("[data-hs-close]", box).onclick = hsClose;
    $$("[data-fit]", box).forEach(b => b.onclick = () => { hsClose(); fitApply(+b.dataset.fit); });              // รุ่น 2.58
    liftWire(box);                                                                                                   // รุ่น 2.59
    $$("[data-fea-fix]", box).forEach(b => b.onclick = () => { hsClose(); editAt(b.dataset.feaFix); });   // รุ่น 2.54: ปุ่มไปช่องกรอกข้อมูลกระบอก
    hsSim = hoistSim(box, H);
    d._sim = hsSim;                                         // ให้ชุดทดสอบหน้าจอถามได้ว่าภาพวาดขึ้นจริง
    box.focus();
    hsSim.play(true);
  }
  function dlgOpen() {
    let d = $("#advDlg");
    if (!d) {
      d = document.createElement("div");
      d.id = "advDlg"; d.className = "dlg-back";
      d.innerHTML = `<div class="dlg" role="dialog" aria-modal="true" aria-labelledby="advDlgT" tabindex="-1"></div>`;
      document.body.appendChild(d);
      d.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); dlgClose(); } }, true);
    }
    d.hidden = false;
    st.dlg = true;
    st.dlgSide = false;                                      // เปิดใหม่ = เต็มหน้าต่างเสมอ
    dlgRender();
    $(".dlg", d).focus();
  }
  function dlgClose() { const d = $("#advDlg"); if (d) { d.hidden = true; d.classList.remove("side"); } st.dlg = st.dlgSide = false; renderDocs(); }
  /* รุ่น 2.74: หน้าต่างผู้ช่วยไม่ปิดเองเมื่อไปดูภาพ 3 มิติ — ย่อไปอยู่ข้างภาพแทน (ฉากหลังโปร่ง คลิกทะลุถึงภาพได้)
     เนื้อหาเดิมอยู่ครบ (ตำแหน่งที่เลื่อนอ่านและภาพที่กางไว้) · หน้าต่างหายก็ต่อเมื่อกดปิดเอง (✕ ปุ่มปิด หรือ Esc) หรือกดใช้แบบที่แก้แล้ว */
  const sideTip = () => st.dlgSide ? "ขยายหน้าต่างผู้ช่วยกลับเต็มขนาด" : "ย่อหน้าต่างนี้ไปไว้ด้านข้าง เพื่อดูและหมุนภาพ 3 มิติไปพร้อมกัน — หน้าต่างยังอยู่จนกว่าจะกดปิด";
  function dlgPlace() {
    const d = $("#advDlg");
    if (!d || d.hidden || !st.dlgSide) return;
    const pg = $("#docPage"), cv = $("#feaCanvas"), p = pg && pg.getBoundingClientRect(), c = cv && cv.getBoundingClientRect();
    const free = c && c.width > 200 && c.left > 372 ? c.left - 20 : Math.min(window.innerWidth * 0.44, 560);   // กว้างเท่าที่ไม่บังภาพ 3 มิติ
    d.style.setProperty("--side-top", `${Math.max(8, Math.round(p ? p.top : 8))}px`);
    d.style.setProperty("--side-w", `${Math.round(Math.max(340, Math.min(free, 720)))}px`);
  }
  function dlgSide(on) {
    const d = $("#advDlg");
    if (!d || d.hidden) return;
    st.dlgSide = !!on;
    d.classList.toggle("side", st.dlgSide);
    const box = $(".dlg", d), b = $('[data-dlg="side"]', box);
    box.setAttribute("aria-modal", st.dlgSide ? "false" : "true");
    if (b) { b.textContent = st.dlgSide ? "ขยายเต็ม" : "ย่อไว้ข้างภาพ"; b.title = sideTip(); b.setAttribute("aria-pressed", String(st.dlgSide)); }
    dlgPlace();
  }
  window.addEventListener("resize", dlgPlace);
  function dlgRender() {
    const d = $("#advDlg");
    if (!d || d.hidden) return;
    const box = $(".dlg", d), keepScroll = ($(".dlg-body", box) || {}).scrollTop || 0;
    d.classList.toggle("side", !!st.dlgSide);
    box.setAttribute("aria-modal", st.dlgSide ? "false" : "true");
    const run = st.advRun || { mode: (st.adv && st.adv.mode) || "redesign", log: [], start: [] };
    const a = st.adv, step = run.err ? 0 : dlgStep(), sOnly = (a ? a.focus : run.focus) === "strength",
      title = sOnly ? `ผู้ช่วยความแข็งแรง — ${run.mode === "retrofit" ? "เสริมของที่ผลิตแล้ว" : "แก้แบบ"} (${(a ? a.ball : run.ball) === "info" ? "คงตำแหน่งชุดเพลา · ไม่คิดเกณฑ์น้ำหนักและแรงกดลูกบอล" : "ไม่คิดเกณฑ์น้ำหนัก"})` : run.mode === "retrofit" ? "ผู้ช่วยเสริมของที่ผลิตแล้ว" : "ผู้ช่วยแก้แบบให้ผ่าน";
    const steps = `<ol class="dlg-steps">${DLG_STEPS.map((t, i) => `<li class="${i + 1 < step || (a && i + 1 === step) ? "done" : i + 1 === step ? "now" : ""}"><span>${a && i + 1 <= step || i + 1 < step ? "✓" : i + 1}</span>${t}</li>`).join("")}</ol>`;
    let body = "";
    if (run.err) {
      body = `<div class="verdict fail"><b>ผู้ช่วยหยุดทำงาน</b><p>${esc(run.err)}</p><p>ตรวจค่าแบบแล้วลองกดใหม่อีกครั้ง</p></div>`;
    } else if (!a) {
      const p = st.prog || {}, pc = Math.min(95, Math.max(4, (p.runs || 0) / 50 * 100));
      body = `<div class="dlg-live"><div class="sw-top"><b class="sw-pct">${pc.toFixed(0)}<small>%</small></b><span class="sw-state">กำลังทำงาน (ร้อยละโดยประมาณ)</span></div>
          <div class="pbar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pc.toFixed(0)}"><i style="width:${pc.toFixed(0)}%"></i></div>
          <p class="now"><span class="spin"></span>${esc(p.text || "กำลังเริ่ม")}</p>
          <div class="kpis"><div><small>คำนวณแล้ว</small><b>${p.runs || 0} รอบ</b></div><div><small>เวลา</small><b>${f(p.seconds || 0, 0)} วินาที</b></div>
            <div><small>รายการที่ยังไม่ผ่าน</small><b>${p.fails != null ? p.fails : "—"}</b></div><div><small>เกินเกณฑ์มากสุด</small><b>${p.worst ? `${upct(p.worst)} %` : "—"}</b></div></div>
          <p class="note">ทุกทางแก้ที่ลองถูกคำนวณไฟไนต์เอลิเมนต์จริงก่อนเลือก · ปกติใช้เวลาไม่เกิน 1–3 นาที · ปิดหน้าต่างนี้ได้ โปรแกรมยังคำนวณต่อ แล้วเปิดดูผลได้จากปุ่ม "หน้าต่างผู้ช่วย"</p>
          ${run.log.length ? `<details class="dlg-log" open><summary>สิ่งที่ผู้ช่วยกำลังทำ (ล่าสุดอยู่บน)</summary><ul>${run.log.slice(-8).reverse().map((t, i) => `<li class="${i ? "" : "now"}">${esc(t)}</li>`).join("")}</ul></details>` : ""}</div>`;
      if (run.start.length) body += `<h4>ปัญหาของแบบปัจจุบันที่ผู้ช่วยกำลังแก้ (${run.start.length} รายการ)</h4>
          <div class="scroll"><table class="fea-tbl dlg-tbl"><thead><tr><th>รายการตรวจ</th><th>ค่าที่ได้</th><th>เทียบเกณฑ์</th></tr></thead><tbody>
          ${run.start.map(k => `<tr><td><b>${esc(k.label)}</b> — ${esc(k.what)}<br><small>${esc(caseName(k))}</small></td><td>${valTxt(k)}</td><td>${utilBar(k)}</td></tr>`).join("")}</tbody></table></div>`;
    } else body = dlgResult(a);
    const foot = a ? `${a.changes.length && a.spec ? `<button class="btn" data-dlg="apply">${icon("refresh")}${a._plan ? "ใช้แบบที่รวมข้อเสนอแนะน้ำหนัก และวิเคราะห์ใหม่" : "ใช้แบบที่แก้แล้ว และวิเคราะห์ใหม่"}</button>` : ""}
        ${a.work && (a.work.rows.length || a.work.moves.length) ? `<button class="btn ghost" data-dlg="print">${icon("sheet")}พิมพ์ใบสั่งงานช่าง</button>` : ""}
        ${a.changes.length && a.text ? `<button class="btn ghost" data-dlg="copy" title="คัดลอกสรุปทางแก้ ส่งผู้เขียนแบบ — วางในอีเมลหรือ Word ได้ข้อความพร้อมภาพตำแหน่ง · วางในไลน์ได้ข้อความ">${icon("list")}คัดลอกส่งผู้เขียนแบบ</button>` : ""}
        ${a.changes.length && a.text && a.changes.some(x => locOf(x)) ? `<button class="btn ghost" data-dlg="copyimg" title="คัดลอกภาพตำแหน่งของทุกข้อเป็นรูปแผ่นเดียว — วางในไลน์ต่อจากข้อความได้">${icon("body")}คัดลอกภาพตำแหน่ง</button>` : ""}
        ${a.after.status === "fail" ? `<button class="btn ghost" data-dlg="edit">${icon("body")}แก้ค่าแบบ / ข้อกำหนดเอง</button>` : ""}
        <button class="btn ghost" data-dlg="close">ปิด</button>`
      : `${!run.err && st.jobId ? `<button class="btn ghost" data-dlg="cancel" ${st.jobStop ? "disabled" : ""} title="หยุดผู้ช่วย — แบบและผลที่มีอยู่เดิมไม่ถูกแตะ">${st.jobStop ? "กำลังยกเลิก…" : "ยกเลิกการคำนวณ"}</button>` : ""}
        <button class="btn ghost" data-dlg="close">${run.err ? "ปิด" : "ปิดหน้าต่าง (คำนวณต่อเบื้องหลัง)"}</button>`;
    box.innerHTML = `<div class="dlg-head">${icon(run.mode === "retrofit" ? "link" : "help")}<div><h2 id="advDlgT">${title}</h2>
        <small>${run.mode === "retrofit" ? "งานที่ผลิตแล้ว: เชื่อมเหล็กเสริมจากสต็อก ไม่รื้อชิ้นเดิม · หางลาก: ตัดย้ายชุดเพลาได้" : "แบบที่ยังไม่ผลิต: เปลี่ยนขนาดชิ้นส่วนได้ ใช้เฉพาะเหล็กในสต็อก"}${st.spec && st.spec.name ? ` · ${esc(st.spec.name)}` : ""}</small></div>
        <button class="btn ghost sm dlg-side" data-dlg="side" aria-pressed="${st.dlgSide ? "true" : "false"}" title="${sideTip()}">${st.dlgSide ? "ขยายเต็ม" : "ย่อไว้ข้างภาพ"}</button>
        <button class="okx x" data-dlg="close" title="ปิด (Esc)" aria-label="ปิด">✕</button></div>
      ${steps}<div class="dlg-body">${body}</div><div class="dlg-foot">${foot}</div>`;
    const nb = $(".dlg-body", box);
    if (nb && a) nb.scrollTop = 0; else if (nb) nb.scrollTop = keepScroll;
    dlgPlace();
    const acts = { close: dlgClose, side: () => dlgSide(!st.dlgSide), cancel: jobCancel, apply: () => { dlgClose(); applyAdvice(); }, print: workPrint, copy: copyAdvice, copyimg: copyLocSheet,
                   edit: () => { dlgClose(); openCmd("feaspec"); } };
    $$("[data-dlg]", box).forEach(b => b.onclick = () => acts[b.dataset.dlg]());
    $$("[data-dlg-pick]", box).forEach(b => b.onclick = () => { st.view.case = b.dataset.dlgPick; renderDocs(); showView(); dlgSide(true); });   // 2.74: ไม่ปิดหน้าต่าง
    $$("[data-prop-open]", box).forEach(b => b.onclick = () => propOpen(false, true));
    $$("[data-adv-plan]", box).forEach(b => b.onclick = () => advPlan(b.dataset.advPlan === "1"));
    $$("[data-fx-loc]", box).forEach(b => b.onclick = () => {
      const i = +b.dataset.fxLoc, bx = $(`[data-fx-box="${i}"]`, box), x = st.adv && st.adv.changes[i];
      if (!bx || !x) return;
      if (!bx.innerHTML) { bx.innerHTML = locHtml(x, i); $$("[data-fx-goto]", bx).forEach(q => q.onclick = () => locGoto(x)); }
      bx.hidden = !bx.hidden;
      b.setAttribute("aria-expanded", String(!bx.hidden));
      $("span", b).textContent = bx.hidden ? "แสดงตำแหน่งบนโมเดล" : "ซ่อนภาพตำแหน่ง";
    });
  }
  /* ---------- รูปประกอบคำแนะนำ: วาดด้วย SVG ใช้ชั้นสี sk-* (หน้าต่างผู้ช่วยและใบสั่งงานใช้ชุดเดียวกัน) ---------- */
  const SK_CSS = `.sk{width:100%;height:auto;display:block}.sk text{font-size:11px;fill:#16202a;font-family:inherit}.sk .sk-ink{stroke:#16202a;fill:none}.sk .sk-body{fill:#e8ecf1;stroke:#16202a}
    .sk .sk-old{stroke:#86909b;fill:none;stroke-dasharray:5 4}.sk .sk-oldf{fill:#86909b}.sk .sk-new{stroke:#b3261e;fill:#f9e1df}.sk .sk-newl{stroke:#b3261e;fill:none}.sk .sk-newf{fill:#b3261e;font-weight:700}
    .sk .sk-dim{stroke:#1667c7;fill:none}.sk .sk-dimf{fill:#1667c7}.sk .sk-mid{stroke:#55606c;stroke-dasharray:8 3 2 3;fill:none}.sk .sk-hole{fill:#fff;stroke:#16202a}.sk .sk-okband{fill:#24704a;opacity:.55}.sk .sk-okf{fill:#24704a}.sk .sk-okl{stroke:#24704a;fill:none;stroke-dasharray:6 4}.sk .sk-oks{stroke:#24704a;fill:none}`;
  const arrow = (x1, x2, y, cls = "sk-dim") => {                 // เส้นบอกระยะมีหัวลูกศรสองข้าง
    const d = x2 > x1 ? 1 : -1, a = 6;
    return `<path class="${cls}" stroke-width="1.2" d="M${x1},${y}H${x2}M${x1 + d * a},${y - 3.5}L${x1},${y}L${x1 + d * a},${y + 3.5}M${x2 - d * a},${y - 3.5}L${x2},${y}L${x2 - d * a},${y + 3.5}"/>`;
  };
  // หางลากมองจากด้านข้าง: พื้น หัวลาก ชุดเพลาเดิม (เส้นประ) และใหม่ (แดง) พร้อมระยะที่ต้องวัด
  function skAxle(d) {
    const pad = 70, W = 720, sc = (W - 2 * pad) / (d.L - d.xc), X = x => pad + (x - d.xc) * sc, yF = 96, back = d.a1 > d.a0;
    const wheel = (x, cls) => `<circle class="${cls}" cx="${X(x)}" cy="${yF + 42}" r="20" stroke-width="2"/><circle class="${cls}" cx="${X(x)}" cy="${yF + 42}" r="4" stroke-width="1.5"/>
      <path class="${cls}" stroke-width="1.5" d="M${X(x)},${yF + 10}V${yF + 38}"/>`;
    const hang = (x, cls) => (d.dx > 0 ? [-1, 1].map(k => `<path class="${cls}" stroke-width="1.5" d="M${X(x + k * d.dx) - 5},${yF + 10}h10l-5,9z"/>`).join("") : "");
    const mid = d.L / 2, off = d.a1 - mid;
    return `<svg class="sk" viewBox="0 0 ${W} 222" role="img" aria-label="ตำแหน่งชุดเพลาเดิมและใหม่ มองจากด้านข้าง">
      ${d.lo != null && d.hi >= d.lo ? `<rect class="sk-okband" x="${X(d.lo)}" y="${yF - 9}" width="${Math.max(2, (d.hi - d.lo) * sc)}" height="7"/>
        <text class="sk-okf" x="${X(d.hi) + 5}" y="${yF - 14}">ช่วงที่แรงกดลูกบอลผ่าน ${n0(d.lo)}–${n0(d.hi)}</text>` : ""}
      <rect class="sk-body" x="${X(0)}" y="${yF}" width="${d.L * sc}" height="10" stroke-width="1.5"/>
      <path class="sk-ink" stroke-width="3" d="M${X(d.xc)},${yF + 12}L${X(Math.max(d.attach, 0))},${yF + 8}"/><circle class="sk-body" cx="${X(d.xc)}" cy="${yF + 12}" r="6" stroke-width="1.5"/>
      <text x="${X(d.xc)}" y="${yF + 34}" text-anchor="middle">ลูกบอลหัวลาก</text>
      <text x="${X(0) + 4}" y="${yF - 14}">◀ ขอบหน้าพื้น (0)</text><text x="${X(d.L)}" y="${yF + 26}" text-anchor="end">ขอบท้าย (${n0(d.L)}) ▶</text>
      <path class="sk-mid" stroke-width="1" d="M${X(mid)},${yF - 44}V${yF + 22}"/><text x="${X(mid) - 5}" y="${yF - 36}" text-anchor="end">กึ่งกลางพื้น ${n0(mid)}</text>
      ${hang(d.a0, "sk-old")}${wheel(d.a0, "sk-old")}${hang(d.a1, "sk-newl")}${wheel(d.a1, "sk-newl")}
      <text class="sk-oldf" x="${X(d.a0)}" y="${yF + 80}" text-anchor="middle">เดิม ${n0(d.a0)}</text>
      <text class="sk-newf" x="${X(d.a1)}" y="${yF + 80}" text-anchor="middle">ใหม่ ${n0(d.a1)}</text>
      ${arrow(X(0), X(d.a1), 22)}<path class="sk-dim" stroke-width="1" d="M${X(0)},16V${yF}M${X(d.a1)},16V${yF}"/>
      <text class="sk-dimf" x="${(X(0) + X(d.a1)) / 2}" y="16" text-anchor="middle" font-weight="700">ศูนย์ชุดเพลาใหม่ห่างขอบหน้าพื้น ${n0(d.a1)} มม.</text>
      ${Math.abs(off) > 1 ? `${arrow(X(mid), X(d.a1), 46)}<text class="sk-dimf" x="${Math.max(X(mid), X(d.a1)) + 6}" y="50">${off > 0 ? "หลัง" : "หน้า"}กึ่งกลาง ${n0(Math.abs(off))} มม.</text>` : ""}
      ${arrow(X(d.a0), X(d.a1), yF + 104, "sk-newl")}<text class="sk-newf" x="${(X(d.a0) + X(d.a1)) / 2}" y="${yF + 120}" text-anchor="middle">ย้าย${back ? "ไปทางท้าย" : "มาทางหน้า"} ${n0(Math.abs(d.a1 - d.a0))} มม. ${back ? "▶" : "◀"}</text></svg>`;
  }
  /* ---------- หางลาก: น้ำหนักและแรงกดลูกบอล (2.15) — กรณีที่แสดง รูปด้านข้าง แถบเทียบเกณฑ์ และวิธีแก้ ---------- */
  // กรณีโหลดบนจอ → แถวสมดุลน้ำหนักที่ตรงกัน (กรณีวิ่งบนถนนใช้การบรรทุกเดียวกันตอนจอดนิ่ง) · ภาพรวม = กรณีที่ห่างเกณฑ์มากสุด
  function balRow(B, key) {
    const pin = st.view.bal && st.view.bal.at === key ? st.view.bal.k : null;      // ผู้ใช้เลือกกรณีในแผงเอง (ใช้จนกว่าจะเปลี่ยนกรณีโหลดบนภาพ)
    const want = pin || (key === ENV || !key ? null : key.startsWith("pallet") ? "pallet" : key === "empty" ? "empty" : key.startsWith("uniform") ? "uniform" : null);
    const hit = want && B.cases.find(x => x.key === want);
    if (hit) return hit;
    const dev = r => (r.ball_pct < B.pmin ? B.pmin - r.ball_pct : r.ball_pct > B.pmax ? r.ball_pct - B.pmax : -1);
    return B.cases.slice().sort((a, b) => dev(b) - dev(a) || b.payload_kg - a.payload_kg)[0];
  }
  const balSay = (B, r) => (r.state === "ok" ? "อยู่ในเกณฑ์" : r.ball_kg < 0 ? "หัวลากถูกยก" : r.state === "low" ? "น้อยไป" : "มากไป");
  function skBalance(B, r) {
    const pad = 84, W = 660, sc = (W - 2 * pad) / (B.L - B.xc), X = x => pad + (x - B.xc) * sc, yF = 112, a0 = B.axle_x;
    const bad = r.state !== "ok", up = r.ball_kg < 0, fc = bad ? "sk-newf" : "sk-okf", lc = bad ? "sk-newl" : "sk-oks";
    const fx = (B.fixes || []).find(q => q.kind === "axle"), rg = B.range;
    const vArr = (x, y1, y2, cls, wd = 2.4) => { const d = y2 > y1 ? 1 : -1; return `<path class="${cls}" stroke-width="${wd}" d="M${x},${y1}V${y2}M${x - 6},${y2 - d * 9}L${x},${y2}L${x + 6},${y2 - d * 9}"/>`; };
    const wheel = (x, cls) => `<circle class="${cls}" cx="${X(x)}" cy="${yF + 42}" r="20" stroke-width="2"/><circle class="${cls}" cx="${X(x)}" cy="${yF + 42}" r="4" stroke-width="1.5"/><path class="${cls}" stroke-width="1.5" d="M${X(x)},${yF + 10}V${yF + 38}"/>`;
    const cg = Math.min(Math.max(r.cg_x, 0), B.L), xg = X(cg), tg = Math.min(Math.max(xg, 150), W - 150);
    const ah = r.cg_ahead, back = fx && fx.to > a0;
    return `<svg class="sk big" viewBox="0 0 ${W} 246" role="img" aria-label="น้ำหนัก จุดศูนย์ถ่วง แรงกดลูกบอล และน้ำหนักลงชุดเพลา มองจากด้านข้าง">
      ${rg && rg.ok ? `<rect class="sk-okband" x="${X(rg.lo)}" y="${yF + 10}" width="${Math.max(3, (rg.hi - rg.lo) * sc)}" height="6"/>` : ""}
      <rect class="sk-body" x="${X(0)}" y="${yF}" width="${B.L * sc}" height="10" stroke-width="1.5"/>
      <path class="sk-ink" stroke-width="3" d="M${X(B.xc)},${yF + 12}L${X(Math.max(B.attach_x, 0))},${yF + 8}"/><circle class="sk-body" cx="${X(B.xc)}" cy="${yF + 12}" r="6" stroke-width="1.5"/>
      <text x="${X(0) + 6}" y="${yF + 32}">◀ ขอบหน้าพื้น (0)</text><text x="${X(B.L)}" y="${yF + 32}" text-anchor="end">ขอบท้าย (${n0(B.L)}) ▶</text>
      ${fx ? wheel(fx.to, "sk-okl") : ""}${wheel(a0, "sk-ink")}<path class="sk-ink" stroke-width="1" d="M${X(a0) - 30},${yF + 63}h60"/>
      <path class="sk-mid" stroke-width="1" d="M${X(a0)},${yF - 30}V${yF}"/>
      ${vArr(xg, 36, yF - 3, "sk-ink", 3)}<circle class="sk-hole" cx="${xg}" cy="${yF + 5}" r="6" stroke-width="1.5"/><path class="sk-ink" stroke-width="1.5" d="M${xg - 6},${yF + 5}h12M${xg},${yF - 1}v12"/>
      <text x="${tg}" y="13" text-anchor="middle" font-weight="700">น้ำหนักบนโครง ${n0(r.sprung_kg)} กก.</text>
      <text x="${tg}" y="28" text-anchor="middle">จุดศูนย์ถ่วงห่างขอบหน้าพื้น ${n0(r.cg_x)} มม.</text>
      ${Math.abs(ah) > 1 ? `${arrow(xg, X(a0), yF - 20, lc)}<text class="${fc}" x="${Math.max(xg, X(a0)) + 7}" y="${yF - 16}">จุดศูนย์ถ่วงอยู่${ah > 0 ? "หน้า" : "หลัง"}เพลา ${n0(Math.abs(ah))} มม.</text>` : ""}
      ${up ? vArr(X(B.xc), yF + 2, yF - 44, lc) : vArr(X(B.xc), yF - 46, yF + 2, lc)}
      <text x="6" y="${yF - 84}">แรงกดลูกบอล</text>
      <text class="${fc}" x="6" y="${yF - 68}" font-weight="700" style="font-size:14px">${n0(r.ball_kg)} กก. (${f(r.ball_pct, 1)} %)</text>
      <text class="${fc}" x="6" y="${yF - 53}">${up ? "▲ หัวลากถูกยกขึ้น" : bad ? (r.state === "low" ? "▼ กดน้อยไป" : "▼ กดมากไป") : "▼ อยู่ในเกณฑ์"}</text>
      <text x="${X(a0) + (fx && back ? 24 : fx ? -24 : 0)}" y="${yF + 80}" text-anchor="${fx ? (back ? "end" : "start") : "middle"}">ลงชุดเพลา <tspan font-weight="700">${n0(r.axle_kg)} กก.</tspan> · ศูนย์เพลาที่ ${n0(a0)}</text>
      ${fx ? `${arrow(X(a0), X(fx.to), yF + 100, "sk-okl")}<text class="sk-okf" x="${(X(a0) + X(fx.to)) / 2}" y="${yF + 118}" text-anchor="middle" font-weight="700">แนะนำ: ย้ายเพลา${back ? "ไปทางท้าย" : "มาทางหน้า"} ${n0(Math.abs(fx.move))} มม. → ที่ ${n0(fx.to)} ${back ? "▶" : "◀"}</text>` : ""}</svg>`;
  }
  function balHtml(r) {
    const B = r.balance;
    if (!B) return "";
    const row = balRow(B, st.view.case), ok = B.state === "ok";
    const lo = Math.min(-5, Math.floor(Math.min(...B.cases.map(c => c.ball_pct)) / 5) * 5 - 5), hi = Math.max(25, Math.ceil(Math.max(...B.cases.map(c => c.ball_pct)) / 5) * 5 + 5);
    const P = v => Math.min(100, Math.max(0, (v - lo) / (hi - lo) * 100));
    const rows = B.cases.map(c => `<tr class="pick ${c.key === row.key ? "on" : ""}" data-bal-case="${c.key}" title="กดเพื่อดูกรณีนี้ในรูป">
        <td><b>${esc(c.name)}</b> <span class="tag ${c.state === "ok" ? "pass" : "fail"}">${balSay(B, c)}</span><br><small>น้ำหนักรวม ${n0(c.gross_kg)} กก. · ลงชุดเพลา ${n0(c.axle_kg)} กก.</small></td>
        <td class="bal-trk"><div class="trk"><i class="band" style="left:${P(B.pmin)}%;width:${P(B.pmax) - P(B.pmin)}%"></i>${lo < 0 ? `<i class="zero" style="left:${P(0)}%"></i>` : ""}<i class="dot ${c.state === "ok" ? "ok" : "bad"}" style="left:${P(c.ball_pct)}%"></i></div></td>
        <td class="bal-val"><b class="${c.state === "ok" ? "ok" : "bad"}">${f(c.ball_pct, 1)} %</b> <span>${n0(c.ball_kg)} กก.</span><br><small>ต้องได้ ${n0(c.ball_need_kg[0])}–${n0(c.ball_need_kg[1])} กก.</small></td></tr>`).join("");
    const fixes = (B.fixes || []).map((q, i) => `<li class="${q.kind}${q.kind === "load" && !q.ok ? " weak" : ""}"><b>${esc(q.title)}</b>${q.kind === "axle" ? ` <span class="tag pass">แก้ได้ทุกกรณี</span>` : q.kind === "load" && !q.ok ? ` <span class="tag warn">อย่างเดียวไม่พอ</span>` : ""}
        <ul>${q.lines.map(l => `<li>${esc(l)}</li>`).join("")}</ul>
        ${q.kind === "axle" ? `<div class="bal-btns"><button class="btn" data-bal-axle="${q.to}" ${st.busy ? "disabled" : ""}>${icon("refresh")}ย้ายเพลาในแบบเป็น ${n0(q.to)} มม. แล้ววิเคราะห์ใหม่</button>
          <button class="btn ghost" data-fea="adv" ${st.busy ? "disabled" : ""} title="ผู้ช่วยย้ายเพลาและแก้ชิ้นส่วนอื่นที่ไม่ผ่านให้ครบในคราวเดียว">${icon("help")}ให้ผู้ช่วยแก้ทั้งแบบให้ผ่าน</button>
          <button class="btn ghost" data-fea-fix="tow.axle_x">${icon("body")}แก้ตำแหน่งชุดเพลาเอง</button></div>` : ""}
        ${q.kind === "load" ? `<div class="bal-btns"><button class="btn ghost" data-bal-pal>${icon("body")}แก้ตำแหน่งวางของ (พาเลท)</button></div>` : ""}</li>`).join("");
    return `<div class="pg-sec bal" data-bal>
      <h3>น้ำหนักและแรงกดลูกบอล ${B.judged ? tag(ok ? "pass" : "fail") : `<span class="tag info">ไม่ได้ตั้งเกณฑ์</span>`}</h3>
      <div class="bal-verdict ${ok ? "pass" : "fail"}"><b>${esc(B.title)}</b><span>${esc(B.text)}</span></div>
      <div class="bal-grid">
        <div class="bal-sk"><div class="seg">${B.cases.map(c => `<button data-bal-case="${c.key}" class="${c.key === row.key ? "on" : ""}">${esc(c.name)}</button>`).join("")}</div>
          ${skBalance(B, row)}
          <p class="note">รูปมองจากด้านข้าง · ระยะวัดจากขอบหน้าของพื้น (ด้านหัวลาก) ไปทางท้าย หน่วย มม.${B.range && B.range.ok ? ` · <b class="ok">แถบเขียวใต้พื้น</b> = ช่วงตำแหน่งศูนย์ชุดเพลาที่ผ่านทุกกรณี (${n0(B.range.lo)}–${n0(B.range.hi)})` : ""}
            · กรณีนี้จุดศูนย์ถ่วงต้องอยู่<b>หน้าเพลา ${n0(row.cg_ahead_need[0])}–${n0(row.cg_ahead_need[1])} มม.</b> จึงได้แรงกดลูกบอล ${f(B.pmin, 0)}–${f(B.pmax, 0)} %</p></div>
        <div class="bal-side">
          <table class="fea-tbl bal-tbl"><thead><tr><th>กรณี</th><th>เทียบเกณฑ์ ${f(B.pmin, 0)}–${f(B.pmax, 0)} % <small>(แถบเขียว)</small></th><th>แรงกดลูกบอล</th></tr></thead><tbody>${rows}</tbody></table>
          <p class="note"><b>อ่านอย่างไร:</b> หางลากเหมือนกระดานหก มีชุดเพลาเป็นจุดหมุน — น้ำหนักที่อยู่<b>หน้าเพลา</b>กดลูกบอลลง น้ำหนักที่อยู่<b>หลังเพลา</b>ยกลูกบอลขึ้น
            · แรงกดลูกบอลคิดเป็น % ของน้ำหนักรวม (รวมล้อ เพลา แหนบ ${n0(B.unsprung_kg)} กก.) · ค่าติดลบ = หัวลากถูกยกขึ้น</p></div>
      </div>
      <div class="bal-fix"><h4>${ok ? "สรุป" : "วิธีแก้ (เรียงจากที่ได้ผลแน่นอนที่สุด)"}</h4><ol>${fixes}</ol></div></div>`;
  }
  async function balAxle(to) {
    if (!st.spec || st.busy || !(to > 0) || !(await takeForm())) return;
    if (formBody()) closeCmd();
    st.spec.tow = { ...(st.spec.tow || {}), axle_x: to }; st.dirty = true; st.touched = true; st.adv = null; st.advRun = null; keep();
    log(`ย้ายศูนย์ชุดเพลาในแบบเป็น ${n0(to)} มม. จากขอบหน้าพื้น กำลังวิเคราะห์ใหม่`, "o");
    run(false);
  }
  // หน้าตัดเดิม → ใหม่: ชิ้นที่คงไว้สีเทา ชิ้นที่เพิ่ม/เปลี่ยนสีแดง พร้อมความลึกรวม
  function skSection(d) {
    const box = q => { const m = q.dims, w = q.kind === "pipe" ? m.d : q.kind === "flat" ? m.t : (m.b ?? m.h), hh = q.kind === "pipe" ? m.d : m.h;
      return q.rot ? { w: hh, h: w, q } : { w, h: hh, q }; };
    const ext = ps => { const b = ps.map(box); return { b, y0: Math.min(...b.map(r => r.q.dy - r.w / 2)), y1: Math.max(...b.map(r => r.q.dy + r.w / 2)),
      z0: Math.min(...b.map(r => r.q.dz - r.h / 2)), z1: Math.max(...b.map(r => r.q.dz + r.h / 2)) }; };
    const A = ext(d.old), B = ext(d.new), span = Math.max(A.z1 - A.z0, B.z1 - B.z0, A.y1 - A.y0, B.y1 - B.y0, 1), sc = 96 / span;
    const draw = (E, cx, isNew) => E.b.map(r => { const cls = isNew && !r.q.kept ? "sk-new" : isNew ? "sk-body" : "sk-body", t = (r.q.dims.t || 3) * sc,
        x = cx + (r.q.dy - (E.y0 + E.y1) / 2) * sc - r.w * sc / 2, y = 70 - (r.q.dz - (E.z0 + E.z1) / 2) * sc - r.h * sc / 2;
      return r.q.kind === "pipe" ? `<circle class="${cls}" cx="${x + r.w * sc / 2}" cy="${y + r.h * sc / 2}" r="${r.w * sc / 2}" stroke-width="1.5"/>`
        : `<rect class="${cls}" x="${x}" y="${y}" width="${r.w * sc}" height="${r.h * sc}" stroke-width="1.5"/>${r.q.kind === "box" && r.w * sc > 3 * t ? `<rect class="sk-hole" x="${x + t}" y="${y + t}" width="${r.w * sc - 2 * t}" height="${r.h * sc - 2 * t}" stroke-width=".8"/>` : ""}`; }).join("");
    const depth = (E, cx) => { const hpx = (E.z1 - E.z0) * sc, x = cx + (E.y1 - E.y0) * sc / 2 + 12;
      return `<path class="sk-dim" stroke-width="1" d="M${x - 4},${70 - hpx / 2}h8M${x - 4},${70 + hpx / 2}h8M${x},${70 - hpx / 2}V${70 + hpx / 2}"/><text class="sk-dimf" x="${x + 6}" y="74">ลึก ${f(E.z1 - E.z0, 0)}</text>`; };
    return `<svg class="sk sk-sec" viewBox="0 0 360 150" role="img" aria-label="หน้าตัดเดิมและหน้าตัดใหม่">
      <text x="80" y="12" text-anchor="middle">เดิม</text><text class="sk-newf" x="260" y="12" text-anchor="middle">ใหม่</text>
      ${draw(A, 80, false)}${depth(A, 80)}<text x="170" y="76" text-anchor="middle" font-size="18">→</text>${draw(B, 260, true)}${depth(B, 260)}
      <text x="180" y="144" text-anchor="middle">มองตามแนวยาวของชิ้น · บน = ด้านพื้น · สีแดง = ชิ้นที่เปลี่ยน/เพิ่ม (มม.)</text></svg>`;
  }
  // ผังคานขวางมองจากด้านบน: เส้นแดง = เส้นที่เพิ่ม/จัดใหม่ พร้อมระยะจากขอบหน้าพื้น
  function skPlan(p) {
    const sc = 680 / p.L, H = Math.min(150, p.W * sc), X = x => 20 + x * sc, isNew = x => p.new.includes(x), sy = H / p.W;
    return `<svg class="sk" viewBox="0 0 720 ${Math.round(H + 86)}" role="img" aria-label="ผังตำแหน่งคานขวาง มองจากด้านบน">
      <rect class="sk-body" x="20" y="60" width="680" height="${H}" stroke-width="1.5"/>
      ${[-1, 1].map(k => `<path class="sk-ink" stroke-width="3" opacity=".5" d="M${X(p.x0)},${60 + (p.W + k * p.rails) / 2 * sy}H${X(p.x1)}"/>`).join("")}
      ${(p.old || []).filter(x => !p.cross.includes(x)).map(x => `<path class="sk-old" stroke-width="1.2" d="M${X(x)},60V${60 + H}"/>`).join("")}
      ${p.cross.map(x => `<path class="${isNew(x) ? "sk-newl" : "sk-ink"}" stroke-width="${isNew(x) ? 2.5 : 1.3}" d="M${X(x)},60V${60 + H}"/>
        <text class="${isNew(x) ? "sk-newf" : ""}" transform="translate(${X(x) + 4},54) rotate(-60)">${n0(x)}</text>`).join("")}
      <text x="20" y="${H + 76}">◀ ขอบหน้าพื้น (0)</text><text x="700" y="${H + 76}" text-anchor="end">ขอบท้าย (${n0(p.L)}) ▶</text>
      <text x="360" y="${H + 76}" text-anchor="middle">แดง = คานที่เพิ่ม/ตำแหน่งใหม่ · เส้นประเทา = ตำแหน่งเดิมที่เลิกใช้ · เส้นนอน = คานยาว</text></svg>`;
  }
  const skDraw = d => (!d ? "" : d.type === "axle" ? skAxle(d) : d.type === "section" ? skSection(d) : d.type === "plan" ? skPlan(d) : "");
  // การ์ดทางแก้หนึ่งข้อ: ทำอะไร → รูป → ตำแหน่ง/ขนาด → ทำไม → ผลที่ได้ → วิธีตรวจ → เหล็กที่ใช้
  function fixCard(x, a, i) {
    const d = x.detail || {}, fin = Object.fromEntries((a.items || []).map(q => [q.id, q.after]));
    const res = (x.steps || []).map(s => {
      const end = fin[s.id];
      if (s.lower != null && s.value) return `<li><b>${esc(s.what)}</b> จาก ${f(s.value[0], 1)} ${esc(s.unit)} เป็น <b>${f(s.value[1], 1)} ${esc(s.unit)}</b> (เกณฑ์ ${f(s.lower, 0)}–${f(s.limit, 0)} ${esc(s.unit)})</li>`;
      return `<li><b>${esc(s.what)}</b> ${s.util[1] < s.util[0] ? "ลดจาก" : ""} ${upct(s.util[0])} % ${s.util[1] < s.util[0] ? "เหลือ" : "→"} <b>${upct(s.util[1])} %</b> ของเกณฑ์${end && end.util < s.util[1] - 0.02 ? ` · เมื่อแก้ครบทุกข้อเหลือ <b>${upct(end.util)} %</b>` : ""}</li>`; }).join("");
    const rows = (d.rows || []).filter(r => r.kg > 0);
    return `<li class="${x.kind === "trim" ? "trim" : ""}">
      <div class="fx-h"><b>${esc(x.part)}</b>${x.kind === "trim" ? ` <span class="tag info">ลดน้ำหนัก</span>` : ""}${a._plan && x.extra ? ` <span class="tag info">ข้อเสนอแนะน้ำหนัก</span>` : ""}</div>
      <p class="fx-what">${esc(d.what || `${x.how || "เปลี่ยนเป็น"} ${x.to}`)}</p>
      <div class="fx-ft"><span class="from">${esc(x.from)}</span><span class="arr">→</span><span class="to">${esc(x.to)}</span>${x.sec ? `<code title="รหัสหน้าตัดในโปรแกรม">${esc(x.sec)}</code>` : ""}</div>
      ${d.draw ? `<div class="fx-sk ${d.draw.type}">${skDraw(d.draw)}</div>` : ""}
      ${i != null && locOf(x) ? `<p class="fx-locbtn"><button class="btn sm" data-fx-loc="${i}" aria-expanded="false">${icon("body")}<span>แสดงตำแหน่งบนโมเดล</span></button> <small>ดูว่าข้อนี้ต้องแก้ชิ้นไหน ตรงไหนของคัน</small></p><div class="fx-loc" data-fx-box="${i}" hidden></div>` : ""}
      <dl class="fx-dl">
        ${(d.where || []).length ? `<dt>ตำแหน่ง / ขนาด</dt><dd><ul>${d.where.map(w => `<li>${esc(w)}</li>`).join("")}</ul></dd>` : ""}
        ${(d.why || []).filter(Boolean).length ? `<dt>ทำไมต้องแก้</dt><dd><ul>${d.why.filter(Boolean).map(w => `<li>${esc(w)}</li>`).join("")}</ul></dd>` : (x.why ? `<dt>ทำไมต้องแก้</dt><dd>${esc(x.why)}</dd>` : "")}
        ${res ? `<dt>ผลที่ได้ (คำนวณยืนยันแล้ว)</dt><dd><ul>${res}</ul></dd>` : ""}
        ${d.check ? `<dt>วิธีตรวจหลังทำ</dt><dd>${esc(d.check)}</dd>` : ""}
        ${rows.length ? `<dt>เหล็กที่ใช้</dt><dd><ul>${rows.map(r => `<li><b>${esc(r.sec)}</b> ${r.qty} ท่อน × ${n0(r.len)} มม. ≈ ${f(r.kg, 1)} กก. — ${esc(r.action)}</li>`).join("")}</ul></dd>` : ""}
      </dl></li>`;
  }
  /* คัดลอกส่งผู้เขียนแบบ (รุ่น 2.25: มีภาพตำแหน่ง) — คลิปบอร์ดได้สองแบบพร้อมกัน:
     ข้อความล้วน (ไลน์) และข้อความพร้อมภาพตำแหน่งใต้แต่ละข้อ (อีเมล Word) · ไลน์วางภาพได้ทีละรูป จึงมีปุ่ม "คัดลอกภาพตำแหน่ง" แยก */
  function adviceHtml(a, shots) {
    const out = [], img = i => { const s = shots[i] || []; if (s.length) out.push(`<p style="margin:4px 0 2px 18px;font-size:12px;color:#55606c">ตำแหน่งของข้อ ${i + 1} บนโมเดล — สีน้ำเงิน = ชิ้นที่ต้องแก้${a.changes[i] && /^(cross\.x|tow\.axle_x)$/.test(a.changes[i].path) ? " · เส้นแดง = ตำแหน่งใหม่ (ระยะจากขอบหน้าพื้น มม.)" : ""}</p><p style="margin:0 0 10px 18px">${s.map(m => `<img src="${m.data}" alt="${esc(m.title)}" width="360" style="border:1px solid #c3cad3;margin-right:6px">`).join("")}</p>`); };
    let cur = null;
    for (const ln of a.text.split("\n")) {
      const m = /^(\d+)\. /.exec(ln), sub = /^\s+- /.test(ln);
      if (cur != null && !sub) { img(cur); cur = null; }
      if (m && +m[1] >= 1 && +m[1] <= a.changes.length) cur = +m[1] - 1;
      out.push(ln ? `<div style="${sub ? "margin-left:18px" : m ? "margin-top:8px;font-weight:600" : ""}">${esc(ln)}</div>` : "<br>");
    }
    if (cur != null) img(cur);
    out.push(`<p style="font-size:12px;color:#55606c">ภาพจากโมเดลของแบบก่อนแก้ ใช้บอกว่าแก้ชิ้นไหน ตรงไหนของคัน — ขนาดและระยะให้ยึดตัวเลขในข้อความ</p>`);
    return `<div style="font-family:'Segoe UI',Tahoma,sans-serif;font-size:14px;color:#1a2230">${out.join("")}</div>`;
  }
  async function copyAdvice() {
    const a = st.adv, t = (a && a.text) || "";
    if (!t) return;
    let shots = [];
    try { shots = a.changes.map(x => locShots(x, true)); } catch (e) { shots = []; }
    const pics = shots.some(s => s.length);
    let rich = false;
    if (pics && window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {
      try {
        await navigator.clipboard.write([new ClipboardItem({ "text/plain": new Blob([t], { type: "text/plain" }), "text/html": new Blob([adviceHtml(a, shots)], { type: "text/html" }) })]);
        rich = true;
      } catch (e) { /* เบราว์เซอร์ไม่รับ = คัดลอกเป็นข้อความล้วน */ }
    }
    if (!rich) {
      try { await navigator.clipboard.writeText(t); }
      catch (e) { const ta = document.createElement("textarea"); ta.value = t; ta.style.cssText = "position:fixed;opacity:0"; document.body.appendChild(ta); ta.select(); try { document.execCommand("copy"); } catch (e2) { /* คัดลอกไม่ได้ */ } ta.remove(); }
    }
    toast(rich ? "คัดลอกแล้ว — วางในอีเมลหรือ Word ได้ข้อความพร้อมภาพตำแหน่ง · ไลน์ได้เฉพาะข้อความ: กด \"คัดลอกภาพตำแหน่ง\" แล้ววางต่ออีกครั้ง"
      : pics ? "คัดลอกข้อความแล้ว (เบราว์เซอร์นี้คัดลอกภาพพร้อมข้อความไม่ได้) — กด \"คัดลอกภาพตำแหน่ง\" เพื่อส่งภาพ"
        : "คัดลอกสรุปทางแก้แล้ว — วางในไลน์หรืออีเมลถึงผู้เขียนแบบได้เลย", rich || pics ? 7000 : 4000);
  }
  // ภาพตำแหน่งของทุกข้อรวมเป็นรูปแผ่นเดียว (PNG) — หัวข้อแต่ละแถวตรงกับเลขข้อในข้อความ
  async function locSheet(a) {
    const rows = a.changes.map((x, i) => ({ i, x, s: locShots(x, true) })).filter(r => r.s.length);
    if (!rows.length) return null;
    const load = src => new Promise((ok, no) => { const im = new Image(); im.onload = () => ok(im); im.onerror = no; im.src = src; });
    for (const r of rows) r.im = await Promise.all(r.s.map(m => load(m.data)));
    const W = 1120, P = 16, GW = (W - 3 * P) / 2, GH = Math.round(GW * 320 / 540), HEAD = 74, ROW = 34 + GH + 26 + 12, FOOT = 34;
    const cv = document.createElement("canvas"); cv.width = W; cv.height = HEAD + rows.length * ROW + FOOT;
    const g = cv.getContext("2d"), F = "'Segoe UI', Tahoma, 'Leelawadee UI', sans-serif";
    const fit = (t, w) => { if (g.measureText(t).width <= w) return t; while (t.length > 4 && g.measureText(t + "…").width > w) t = t.slice(0, -1); return t + "…"; };
    g.fillStyle = "#fff"; g.fillRect(0, 0, W, cv.height);
    g.textBaseline = "middle"; g.fillStyle = "#1a2230"; g.font = `600 21px ${F}`;
    g.fillText(fit(`ภาพตำแหน่งที่ต้องแก้${st.spec && st.spec.name ? ` — ${st.spec.name}` : ""}`, W - 2 * P), P, 24);
    g.font = `14px ${F}`; g.fillStyle = "#55606c";
    const lg = [["#1565d8", "ชิ้นที่ต้องแก้"], ["#c8cdd4", "ชิ้นอื่น"]];
    if (rows.some(r => /^(cross\.x|tow\.axle_x)$/.test(r.x.path))) lg.push(["#d32f2f", "ตำแหน่งใหม่ (ระยะจากขอบหน้าพื้น มม.)"]);
    let lx = P;
    for (const [c, t] of lg) { g.fillStyle = c; g.fillRect(lx, 45, 16, 12); g.fillStyle = "#55606c"; g.fillText(t, lx + 22, 52); lx += 22 + g.measureText(t).width + 22; }
    rows.forEach((r, k) => {
      const y = HEAD + k * ROW, d = r.x.detail || {};
      g.fillStyle = "#eef2f7"; g.fillRect(P, y, W - 2 * P, 30);
      g.fillStyle = "#1a2230"; g.font = `600 16px ${F}`;
      g.fillText(fit(`${r.i + 1}. ${r.x.part}: ${d.what || r.x.to || ""}`, W - 2 * P - 16), P + 8, y + 15);
      r.im.forEach((im, j) => {
        const x = P + j * (GW + P);
        g.drawImage(im, x, y + 34, GW, GH);
        g.strokeStyle = "#c3cad3"; g.lineWidth = 1; g.strokeRect(x + 0.5, y + 34.5, GW - 1, GH - 1);
        g.fillStyle = "#55606c"; g.font = `13px ${F}`; g.fillText(r.s[j].title, x + 4, y + 34 + GH + 13);
      });
    });
    g.fillStyle = "#55606c"; g.font = `13px ${F}`;
    g.fillText(fit("ภาพจากโมเดลของแบบก่อนแก้ ใช้บอกว่าแก้ชิ้นไหน ตรงไหนของคัน — ขนาดและระยะให้ยึดตัวเลขในข้อความ · RRS CAE", W - 2 * P), P, cv.height - 17);
    return new Promise(ok => cv.toBlob(ok, "image/png"));
  }
  async function copyLocSheet() {
    const a = st.adv;
    if (!a) return;
    let blob = null, done = false;
    try {
      const pr = locSheet(a);
      if (window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {
        try { await navigator.clipboard.write([new ClipboardItem({ "image/png": pr.then(b => b || Promise.reject(new Error("no image"))) })]); done = true; } catch (e) { /* ลองบันทึกเป็นไฟล์แทน */ }
      }
      blob = await pr;
    } catch (e) { blob = null; }
    if (!blob) { toast("ทางแก้ชุดนี้ไม่มีชิ้นที่ชี้บนภาพโมเดลได้", 4000); return; }
    if (done) { toast("คัดลอกภาพตำแหน่งแล้ว — วางในไลน์หรืออีเมลต่อจากข้อความได้เลย", 5000); return; }
    const u = URL.createObjectURL(blob), l = document.createElement("a");
    l.href = u; l.download = "RRS_CAE_fix_location.png"; document.body.appendChild(l); l.click(); l.remove();
    setTimeout(() => URL.revokeObjectURL(u), 4000);
    toast("เบราว์เซอร์นี้คัดลอกภาพไม่ได้ — บันทึกเป็นไฟล์ภาพแทนแล้ว (ดูในโฟลเดอร์ดาวน์โหลด) แนบส่งผู้เขียนแบบได้", 7000);
  }
  /* ---------- ข้อเสนอทางเลือก (รุ่น 2.17): ลดน้ำหนักบรรทุกเหลือเท่าไร หรือต้องขอปรับเกณฑ์ข้อไหนเป็นเท่าไร ----------
     ใช้เสนอผู้บริหารและปรึกษาลูกค้า — ทุกตัวเลือกคำนวณยืนยันแล้วที่น้ำหนักบรรทุกนั้น · เกณฑ์ความแข็งแรงไม่เสนอให้ผ่อน */
  const nk = (v, d = 0) => (v == null || !isFinite(v) ? "—" : Number(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }));
  // ถ้าปัดแล้วค่าที่ได้ดูเท่ากับเกณฑ์ (เกินนิดเดียว) ให้แสดงทศนิยมเพิ่ม 2 ตำแหน่ง — ตรงกับ assist._dp
  const askD = a => { const d = a.unit === "%" ? 1 : 0;
    return a.value != null && a.limit != null && Number(a.value).toFixed(d) === Number(a.limit).toFixed(d) && Math.abs(a.value - a.limit) > 1e-9 ? d + 2 : d; };
  // ขนาดการขอปรับเทียบเกณฑ์เดิม (รุ่น 2.20): −17.0 % = ลดขีดล่างลง · +9.7 % = ยกเกณฑ์ขึ้น
  const relTxt = a => (a.rel == null ? "" : `${a.side === "lower" ? "−" : "+"}${f(a.rel, 1)} %`);
  const relTag = a => (a.rel == null ? "" : ` <span class="prop-rel" title="ขนาดการขอปรับ คิดเป็นร้อยละของเกณฑ์เดิม">${relTxt(a)}</span>`);
  function askHtml(a) {
    const d = askD(a);
    if (a.equip) return `<li><b>${esc(a.what)}</b>: ต้องใช้ ${nk(a.value)} กก.${(a.cases || []).length > 1 ? ` <small>(${a.cases.map(c => `${esc(c.name)} ${nk(c.value)} กก.`).join(" · ")})</small>` : ""} · พิกัดกระบอกเดิม ${nk(a.limit)} กก. → <b>เปลี่ยนเป็นกระบอกพิกัดอย่างน้อย ${nk(a.need)} กก.</b>${relTag(a)} — ไม่ใช่เกณฑ์ที่ขอปรับ</li>`;
    if (a.vehicle) return `<li><b>${esc(a.what)}</b>: ได้ ${nk(a.value)} กก. · พิกัดรถ ${nk(a.limit)} กก. → <b>ต้องใช้รถที่พิกัดข้อนี้อย่างน้อย ${nk(a.need)} กก.</b>${relTag(a)} หรือให้ผู้ผลิตรถรับรองพิกัดที่สูงขึ้น — ปรับเองไม่ได้</li>`;
    if (a.uplift) return `<li><b>${esc(a.what)}</b>: ได้ ${nk(a.value, d)} % (แทบไม่มีแรงกดหรือติดลบ = หัวลากถูกยกขึ้น) — <b>ขอปรับเกณฑ์ไม่ได้</b> ต้องย้ายเพลาหรือจัดตำแหน่งของบรรทุก</li>`;
    const each = (a.cases || []).length > 1 ? ` <small>(${a.cases.map(c => `${esc(c.name)} ${nk(c.value, 1)} %`).join(" · ")})</small>` : "";
    return `<li><b>${esc(a.what)}</b>: ได้ ${nk(a.value, d)} ${a.unit}${each} · ${a.side === "lower" ? "ขีดล่าง" : "เกณฑ์"}เดิม ${nk(a.limit, d)} ${a.unit}
      → ขอปรับเป็น${a.side === "lower" ? "ไม่เกิน" : "อย่างน้อย"} <b>${nk(a.need, d)} ${a.unit}</b>${relTag(a)}${Math.abs(a.propose - a.need) > 1e-9 ? ` <span class="prop-sug" title="ค่าที่เสนอ — ปัดจากค่าต่ำสุดให้มีเผื่อน้อยที่สุด">เสนอ ${nk(a.propose, d)} ${a.unit}</span>` : ""}${a.always ? ` <span class="tag info" title="ลดน้ำหนักบรรทุกเท่าไร ข้อนี้ก็ไม่เปลี่ยน">ไม่ขึ้นกับน้ำหนักบรรทุก</span>` : ""}</li>`;
  }
  const askName = a => esc(a.what.replace(/บรรทุกเต็มพิกัด/, "").trim());
  const askShort = a => (a.equip ? `เปลี่ยนกระบอกเป็นพิกัด ${nk(a.need)} กก. ขึ้นไป${a.rel == null ? "" : ` <small>(${relTxt(a)})</small>`}`
    : a.vehicle ? `${askName(a)}: ใช้รถพิกัด ${nk(a.need)} กก. ขึ้นไป${a.rel == null ? "" : ` <small>(${relTxt(a)})</small>`}`
    : a.uplift ? `${esc(a.what)} ${nk(a.value, 1)} % — ขอปรับไม่ได้ ต้องแก้แบบ`
    : `${askName(a)}: ${a.side === "lower" ? "ขีดล่างใหม่" : "เกณฑ์ใหม่"} ${nk(a.need, askD(a))} ${a.unit}${a.rel == null ? "" : ` <small>(${relTxt(a)})</small>`}`);
  const propNow = pr => [...pr.now.struct_fails.map(k => `<li><span class="tag fail">ความแข็งแรง</span> <b>${esc(k.label)}</b> — ${esc(k.what)} ใช้ไป <b>${upct(k.util)} %</b> ของเกณฑ์ <small>(${esc(k.case)})</small></li>`),
    ...pr.now.asks.map(a => `<li><span class="tag warn">ข้อกำหนด</span> <b>${esc(a.what)}</b> ${nk(a.value, askD(a))} ${a.unit} — ${a.side === "lower" ? "ต่ำกว่าขีดล่าง" : "เกินเกณฑ์"} ${nk(a.limit, askD(a))} ${a.unit} อยู่ <b>${nk(a.over, askD(a))} ${a.unit}</b>${a.rel == null ? "" : ` <small>(${f(a.rel, 1)} % ของเกณฑ์)</small>`}</li>`)].join("");
  // ส่วนประกอบของขนาดการปรับรวม: [ชนิด, ร้อยละ, คำอธิบาย] — น้ำหนักบรรทุกที่ลด + เกณฑ์แต่ละข้อที่ขอปรับ
  const propSegs = o => [o.cut_kg > 0 ? ["cut", o.cut_pct, `ลดน้ำหนักบรรทุก ${f(o.cut_pct, 1)} %`] : null,
    ...o.asks.filter(a => !a.uplift && a.rel != null).map(a => [a.equip || a.vehicle ? "hard" : "ask", a.rel, `${a.what.replace(/บรรทุกเต็มพิกัด/, "").trim()} ${relTxt(a)}`])].filter(Boolean);
  function propOpt(o, use) {
    const segs = propSegs(o);
    return `<div class="prop-opt${o.recommended ? " rec" : ""}" data-prop-opt="${o.id}">
      <div class="prop-h"><span class="prop-l">${o.letter}</span><div><b>${esc(o.title)}</b>${o.recommended ? ' <span class="tag pass">แนะนำ</span>' : ""}<small>${esc(o.how)}</small></div></div>
      ${(o.best || []).length ? `<p class="prop-badges">${o.best.map(b => `<span class="prop-badge">${esc(b)}</span>`).join(" ")}</p>` : ""}
      <div class="prop-big"><b>${nk(o.payload)}</b> กก. <small>น้ำหนักบรรทุกพิกัด · ${o.cut_kg > 0 ? `ลดจากเดิม <b>${nk(o.cut_kg)} กก.</b> (${f(o.cut_pct, 1)} %)` : "เท่าเดิม ไม่ต้องลด"}</small></div>
      <p class="prop-kv">${o.gross_kg ? `น้ำหนักหางเปล่า ${nk(o.tare_kg)} กก. · น้ำหนักรวมบรรทุกเต็ม ${nk(o.gross_kg)} กก. · ` : ""}ความแข็งแรง ${tag("pass")} ใช้กำลังสูงสุด ${upct(o.struct_util)} % ของเกณฑ์ <small>(คำนวณยืนยันแล้ว)</small></p>
      ${o.limited_by ? `<p class="prop-kv"><small>ตัวจำกัดน้ำหนักบรรทุก: ${esc(o.limited_by.label)} — ${esc(o.limited_by.what)}${o.limited_by.case && o.limited_by.case !== o.limited_by.label ? ` (${esc(o.limited_by.case)})` : ""}</small></p>` : ""}
      ${o.asks.length ? `<p class="prop-ask"><b>ข้อที่ต้องขอปรับหรือเปลี่ยน ${o.asks.length} ข้อ</b> <small>(ค่าต่ำสุดที่ทำให้ผ่าน)</small></p><ul class="prop-asks">${o.asks.map(askHtml).join("")}</ul>` : `<p class="prop-ask ok"><b>ไม่ต้องขอปรับเกณฑ์ข้อใด</b> — ผ่านทุกเกณฑ์เดิม</p>`}
      ${(o.tight || []).length ? `<p class="prop-tight" data-prop-tight><b>ผ่านแบบเฉียดเกณฑ์:</b> ${o.tight.map(q => `${esc(q.what.replace(/บรรทุกเต็มพิกัด/, "").trim())} ${nk(q.value)} จาก ${nk(q.limit)} ${q.unit} <small>(เหลือเผื่อ ${nk(q.left)} ${q.unit})</small>`).join(" · ")}${o.tight.some(q => q.est) ? " — ตัวเลขยังเป็นค่าประมาณจากโมเดล ของจริงอาจเกิน" : ""}</p>` : ""}
      ${o.dev == null ? "" : `<p class="prop-dev" data-prop-dev title="ร้อยละที่ลดน้ำหนักบรรทุก + ร้อยละที่ขอปรับของแต่ละเกณฑ์ (เทียบค่าเดิม) — ใช้เทียบทางเลือกเท่านั้น">ขนาดการปรับรวม <b>${f(o.dev, 1)} %</b> ของค่าเดิม${segs.length > 1 ? ` <small>= ${segs.map(s => esc(s[2])).join(" + ")}</small>` : ""}</p>`}
      ${o.why ? `<p class="prop-why">เหตุที่แนะนำ: ${esc(o.why)}</p>` : ""}
      ${use ? `<div class="bal-btns"><button class="btn ${o.recommended ? "" : "ghost"} sm" data-prop-use="${o.payload}" title="ตั้งน้ำหนักบรรทุกพิกัดของแบบเป็นค่านี้ (พร้อมแบบที่ผู้ช่วยแก้) แล้ววิเคราะห์ใหม่ — เกณฑ์ในข้อกำหนดไม่ถูกแก้">ใช้น้ำหนักบรรทุก ${nk(o.payload)} กก. และวิเคราะห์ใหม่</button></div>` : ""}</div>`;
  }
  // เทียบขนาดการปรับของทุกทางเลือกในภาพเดียว (รุ่น 2.20): แถบซ้อน = น้ำหนักบรรทุกที่ลด + เกณฑ์แต่ละข้อที่ขอปรับ (ร้อยละของค่าเดิม)
  function propSum(pr) {
    if (pr.options.length < 2 || pr.options.some(o => o.dev == null)) return "";
    const max = Math.max(0.1, ...pr.options.map(o => o.dev));
    const kinds = new Set(pr.options.flatMap(o => propSegs(o).map(s => s[0])));
    return `<div class="prop-sum" data-prop-sum><h6>เทียบขนาดการปรับของแต่ละทางเลือก <small>ร้อยละของค่าเดิม — แถบสั้นกว่า = ปรับน้อยกว่า</small></h6>
      ${pr.options.map(o => { const segs = propSegs(o);
        return `<div class="prop-sr${o.recommended ? " rec" : ""}"><span class="prop-l sm">${o.letter}</span>
          <div class="prop-bar" title="${esc(segs.map(s => s[2]).join(" + ") || "ไม่ต้องปรับ")}">${segs.map(s => `<i class="${s[0]}" style="width:${(100 * s[1] / max).toFixed(2)}%"></i>`).join("")}</div>
          <span class="prop-sv"><b>${f(o.dev, 1)} %</b> <small>บรรทุก ${nk(o.payload)} กก.${o.cut_kg > 0 ? ` (−${f(o.cut_pct, 1)} %)` : ""} · ${o.asks.length ? `ต้องปรับ/เปลี่ยน ${o.asks.length} ข้อ` : "ไม่ต้องขอปรับเกณฑ์"}</small></span></div>`; }).join("")}
      <p class="prop-leg">${kinds.has("cut") ? `<span><i class="cut"></i>ลดน้ำหนักบรรทุก</span>` : ""}${kinds.has("ask") ? `<span><i class="ask"></i>ขอปรับเกณฑ์</span>` : ""}${kinds.has("hard") ? `<span><i class="hard"></i>เปลี่ยนรถ / อุปกรณ์</span>` : ""}</p></div>`;
  }
  function propTable(pr) {
    const tr = pr.kind === "trailer", dv = pr.table.every(r => r.dev != null);
    return `<table class="fea-tbl prop-tbl"><thead><tr><th>น้ำหนักบรรทุกพิกัด</th><th>ลดจากเดิม</th>${tr ? "<th>น้ำหนักรวม</th>" : ""}<th>ความแข็งแรง</th><th>เกณฑ์ที่ต้องขอปรับ (ค่าต่ำสุดที่ต้องได้)</th>${dv ? "<th>ปรับรวม</th>" : ""}</tr></thead><tbody>
      ${pr.table.map(r => `<tr class="${r.struct_ok ? "" : "left"}"><td class="num"><b>${nk(r.payload)} กก.</b>${r.tag ? `<br><small>${esc(r.tag)}</small>` : ""}</td>
        <td class="num">${r.cut_kg > 0 ? `${nk(r.cut_kg)} กก.<br><small>${f(r.cut_pct, 1)} %</small>` : "—"}</td>${tr ? `<td class="num">${nk(r.gross_kg)} กก.</td>` : ""}
        <td>${tag(r.struct_ok ? "pass" : "fail")} ${upct(r.struct_util)} %${r.struct_ok ? "" : `<br><small>${esc((r.struct_fails[0] || {}).label || "")} — ${esc((r.struct_fails[0] || {}).what || "")}</small>`}</td>
        <td>${r.asks.length ? r.asks.map(askShort).join("<br>") : (r.struct_ok ? "ไม่ต้องขอปรับ" : "—")}</td>${dv ? `<td class="num">${r.struct_ok && !r.asks.some(a => a.uplift) ? `${f(r.dev, 1)} %` : "—"}</td>` : ""}</tr>`).join("")}</tbody></table>`;
  }
  const PROP_NOTE = pr => `${pr.weighed ? "น้ำหนักอ้างอิงใบชั่งจริง" : "<b>น้ำหนักเป็นค่าประมาณจากโมเดล (ยังไม่ชั่ง)</b> — ชั่งของจริงก่อนตกลงตัวเลขสุดท้าย"}
    · เกณฑ์ความแข็งแรง (ความเค้น ระยะยุบ) ไม่เสนอให้ผ่อน · ทุกแถวมาจากการคำนวณไฟไนต์เอลิเมนต์ที่น้ำหนักบรรทุกนั้นจริง
    · ค่าที่ขอปรับคือค่าต่ำสุดที่ทำให้ผ่าน ค่า "เสนอ" ปัดให้มีเผื่อน้อยที่สุด (น้ำหนักทีละ ${nk(pr.step_kg || 10)} กก. · ร้อยละทีละ ${pr.step_pct || 0.5})
    · ขนาดการปรับรวม = ร้อยละที่ลดน้ำหนักบรรทุก + ร้อยละที่ขอปรับของแต่ละเกณฑ์ ใช้เทียบทางเลือกเท่านั้น`;
  const propBall = pr => (pr.options.some(o => o.asks.some(a => a.key === "ball_min")) ? `<p class="prop-alt warn" data-prop-ball><b>คำเตือนเรื่องแรงกดลูกบอล:</b> แรงกดลูกบอลยิ่งต่ำ หางยิ่งส่ายง่ายเมื่อวิ่งเร็ว — การขอลดขีดล่างต้องให้วิศวกรและลูกค้ายืนยันก่อนตกลง${pr.axle_hint ? `<br><b>ทางที่ไม่ต้องขอปรับ:</b> ${esc(pr.axle_hint)}` : ""}</p>` : "");
  const propRates = pr => ((pr.rates || []).length && pr.options.length ? `<p class="prop-alt" data-prop-rates><b>ลดน้ำหนักบรรทุกทุก 10 กก. ข้อที่ไม่ผ่านเปลี่ยนเท่าไร:</b> ${pr.rates.map(q => `${esc(q.what)} <b>${Math.abs(q.per10) < (q.unit === "%" ? 0.005 : 0.05) ? "ไม่เปลี่ยน" : `${q.per10 > 0 ? "+" : "−"}${nk(Math.abs(q.per10), q.unit === "%" ? 2 : 0)} ${q.unit}`}</b>`).join(" · ")}</p>` : "");
  // ในหน้าต่างผู้ช่วย: สรุปสั้นของทางเลือกที่แนะนำ + ปุ่มเปิดหน้าต่างข้อเสนอทางเลือก (รายละเอียดเต็มอยู่ที่นั่น)
  function propBrief(a) {
    const pr = a.proposal, o = pr.options[0];
    return `<div class="prop prop-brief" data-prop-brief><div class="prop-top"><div><h5>ข้อเสนอทางเลือก — สำหรับเสนอผู้บริหารและปรึกษาลูกค้า</h5>
        <p>${o ? `มี ${pr.options.length} ทางเลือก · แนะนำ <b>ทางเลือก ${o.letter}: น้ำหนักบรรทุกพิกัด ${nk(o.payload)} กก.</b>${o.cut_kg > 0 ? ` (ลดจากเดิม ${nk(o.cut_kg)} กก. = ${o.cut_pct.toFixed(1)} %)` : " (เท่าเดิม)"}
          · ${o.asks.length ? `ต้องปรับ/เปลี่ยน ${o.asks.length} ข้อ: ${o.asks.map(askShort).join(" · ")}` : "ไม่ต้องขอปรับเกณฑ์ข้อใด"}${o.dev == null || pr.options.length < 2 ? "" : (o.best || []).includes("ปรับรวมน้อยที่สุด") ? ` · <b>ปรับรวมน้อยที่สุด ${f(o.dev, 1)} %</b> ของค่าเดิม` : ` · ปรับรวม <b>${f(o.dev, 1)} %</b> ของค่าเดิม`}`
          : (pr.blocked || []).length ? "ยังเสนอทางเลือกไม่ได้ — แรงกดลูกบอลติดลบ ขอปรับเกณฑ์ไม่ได้ ต้องแก้ที่แบบก่อน"
          : "ลดน้ำหนักบรรทุกหรือปรับข้อกำหนดน้ำหนักอย่างเดียวไม่ทำให้ความแข็งแรงผ่าน — ต้องแก้โครงสร้างก่อน"}</p></div>
        <div class="prop-acts"><button class="btn sm" data-prop-open>${icon("sheet")}เปิดข้อเสนอทางเลือก</button></div></div></div>`;
  }
  function propHtml(a) {
    const pr = a.proposal;
    if (!pr) return "";
    const n = pr.now.struct_fails.length + pr.now.asks.length;
    return `<div class="prop" data-prop-box>
      <div class="prop-top"><div><h5>ข้อเสนอทางเลือก — สำหรับเสนอผู้บริหารและปรึกษาลูกค้า</h5>
        <p>${esc(pr.design)} ที่น้ำหนักบรรทุกพิกัด <b>${nk(pr.rated)} กก.</b> ยังไม่ผ่าน ${n} ข้อ:</p></div></div>
      <ul class="prop-now">${propNow(pr)}</ul>
      ${propSum(pr)}
      ${pr.options.length ? `<div class="prop-opts">${pr.options.map(o => propOpt(o, true)).join("")}</div>`
        : (pr.blocked || []).length ? `<div class="warnbar" data-prop-blocked><b>ยังเสนอทางเลือกไม่ได้ — แรงกดลูกบอลแทบไม่มีหรือติดลบ (หัวลากถูกยกขึ้น) ซึ่งขอปรับเกณฑ์ไม่ได้</b>
            <ul>${pr.blocked.map(b => `<li>ที่น้ำหนักบรรทุก ${nk(b.payload)} กก.: ${b.asks.map(a => `${esc(a.what)} ${nk(a.value, 1)} %`).join(" · ")}</li>`).join("")}</ul>
            ต้องแก้ที่แบบก่อน: ย้ายเพลา หรือจัดตำแหน่งของบรรทุก${pr.advised ? "" : " หรือกด <b>แก้แบบให้ผ่าน</b> ให้ผู้ช่วยแก้ แล้วเปิดข้อเสนอทางเลือกอีกครั้ง"}${pr.axle_hint ? `<p data-prop-axle>${esc(pr.axle_hint)}</p>` : ""}</div>`
        : `<div class="warnbar"><b>ลดน้ำหนักบรรทุกหรือปรับข้อกำหนดน้ำหนักอย่างเดียวไม่ทำให้ความแข็งแรงผ่าน</b> — ต้องแก้โครงสร้างก่อน (เพิ่มขนาดเหล็กใน "สต็อกเหล็ก" หรือเปลี่ยนแบบ)</div>`}
      ${pr.tare_cut ? `<p class="prop-alt"><b>ทางที่ไม่ต้องขอปรับเกณฑ์น้ำหนักหางเปล่า:</b> ลดน้ำหนักส่วนประกอบบนโครง (ตู้ อุปกรณ์ ส่วนที่ไม่ใช่โครงรับแรง) ลงอย่างน้อย <b>${nk(pr.tare_cut)} กก.</b>${pr.fixed_design ? " — เหล็กโครงลดต่อไม่ได้แล้วโดยที่ความแข็งแรงยังผ่าน" : ""}</p>` : ""}
      ${propBall(pr)}
      ${propRates(pr)}
      ${pr.table.length > 1 ? `<h6>ตารางเทียบ: บรรทุกเท่าไร ต้องขอปรับเกณฑ์อะไรบ้าง</h6><div class="scroll">${propTable(pr)}</div>` : ""}
      <p class="note">${PROP_NOTE(pr)}</p></div>`;
  }
  /* หน้าต่าง "ข้อเสนอทางเลือก" (รุ่น 2.18): เปิดจากปุ่มของตัวเอง หรือจากหน้าต่างผู้ช่วย
     st.prop = { proposal, spec (แบบที่ข้อเสนอนี้คิดจาก), fixed ({n, before, after} เมื่อมาจากแบบที่ผู้ช่วยแก้), sig } */
  const propSig = () => JSON.stringify(st.spec || {});
  const propWeak = a => !a.proposal.advised && (!a.proposal.now.struct_ok || !a.proposal.options.length);
  const propFromAdv = a => ({ proposal: a.proposal, spec: a.spec || st.spec, sig: propSig(), adv: true,
    fixed: a.changes.length ? { n: a.changes.length, before: a.before.fails, after: a.after.fails } : null });
  function propShow() {
    let d = $("#propDlg");
    if (!d) {
      d = document.createElement("div");
      d.id = "propDlg"; d.className = "dlg-back prop-back";
      d.innerHTML = `<div class="dlg prop-dlg" role="dialog" aria-modal="true" aria-labelledby="propDlgT" tabindex="-1"></div>`;
      document.body.appendChild(d);
      d.addEventListener("keydown", e => { if (e.key === "Escape") { e.stopPropagation(); propClose(); } }, true);
      d.addEventListener("mousedown", e => { if (e.target === d) propClose(); });
    }
    const a = st.prop, pr = a.proposal, box = $(".dlg", d);
    propShow.back = document.activeElement;
    const weak = propWeak(a);
    box.innerHTML = `<div class="dlg-head">${icon("sheet")}<div><h2 id="propDlgT">ข้อเสนอทางเลือก</h2>
        <small>น้ำหนักบรรทุกพิกัดที่แนะนำ และเกณฑ์ที่ต้องขอปรับ · ${esc(st.spec.name || KIND[st.spec.kind] || "")} · ${esc(pr.design)}</small></div>
        <button class="okx x" data-pd="close" title="ปิด (Esc)" aria-label="ปิด">✕</button></div>
      <div class="dlg-body">${weak ? `<div class="infobar"><b>ข้อเสนอนี้คิดจากแบบบนจอที่ยังไม่ได้ให้ผู้ช่วยแก้</b> — ${pr.now.struct_ok ? "ยังมีข้อที่ต้องแก้ที่แบบ" : "ความแข็งแรงยังไม่ผ่านที่พิกัดเดิม น้ำหนักบรรทุกที่เสนอจึงต่ำ"}
          · กด <b>แก้แบบให้ผ่าน</b> ให้ผู้ช่วยแก้ด้วยเหล็กในสต็อกก่อน แล้วเปิดข้อเสนอทางเลือกอีกครั้ง จะได้น้ำหนักบรรทุกสูงขึ้น
          <div class="bal-btns"><button class="btn sm" data-pd="adv">${icon("help")}แก้แบบให้ผ่านก่อน</button></div></div>` : ""}
        ${propHtml(a)}</div>
      <div class="dlg-foot"><button class="btn" data-prop="print">${icon("sheet")}พิมพ์ใบเสนอทางเลือก</button>
        <button class="btn ghost" data-prop="copy">${icon("list")}คัดลอกข้อความ</button>
        <button class="btn ghost" data-pd="redo" title="คำนวณข้อเสนอใหม่จากแบบที่อยู่บนจอตอนนี้">${icon("refresh")}คำนวณใหม่จากแบบบนจอ</button>
        <button class="btn ghost" data-pd="close">ปิด</button></div>`;
    const acts = { close: propClose, redo: () => { propClose(); propOpen(true); }, adv: () => { propClose(); advise("redesign"); } };
    $$("[data-pd]", box).forEach(b => b.onclick = () => acts[b.dataset.pd]());
    $$("[data-prop]", box).forEach(b => b.onclick = () => ({ print: propPrint, copy: propCopy })[b.dataset.prop]());
    $$("[data-prop-use]", box).forEach(b => b.onclick = () => propUse(+b.dataset.propUse));
    d.hidden = false;
    $(".dlg-body", box).scrollTop = 0;
    box.focus();
  }
  function propClose() {
    const d = $("#propDlg");
    if (!d || d.hidden) return;
    d.hidden = true;
    const b = propShow.back; if (b && b.isConnected && b.focus) b.focus();
  }
  // ปุ่ม "ข้อเสนอทางเลือก": ใช้ผลของผู้ช่วยที่เพิ่งแก้แบบ (ถ้ามี) ไม่อย่างนั้นคำนวณจากแบบบนจอ · fresh_ = บังคับคำนวณใหม่จากแบบบนจอ
  async function propOpen(fresh_, fromDlg) {
    if (!st.spec || st.busy || st.work) return;
    if (!fromDlg && !(await takeForm())) return;          // ฟอร์มที่เปิดแก้อยู่ = แบบบนจอ: รับค่าก่อนตัดสินว่าใช้ผลเดิมได้ไหม
    if (st.busy || st.work) return;
    if (!fresh_ && st.adv && st.adv.proposal && (fromDlg || st.advSig === propSig())) { st.prop = propFromAdv(st.adv); propShow(); return; }
    if (!fresh_ && st.prop && st.prop.sig === propSig() && !st.prop.adv) { propShow(); return; }
    let done = false;
    await assist("กำลังคำนวณข้อเสนอทางเลือก…", async () => {
      const spec = JSON.parse(JSON.stringify(st.spec)), sig = JSON.stringify(spec);
      const r = await jobRun("/api/fea/proposal", { spec },
        { title: "กำลังคำนวณข้อเสนอทางเลือก", sub: swSub(), steps: SW_PROP, icon: "sheet", note: "คำนวณไฟไนต์เอลิเมนต์ที่น้ำหนักบรรทุกหลายค่า เพื่อหาน้ำหนักบรรทุกที่ผ่าน และเกณฑ์ที่ต้องขอปรับของแต่ละทางเลือก" });
      if (!r.proposal) {
        st.prop = null;
        swDone(`<b>แบบนี้ผ่านทุกข้อที่น้ำหนักบรรทุกพิกัด ${nk(r.rated)} กก. แล้ว</b><br><small>ไม่มีข้อเสนอทางเลือกให้พิจารณา — ไม่ต้องลดน้ำหนักบรรทุกหรือขอปรับเกณฑ์</small>`);
        log(`ข้อเสนอทางเลือก: แบบผ่านทุกข้อที่น้ำหนักบรรทุกพิกัด ${nk(r.rated)} กก. — ไม่มีอะไรต้องเสนอ`, "o");
        return;
      }
      st.prop = { proposal: r.proposal, spec, sig, fixed: null, adv: false }; done = true;
      const o = r.proposal.options[0];
      swDone(o ? `<b>ทางเลือกที่แนะนำ: น้ำหนักบรรทุกพิกัด ${nk(o.payload)} กก.</b>` : "<b>ต้องแก้โครงสร้างก่อน</b>", true);
      log(`ข้อเสนอทางเลือก (${r.proposal.design}): ${r.proposal.options.length} ทาง` + (o ? ` · แนะนำน้ำหนักบรรทุกพิกัด ${nk(o.payload)} กก.` + (o.asks.length ? ` ขอปรับเกณฑ์ ${o.asks.length} ข้อ` : " ไม่ต้องขอปรับเกณฑ์") + (o.dev == null ? "" : ` (ปรับรวม ${f(o.dev, 1)} % ของค่าเดิม)`) : " — ต้องแก้โครงสร้างก่อน"), o ? "o" : "w");
    });
    if (done && st.prop && st.prop.sig === propSig()) propShow();
    else if (done) toast("แบบบนจอเปลี่ยนระหว่างคำนวณ — กด \"ข้อเสนอทางเลือก\" อีกครั้งเพื่อคำนวณจากแบบล่าสุด", 6000);
  }
  /* รุ่น 2.42: ของหนัก/พาเลทวางตามตำแหน่ง — กรอกทีละชิ้นเป็นช่องมีป้ายชื่อ (แทนข้อความบรรทัดละชิ้น) พร้อมภาพมองจากด้านบน
   * ที่วาดตามค่าที่กรอกทันที และลากกรอบของแต่ละชิ้นเพื่อย้ายตำแหน่งได้ · ภาพหันเหมือนมุม "บน" ของภาพ 3 มิติ (หน้ารถอยู่ซ้าย) */
  const PAL_F = [["kg", "น้ำหนัก", "kg"], ["x", "ศูนย์ห่างจากขอบหน้า", "mm"], ["a", "ยาวตามรถ", "mm"], ["b", "กว้างตามขวาง", "mm"], ["y", "เยื้องจากกึ่งกลาง (+/−)", "mm"]];
  const PAL_NEED = { kg: "น้ำหนัก", x: "ระยะศูนย์ห่างจากขอบหน้า", a: "ความยาวตามรถ", b: "ความกว้างตามขวาง" };
  const palRow = (p, i, word) => `<div class="fld full pal-row" data-pal-row>
      <div class="pal-hd"><b data-pal-no>${esc(word)}ที่ ${i + 1}</b><button type="button" class="btn sm ghost" data-pal-del title="ลบรายการนี้">ลบ</button></div>
      <div class="pal-grid">${PAL_F.map(([k, lb, u]) => `<label>${lb}<div class="unit"><input type="text" inputmode="decimal" autocomplete="off" class="mono" data-pal="${k}" value="${p[k] == null || (k === "y" && !Number(p[k])) ? (k === "y" ? "0" : "") : esc(String(p[k]))}"><span>${u}</span></div></label>`).join("")}</div>
    </div>`;
  const palEd = (s, word, note) => `<div class="pal-ed" data-pal-ed data-pal-word="${esc(word)}" data-pal-l="${Number(s.L) || 0}" data-pal-w="${Number(s.W) || 0}">
      <div data-pal-rows>${(s.pallets || []).map((p, i) => palRow(p, i, word)).join("")}</div>
      <button type="button" class="btn sm" data-pal-add>+ เพิ่ม${esc(word)}</button>
      <div class="pal-top" data-pal-top><svg data-pal-svg xmlns="http://www.w3.org/2000/svg"></svg></div>
      <small>ภาพมองจากด้านบน (หน้ารถอยู่ซ้าย เหมือนมุม "บน" ของภาพ 3 มิติ) · ลากกรอบในภาพเพื่อย้ายตำแหน่งได้ · "ศูนย์ห่างจากขอบหน้า" = ระยะจากขอบหน้าพื้นถึงกึ่งกลางของชิ้น
        · เยื้อง 0 = วางกลางความกว้าง${note ? " · " + note : ""}</small></div>`;
  function palRead(ed) {          // ค่าที่กรอกของแต่ละแถว (ช่องที่อ่านไม่ได้/ว่าง = undefined)
    return $$("[data-pal-row]", ed).map(row => { const o = {}; PAL_F.forEach(([k]) => { const r = pnum($(`[data-pal="${k}"]`, row).value); if (r.v != null) o[k] = r.v; }); return o; });
  }
  function palSize(ed, body) {    // ความยาว/กว้างพื้นจากช่องในฟอร์ม (แก้แล้วภาพเปลี่ยนตาม) — อ่านไม่ได้ = ค่าของแบบ
    const g = (p, d) => { const el = $(`[data-p="${p}"]`, body), r = el ? pnum(el.value) : {}; return r.v > 0 ? r.v : Number(d) || 0; };
    return [g("L", ed.dataset.palL), g("W", ed.dataset.palW)];
  }
  function palDraw(ed, body) {
    const svg = $("[data-pal-svg]", ed), [L, W] = palSize(ed, body), rows = palRead(ed);
    if (!svg) return;
    if (!(L > 0 && W > 0)) { svg.innerHTML = ""; return; }
    const u = L / 300, f = v => Math.round(v * 10) / 10;
    svg.setAttribute("viewBox", `${f(-5 * u)} ${f(-18 * u)} ${f(L + 10 * u)} ${f(W + 23 * u)}`);
    let h = `<text x="0" y="${f(-6 * u)}" font-size="${f(10 * u)}" class="pal-t">◀ หน้า</text>
      <text x="${f(L)}" y="${f(-6 * u)}" font-size="${f(10 * u)}" text-anchor="end" class="pal-t">ท้าย ▶</text>
      <text x="${f(L / 2)}" y="${f(-6 * u)}" font-size="${f(9.5 * u)}" text-anchor="middle" class="pal-t">พื้น ${n0(L)} × ${n0(W)} มม.</text>
      <rect x="0" y="0" width="${f(L)}" height="${f(W)}" class="pal-floor" stroke-width="${f(1.3 * u)}"/>
      <line x1="0" y1="${f(W / 2)}" x2="${f(L)}" y2="${f(W / 2)}" class="pal-mid" stroke-width="${f(0.7 * u)}" stroke-dasharray="${f(5 * u)} ${f(4 * u)}"/>`;
    let shown = 0;
    rows.forEach((p, i) => {
      if (!(p.x != null && p.a > 0 && p.b > 0)) return;
      const y = p.y || 0, x0 = p.x - p.a / 2, y0 = W / 2 - y - p.b / 2;
      const out = x0 < -0.5 || p.x + p.a / 2 > L + 0.5 || Math.abs(y) + p.b / 2 > W / 2 + 0.5;
      const txt = p.a > 62 * u && p.kg != null ? `${i + 1} · ${n0(p.kg)} กก.` : String(i + 1);
      h += `<g data-i="${i}" class="pal-it${out ? " out" : ""}${Number(ed.dataset.palSel) === i ? " sel" : ""}"><rect x="${f(x0)}" y="${f(y0)}" width="${f(p.a)}" height="${f(p.b)}" stroke-width="${f(1.4 * u)}"/>
        <text x="${f(p.x)}" y="${f(W / 2 - y + 3.5 * u)}" font-size="${f(10 * u)}" text-anchor="middle">${esc(txt)}</text></g>`;
      shown++;
    });
    if (!shown) h += `<text x="${f(L / 2)}" y="${f(W / 2 + 4 * u)}" font-size="${f(10 * u)}" text-anchor="middle" class="pal-t">${rows.length ? "กรอกตำแหน่งและขนาดให้ครบ ภาพจะขึ้นตรงนี้" : `ยังไม่มีรายการ — กด "+ เพิ่ม${ed.dataset.palWord}"`}</text>`;
    svg.innerHTML = h;
  }
  function palInit(ed, body) {
    const rowsEl = $("[data-pal-rows]", ed), svg = $("[data-pal-svg]", ed), word = ed.dataset.palWord;
    const draw = () => palDraw(ed, body);
    const renum = () => $$("[data-pal-row]", ed).forEach((r, i) => { $("[data-pal-no]", r).textContent = `${word}ที่ ${i + 1}`; });
    const pick = i => { ed.dataset.palSel = i; $$("[data-pal-row]", ed).forEach((r, k) => r.classList.toggle("sel", k === i)); };
    rowsEl.addEventListener("input", e => { if (e.target.dataset.pal) { fldMsg(e.target, ""); draw(); } });
    rowsEl.addEventListener("focusin", e => { const r = e.target.closest("[data-pal-row]"); if (r) { pick($$("[data-pal-row]", ed).indexOf(r)); draw(); } });
    rowsEl.addEventListener("click", e => {
      const b = e.target.closest("[data-pal-del]");
      if (!b) return;
      b.closest("[data-pal-row]").remove(); delete ed.dataset.palSel; renum(); draw();
    });
    $("[data-pal-add]", ed).onclick = () => {
      const [L, W] = palSize(ed, body), n = $$("[data-pal-row]", ed).length;
      // ค่าเริ่มของชิ้นใหม่: วางกลางพื้น รอยกด 1,000 × 1,000 มม. (ไม่เกินพื้น) — เหลือกรอกน้ำหนัก แล้วลากย้ายในภาพได้
      rowsEl.insertAdjacentHTML("beforeend", palRow({ x: Math.round(L / 2) || "", a: Math.min(1000, L) || "", b: Math.min(1000, W) || "" }, n, word));
      pick(n); draw();
      const kg = $('[data-pal="kg"]', rowsEl.lastElementChild);
      kg.scrollIntoView({ block: "nearest" }); kg.focus();
    };
    ["L", "W"].forEach(p => { const el = $(`[data-p="${p}"]`, body); if (el) el.addEventListener("input", draw); });
    // ลากกรอบในภาพ = ย้ายศูนย์ของชิ้น (ปัดทีละ 10 มม. และไม่ให้เลยขอบพื้น)
    let drag = null;
    const at = e => { const m = svg.getScreenCTM(); return m ? new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse()) : null; };
    svg.addEventListener("pointerdown", e => {
      const g = e.target.closest("[data-i]"), q = at(e);
      if (!g || !q) return;
      const i = Number(g.dataset.i), p = palRead(ed)[i];
      drag = { i, px: q.x, py: q.y, x: p.x, y: p.y || 0, a: p.a, b: p.b };
      pick(i); draw();
      try { svg.setPointerCapture(e.pointerId); } catch (_) { /* เบราว์เซอร์เก่า: ลากได้เท่าที่เมาส์ยังอยู่บนภาพ */ }
      e.preventDefault();
    });
    svg.addEventListener("pointermove", e => {
      const q = drag && at(e);
      if (!q) return;
      const [L, W] = palSize(ed, body), row = $$("[data-pal-row]", ed)[drag.i], r10 = v => Math.round(v / 10) * 10;
      const cl = (v, lo, hi) => (lo > hi ? (lo + hi) / 2 : Math.min(hi, Math.max(lo, v)));
      if (!row) return;
      $('[data-pal="x"]', row).value = r10(cl(drag.x + q.x - drag.px, drag.a / 2, L - drag.a / 2));
      $('[data-pal="y"]', row).value = r10(cl(drag.y - (q.y - drag.py), -(W - drag.b) / 2, (W - drag.b) / 2));
      $$("[data-pal]", row).forEach(el => fldMsg(el, ""));
      draw();
    });
    ["pointerup", "pointercancel"].forEach(ev => svg.addEventListener(ev, () => { drag = null; }));
    draw();
  }
  // ใช้ตัวเลือก: ตั้งน้ำหนักบรรทุกพิกัด (พาเลทปรับตามสัดส่วน) บนแบบที่ผู้ช่วยแก้ แล้ววิเคราะห์ใหม่ — ไม่แก้เกณฑ์ให้เอง
  function propUse(p) {
    const a = st.prop;
    if (!a || !a.proposal || !(p > 0) || st.busy) return;
    const s = JSON.parse(JSON.stringify(a.spec || st.spec)), r = a.proposal.rated;
    if (Array.isArray(s.pallets) && r > 0) s.pallets.forEach(q => { q.kg = Number(q.kg) * p / r; });
    s.payload_kg = p;
    propClose(); dlgClose();
    st.spec = s; st.dirty = true; st.touched = true; st.adv = null; st.advRun = null; st.prop = null; keep();
    log(`ใช้ทางเลือกของผู้ช่วย: น้ำหนักบรรทุกพิกัด ${nk(r)} → ${nk(p)} กก.${a.fixed ? " พร้อมแบบที่แก้แล้ว" : ""} · เกณฑ์ในข้อกำหนดยังเป็นค่าเดิม — แก้ที่ฟอร์มเมื่อตกลงกับลูกค้าแล้ว`, "o");
    run(false);
  }
  async function propCopy() {
    const t = (st.prop && st.prop.proposal && st.prop.proposal.text) || "";
    if (!t) return;
    try { await navigator.clipboard.writeText(t); }
    catch (e) { const ta = document.createElement("textarea"); ta.value = t; ta.style.cssText = "position:fixed;opacity:0"; document.body.appendChild(ta); ta.select(); try { document.execCommand("copy"); } catch (e2) { /* คัดลอกไม่ได้ */ } ta.remove(); }
    toast("คัดลอกข้อเสนอทางเลือกแล้ว — วางในไลน์ อีเมล หรือเอกสารประชุมได้เลย", 4000);
  }
  function propPrint() {
    const a = st.prop, s = st.spec, pr = a && a.proposal;
    if (!pr) return;
    const win = window.open("", "_blank");
    if (!win) { toast("เบราว์เซอร์บล็อกหน้าต่างใหม่ — อนุญาตป๊อปอัปของหน้านี้แล้วกดอีกครั้ง", 6000); return; }
    win.document.write(`<!DOCTYPE html><html lang="th"><head><meta charset="utf-8"><title>ใบเสนอทางเลือก — ${esc(s.name || "")}</title><style>
      body{font-family:"IBM Plex Sans Thai","Noto Sans Thai",Tahoma,sans-serif;font-size:13px;color:#16202a;max-width:190mm;margin:12mm auto;line-height:1.5}
      h1{font-size:19px;margin:0} h2{font-size:14.5px;margin:16px 0 6px;border-bottom:1.5px solid #1e3a55} h5,h6{display:none}
      table{border-collapse:collapse;width:100%;font-size:12px} th,td{border:1px solid #c3cad3;padding:3px 6px;text-align:left;vertical-align:top}
      th{background:#eef1f5} .num{text-align:right;white-space:nowrap} small,.note{color:#55606c;font-size:11.5px}
      .head{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #1e3a55;padding-bottom:6px}
      .warn{background:#fbefd9;border-left:5px solid #b06d06;padding:6px 10px;margin:8px 0}
      .tag{display:inline-block;border:1px solid #86909b;border-radius:3px;padding:0 5px;font-size:11px;font-weight:600}
      .tag.pass{color:#24704a;border-color:#24704a} .tag.fail{color:#b3261e;border-color:#b3261e} .tag.warn{color:#b06d06;border-color:#b06d06}
      ul{margin:4px 0;padding-left:18px}
      .prop-opt{border:1px solid #c3cad3;border-radius:4px;padding:8px 12px;margin:8px 0;break-inside:avoid} .prop-opt.rec{border:2px solid #24704a}
      .prop-h{display:flex;gap:10px;align-items:flex-start} .prop-h small{display:block}
      .prop-l{flex:none;width:26px;height:26px;border-radius:50%;background:#1e3a55;color:#fff;display:inline-flex;align-items:center;justify-content:center;font-weight:700}
      .prop-big{margin:6px 0 2px} .prop-big>b{font-size:24px} .prop-kv,.prop-ask,.prop-why{margin:3px 0}
      .prop-sug{border:1px solid #1667c7;color:#1667c7;border-radius:3px;padding:0 5px;font-size:11.5px;white-space:nowrap}
      .prop-why{color:#24704a} tr.left td{background:#f9e1df}
      .prop-badge{display:inline-block;border:1px solid #1667c7;color:#1667c7;border-radius:10px;padding:0 7px;font-size:11px} .prop-badges{margin:4px 0 0}
      .prop-tight{margin:3px 0;color:#8a5604} .prop-alt.warn{background:#fbefd9;border-left:5px solid #b06d06;padding:6px 10px}
      .prop-rel{font-weight:700;white-space:nowrap} .prop-dev{margin:3px 0;font-weight:600} .prop-dev small{font-weight:400}
      .prop-sum{margin:8px 0;break-inside:avoid} .prop-sum h6{display:block;font-size:12.5px;margin:0 0 4px} .prop-sum h6 small{font-weight:400}
      .prop-sr{display:grid;grid-template-columns:26px 1fr 250px;gap:8px;align-items:center;margin:3px 0}
      .prop-l.sm{width:22px;height:22px;font-size:12px} .prop-bar{display:flex;height:12px;background:#eef1f5;border:1px solid #c3cad3}
      .prop-bar i,.prop-leg i{display:block;height:100%;-webkit-print-color-adjust:exact;print-color-adjust:exact}
      .prop-bar i.cut,.prop-leg i.cut{background:#1667c7} .prop-bar i.ask,.prop-leg i.ask{background:#b06d06} .prop-bar i.hard,.prop-leg i.hard{background:#b3261e}
      .prop-bar i+i{border-left:1px solid #fff} .prop-leg{display:flex;gap:14px;margin:4px 0 0 34px;font-size:11.5px;color:#55606c}
      .prop-leg span{display:inline-flex;align-items:center;gap:5px} .prop-leg i{display:inline-block;width:12px;height:10px}
      .sign{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:44px} .sign div{border-top:1px solid #16202a;padding-top:4px;text-align:center}
      @media print{body{margin:0} .noprint{display:none} tr{break-inside:avoid}}</style></head><body>
      <p class="noprint"><button onclick="print()">พิมพ์ / บันทึกเป็น PDF</button></p>
      <div class="head"><div><h1>ใบเสนอทางเลือก — น้ำหนักบรรทุกพิกัดและเกณฑ์</h1><div>${esc(s.name || "")}${s.customer ? `<br>ลูกค้า <b>${esc(s.customer)}</b>` : ""}${s.so_no ? `<br>เลขที่งาน / SO <b>${esc(s.so_no)}</b>` : ""}</div></div>
        <div style="text-align:right">วันที่ ${new Date().toLocaleDateString("th-TH")}<br>${KIND[s.kind]} พื้น ${n0(s.L)} × ${n0(s.W)} มม.<br>${esc(pr.design)}</div></div>
      <div class="warn">เอกสารนี้ใช้ประกอบการตัดสินใจของผู้บริหารและการปรึกษากับลูกค้า เพื่อหาน้ำหนักบรรทุกพิกัดและเกณฑ์ที่ยอมรับร่วมกันได้ — ยังไม่ใช่ข้อตกลง
        <br>${PROP_NOTE(pr)}${propWeak(a) ? "<br><b>ข้อควรระวัง: ข้อเสนอนี้คิดจากแบบที่ยังไม่ได้ให้ผู้ช่วยแก้ด้วยเหล็กในสต็อก</b> — เมื่อแก้แบบก่อน น้ำหนักบรรทุกที่เสนอได้อาจสูงขึ้น" : ""}</div>
      <h2>1. สถานะปัจจุบัน — น้ำหนักบรรทุกพิกัด ${nk(pr.rated)} กก.</h2>
      <p>${a.fixed ? `ผู้ช่วยแก้แบบด้วยเหล็กในสต็อกแล้ว ${a.fixed.n} ข้อ (รายการไม่ผ่าน ${a.fixed.before} → ${a.fixed.after}) ` : ""}ยังไม่ผ่าน ${pr.now.struct_fails.length + pr.now.asks.length} ข้อ:</p><ul>${propNow(pr)}</ul>
      <h2>2. ทางเลือก</h2>
      ${propSum(pr)}
      ${pr.options.length ? pr.options.map(o => propOpt(o, false)).join("") : (pr.blocked || []).length ? "<p><b>ยังเสนอทางเลือกไม่ได้</b> — แรงกดลูกบอลแทบไม่มีหรือติดลบ (หัวลากถูกยกขึ้น) ซึ่งขอปรับเกณฑ์ไม่ได้ ต้องแก้ที่แบบก่อน (ย้ายเพลา หรือจัดตำแหน่งของบรรทุก)</p>" + (pr.axle_hint ? `<p>${esc(pr.axle_hint)}</p>` : "") : "<p>ลดน้ำหนักบรรทุกหรือปรับข้อกำหนดน้ำหนักอย่างเดียวไม่ทำให้ความแข็งแรงผ่าน — ต้องแก้โครงสร้างก่อน</p>"}
      ${pr.tare_cut ? `<p><b>ทางที่ไม่ต้องขอปรับเกณฑ์น้ำหนักหางเปล่า:</b> ลดน้ำหนักส่วนประกอบบนโครง (ตู้ อุปกรณ์ ส่วนที่ไม่ใช่โครงรับแรง) ลงอย่างน้อย <b>${nk(pr.tare_cut)} กก.</b></p>` : ""}
      ${propBall(pr)}
      ${propRates(pr)}
      ${pr.table.length > 1 ? `<h2>3. ตารางเทียบ: บรรทุกเท่าไร ต้องขอปรับเกณฑ์อะไรบ้าง</h2>${propTable(pr)}` : ""}
      <h2>${pr.table.length > 1 ? 4 : 3}. ผลการพิจารณา</h2>
      ${pr.options.length ? `<p>ทางเลือกที่ตกลง: ☐ ${pr.options.map(o => `ทางเลือก ${o.letter}`).join(" ☐ ")} ☐ อื่น ๆ ...............................................................</p>
      <p>น้ำหนักบรรทุกพิกัดที่ตกลง ...................... กก. · เกณฑ์ที่ตกลงปรับ ......................................................................................</p>
      <div class="sign"><div>ผู้จัดทำ (วิศวกร / ผู้เขียนแบบ)</div><div>ผู้อนุมัติ (ผู้บริหาร)</div><div>ลูกค้า</div></div>`
      : `<p><b>ยังไม่มีทางเลือกให้พิจารณา — ต้องแก้แบบก่อน</b> แล้วจัดทำใบเสนอทางเลือกใหม่</p>
      <p>แนวทางแก้ที่ตกลง ......................................................................................................................................</p>
      <div class="sign" style="grid-template-columns:repeat(2,1fr)"><div>ผู้จัดทำ (วิศวกร / ผู้เขียนแบบ)</div><div>ผู้อนุมัติ (ผู้บริหาร)</div></div>`}
      <p class="note" style="margin-top:18px">จัดทำจากผู้ช่วยในโปรแกรม RRS CAE รุ่น ${esc((st.res && st.res.program_version) || "")} · คำนวณยืนยัน ${pr.runs} จุดน้ำหนักบรรทุก</p>
      </body></html>`);
    win.document.close();
  }
  /* ข้อเสนอแนะเรื่องน้ำหนัก (รุ่น 2.26) — แยกจากการแก้ความแข็งแรง: ผู้ช่วยเสริมให้แข็งแรงพอก่อนโดยไม่นำข้อกำหนดน้ำหนักมาจำกัด
     แล้วบอกว่าข้อกำหนดน้ำหนักเป็นอย่างไร และมีทางปรับแบบให้น้ำหนักผ่านด้วยไหม (เลือกใช้หรือไม่ก็ได้) */
  function weightHtml(a) {
    const w = a.weight, rules = a.rules || [];
    if (!w || !rules.length) return "";
    const num = (v, u) => u === "%" ? f(v, 1) : n0(v), bad = rules.filter(r => r.status === "fail"), p = w.plan;
    let h = `<h4>ข้อเสนอแนะเรื่องน้ำหนัก <small>(แยกจากการแก้ความแข็งแรง)</small></h4><div class="adv-weight" data-adv-weight>
      <p class="note fx-ref">ผู้ช่วยเสริมให้แข็งแรงพอก่อน <b>โดยไม่นำข้อกำหนดน้ำหนัก (กก.) มาจำกัด</b>${a.changes.length ? ` — โครงหลังแก้${a.after.body_kg >= a.before.body_kg ? "หนักขึ้น" : "เบาลง"} ${n0(Math.abs(a.after.body_kg - a.before.body_kg))} กก.` : ""} · ตารางนี้คือข้อกำหนดน้ำหนักของแบบ${a._plan ? "ที่รวมข้อเสนอแนะน้ำหนัก" : a.changes.length ? "หลังแก้ความแข็งแรง" : "ปัจจุบัน"}</p>
      <div class="scroll"><table class="fea-tbl dlg-tbl"><thead><tr><th>ข้อกำหนด</th><th>ก่อนแก้</th><th>หลังแก้</th><th>เกณฑ์</th><th>ผล</th></tr></thead><tbody>
      ${rules.map(r => `<tr class="${r.status === "fail" ? "left" : ""}"><td>${esc(r.what)}</td><td>${r.before ? `${num(r.before.value, r.unit)} ${esc(r.unit)}` : "—"}</td>
        <td><b>${num(r.value, r.unit)} ${esc(r.unit)}</b></td><td>${r.lower != null ? `${num(r.lower, r.unit)}–` : "ไม่เกิน "}${num(r.limit, r.unit)} ${esc(r.unit)}</td>
        <td>${tag(r.status)}${r.status === "fail" && r.lower == null ? ` <small>เกิน ${num(r.value - r.limit, r.unit)} ${esc(r.unit)}</small>` : ""}</td></tr>`).join("")}</tbody></table></div>`;
    if (a._plan) h += `<div class="infobar"><b>กำลังดู: แบบที่รวมข้อเสนอแนะน้ำหนัก</b> — ข้อที่ติดป้าย <span class="tag info">ข้อเสนอแนะน้ำหนัก</span> คือส่วนที่ทำเพิ่มจากการแก้ความแข็งแรง · ปุ่มใช้แบบ ใบสั่งงาน และคัดลอก จะเป็นของแบบนี้
        <button class="btn sm ghost" data-adv-plan="0">กลับไปดูแบบที่แก้ความแข็งแรงอย่างเดียว</button></div>`;
    else if (p) {
      const ex = p.changes.filter(c => c.extra), pa = p.after;
      h += `<div class="infobar"><b>ข้อเสนอแนะ (เลือกทำหรือไม่ก็ได้):</b> ทำเพิ่ม ${ex.length} ข้อ แล้ว${pa.rule_fails ? `ข้อกำหนดน้ำหนักเหลือไม่ผ่าน ${pa.rule_fails} ข้อ (จาก ${w.fails})` : "ข้อกำหนดน้ำหนักผ่านทุกข้อ"}
        · ความแข็งแรง ${tag(pa.struct_status)} · น้ำหนักโครง ${n0(a.after.body_kg)} → <b>${n0(pa.body_kg)} กก.</b> — คำนวณยืนยันแล้ว
        <ul>${ex.map(c => `<li><b>${esc(c.part)}</b>: ${esc((c.detail || {}).what || `${c.from} → ${c.to}`)}</li>`).join("")}</ul>
        <button class="btn sm" data-adv-plan="1">ดูและใช้แบบที่รวมข้อเสนอแนะนี้</button></div>`;
    } else if (bad.length) {
      h += `<div class="warnbar"><ul>${(a.rule_notes || []).map(x => `<li>${esc(x)}</li>`).join("")}</ul>
        ${w.note === "weak" ? "ผู้ช่วยลองปรับแบบให้ข้อกำหนดน้ำหนักผ่านแล้ว แต่ทำให้ความแข็งแรงไม่ผ่าน จึงไม่เสนอ — " : a.mode === "retrofit" ? "งานที่ผลิตแล้วลดขนาดชิ้นเดิมไม่ได้ — " : "ผู้ช่วยลองลดขนาดชิ้นที่ยังเหลือกำลังแล้ว ไม่มีทางที่ทำให้ข้อกำหนดน้ำหนักดีขึ้นโดยความแข็งแรงยังผ่าน — "}
        ทางเลือกคือลดน้ำหนักบรรทุกพิกัด ลดอุปกรณ์บนโครง หรือขอปรับเกณฑ์ (ดู "ข้อเสนอทางเลือก" ด้านล่าง)</div>`;
    } else h += `<p class="note">ข้อกำหนดน้ำหนักผ่านทุกข้อ${rules.some(r => r.status === "marginal") ? " (บางข้อก้ำกึ่ง)" : ""} — ไม่มีข้อเสนอแนะเพิ่ม</p>`;
    return h + "</div>";
  }
  // ผู้ช่วยความแข็งแรง: น้ำหนักแสดงเป็นข้อมูลต่างหาก ไม่มีเกณฑ์ ไม่มีคำตัดสิน
  function weightInfoHtml(a) {
    const w = a.weight_info;
    if (!w) return "";
    const bi = a.ball === "info", val = (r, x) => r.unit === "%" ? `${f(x, 1)} %` : `${n0(x)} กก.`;
    const outs = w.rows.filter(r => r.out), up = w.rows.some(r => r.uplift);
    return `<h4>${bi ? "น้ำหนักและแรงกดลูกบอล" : "น้ำหนัก"} <small>(แสดงเป็นข้อมูล — ผู้ช่วยนี้ไม่มีเกณฑ์${bi ? "น้ำหนักและแรงกดลูกบอล" : "น้ำหนัก"})</small></h4><div class="adv-weight" data-adv-winfo>
      <div class="scroll"><table class="fea-tbl dlg-tbl"><thead><tr><th>รายการ</th><th>ก่อนแก้</th><th>หลังแก้</th><th>เปลี่ยน</th></tr></thead><tbody>
      ${w.rows.map(r => { const d = r.after - r.before, pc = r.unit === "%"; return `<tr><td>${esc(r.what)}${r.out ? ` <small data-winfo-out>(นอกช่วงที่แบบตั้งไว้)</small>` : ""}</td><td>${val(r, r.before)}</td><td><b>${val(r, r.after)}</b></td><td>${Math.abs(d) < (pc ? 0.05 : 0.5) ? "—" : `${d > 0 ? "+" : "−"}${pc ? f(Math.abs(d), 1) + " %" : n0(Math.abs(d)) + " กก."}`}</td></tr>`; }).join("")}</tbody></table></div>
      ${bi ? `<div class="infobar" data-winfo-axle>ผู้ช่วยแบบนี้<b>คงตำแหน่งชุดเพลา</b>${w.axle_x != null ? ` (x = ${n0(w.axle_x)} มม.)` : ""} และไม่ใช้แรงกดลูกบอลตัดสิน${outs.length ? ` · แรงกดลูกบอล ${outs.length} กรณีอยู่นอกช่วงที่แบบตั้งไว้` : ""}${up ? ` — <b>แรงกดติดลบหรือแทบไม่มี = หัวลากถูกยก หางส่ายง่าย</b> ต้องให้วิศวกรพิจารณาตำแหน่งชุดเพลาก่อนใช้งานจริง` : ""}</div>` : ""}
      <div class="warnbar"><b>ผู้ช่วยนี้ไม่ได้ตรวจข้อกำหนดน้ำหนัก${bi ? "และแรงกดลูกบอล" : ""}</b>${w.skipped.length ? ` — เกณฑ์ที่แบบนี้ตั้งไว้และไม่ถูกตรวจ: ${w.skipped.map(esc).join(" · ")}` : ""}
        · หลังกด "ใช้แบบที่แก้แล้ว" โปรแกรมวิเคราะห์ใหม่ตามปกติ และแสดงผลข้อกำหนดน้ำหนักในหน้าผลแยกต่างหาก — ถ้าเกิน ใช้ปุ่ม "แก้แบบให้ผ่าน" หรือ "ข้อเสนอทางเลือก"</div></div>`;
  }
  function advPlan(on) {
    const b = st.advBase, p = b && b.weight && b.weight.plan;
    if (!b) return;
    st.adv = on && p ? { ...b, ...p, weight: b.weight, polish: null, _plan: true } : b;
    dlgRender();
  }
  function dlgResult(a) {
    const b = a.before, af = a.after, dk = af.body_kg - b.body_kg, fb = a.fallback, items = a.items || [];
    const left = items.filter(x => x.after && x.after.status === "fail");
    let v;
    const sOk = af.struct_status && af.struct_status !== "fail";       // รุ่น 2.26: ความแข็งแรงตัดสินแยกจากข้อกำหนดน้ำหนัก
    if (a.focus === "strength" && af.status !== "fail") v = { c: af.status === "pass" ? "pass" : "warn",
      h: `${a.changes.length ? "แก้แล้วความแข็งแรงผ่าน" : "ความแข็งแรงผ่านอยู่แล้ว ไม่ต้องแก้"}${af.status === "marginal" ? " (บางรายการก้ำกึ่ง)" : ""}`,
      p: `${a.changes.length ? `ทำตาม ${a.changes.length} ข้อด้านล่าง แล้วรายการความแข็งแรงไม่มีข้อไม่ผ่าน` : "รายการความแข็งแรงไม่มีข้อไม่ผ่าน"} · ${a.ball === "info" ? "น้ำหนักและแรงกดลูกบอลไม่มีเกณฑ์ตัดสินในผู้ช่วยนี้ (คงตำแหน่งชุดเพลา) — แสดงเป็นข้อมูลในหัวข้อ \"น้ำหนักและแรงกดลูกบอล\" ด้านล่าง" : "น้ำหนักโครงและน้ำหนักบรรทุกไม่มีเกณฑ์ตัดสินในผู้ช่วยนี้ — แสดงเป็นข้อมูลในหัวข้อ \"น้ำหนัก\" ด้านล่าง"}` };
    else if (sOk && af.rule_fails) v = { c: "warn", h: `${a.changes.length ? "ความแข็งแรงผ่านแล้ว" : "ความแข็งแรงผ่านอยู่แล้ว"}${af.struct_status === "marginal" ? " (บางรายการก้ำกึ่ง)" : ""} — ข้อกำหนดน้ำหนักยังไม่ผ่าน ${af.rule_fails} ข้อ`,
      p: `${a.changes.length ? `ทำตาม ${a.changes.length} ข้อด้านล่างแล้วรายการความแข็งแรงไม่มีข้อไม่ผ่าน` : "ไม่ต้องเสริมเหล็ก"} · ผู้ช่วยไม่นำข้อกำหนดน้ำหนักมาจำกัดการเสริมความแข็งแรง — เรื่องน้ำหนักแยกเป็นหัวข้อ "ข้อเสนอแนะเรื่องน้ำหนัก" ด้านล่าง` };
    else if (!a.changes.length && b.status !== "fail") v = { c: b.status === "pass" ? "pass" : "warn", h: b.status === "pass" ? "แบบนี้ผ่านทุกรายการอยู่แล้ว ไม่ต้องแก้" : "แบบนี้ผ่าน มีบางรายการก้ำกึ่ง",
      p: b.status === "pass" ? "ผลวิเคราะห์ CAE และข้อกำหนดทุกข้อผ่าน ผลิตตามแบบได้" : "ยังผ่านเกณฑ์ ถ้าต้องการเผื่อมากขึ้นให้ดูรายการก้ำกึ่งด้านล่าง" };
    else if (!a.changes.length) v = { c: "fail", h: "ยังไม่มีทางแก้ด้วยเหล็กในสต็อก", p: "ผู้ช่วยลองครบทุกทางเลือกแล้วไม่มีทางที่ทำให้ดีขึ้น — ดูสาเหตุและทางเลือกอื่นด้านล่าง" };
    else if (af.status === "pass") v = { c: "pass", h: "แก้แล้วผ่านทุกรายการ", p: `ทำตาม ${a.changes.length} ข้อด้านล่าง แล้วแบบนี้ผ่านทั้งการวิเคราะห์ CAE และข้อกำหนดที่ตั้งไว้` };
    else if (af.status === "marginal") v = { c: "warn", h: "แก้แล้วผ่าน (บางรายการก้ำกึ่ง)", p: `ทำตาม ${a.changes.length} ข้อด้านล่าง แล้วไม่มีรายการไม่ผ่าน · รายการก้ำกึ่งยังอยู่ในเกณฑ์แต่เหลือเผื่อน้อย` };
    else v = { c: "fail", h: "ยังผ่านไม่ครบ — นี่คือแบบที่ใกล้เคียงที่สุดที่ทำได้", p: `ทำตาม ${a.changes.length} ข้อด้านล่างแล้วรายการไม่ผ่านลดจาก ${b.fails} เหลือ ${af.fails} · ส่วนที่เหลือต้องใช้ทางเลือกในข้อ 3` };
    let h = `<div class="verdict ${v.c}"><b>${v.h}</b><p>${v.p}</p></div>
      <div class="kpis"><div><small>ผลรวม ก่อน → หลังแก้</small><b>${tag(b.status)} → ${tag(af.status)}</b></div>
        ${af.struct_status ? `<div><small>ความแข็งแรง ก่อน → หลังแก้</small><b>${tag(b.struct_status)} → ${tag(af.struct_status)}</b></div>` : ""}
        <div><small>รายการไม่ผ่าน</small><b>${b.fails} → ${af.fails}</b></div>
        <div><small>น้ำหนักโครง</small><b>${n0(b.body_kg)} → ${n0(af.body_kg)} กก.</b><small>${dk >= 0 ? "+" : ""}${n0(dk)} กก.</small></div>
        <div><small>ค่าความปลอดภัยต่ำสุด</small><b>${b.min_sf ? sf2(b.min_sf) : "—"} → ${af.min_sf ? sf2(af.min_sf) : "—"}</b></div></div>`;
    // รุ่น 2.20: ผู้ช่วยตรวจย้อนแล้วถอดเหล็กที่เพิ่มเกินจำเป็นออก · ปริมาณงานของช่าง (ชิ้น · รอยเชื่อมตลอดแนว)
    const po = a.polish || {}, wk = a.work || {};
    if (a.changes.length && (po.n || wk.pieces)) h += `<p class="note fx-ref" data-adv-work>${po.n ? `<b>ตรวจย้อนแล้ว:</b> ถอดเหล็กที่เพิ่มเกินจำเป็นออก ${po.n} รายการ (เบาลงราว ${n0(po.kg)} กก.) — รายการด้านล่างคือเท่าที่จำเป็น${wk.pieces ? " · " : ""}` : ""}${wk.pieces ? `<b>งานของช่าง:</b> เหล็กใหม่ ${wk.pieces} ชิ้น รวมราว ${n0(wk.total_kg)} กก.${wk.weld_m ? ` · รอยเชื่อมตลอดแนวของชิ้นเสริมราว ${f(wk.weld_m, 1)} ม.` : ""}` : ""}</p>`;
    if (a.changes.length) h += `<h4>1. สิ่งที่ต้องแก้ (${a.changes.length} ข้อ ทำตามลำดับ)</h4>
      <p class="note fx-ref">ระยะตามยาวทุกค่า <b>วัดจากขอบหน้าของพื้น (ด้าน${st.spec && st.spec.kind === "trailer" ? "หัวลาก" : "หัวรถ"}) ไปทางท้าย</b> หน่วย มม. — ตรงกับช่องในฟอร์มและใบสั่งงานช่าง</p>
      <ol class="fixes">${a.changes.map((x, i) => fixCard(x, a, i)).join("")}</ol>`;
    h += a.focus === "strength" ? weightInfoHtml(a) : weightHtml(a);
    if (items.length) h += `<h4>${a.changes.length ? "2." : "1."} รายการตรวจที่เกี่ยวข้อง ก่อน → หลังแก้</h4>
      <div class="scroll"><table class="fea-tbl dlg-tbl"><thead><tr><th>รายการตรวจ</th><th>ก่อนแก้</th><th>หลังแก้</th><th>แก้ด้วย / สาเหตุที่เหลือ</th><th></th></tr></thead><tbody>
      ${items.map(x => { const k = x.after || x.before; return `<tr class="${x.after && x.after.status === "fail" ? "left" : ""}"><td><b>${esc(x.label)}</b> — ${esc(x.what)}<br><small>${esc(caseName(k))}</small></td>
        <td>${valTxt(x.before)}<br>${utilBar(x.before)}</td><td>${valTxt(x.after)}<br>${utilBar(x.after)}</td>
        <td>${x.fixed_by.length ? x.fixed_by.map(p => `<span class="chip on">${esc(p)}</span>`).join(" ") : ""}${x.hint ? `<small class="hint">${esc(x.hint)}</small>` : (!x.fixed_by.length && x.after && x.after.status !== "fail" && x.before && x.before.status === "fail" ? "<small>ผ่านเพราะชิ้นที่แก้ข้างเคียง</small>" : "")}</td>
        <td>${k.case !== "rules" ? `<button class="btn ghost sm" data-dlg-pick="${esc(k.case)}">ดูบนภาพ</button>` : ""}</td></tr>`; }).join("")}</tbody></table></div>`;
    if (af.status === "fail" || left.length) {
      h += `<h4>${a.changes.length ? "3." : "2."} ส่วนที่ยังไม่ผ่าน และทางเลือกให้ผ่าน</h4><div class="alts">`;
      if (a.notes.length) h += `<div class="warnbar"><b>เหล็กในสต็อกแก้ไม่ได้:</b><ul>${a.notes.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
      if (a.proposal) h += propBrief(a);
      else if (fb) h += `<div class="infobar"><b>ทางเลือก — ลดน้ำหนักบรรทุกพิกัด:</b> ${fb.payload_max > 0 && fb.status_at_max !== "fail"
          ? `${a.changes.length ? "ใช้แบบที่แก้แล้ว และ" : ""}ลดจาก ${n0(fb.rated)} เหลือ <b>${n0(fb.payload_max)} กก.</b> คำนวณยืนยันแล้ว รายการที่ขึ้นกับน้ำหนักบรรทุกผ่านทั้งหมด${fb.payload_min > 0 ? ` (ต้องบรรทุกอย่างน้อย ${n0(fb.payload_min)} กก.)` : ""}${fb.governed ? ` · ตัวจำกัด: ${esc(fb.governed.label)} — ${esc(fb.governed.what)}` : ""}`
          : fb.payload_max > 0 ? `ลดเหลือ ${n0(fb.payload_max)} กก. แล้วคำนวณยืนยัน ยังมีรายการไม่ผ่าน — ลดน้ำหนักบรรทุกอย่างเดียวไม่พอ` : "ลดน้ำหนักบรรทุกอย่างเดียวไม่พอ ยังมีรายการไม่ผ่าน"}
          ${(fb.fixed || []).map(q => `<br>· ${esc(q.what)} ${n0(q.value)} ${esc(q.unit)} เกินเกณฑ์ ${n0(q.limit)} ${esc(q.unit)} โดยไม่ขึ้นกับน้ำหนักบรรทุก`).join("")}</div>`;
      h += `<div class="infobar"><b>ทางเลือกอื่น:</b> เพิ่มขนาดเหล็กใน "สต็อกเหล็ก" แล้วให้ผู้ช่วยลองใหม่ · ปรับตำแหน่งชุดเพลา/ตำแหน่งวางของ · หรือทบทวนเกณฑ์ในข้อกำหนดกับวิศวกร (กด "แก้ค่าแบบ / ข้อกำหนดเอง")</div></div>`;
    }
    h += `<p class="note">คำนวณยืนยัน ${a.runs} รอบ ใน ${a.seconds} วินาที · ใช้เฉพาะเหล็กในสต็อก ไม่เปลี่ยนเกรดเหล็ก · เลือกทางที่เพิ่มน้ำหนักน้อยที่สุด
      · ${a.changes.length ? "กด \"ใช้แบบที่แก้แล้ว\" เพื่อวิเคราะห์ใหม่และบันทึกเป็นแบบ ก่อนสั่งผลิตให้วิศวกรตรวจรายการตัดเหล็ก" : "ไม่มีการเปลี่ยนแปลงแบบ"}</p>`;
    return h;
  }
  /* สต็อกเหล็ก: รายการที่ผู้ช่วยแก้แบบเลือกใช้ได้ */
  async function stockOpen() {
    if (!st.spec) return;
    try { st.stock = await get("/api/fea/stock"); st.stockEdit = true; openDoc("fea"); renderDocs(); }
    catch (e) { toast(e.message, 6000); }
  }
  async function stockSave(reset) {
    const pg = document;
    const body = reset ? { reset: true } : {
      plates: ($("#stkPlates", pg).value || "").split(/[\s,;]+/).filter(Boolean),
      tubes: ($("#stkTubes", pg).value || "").split(/\n+/).map(x => x.trim()).filter(Boolean),
      brake_len: +($("#stkBrake", pg).value || 0) || null,
      bend_t: +($("#stkBendT", pg).value || 0) || null,
      grades: ($("#stkGrades", pg).value || "").split(/[\s,;]+/).filter(Boolean),
    };
    try {
      st.stock = await post("/api/fea/stock", body); st.stockEdit = !!reset; st.adv = null;
      loadDefaults(st.spec.kind, false).catch(() => {});      // รายการเลือกหน้าตัดในฟอร์มต้องตรงกับสต็อกที่เพิ่งบันทึก
      const g0 = st.grades.join(); st.grades = st.stock.stock.grades;
      if (g0 !== st.grades.join() && st.res) st.dirty = true;      // รายการเกรดเปลี่ยน คำเตือนเหล็กนอกสต็อกต้องตรวจใหม่
      renderDocs();
      log(reset ? "คืนค่ารายการสต็อกเหล็กเป็นค่าตั้งต้น" : `บันทึกสต็อกเหล็ก: แผ่น ${st.stock.stock.plates.length} ความหนา · ท่อ ${st.stock.stock.tubes.length} ขนาด`, "o");
    } catch (e) { toast(e.message, 7000); }
  }
  function stockHtml() {
    const k = st.stock && st.stock.stock;
    if (!st.stockEdit || !k) return "";
    return `<div class="panel"><h3>สต็อกเหล็ก — ผู้ช่วยแก้แบบจะเลือกใช้เฉพาะรายการนี้</h3>
      <div class="stk"><label>ความหนาเหล็กแผ่นที่มี (มม.) คั่นด้วยจุลภาค
        <input type="text" id="stkPlates" value="${esc(k.plates.join(", "))}"></label>
        <label>ชิ้นพับยาวสุดที่เครื่องพับทำได้ (มม.)
        <input type="number" id="stkBrake" value="${esc(k.brake_len)}" step="100" min="500"></label>
        <label>ชิ้นพับหนาสุดที่เครื่องพับทำได้ (มม.)
        <input type="number" id="stkBendT" value="${esc(k.bend_t)}" step="0.5" min="1"></label>
        <label class="wide">เกรดเหล็กที่โรงงานมีหรือซื้อเป็นประจำ คั่นด้วยจุลภาค — แบบที่ใช้เกรดนอกรายการนี้จะถูกเตือน (เลือกได้: ${esc(Object.keys(st.mats).join(", "))})
        <input type="text" id="stkGrades" value="${esc(k.grades.join(", "))}"></label>
        <label class="wide">เหล็กกล่อง/ท่อที่มี — บรรทัดละขนาด เช่น box 100x50x3 (สูง × กว้าง × หนา)
        <textarea id="stkTubes" rows="${Math.min(10, Math.max(5, k.tubes.length + 1))}">${esc(k.tubes.join("\n"))}</textarea></label></div>
      <p class="note">ความหนาแผ่นในทะเบียนใบเซอร์: ${st.stock.cert_plates.length ? esc(st.stock.cert_plates.join(", ")) + " มม." : "ยังไม่มีใบเซอร์ในเครื่องนี้"} · ผู้ช่วยแก้แบบไม่เสนอเปลี่ยนเกรดเหล็ก · ชิ้นพับ เช่น ตัวยู ราง ฉาก คิดจากความหนาแผ่นในรายการ</p>
      <button class="btn" data-fea="stocksave">บันทึกรายการ</button>
      <button class="btn ghost" data-fea="stockreset">คืนค่าตั้งต้น</button>
      <button class="btn ghost" data-fea="stockclose">ปิด</button></div>`;
  }
  /* ---------------- ผลวัดจริง (2.12 B1–B5): บันทึก เทียบกับโมเดล และปรับเทียบทีละเรื่อง ---------------- */
  const MP_KEYS = ["name", "type", "x", "y", "z", "member", "ref", "face", "dir", "values", "unload", "bore", "desc"];
  const MP_NUM = ["x", "y", "z", "dir", "unload", "bore"];
  const MP_LBL = { x: "x", y: "y", z: "z", dir: "ทิศ°", unload: "หลังเอาของออก", bore: "ลูกสูบ มม." };
  const mpBlank = i => Object.fromEntries(MP_KEYS.map(k => [k, k === "name" ? `P${i + 1}` : ""]));
  function measBlank() {
    return { id: null, type: "defl", date: new Date().toISOString().slice(0, 10), serial_no: "", instrument: "", cal_cert: "",
             operator: "", support: st.spec && st.spec.kind === "trailer" ? "tow" : "rest", load_desc: "", loads: "",
             steps: "100", points: [mpBlank(0)] };
  }
  const nstr = v => (v == null || v === "" ? "" : String(v));
  function measFromRow(m) {               // แถวในทะเบียน → ค่าในฟอร์ม
    return { id: m.id, type: m.type, date: m.date, serial_no: m.serial_no || "", instrument: m.instrument || "",
             cal_cert: m.cal_cert || "", operator: m.operator || "", support: m.support, load_desc: m.load_desc || "",
             loads: (m.loads || []).map(q => [q.kg, q.x, q.y, q.a, q.b].join(" ")).join("\n"),
             steps: (m.steps || [100]).join(" "),
             points: (m.points || []).map(p => ({ ...mpBlank(0), ...Object.fromEntries(MP_KEYS.map(k => [k, nstr(p[k])])),
                                                  type: p.type === m.type ? "" : p.type, values: (p.values || []).join(" "),
                                                  dir: (p.dir_set || p.dir) ? String(p.dir) : "" })) };
  }
  async function measOpen() {
    const keepCmp = st.meas && st.meas.cmp, keepEdit = st.meas && st.meas.edit, keepPh = st.meas && st.meas.ph;
    st.meas = { open: true, list: [], M: null, edit: keepEdit || null, cmp: keepCmp || null, cal: null, fy: null, ph: keepPh || null };
    if (st.id) {
      try {
        const r = await get(`/api/fea/measures?id=${st.id}`);
        st.meas.list = r.measures; st.meas.M = r;
      } catch (e) { toast(e.message, 6000); }
    }
    renderDocs(); showView(".meas");
  }
  function measRead() {                    // ค่าที่พิมพ์ในฟอร์ม → st.meas.edit (ก่อนวาดหน้าใหม่ทุกครั้ง)
    const e = st.meas && st.meas.edit, pg = $("#docPage");
    if (!e || !pg || !$("[data-meas-form]", pg)) return;
    $$("[data-m]", pg).forEach(el => { e[el.dataset.m] = el.value; });
    $$("[data-mp]", pg).forEach(tr => {
      const p = e.points[+tr.dataset.mp];
      if (p) $$("[data-p]", tr).forEach(el => { p[el.dataset.p] = el.value; });
    });
  }
  const mopt = (obj, cur, blank) => (blank != null ? `<option value="">${esc(blank)}</option>` : "")
    + Object.entries(obj || {}).map(([k, v]) => `<option value="${k}" ${k === cur ? "selected" : ""}>${esc(typeof v === "string" ? v : v.label)}</option>`).join("");
  function measForm(e, M) {
    const inp = (k, w) => `<input type="text" data-p="${k}" value="${esc(nstr(e._p[k]))}"${w ? ` style="width:${w}px"` : ""}>`;
    return `<div class="meas-form" data-meas-form>
      <div class="stk">
        <label>ชนิดการวัดหลัก<select data-m="type">${mopt(M.types, e.type)}</select></label>
        <label>วันที่วัด<input type="date" data-m="date" value="${esc(e.date)}"></label>
        <label>หมายเลขของที่ผลิต (คันที่วัด)<input type="text" data-m="serial_no" value="${esc(e.serial_no)}"></label>
        <label>ตอนวัดตั้งอยู่บน<select data-m="support">${mopt(M.supports, e.support)}</select></label>
        <label>เครื่องมือ<input type="text" data-m="instrument" value="${esc(e.instrument)}" placeholder="เช่น ไดอัลเกจ 0.01 มม."></label>
        <label>ใบสอบเทียบเครื่องมือ<input type="text" data-m="cal_cert" value="${esc(e.cal_cert)}"></label>
        <label>ผู้วัด<input type="text" data-m="operator" value="${esc(e.operator)}"></label>
        <label>ขั้นการวางของ (%)<input type="text" data-m="steps" value="${esc(e.steps)}" placeholder="25 50 75 100"></label>
        <label class="wide">ของที่วางตอนวัด — บรรทัดละชิ้น: กก. · ศูนย์ x · ศูนย์ y · ยาว · กว้าง (มม.) · ชั่งเปล่าให้เว้นว่าง
          <textarea data-m="loads" rows="3" placeholder="1000 800 0 1200 1000">${esc(e.loads)}</textarea></label>
        <label class="wide">คำอธิบายการวางของ<input type="text" data-m="load_desc" value="${esc(e.load_desc)}" placeholder="เช่น ถุงทราย 25 กก. 40 ถุง วางเต็มช่องที่ 3"></label>
      </div>
      <div class="scroll"><table class="fea-tbl meas-pts"><thead><tr><th>จุด</th><th>วัดอะไร</th><th>x</th><th>y</th><th>z</th><th>ชิ้นส่วน</th>
        <th>เทียบกับ</th><th>ผิว · ทิศ°</th><th>ค่าที่วัดได้ (ทีละขั้น)</th><th>หลังเอาของออก</th><th>ลูกสูบ มม.</th><th></th></tr></thead><tbody>
        ${e.points.map((p, i) => { e._p = p; return `<tr data-mp="${i}"><td>${inp("name", 56)}</td>
          <td><select data-p="type">${mopt(M.types, p.type, "ตามชนิดหลัก")}</select></td>
          <td>${inp("x", 64)}</td><td>${inp("y", 64)}</td><td>${inp("z", 48)}</td>
          <td><select data-p="member">${mopt(M.members, p.member, "แผ่นพื้น/ไม่ระบุ")}</select></td>
          <td><select data-p="ref">${mopt(M.refs, p.ref, "ตั้งต้น")}</select></td>
          <td class="nowrap"><select data-p="face" style="width:76px">${mopt(M.faces, p.face, "—")}</select> ${inp("dir", 40)}</td>
          <td>${inp("values", 130)}</td><td>${inp("unload", 56)}</td><td>${inp("bore", 48)}</td>
          <td><button class="btn sm ghost" data-measdel="${i}" title="ลบจุดนี้">ลบ</button></td></tr>`; }).join("")}
      </tbody></table></div>
      <div class="row"><button class="btn sm ghost" data-fea="measrow">+ เพิ่มจุดวัด</button>
        <button class="btn" data-fea="meassave">บันทึกผลวัด</button> <button class="btn ghost" data-fea="measclose">ยกเลิก</button>
        <small class="muted">${e.id ? "รูปถ่ายของผลวัดนี้: ปุ่ม \"รูป\" ในรายการด้านบน (แก้ผลวัดแล้วรูปเดิมยังอยู่)" : "รูปถ่าย (จุดวัด หน้าปัดเกจ ใบชั่ง) เพิ่มได้หลังบันทึกผลวัด"}</small></div>
      <p class="note">ตำแหน่ง: x จากขอบหน้าพื้น · y จากกึ่งกลาง (ซ้ายติดลบ) · z ใส่เมื่อวัดที่คาน · ระยะยุบใส่บวกเมื่อยุบลง ·
        Strain gauge ใส่ไมโครสเตรน (µε) ดึงเป็นบวก ทิศ 0° = ตามแนวยาวรถ · เกจบนแผ่นพื้นติดกลางช่องระหว่างคาน · เกจบนคานติดตามแนวคาน (ทิศเว้นว่างได้) ตำแหน่งบนความกว้างผิว: คานยาวกรอก y · คานขวางกรอก x ตรงตำแหน่งจริง ·
        ระยะยุบตั้งเกจเป็นศูนย์ตอนตัวรถเปล่าก่อนวางของ · ตำแหน่งกรอกแบบมีจุลภาคได้ (1,594) · ชั่งน้ำหนักใส่ กก. · ความหนาใส่หลายค่าได้ (เฉลี่ยให้) ·
        "เทียบกับ" ต้องตรงกับวิธีวัด เช่น พื้นยุบวัดด้วยไม้บรรทัดพาดคานขวาง = "พื้นยุบเทียบไม้บรรทัดพาดคานขวางสองตัว"</p></div>`;
  }
  function measCmpHtml(c, M) {
    const d = u => (u === "กก." || u === "µε" || u === "บาร์" ? 0 : 2);
    const rows = c.rows.map(r => {
      const dd = d(r.unit), rng = r.lo != null ? `${f(r.lo, dd)}–${f(r.hi, dd)}` : "—";
      const steps = (r.steps || []).map(q => `${n0(q.pct)} %: ${f(q.measured, dd)} / ${f(q.model, dd)}`).join(" · ");
      const where = [r.member_label, r.where, r.face, r.type === "strain" && r.dir ? `${r.dir}°` : ""].filter(Boolean).join(" ");
      return `<tr class="${r.status}"><td><b>${esc(r.name)}</b></td><td>${esc(r.type_label)}${r.ref_label ? `<br><small>${esc(r.ref_label)}</small>` : ""}</td>
        <td>${esc(where)}</td><td class="num">${r.measured == null ? "—" : f(r.measured, dd)} ${esc(r.unit)}</td>
        <td class="num">${r.model == null ? "—" : f(r.model, dd)}</td><td class="num">${rng}${r.inside != null ? `<br><small>${r.inside ? "อยู่ในช่วง" : "นอกช่วง"}</small>` : ""}</td>
        <td class="num">${r.err_in_unit && r.err_abs != null ? `${r.err_abs >= 0 ? "+" : ""}${f(r.err_abs, dd)} ${esc(r.unit)}` : r.err_pct == null ? "—" : `${r.err_pct >= 0 ? "+" : ""}${f(r.err_pct, 1)} %`}${r.err_lin_pct != null ? `<br><small>เทียบค่าเชิงเส้น ${r.err_lin_pct >= 0 ? "+" : ""}${f(r.err_lin_pct, 0)} %</small>` : ""}</td><td>${esc(r.tol || "")}</td><td>${r.verdict ? `<span class="tag ${r.status === "fail" ? "fail" : "info"}">${esc(r.verdict)}</span>` : tag(r.status)}</td></tr>
        ${steps || r.note || r.unload ? `<tr class="sub"><td></td><td colspan="8"><small>${[steps && "ทีละขั้น (วัด / โปรแกรม): " + steps, r.note, r.unload && r.unload.text].filter(Boolean).map(esc).join(" · ")}</small></td></tr>` : ""}`;
    }).join("");
    return `<h4>เทียบกับโมเดล — ผลวัดเลขที่ ${esc(c.no)} วันที่ ${esc(c.date)} ${tag(c.status)}</h4>
      <p class="note">${esc(c.support_label)}${c.load_kg ? ` · ของทดสอบ ${n0(c.load_kg)} กก.` : ""} · ไม่คูณตัวคูณ · เกจตั้งศูนย์ก่อนวางของ
        · <b>ช่วงที่คาด</b> = ค่าที่คาดว่าจะวัดได้จริง (แผ่นพื้นยุบมาก ขอบยึดแน่น–เลื่อนได้) · <b>คลาด</b> = โปรแกรม − วัดได้ (บวก = โปรแกรมสูงกว่า) คิดจากขอบช่วงที่คาดที่ใกล้สุด (อยู่ในช่วง = 0) หรือจากค่าโปรแกรมเมื่อไม่มีช่วง · เกณฑ์เป็นค่าคงที่ (เช่น ลูกบอล ±10 กก.) บอกคลาดเป็นหน่วยเดียวกับเกณฑ์ · ผ่านเกณฑ์ ${c.n - c.n_fail} จาก ${c.n} จุด${c.n_box ? ` · <b>เทียบขอบเขตผนังตู้ที่ยังไม่ได้ปรับเทียบ ${c.n_box} จุด</b> (ข้อมูล ไม่นับผ่าน/ไม่ผ่าน — ช่วงกว้างมาก อยู่ในช่วงยังไม่ได้แปลว่าโมเดลถูก ปรับเทียบ "ผนังตู้" ก่อน)` : ""}
        ${c.from_saved ? "· เก็บผลนี้ไว้พิมพ์ในรายงานแล้ว" : "· <b>เทียบกับค่าในฟอร์มที่ยังไม่บันทึก</b> — บันทึกผลวิเคราะห์ก่อนจึงพิมพ์ในรายงานได้"}</p>
      <div class="scroll"><table class="fea-tbl meas-res"><thead><tr><th>จุด</th><th>วัดอะไร</th><th>ตำแหน่ง</th><th class="num">วัดได้</th>
        <th class="num">โปรแกรม</th><th class="num">ช่วงที่คาด</th><th class="num">คลาด</th><th>เกณฑ์</th><th>ผล</th></tr></thead><tbody>${rows}</tbody></table></div>
      ${(c.params || []).length ? `<div class="row"><b>ปรับเทียบทีละเรื่อง:</b> ${c.params.map(p => `<button class="btn sm ghost" data-meascal="${p}">${esc(M.params[p] || p)}</button>`).join(" ")}</div>` : ""}`;
  }
  function measCalHtml(x) {
    if (!x) return "";
    const ba = x.param === "inplane" && x.before && x.after && x.before.mode
      ? ` · ค่าคลาดเฉลี่ยเทียบค่า${EDGE[x.before.mode]} ${f(x.before.rms_pct, 1)} % → เทียบค่า${EDGE[x.after.mode]} ${f(x.after.rms_pct, 1)} %`
        + (x.same ? ` · <b>ค่าที่ใช้ตัดสินไม่เปลี่ยน</b> (ตัดสินที่${EDGE[x.after.mode]}อยู่แล้ว)` : "")
        + `<br><small>ค่าคลาดนี้เทียบค่าเดี่ยวของขอบแต่ละแบบ — ช่อง "คลาด" ในตารางเทียบคิดจากช่วงที่คาด (อยู่ในช่วง = 0 %) จึงต่างกันได้</small>`
      : x.before && x.after && x.before.rms_pct != null ? ` · ค่าคลาดเฉลี่ย ${f(x.before.rms_pct, 1)} % → ${f(x.after.rms_pct, 1)} %`
      : x.after && x.after.rms_pct != null ? ` · ค่าคลาดเฉลี่ยหลังปรับ ${f(x.after.rms_pct, 1)} %` : "";
    const bxt = x.param === "box" && x.ok && x.before && x.after ? ` · ท้ายตกของโมเดล (เสา + ขอบบน) ${f(x.before.tail_mm, 1)} → ${f(x.after.tail_mm, 1)} มม. · วัดได้ ${f(x.before.meas_mm, 1)} มม.`
      + ` · ขอบเขต แผ่นผนังแข็งเต็มที่ ${f(x.before.stiff_mm, 1)} – แผ่นผนัง × ${x.before.soft_ef != null ? String(x.before.soft_ef) : "ต่ำสุด"} (แทบไม่ช่วย) ${f(x.before.soft_mm, 1)} มม.` : "";
    const wt = x.param === "weigh" && x.ok ? ` · น้ำหนักในโมเดล ${n0(x.total_before)} → ${n0(x.total_after)} กก.${x.ball_after != null ? ` · แรงกดลูกบอล ${n0(x.ball_before)} → ${n0(x.ball_after)} กก.` : ""}` : "";
    const cand = x.candidates ? `<br><small>ค่าคลาดเฉลี่ยของแต่ละทางเลือก: ${Object.entries(x.candidates).map(([k, v]) => `${esc(k)} ${f(v, 1)} %`).join(" · ")}</small>` : "";
    if (!x.ok) return `<div class="${x.mismatch ? "failbar" : "warnbar"}"><b>${esc(x.label || "")}: ไม่ปรับ</b> — ${esc(x.msg || "")}${cand}</div>`;
    return `<div class="infobar ok"><b>ปรับเทียบ${esc(x.label || "")}: ${esc(x.value || "")}</b> (จากผลวัด ${esc(x.no || "")})${ba}${bxt}${wt}${cand}
      ${(x.warn || []).length ? `<ul>${x.warn.map(w => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
      <div class="row"><button class="btn" data-fea="measapply">ใช้ค่านี้กับแบบ แล้ววิเคราะห์ใหม่</button>
      <small>แล้วกด "บันทึกผล" ให้รายงานแสดง "ปรับเทียบแล้ว"</small></div></div>`;
  }
  function measHtml() {
    const S = st.meas;
    if (!S || !S.open) return "";
    const r = st.res, M = S.M;
    const cal = (r && r.calib || []).map(c => `<span class="tag ${c.done ? "pass" : "info"}" title="${esc(c.text)}">${esc(c.label)}: ${c.done ? "ปรับเทียบแล้ว" : "ยังไม่ปรับเทียบ"}</span>`).join(" ");
    let h = `<div class="panel meas"><h3>ผลวัดจริง — เทียบค่าที่โปรแกรมแสดงกับของที่ผลิตจริง</h3>
      ${cal ? `<p>${cal}</p>` : ""}`;
    if (!st.id || !M) {
      return h + `<div class="infobar">บันทึกผลวิเคราะห์ของแบบนี้ก่อน (ปุ่ม "บันทึกผล") แล้วจึงบันทึกผลวัดของคันที่ผลิตได้ — ผลวัดผูกกับแบบในทะเบียน</div>
        <button class="btn ghost" data-fea="measclose">ปิด</button></div>`;
    }
    h += S.list.length ? `<div class="scroll"><table class="fea-tbl"><thead><tr><th>เลขที่</th><th>วันที่</th><th>วัดอะไร</th><th>คันที่วัด</th><th class="num">จุด</th><th>ผลเทียบล่าสุด</th><th></th></tr></thead><tbody>
      ${S.list.map(m => `<tr><td>${esc(m.no)}</td><td>${esc(m.date)}</td><td>${esc(m.type_label)}</td><td>${esc(m.serial_no || "—")}</td>
        <td class="num">${(m.points || []).length}</td><td>${m.result ? `${tag(m.result.status)} <small>(ฉบับ R${m.result_rev})</small>` : "<small>ยังไม่เทียบ</small>"}</td>
        <td><button class="btn sm" data-measrun="${m.id}">เทียบกับโมเดล</button> <button class="btn sm ghost" data-measedit="${m.id}">แก้</button>
          <button class="btn sm ghost ${S.ph === m.id ? "on" : ""}" data-measph="${m.id}" title="รูปถ่ายประกอบผลวัด: จุดวัด หน้าปัดเกจ ใบชั่ง การวางของ">รูป (${phN(m)})</button>
          <button class="btn sm ghost" data-measrm="${m.id}">ลบ</button></td></tr>`).join("")}</tbody></table></div>`
      : `<p class="note">ยังไม่มีผลวัดของแบบนี้ — ชั่งน้ำหนัก วัดระยะยุบ หรือติด Strain gauge แล้วกรอกที่นี่ โปรแกรมจะคำนวณค่าที่จุดเดียวกันมาเทียบ</p>`;
    h += measPhotosHtml(S);
    if (S.edit) h += measForm(S.edit, M);
    else h += `<div class="row"><button class="btn" data-fea="measnew">+ เพิ่มผลวัด</button>
      ${st.id ? `<a class="btn ghost" href="/api/fea/testsheet?id=${st.id}" target="_blank" data-testsheet title="กระดาษหน้างานของฉบับล่าสุดที่บันทึกไว้: ช่องจดค่าที่อ่านได้ (ชั่งน้ำหนัก · มุมยกสุดและแรงดันของดั้มพ์ · ระยะยุบหนึ่งจุด) พร้อมค่าที่โปรแกรมคาด — ไม่มีช่องตัดสิน กรอกกลับที่นี่แล้วโปรแกรมเทียบให้">พิมพ์ใบบันทึกทดสอบคันแรก</a>` : ""}
      <button class="btn ghost" data-fea="measfy" title="เทียบกำลังครากที่ใช้คำนวณกับใบเซอร์ในทะเบียน">ตรวจกำลังครากจากใบเซอร์</button>
      <button class="btn ghost" data-fea="measclose">ปิด</button>
      <a href="#" data-help-open="measure" title="ขั้นตอนวัด เครื่องมือ การเลือก &quot;เทียบกับ&quot; และเกณฑ์ยอมรับ">วิธีวัดของจริง</a>
      · <a href="/help/measure" target="_blank" rel="noopener" title="ขั้นตอนเต็ม เครื่องมือ และแบบฟอร์มจดผลหน้างาน">ขั้นตอนเต็มและแบบฟอร์มจดผล (พิมพ์ได้)</a></div>`;
    if (S.fy) h += `<div class="scroll"><table class="fea-tbl"><thead><tr><th>ชิ้นส่วน</th><th>วัสดุ</th><th class="num">หนา</th><th class="num">ใช้คำนวณ</th><th class="num">ใบเซอร์ต่ำสุด</th><th>หมายเหตุ</th></tr></thead><tbody>
      ${S.fy.rows.map(q => `<tr class="${q.status === "fail" ? "fail" : ""}"><td>${esc(q.label)}</td><td>${esc(q.mat)}</td><td class="num">${q.t == null ? "—" : f(q.t, 1)}</td>
        <td class="num">${n0(q.fy_used)} MPa</td><td class="num">${q.fy_cert == null ? "—" : n0(q.fy_cert) + " MPa"}</td><td>${q.status === "none" ? `<span class="tag warn">ไม่มีใบเซอร์</span> ` : q.status === "fail" ? `<span class="tag fail">ต่ำกว่า</span> ` : ""}${esc(q.text)}</td></tr>`).join("")}</tbody></table></div>`;
    if (S.cmp) h += measCmpHtml(S.cmp, M);
    h += measCalHtml(S.cal);
    h += abHtml(M);
    return h + `<p class="note">เกณฑ์ยอมรับ: ระยะยุบ ±15 % · ความเครียด ±15 % (แผ่นพื้น ±20 %) · น้ำหนัก ±2 % · แรงกดลูกบอล ±10 กก. · มุมยกสุดของดั้มพ์ ±2° (เกณฑ์ของโปรแกรมเอง) · น้ำหนักลงเพลาของรถที่ติดตั้งกระบะเป็นข้อมูล ไม่ตัดสิน
      · ปรับเทียบได้ทีละเรื่องในช่วงที่เป็นไปได้จริงเท่านั้น ถ้าเกินช่วง โปรแกรมจะไม่ปรับและแจ้ง "แบบกับของจริงไม่ตรงกัน ให้ตรวจ"</p></div>`;
  }
  /* ---------------- รูปถ่ายประกอบผลวัด (2.13 ขั้น 3) ----------------
   * เบราว์เซอร์ย่อรูปก่อนส่ง (ด้านยาว 1600 px JPEG + ภาพย่อ 480 px) — วาดใหม่ลงผืนภาพจึงตัดข้อมูล EXIF/GPS ออกด้วย
   * เปิดรูปไม่ได้ (เช่น HEIC บน Windows) ส่งไฟล์เดิม ให้โปรแกรมตรวจชนิดแล้วแจ้งเป็นภาษาไทย · ไม่ใช้ไลบรารีจากเน็ต */
  const PH_MAX = 1600, PH_THUMB = 480, PH_MB = 15;
  const phN = m => (m.photos || []).filter(p => p.f).length;
  const phUrl = (mid, p, thumb) => `/api/fea/measure/photo?model=${st.id}&id=${mid}&f=${encodeURIComponent(p.f)}${thumb ? "&thumb=1" : ""}`;
  function measPhotosHtml(S) {
    const m = S.ph && S.list.find(x => x.id === S.ph);
    if (!m) return "";
    const ps = m.photos || [], n = phN(m);
    const figs = ps.map((p, i) => p.f
      ? `<figure class="mph"><img src="${phUrl(m.id, p, true)}" alt="รูป ${esc(m.no)}-${i + 1}" loading="lazy" data-mph-big="${esc(p.f)}" title="กดเพื่อดูรูปใหญ่">
          <figcaption><b>รูป ${i + 1}</b>${p.w ? ` <small>${p.w}×${p.h}</small>` : ""}
            <input type="text" data-mph-cap="${esc(p.f)}" value="${esc(p.caption || "")}" maxlength="200" placeholder="คำอธิบาย เช่น จุด P3 · เกจ 0.01 · ใบชั่ง 1234">
            <button class="btn sm ghost" data-mph-del="${esc(p.f)}">ลบรูป</button></figcaption></figure>`
      : `<figure class="mph txt"><div>บันทึกเป็นข้อความ (ไม่มีไฟล์รูป)</div><figcaption>${esc(p.caption || "")}</figcaption></figure>`).join("");
    return `<div class="mph-panel" data-mph-panel="${m.id}"><h4>รูปถ่ายประกอบผลวัด ${esc(m.no)} — ${n} รูป</h4>
      <p class="note">ถ่ายจุดที่ทำเครื่องหมาย หน้าปัดเกจหรือตาชั่ง ใบชั่ง และการวางของ แล้วใส่คำอธิบายใต้รูป (จุดไหน เครื่องมืออะไร ใบชั่งเลขที่เท่าไร)
        · โปรแกรมย่อรูปเหลือด้านยาว ${PH_MAX} px และตัดพิกัด GPS ในรูปออกก่อนเก็บ · รูปละไม่เกิน ${PH_MB} MB รับ JPEG / PNG / WebP
        · รูปพิมพ์ในรายงานพร้อมตารางผลวัด เมื่อเทียบผลวัดนี้กับฉบับที่บันทึกแล้ว · เก็บในโฟลเดอร์ข้อมูลและไปกับไฟล์สำรองข้อมูล</p>
      <div class="row"><label class="btn sm">+ เพิ่มรูปจากเครื่อง<input type="file" accept="image/*" multiple data-mph-file hidden></label>
        <label class="btn sm ghost" title="เครื่องที่มีกล้อง (แท็บเล็ต/โน้ตบุ๊ก) เปิดกล้องถ่ายได้เลย">ถ่ายรูปด้วยกล้อง<input type="file" accept="image/*" capture="environment" data-mph-file hidden></label>
        <button class="btn sm ghost" data-mph-close>ปิดรูป</button></div>
      ${ps.length ? `<div class="mph-grid">${figs}</div>` : `<p class="note">ยังไม่มีรูปของผลวัดนี้</p>`}</div>`;
  }
  function phLoad(src) {
    return new Promise((ok, no) => { const im = new Image(); im.onload = () => ok(im); im.onerror = () => no(new Error("เปิดรูปไม่ได้")); im.src = src; });
  }
  function phCanvas(src, w, h, max, q) {
    const k = Math.min(1, max / Math.max(w, h)), cw = Math.max(1, Math.round(w * k)), ch = Math.max(1, Math.round(h * k));
    const c = document.createElement("canvas"); c.width = cw; c.height = ch;
    const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, cw, ch); g.drawImage(src, 0, 0, cw, ch);
    return c.toDataURL("image/jpeg", q);
  }
  async function phShrink(file) {           // {data, thumb} หรือ null เมื่อเบราว์เซอร์เปิดรูปนี้ไม่ได้
    let src = null, w = 0, h = 0, done = () => {};
    try {
      if (window.createImageBitmap) { src = await createImageBitmap(file); w = src.width; h = src.height; done = () => src.close && src.close(); }
    } catch (e) { src = null; }
    if (!src) {
      const url = URL.createObjectURL(file);
      try { src = await phLoad(url); w = src.naturalWidth; h = src.naturalHeight; } catch (e) { URL.revokeObjectURL(url); return null; }
      done = () => URL.revokeObjectURL(url);
    }
    try {
      if (!(w > 0 && h > 0)) return null;
      return { data: phCanvas(src, w, h, PH_MAX, 0.85), thumb: phCanvas(src, w, h, PH_THUMB, 0.8) };
    } catch (e) { return null; } finally { done(); }
  }
  const phRaw = file => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => no(new Error("อ่านไฟล์ไม่ได้")); r.readAsDataURL(file); });
  function phSet(mid, photos) { const m = st.meas && st.meas.list.find(x => x.id === mid); if (m) m.photos = photos; }
  async function phAdd(mid, files) {
    files = [...files].filter(Boolean);
    let okN = 0;
    for (let i = 0; i < files.length; i++) {
      const fl = files[i];
      st.work = `กำลังเพิ่มรูป ${i + 1}/${files.length}…`; renderDocs();
      try {
        let body = await phShrink(fl);
        if (!body) {
          if (fl.size > PH_MB * 1048576) throw new Error(`รูปใหญ่เกิน ${PH_MB} MB และเบราว์เซอร์นี้ย่อรูปนี้ไม่ได้ — ลดขนาดรูปหรือส่งเป็น JPEG`);
          body = { data: await phRaw(fl) };
        }
        const r = await post("/api/fea/measure/photo", { model_id: st.id, id: mid, name: fl.name, caption: "", ...body });
        phSet(mid, r.photos); okN++;
      } catch (e) { toast(`${fl.name}: ${e.message}`, 8000); }
    }
    st.work = ""; renderDocs();
    if (okN) toast(`เพิ่มรูปแล้ว ${okN} รูป — ใส่คำอธิบายใต้รูป`, 4000);
  }
  function phBig(mid, f) {
    const m = st.meas && st.meas.list.find(x => x.id === mid), ps = (m && m.photos || []).filter(p => p.f);
    let i = ps.findIndex(p => p.f === f);
    if (i < 0) return;
    const box = document.createElement("div");
    box.className = "mph-box"; box.setAttribute("role", "dialog"); box.setAttribute("aria-label", "รูปถ่ายประกอบผลวัด");
    const draw = () => {
      const p = ps[i], k = (m.photos || []).indexOf(p) + 1;
      box.innerHTML = `<img src="${phUrl(mid, p, false)}" alt="รูป ${esc(m.no)}-${k}">
        <div class="cap"><b>รูป ${esc(m.no)}-${k}</b>${p.caption ? ` · ${esc(p.caption)}` : ""}${p.w ? ` · ${p.w}×${p.h} px` : ""}
          ${ps.length > 1 ? `<button class="btn sm ghost" data-mph-prev>‹ ก่อนหน้า</button> <button class="btn sm ghost" data-mph-next>ถัดไป ›</button>` : ""}
          <button class="btn sm" data-mph-x>ปิด ✕</button></div>`;
    };
    const step = d => { i = (i + d + ps.length) % ps.length; draw(); };
    const close = () => { box.remove(); document.removeEventListener("keydown", key); };
    const key = ev => { if (ev.key === "Escape") close(); else if (ev.key === "ArrowRight") step(1); else if (ev.key === "ArrowLeft") step(-1); };
    box.onclick = ev => {
      if (ev.target.closest("[data-mph-prev]")) step(-1);
      else if (ev.target.closest("[data-mph-next]")) step(1);
      else close();
    };
    document.addEventListener("keydown", key);
    draw(); document.body.appendChild(box);
  }
  function phWire(pg) {
    const panel = $("[data-mph-panel]", pg);
    if (!panel) return;
    const mid = +panel.dataset.mphPanel;
    $$("[data-mph-file]", panel).forEach(inp => inp.onchange = () => { const fl = [...inp.files]; inp.value = ""; if (fl.length) phAdd(mid, fl); });
    $$("[data-mph-close]", panel).forEach(b => b.onclick = () => { st.meas.ph = null; renderDocs(); });
    $$("[data-mph-big]", panel).forEach(im => im.onclick = () => phBig(mid, im.dataset.mphBig));
    $$("[data-mph-cap]", panel).forEach(inp => inp.onchange = async () => {
      try { const r = await patch("/api/fea/measure/photo", { model_id: st.id, id: mid, f: inp.dataset.mphCap, caption: inp.value }); phSet(mid, r.photos); toast("บันทึกคำอธิบายรูปแล้ว", 2500); }
      catch (e) { toast(e.message, 6000); }
    });
    $$("[data-mph-del]", panel).forEach(b => b.onclick = async () => {
      if (!confirm("ลบรูปนี้? (ลบแล้วกู้คืนได้จากไฟล์สำรองข้อมูลเท่านั้น)")) return;
      try { const r = await del(`/api/fea/measure/photo?model=${st.id}&id=${mid}&f=${encodeURIComponent(b.dataset.mphDel)}`); phSet(mid, r.photos); renderDocs(); }
      catch (e) { toast(e.message, 6000); }
    });
    // ลากรูปมาวางที่แผงรูป (ไม่ไปถึงตัวรับไฟล์แบบของทั้งหน้า)
    panel.ondragover = e => { if ([...(e.dataTransfer.types || [])].includes("Files")) e.preventDefault(); };
    panel.ondrop = e => { const fl = [...(e.dataTransfer.files || [])]; if (fl.length && !isCad(fl[0].name)) { e.preventDefault(); e.stopPropagation(); phAdd(mid, fl); } };
  }
  /* ของที่ผลิตจริง (B6): ความหนาผนัง/รัศมีมุมที่วัดได้ต่อชิ้นส่วน การเชื่อมแผ่นพื้นที่ตรวจจริง และหมายเลขคัน
   * โปรแกรมใช้ค่าวัดแทนค่าในแบบเอง (หน้าตัดในโมเดล) — ค่าในแบบยังเก็บไว้แสดงคู่กัน */
  function abHtml(M) {
    const av = st.res && st.res.asbuilt_avail;
    if (!av || !Object.keys(av).length) return "";
    const ab = (st.spec && st.spec.asbuilt) || {}, mem = ab.members || {};
    const w = ab.weld, wk = w == null || w === "" ? "" : typeof w === "object" ? "pitch" : w;
    const rows = Object.entries(av).map(([g, nom]) => `<tr data-ab="${g}"><td>${esc(M.members[g] || g)}</td><td><small>${esc(nom)}</small></td>
      <td><input type="text" data-abt value="${esc(nstr((mem[g] || {}).t))}" style="width:64px" placeholder="ตามแบบ"></td>
      <td>${/\.t$/.test(g) || ["floor", "side", "front"].includes(g) ? "—" : `<input type="text" data-abr value="${esc(nstr((mem[g] || {}).r))}" style="width:56px" placeholder="ตามแบบ">`}</td></tr>`).join("");
    return `<details class="ab" ${Object.keys(mem).length || ab.weld || ab.serial ? "open" : ""}><summary>ของที่ผลิตจริง — ความหนาที่วัดได้ การเชื่อม หมายเลขคัน</summary>
      <div class="stk"><label>หมายเลขของที่ผลิต<input type="text" id="abSerial" value="${esc(ab.serial || "")}"></label>
        <label>แผ่นพื้นเชื่อมกับคานจริง<select id="abWeld"><option value="">ตามแบบ</option>
          <option value="continuous" ${wk === "continuous" ? "selected" : ""}>เชื่อมตลอดแนว</option>
          <option value="pitch" ${wk === "pitch" ? "selected" : ""}>เชื่อมเป็นช่วง</option>
          <option value="none" ${wk === "none" ? "selected" : ""}>ไม่เชื่อม (วางเฉย ๆ)</option></select></label>
        <label>ระยะห่างรอยเชื่อมเป็นช่วง (มม.)<input type="text" id="abPitch" value="${esc(wk === "pitch" ? nstr(w.pitch) : "")}"></label></div>
      <div class="scroll"><table class="fea-tbl meas-pts"><thead><tr><th>ชิ้นส่วน</th><th>ในแบบ</th><th>หนาที่วัด (มม.)</th><th>รัศมีมุมนอก (มม.)</th></tr></thead><tbody>${rows}</tbody></table></div>
      <div class="row"><button class="btn" data-fea="abapply">ใช้ค่าวัดจริง แล้ววิเคราะห์ใหม่</button>
        <small>เว้นว่าง = ตามแบบ · โปรแกรมเปลี่ยนความหนาในหน้าตัดให้เอง รายงานแสดงค่าในแบบคู่กับค่าวัด</small></div></details>`;
  }
  function abApply() {
    const pg = $("#docPage"), mem = {}, bad = [];
    $$("[data-ab]", pg).forEach(tr => {
      const g = tr.dataset.ab, o = {};
      [["t", "[data-abt]"], ["r", "[data-abr]"]].forEach(([k, sel]) => {
        const el = $(sel, tr);
        if (!el || !el.value.trim()) return;
        const r = pnum(el.value);
        if (r.err || !(r.v >= 0)) bad.push(`${(st.meas.M.members || {})[g] || g}: "${el.value}" ไม่ใช่ตัวเลข`); else o[k] = r.v;
      });
      if (Object.keys(o).length) mem[g] = o;
    });
    const wk = ($("#abWeld", pg) || {}).value || "";
    let weld = wk || null;
    if (wk === "pitch") {
      const r = pnum(($("#abPitch", pg) || {}).value);
      if (r.err || r.empty || !(r.v > 0)) bad.push("ใส่ระยะห่างรอยเชื่อมเป็นช่วง (มม.)"); else weld = { pitch: r.v };
    }
    if (bad.length) { toast(bad[0], 6000); return; }
    const serial = (($("#abSerial", pg) || {}).value || "").trim();
    const ab = {};
    if (Object.keys(mem).length) ab.members = mem;
    if (weld) ab.weld = weld;
    if (serial) ab.serial = serial;
    if (Object.keys(ab).length) st.spec.asbuilt = ab; else delete st.spec.asbuilt;
    st.dirty = true; st.touched = true; keep();
    log(Object.keys(ab).length ? "ใช้ค่าวัดจากของที่ผลิตจริงกับแบบ" : "กลับไปใช้ค่าตามแบบ", "o");
    go(false);
  }
  async function measSave() {
    measRead();
    const e = st.meas.edit, bad = [];
    const nums = (t, what) => { const r = plist(t || ""); if (r.err) bad.push(`${what}: ${r.err}`); return r.v || []; };
    const loads = (e.loads || "").split("\n").map(l => l.trim()).filter(Boolean).map((l, i) => {
      const v = nums(l, `ของชิ้นที่ ${i + 1}`);
      if (v.length < 4) bad.push(`ของชิ้นที่ ${i + 1}: ต้องมี กก. x y ยาว กว้าง (หรือ กก. x ยาว กว้าง)`);
      return v.length >= 5 ? { kg: v[0], x: v[1], y: v[2], a: v[3], b: v[4] } : { kg: v[0], x: v[1], y: 0, a: v[2], b: v[3] };
    });
    const pts = e.points.filter(p => (p.values || "").trim() || (p.x || "").trim()).map(p => {
      const q = {};
      MP_KEYS.forEach(k => { if (p[k] !== "" && p[k] != null) q[k] = p[k]; });
      // ตำแหน่ง/ทิศ/ลูกสูบ: อ่านแบบเดียวกับช่องอื่น — "1,594" ตามที่ตารางผลแสดง = 1594
      MP_NUM.forEach(k => {
        if (q[k] == null || String(q[k]).trim() === "") { delete q[k]; return; }
        const r = pnum(String(q[k]));
        if (r.err) bad.push(`จุด ${p.name} ช่อง ${MP_LBL[k]}: ${r.err}`); else if (!r.empty) q[k] = r.v;
      });
      q.values = nums(p.values, `จุด ${p.name}`);
      return q;
    });
    if (bad.length) { toast(bad[0], 6000); return; }
    const rec = { type: e.type, date: e.date, serial_no: e.serial_no, instrument: e.instrument, cal_cert: e.cal_cert,
                  operator: e.operator, support: e.support, load_desc: e.load_desc, loads, steps: nums(e.steps, "ขั้นการวางของ"), points: pts };
    try {
      const r = await post("/api/fea/measure", { model_id: st.id, id: e.id, rec });
      toast(`บันทึกผลวัด ${r.measure.no} แล้ว${e.id ? "" : " — เพิ่มรูปถ่ายประกอบได้ที่แผงรูปด้านบน"}`, 4000);
      st.meas.edit = null;
      if (!e.id) st.meas.ph = r.measure.id;
      await measOpen();
      await measRun(r.measure.id);
    } catch (err) { toast(err.message, 7000); }
  }
  async function measRun(id) {
    measRead();
    st.work = "กำลังเทียบผลวัดกับโมเดล…"; renderDocs();
    try {
      st.meas.cmp = await jobRun("/api/fea/measure/compare", isSaved() ? { id } : { id, spec: st.spec },
        { title: "กำลังเทียบผลวัดกับโมเดล", sub: swSub(), steps: SW_MEAS, icon: "list" });
      st.meas.cal = null;
      const r = await get(`/api/fea/measures?id=${st.id}`);
      st.meas.list = r.measures;
      swDone("<b>เทียบผลวัดเสร็จ</b> · ดูตารางเทียบใต้ผลวัด");
    } catch (e) { oops(e, 7000); }
    st.work = ""; renderDocs(); showView(".meas-res");
  }
  async function measCal(param) {
    const c = st.meas.cmp;
    if (!c) return;
    st.work = param === "box" ? "กำลังปรับเทียบผนังตู้… (คำนวณหลายรอบ แบบใหญ่อาจใช้เวลา 1–2 นาที)" : "กำลังปรับเทียบ…"; renderDocs();
    try {
      st.meas.cal = await jobRun("/api/fea/measure/calibrate", isSaved() ? { id: c.id, param } : { id: c.id, param, spec: st.spec },
        { title: "กำลังปรับเทียบโมเดลจากผลวัด", sub: swSub(), steps: SW_CAL, icon: "list",
          note: param === "box" ? "ปรับเทียบผนังตู้คำนวณหลายรอบ แบบใหญ่อาจใช้เวลา 1–2 นาที" : "จำนวนรอบคำนวณขึ้นกับผลวัด ร้อยละจึงเป็นค่าประมาณ" });
      swDone("<b>ปรับเทียบเสร็จ</b> · ตรวจค่าที่เสนอก่อนกดใช้");
    } catch (e) { oops(e, 7000); }
    st.work = ""; renderDocs(); showView(".meas");
  }
  async function measFy() {
    try { st.meas.fy = await post("/api/fea/fy", { spec: st.spec }); } catch (e) { toast(e.message, 6000); }
    renderDocs();
  }
  function measApply() {
    const x = st.meas && st.meas.cal;
    if (!x || !x.spec) return;
    st.spec = x.spec; st.dirty = true; st.touched = true; keep();
    st.meas.cal = null;
    log(`ปรับเทียบ${x.label}: ${x.value} (ผลวัด ${x.no})`, "o");
    go(false);
  }
  /* ---------------- รุ่น 2.57: ส่งออก/นำเข้างานเป็นไฟล์เดียว (ย้ายงานข้ามเครื่อง) ----------------
   * ไฟล์งานมีเฉพาะค่าของแบบ (ที่ผ่านการตรวจแล้ว) — ไม่มีผลคำนวณ ภาพแบบ ZW3D หรือรูปถ่าย · เครื่องปลายทางคำนวณเองด้วยรุ่นของตัวเอง */
  const JOB_EXT = /\.rrsjob(\.json)?$/i;
  async function jobExport(id) {
    if (st.busy) return;
    try {
      let spec = st.spec;
      if (id) spec = (await get(`/api/fea/model?id=${id}`)).spec;        // จากทะเบียนแบบ: ฉบับล่าสุดที่บันทึกไว้
      else if (!spec || !(await takeForm())) return;
      else spec = st.spec;
      const r = await post("/api/fea/jobfile/export", { spec });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([JSON.stringify(r.file, null, 1)], { type: "application/json" })); a.download = r.filename;
      document.body.appendChild(a); a.click(); a.remove();
      st.jobOut = r.filename;
      toast(`ส่งออกงานแล้ว: ${r.filename}`, 5000);
      log(`ส่งออกงาน "${r.file.name}" เป็นไฟล์ ${r.filename} — ส่งไฟล์นี้ให้เครื่องอื่น แล้วกด "นำเข้างาน" ที่เครื่องนั้น (ไฟล์มีค่าของแบบเท่านั้น ไม่มีผลคำนวณ ภาพแบบ ZW3D และรูปถ่าย)`, "o");
    } catch (e) { toast(e.message, 8000); log(`ส่งออกงาน: ${e.message}`, "e"); }
  }
  function jobImportPick() {
    let inp = $("#feaJobFile");
    if (!inp) {
      inp = document.createElement("input");
      inp.type = "file"; inp.id = "feaJobFile"; inp.hidden = true; inp.accept = ".json,.rrsjob";
      document.body.appendChild(inp);
    }
    inp.value = "";
    inp.onchange = () => { if (inp.files[0]) jobImport(inp.files[0]); };
    inp.click();
  }
  async function jobImport(file) {
    const bad = "ไฟล์นี้ไม่ใช่ไฟล์งานของ RRS CAE — ใช้ไฟล์ .rrsjob.json ที่ได้จากปุ่ม \"ส่งออกงาน\"";
    let data = null;
    try { if (file.size <= 5e6) data = JSON.parse(await file.text()); } catch (e) { data = null; }
    if (!data || typeof data !== "object" || data.format !== "rrs-cae-job") { toast(bad, 8000); log(`นำเข้างาน (${file.name}): ${bad}`, "e"); return false; }
    if (st.busy || !(await leaveOk("นำเข้างานจากไฟล์"))) return false;
    try {
      const r = await post("/api/fea/jobfile/import", { file: data });
      if (formBody()) closeCmd();
      st.spec = r.spec; st.id = null; st.res = null; st.dirty = true; st.touched = true;
      st.wo = st.cap = st.adv = st.ccx = st.meas = st.mount = null; keep(); unpick();
      log(`นำเข้างาน "${r.name || KIND[r.spec.kind]}" จากไฟล์ ${file.name}${r.app ? ` (ส่งออกจากรุ่น ${r.app}${r.exported ? ` เมื่อ ${String(r.exported).replace("T", " ")}` : ""})` : ""} — ตรวจค่าในฟอร์ม กด ✓ เพื่อวิเคราะห์ แล้วกด "บันทึกผล" เพื่อเก็บลงทะเบียนแบบของเครื่องนี้`, "o");
      (r.notes || []).forEach(t => log(t, "w"));
      openDoc("fea"); openCmd("feaspec");
      return true;
    } catch (e) { toast(e.message, 9000); log(`นำเข้างาน (${file.name}): ${e.message}`, "e"); return false; }
  }

  /* ---------------- นำเข้าไฟล์แบบจาก ZW3D (STEP) ---------------- */
  const STEP_EXT = /\.(stp|step)$/i, Z3_EXT = /\.(z3\w*|vx)$/i, IGS_EXT = /\.(igs|iges)$/i;
  const isCad = name => STEP_EXT.test(name) || Z3_EXT.test(name) || IGS_EXT.test(name);
  function importPick() {
    // ช่องเลือกไฟล์ต้องอยู่ในหน้าเอกสาร ไม่อย่างนั้นบางเบราว์เซอร์ไม่แจ้งเมื่อเลือกไฟล์เสร็จ
    let inp = $("#feaCadFile");
    if (!inp) {
      inp = document.createElement("input");
      inp.type = "file"; inp.id = "feaCadFile"; inp.hidden = true;
      inp.accept = ".stp,.step,.z3,.z3prt,.z3asm,.igs,.iges";
      document.body.appendChild(inp);
    }
    inp.value = "";
    inp.onchange = () => { if (inp.files[0]) importFile(inp.files[0]); };
    inp.click();
  }
  async function importFile(file) {
    openDoc("fea");
    if (!STEP_EXT.test(file.name)) {              // .Z3 / IGES: บอกวิธีส่งออกเป็น STEP โดยไม่ต้องส่งไฟล์
      st.imp = { help: Z3_EXT.test(file.name) ? "z3" : IGS_EXT.test(file.name) ? "igs" : "other", file: file.name };
      renderDocs(); return;
    }
    const mb = f(file.size / 1e6, 1), t0 = Date.now();
    const show = text => {
      st.imp = { loading: true, file: file.name, text, seconds: (Date.now() - t0) / 1000 };
      const el = $("#feaImpProg");
      if (el) el.innerHTML = impProg(); else renderDocs();
    };
    swOpen({ title: "กำลังนำเข้าไฟล์แบบ", sub: `${file.name} · ${mb} MB`, steps: SW_IMP, icon: "import", text: `กำลังส่งไฟล์ ${mb} MB เข้าโปรแกรม`,
             note: "ไฟล์ชุดประกอบขนาดใหญ่อาจใช้เวลา 1–2 นาที · ร้อยละระหว่างอ่านไฟล์เป็นค่าประมาณ" });
    swSet({ pct: 1, to: 10 });
    show(`กำลังส่งไฟล์ ${mb} MB เข้าโปรแกรม`);
    try {
      const r = await fetch(`/api/fea/import?name=${encodeURIComponent(file.name)}`,
        { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.error || `ส่งไฟล์ไม่สำเร็จ (${r.status})`);
      for (;;) {
        await sleep(500);
        const q = await get(`/api/fea/job?id=${j.job}`);
        swSet(q.progress || {});
        if (!q.done) { show(q.progress.text); continue; }
        if (q.error) throw new Error(q.error);
        st.imp = q.result;
        break;
      }
      await impBase(null);
      const i = st.imp.info;
      swDone(`<b>อ่านไฟล์เสร็จ</b> · พบ ${n0(i.solids)} ชิ้น<br><small>ตรวจค่าที่อ่านได้บนหน้าเอกสาร แล้วกด "ใช้ค่านี้" ก่อนวิเคราะห์</small>`);
      log(`นำเข้า ${file.name}: ${n0(i.solids)} ชิ้น · พื้น ${n0(i.L)} × ${n0(i.W)} มม. หนา ${i.floor_t} มม. · ชิ้นโครงสร้าง ${i.structure_n} ชิ้น — ตรวจแล้วกด "ใช้ค่านี้และวิเคราะห์"`, "o");
    } catch (e) {
      st.imp = { error: e.message, file: file.name };
      swFail(e.message);
      log(`นำเข้า ${file.name} ไม่สำเร็จ: ${e.message}`, "w");
    }
    renderDocs();
  }
  async function importAgain(change) {
    const i = st.imp;
    if (!i || !i.token) return;
    try { st.imp = await post("/api/fea/import/again", { token: i.token, kind: i.info.kind, flip: i.info.flip, solid_t: (i.info.solid || {}).t || null, ...change }); await impBase(st.impBase); }
    catch (e) { toast(e.message, 7000); }
    renderDocs();
  }
  /* ไฟล์ที่นำเข้าเป็นแบบใหม่ หรือเป็นแบบแก้ไขของแบบเดิม? — แบบแก้ไข: รูปทรงตามไฟล์ใหม่ ส่วนน้ำหนักบรรทุก ข้อมูลรถ เกณฑ์ วัสดุ
   * และค่าที่ยืนยันไว้แล้ว ยกมาจากแบบเดิม และบันทึกเป็นฉบับถัดไปของแบบนั้น */
  function baseCands() {
    const k = st.imp && st.imp.spec && st.imp.spec.kind, out = [];
    if (!k) return out;
    const real = st.spec && st.spec.kind === k && (st.id || st.touched || st.spec.cad);
    if (real) out.push(["cur", `แบบที่เปิดอยู่: ${st.spec.name || KIND[k]}${st.id ? "" : " (ยังไม่ได้บันทึก)"}`]);
    st.models.filter(m => m.kind === k && !(real && m.id === st.id)).forEach(m => out.push([String(m.id), `${m.name} · ${m.report_no}`]));
    return out;
  }
  async function impBase(want) {
    const i = st.imp;
    if (!i || !i.spec) return;
    const cands = baseCands();
    if (want == null || (want && !cands.some(c => c[0] === want))) {
      const same = st.models.find(m => m.kind === i.spec.kind && m.cad_file && m.cad_file === i.file);
      want = cands.some(c => c[0] === "cur") ? "cur" : same && cands.some(c => c[0] === String(same.id)) ? String(same.id) : "";
    }
    st.impBase = want; i.carry = null; i.carryErr = "";
    i.baseId = st.id; i.baseSig = propSig();               // ค่าที่ยกมาคิดจากแบบนี้ (2.70: ตรวจอีกครั้งตอนกดใช้ค่า)
    if (!want) return;
    try { i.carry = await post("/api/fea/import/carry", want === "cur" ? { spec: i.spec, base: st.spec } : { spec: i.spec, base_id: +want }); }
    catch (e) { i.carryErr = e.message; }
  }
  function impBaseHtml() {
    const i = st.imp, cands = baseCands();
    if (!cands.length) return `<p class="note">น้ำหนักบรรทุก ค่าเผื่อ และข้อมูลรถใช้ค่าตั้งต้นของชนิดงาน แก้ได้ในฟอร์มหลังกดใช้ค่า</p>`;
    const c = i.carry, row = d => `<tr><td>${esc(d.label)}</td><td>${esc(d.a)}</td><td><b>${esc(d.b)}</b></td></tr>`;
    return `<div class="imp-rev"><label><b>ไฟล์นี้คือ</b>
        <select data-fea-impbase><option value="">แบบใหม่ — น้ำหนักบรรทุกและข้อมูลรถเริ่มจากค่าตั้งต้น</option>
        ${cands.map(([v, t]) => `<option value="${v}" ${v === st.impBase ? "selected" : ""}>แบบแก้ไขของ ${esc(t)}</option>`).join("")}</select></label>
      ${i.carryErr ? `<div class="failbar">ยกค่าจากแบบเดิมไม่ได้: ${esc(i.carryErr)}</div>` : ""}
      ${c ? `<div class="infobar"><b>คงค่าจากแบบเดิมไว้ ${c.carried.length} รายการ</b> (ไฟล์แบบไม่มีค่าเหล่านี้ให้อ่าน) · รูปทรงใช้ตามไฟล์ใหม่ ·
          เมื่อกด "บันทึกผล" จะเป็น<b>ฉบับถัดไปของแบบเดิม</b> ฉบับก่อนหน้ายังเปิดดูและเทียบได้ในทะเบียนแบบ</div>
        ${c.review.length ? `<div class="warnbar">ต้องตรวจใหม่:<ul>${c.review.map(t => `<li>${esc(t)}</li>`).join("")}</ul></div>` : ""}
        ${c.carried.length ? `<details><summary>ค่าที่คงไว้จากแบบเดิม ${c.carried.length} รายการ</summary><div class="scroll"><table class="fea-tbl"><thead><tr><th>รายการ</th><th>ค่าตั้งต้นของไฟล์</th><th>ใช้ค่าเดิม</th></tr></thead><tbody>${c.carried.map(row).join("")}</tbody></table></div></details>` : ""}
        <details ${c.changes.length && c.changes.length <= 12 ? "open" : ""}><summary>สิ่งที่ต่างจากแบบเดิม ${c.changes.length} รายการ</summary>${c.changes.length ? `<div class="scroll"><table class="fea-tbl"><thead><tr><th>รายการ</th><th>แบบเดิม</th><th>ไฟล์ใหม่</th></tr></thead><tbody>${c.changes.map(row).join("")}</tbody></table></div>` : `<p class="note">ค่าโครงสร้างที่อ่านได้เหมือนแบบเดิมทุกรายการ</p>`}</details>` : ""}
      ${!st.impBase ? `<p class="note">แบบใหม่: น้ำหนักบรรทุก ค่าเผื่อ และข้อมูลรถใช้ค่าตั้งต้นของชนิดงาน แก้ได้ในฟอร์มหลังกดใช้ค่า</p>` : ""}</div>`;
  }
  async function importApply(edit) {
    unpick();
    if (!st.imp || !st.imp.spec) return;
    if (st.impBase === "cur" && st.imp.carry && (st.imp.baseId !== st.id || st.imp.baseSig !== propSig())) {
      // แบบที่เปิดอยู่ไม่ใช่แบบที่ใช้คิดรายการยกค่าแล้ว — คิดใหม่ให้ผู้ใช้ตรวจก่อน ไม่เขียนค่าของแบบหนึ่งลงอีกแบบ
      await impBase("cur"); renderDocs();
      toast("แบบที่เปิดอยู่เปลี่ยนไปจากตอนอ่านไฟล์ — โปรแกรมคิดรายการที่คงไว้ใหม่แล้ว ตรวจอีกครั้งแล้วกดใช้ค่า", 8000);
      return;
    }
    const base = st.impBase && st.imp.carry ? st.impBase : "";
    if (st.impBase && !base) { toast("ยกค่าจากแบบเดิมไม่สำเร็จ — เลือก \"แบบใหม่\" หรือเลือกแบบเดิมอีกครั้ง", 6000); return; }
    // แบบแก้ไขของแบบที่เปิดอยู่: ค่าที่ไม่ได้มาจากไฟล์ถูกยกมาแล้ว จึงไม่มีอะไรหาย ไม่ต้องถาม
    if (base !== "cur" && !(await leaveOk("ใช้ค่าจากไฟล์ที่นำเข้า"))) return;
    if (!st.imp || !st.imp.spec) return;
    if (formBody()) closeCmd();
    const file = st.imp.file, c = base ? st.imp.carry : null;
    st.spec = c ? c.spec : st.imp.spec; st.id = base === "cur" ? st.id : base ? +base : null;
    st.res = null; st.dirty = true; st.touched = true; st.wo = st.cap = st.adv = st.ccx = st.meas = st.mount = null; st.imp = null; keep();
    st.cad = null; cadWant = ""; st.view.cad = true;
    if (c) log(`แบบแก้ไขของ "${st.spec.name}": รูปทรงตามไฟล์ ${file} · คงค่าเดิม ${c.carried.length} รายการ (น้ำหนักบรรทุก ข้อมูลรถ ฯลฯ)${st.id ? " · บันทึกผลแล้วจะเป็นฉบับถัดไป" : ""}`, "o");
    log(`ใช้ค่าจากแบบ ${file} แล้ว${edit ? " — ตรวจและแก้ค่าในฟอร์ม แล้วกด ✓" : " กำลังวิเคราะห์"}`, "o");
    if (edit) { renderDocs(); openCmd("feaspec"); } else run(false);
  }
  const impProg = () => `<span class="working">${esc(st.imp.text || "")}</span> <small>${f(st.imp.seconds || 0, 0)} วินาที</small>`;
  const IMP_HELP = {
    z3: ["ไฟล์ .Z3 ต้องส่งออกเป็น STEP ก่อน", "เป็นรูปแบบเฉพาะของ ZW3D โปรแกรมอื่นเปิดอ่านไม่ได้ ทำครั้งเดียวต่อแบบ ใช้เวลาไม่ถึงนาที"],
    igs: ["ยังไม่รองรับไฟล์ IGES", "ให้ส่งออกเป็น STEP แทน เพราะ STEP เก็บชิ้นงานเป็นก้อนทึบพร้อมชื่อชิ้นส่วน จึงอ่านหน้าตัดและความหนาได้แม่นกว่า"],
    other: ["ไฟล์นี้ไม่ใช่ไฟล์แบบที่อ่านได้", "โปรแกรมอ่านไฟล์ STEP (.stp หรือ .step) ที่ส่งออกจาก ZW3D"],
  };
  function impHtml() {
    const i = st.imp;
    if (!i) return "";
    const pick = `<button class="btn" data-fea="imppick">${icon("import")}เลือกไฟล์ .stp</button> <button class="btn ghost" data-fea="impclose">ปิด</button>`;
    if (i.loading) return `<div class="panel imp"><h3>กำลังนำเข้า ${esc(i.file)}</h3><p id="feaImpProg" class="prog">${impProg()}</p></div>`;
    if (i.error) return `<div class="panel imp"><h3>นำเข้า ${esc(i.file)} ไม่สำเร็จ</h3><div class="failbar">${esc(i.error)}</div>${pick}</div>`;
    if (i.help) {
      const [head, why] = IMP_HELP[i.help];
      return `<div class="panel imp"><h3>${head}</h3><p><b>${esc(i.file)}</b> — ${why}</p>
        <ol><li>เปิดแบบใน ZW3D (ถ้าเป็นชุดประกอบ ให้เปิดไฟล์ชุดประกอบตัวบนสุดของกระบะ)</li>
        <li>เมนู <b>File › Export</b> (ไฟล์ › ส่งออก)</li>
        <li>ช่องชนิดไฟล์เลือก <b>STEP (*.stp)</b> แล้วกด Save โดยไม่ต้องเปลี่ยนตัวเลือกอื่น</li>
        <li>ลากไฟล์ .stp ที่ได้มาวางในหน้านี้ หรือกดปุ่มด้านล่าง</li></ol>${pick}</div>`;
    }
    const n = i.info, s = i.spec, kv = [];
    // แบบแก้ไข: เรื่องที่แบบเดิมยืนยันไว้แล้วถูกยกมา จึงไม่ต้องเตือนซ้ำ
    const asm0 = (st.impBase && i.carry ? i.carry.spec.assumed : s.assumed) || [];
    const sc = v => `<b>${esc((i.sec_names || {})[v] || v)}</b> <code>${esc(v)}</code>`;
    const row = (k, v) => kv.push(`<tr><th>${k}</th><td>${v}</td></tr>`);
    row("พื้น", `${n0(s.L)} × ${n0(s.W)} มม. หนา ${s.floor.t} มม.`);
    if (s.cross && s.cross.x) row("คานขวาง", `${sc(s.cross.sec)} · ${s.cross.x.length} ตัว ที่ระยะจากหน้า ${s.cross.x.map(n0).join(" · ")} มม.${s.cross.between_rails ? " · อยู่ระหว่างคานยาวเท่านั้น" : ""}`);
    if (s.cross && (s.cross.more || []).length) row("คานขวางเฉพาะตัว", s.cross.more.map(q => `${sc(q.sec)} ที่ ${n0(q.x)} มม. (${SPAN_TXT[q.span || "full"] || q.span})`).join("<br>"));
    if ((s.ribs || []).length) row("กระดูกพื้นตามยาว", s.ribs.map(q => `${sc(q.sec)} ${+q.y ? `คู่ซ้าย-ขวา ห่างแนวกลาง ±${n0(q.y)} มม.` : "แนวกลางพื้น"} ช่วง ${n0(q.x0)}–${n0(q.x1)} มม.`).join("<br>"));
    if (s.rails) row("คานยาว", `${sc(s.rails.sec)} · ห่างกัน ${n0(s.rails.spacing)} มม. · ${s.rails.stacked ? "ซ้อนใต้คานขวาง" : "เสมอคานขวาง"}`);
    if (s.spine) row("คานกลาง", sc(s.spine.sec));
    if (s.inner) row("คานยาวคู่ใน", `${sc(s.inner.sec)} · ห่างกัน ${n0(s.inner.spacing)} มม.`);
    if (s.lower) row("คานขวางล่าง", `${(s.lower.secs ? [...new Set(s.lower.secs)] : [s.lower.sec]).map(sc).join(" · ")} · ${s.lower.x.length} ตัว ที่ระยะจากหน้า ${s.lower.x.map(n0).join(" · ")} มม.`);
    if (s.kind === "trailer" && s.tow) row("ชุดลากและเพลา", `หัวลากอยู่หน้าตู้ ${n0(-s.tow.coupling_x)} มม. · ศูนย์ชุดเพลา ${n0(s.tow.axle_x)} มม. · หูแหนบ ±${n0(s.tow.hanger_dx)} มม.${s.tow.equalizer ? " มีโตงเตง (3 จุด)" : ""}`);
    if (s.edge) row("คานขอบ", [["sec", "ข้าง"], ["front", "หน้า"], ["rear", "ท้าย"]].filter(([k]) => s.edge[k]).map(([k, t]) => `${t} ${sc(s.edge[k])}`).join(" · "));
    if (s.front) row("ฝาหน้า", `สูง ${n0(s.front.h)} มม. หนา ${s.front.t} มม.`);
    if (s.kind === "dump" && s.sides) row("ฝาข้าง", `สูง ${n0(s.sides.h)} มม. หนา ${s.sides.t} มม.${s.sides.structural === false ? ` · เปิดได้ ไม่คิดให้ช่วยรับแรง${s.sides.kg != null ? ` (น้ำหนักจากแบบ ${n0(s.sides.kg)} กก. วางที่ขอบพื้น)` : ""}` : ""}`);
    if (s.kind === "dump" && s.lift) row("ชุดยก", `บานพับท้ายที่ ${n0(s.lift.hinge_x)} มม. · ${s.lift.type === "scissor" ? "จุดยกของชุดยก (แบบกรรไกร/คานงัด)" : "หัวกระบอก"}ที่ ${n0(s.lift.cyl_x)} มม.${s.lift.kit && s.lift.kit.name ? ` · ชุดยกจากคลัง: ${esc(s.lift.kit.name)}` : ""}${s.lift.cyl_name ? ` · กระบอก: ${esc(s.lift.cyl_name)}` : ""}`
      + ((s.lift.cyl_y || []).length > 1 ? ` แรงยกเข้าโครงที่ ±${n0(Math.abs(s.lift.cyl_y[0]))} มม. จากแนวกลาง` : ""));
    if (s.kind === "dump" && s.sub) row("เฟรมล่าง", `กระบะนั่งบนเฟรมล่างช่วง ${n0(s.sub.x0)}–${n0(s.sub.x1)} มม.`
      + (n.mass && n.mass.sub_kg ? ` · เฟรมล่างและชุดยกในแบบ ${f(n.mass.sub_kg, 1)} กก. ไม่นับเป็นน้ำหนักกระบะ (ใส่ไว้ในข้อมูลรถ) · ยังไม่ตรวจกำลัง` : ""));
    if (s.mounts) row("จุดยึดแชสซี", `ที่ระยะจากหน้า ${s.mounts.x.map(n0).join(" · ")} มม.`);
    if (s.box) row("ตู้ (จากแบบ)", `${n0(s.box.n)} ชิ้น หนัก <b>${n0(s.box.kg)} กก.</b> · สูงภายใน ${n0(s.box.h)} มม. · ผิวผนังหนา ${s.box.skin_t} มม.`
      + (s.box.roof_t ? ` · หลังคาหนา ${s.box.roof_t} มม.` : "") + (s.box.post ? ` · เสา/เหล็กเสริมผนัง ${sc(s.box.post)}${s.box.pitch ? ` ห่างกันราว ${n0(s.box.pitch)} มม.` : ""}` : "")
      + (s.box.top ? ` · ขอบบนผนัง ${sc(s.box.top)}` : "")
      + (s.box.enabled ? `<br><small>ผนังข้างคิดเป็นโครงสร้าง: ตัดสินที่เสา + ขอบบน (ไม่คิดแผ่นผนัง ปลอดภัยไว้ก่อน) และแสดงขอบเขตเมื่อแผ่นผนังช่วยรับเต็มที่ — วัดท้ายตกของหางจริงแล้วปรับเทียบ "ผนังตู้" ได้ · หลังคา ผนังหน้า ประตู คิดเป็นน้ำหนักรอบขอบพื้น</small>`
        : `<br><small>ตอนนี้คิดตู้เป็นน้ำหนักวางรอบขอบพื้น ยังไม่คิดให้ผนังตู้ช่วยรับแรง — ผลของโครงล่างจึงเป็นค่าขอบบน (ของจริงแอ่นและเค้นน้อยกว่านี้) · ใส่ค่าในหัวข้อ "ผนังตู้" ของฟอร์มเพื่อคิดผนังเป็นโครงสร้าง</small>`));
    const ms = n.mass;
    row("น้ำหนักส่วนที่ไม่อยู่ในโมเดล", `${n0(s.extra_kg)} กก. วาง${EXTRA_AT[s.extra_at] || EXTRA_AT.floor}`
      + (ms ? ` · ชั่งจากแบบ: ทุกชิ้น ${f(ms.cad_kg, 1)} กก. · เหล็กที่โมเดลคิดกำลัง ${f(ms.model_kg, 1)} กก. · ส่วนที่ไม่อยู่ในโมเดล = ชิ้นอื่น ${n0(n.other_n)} ชิ้น ${f(ms.loose_kg, 1)} + ชิ้นโครงสร้างที่โมเดลคิดขาด ${f(ms.add_kg, 1)} กก.`
        + (ms.wheel_kg ? ` · ล้อ เพลา ${f(ms.wheel_kg, 1)} กก. แยกไว้ ไม่นับซ้ำ` : "") + (ms.box_kg ? ` · ตู้ ${f(ms.box_kg, 1)} กก. แยกเป็นรายการน้ำหนักตู้ ไม่นับซ้ำ` : "") : ` จาก ${n0(n.other_n)} ชิ้น (ฝาเปิดได้ บังโคลน ราว ขายึด ฯลฯ)`));
    const grp = i.groups.map(g => `<tr><td>${esc(g.label)}</td><td class="num">${g.n}</td><td>${g.sec ? sc(g.sec) : "—"}</td>
      <td>${esc(g.size)}</td><td>${esc(g.names.join(", "))}</td><td class="num">${f(g.kg, 1)}</td></tr>`).join("");
    const oth = i.others.slice(0, 12).map(g => `${esc(g.names[0] || "ไม่มีชื่อ")}${g.n > 1 ? ` ×${g.n}` : ""} ${f(g.kg, 1)} กก.`).join(" · ");
    return `<div class="panel imp"><h3>นำเข้าจาก ZW3D: ${esc(i.file)} <small>อ่านได้ ${n0(n.solids)} ชิ้น · ใช้เป็นโครงสร้าง ${n.structure_n} ชิ้น${n.box_n ? ` · ตู้ ${n0(n.box_n)} ชิ้น` : ""}</small></h3>
      <div class="imp-opts"><span>ชนิดงาน</span><span class="seg">${Object.keys(KIND).map(k => `<button data-fea-impkind="${k}" class="${n.kind === k ? "on" : ""}">${KIND[k]}</button>`).join("")}</span>
        <button class="btn sm ghost" data-fea="impflip" title="ใช้เมื่อตำแหน่งคานขวางหรือฝาหน้ากลับด้าน">⇄ สลับหน้า-ท้าย${n.flip ? " (สลับแล้ว)" : ""}</button></div>
      <table class="imp-kv"><tbody>${kv.join("")}</tbody></table>
      ${n.solid ? `<div class="imp-opts solid"><span><b>คานที่วาดเป็นแท่งตัน ${n.solid.n} ชิ้น</b> (${esc(n.solid.names.join(", "))} · ${esc(n.solid.size)} มม.) — ถ้าของจริงเป็นเหล็กกล่อง ใส่ความหนาผนัง</span>
        <span class="unit"><input type="text" inputmode="decimal" id="impSolidT" value="${n.solid.t || ""}" placeholder="เช่น 3" style="width:64px"> มม.</span>
        <button class="btn sm" data-fea="impsolid">${n.solid.t ? "เปลี่ยนความหนา" : "ใช้ความหนานี้"}</button>
        ${n.solid.t ? `<small>คิดเป็นเหล็กกล่องหนา ${n.solid.t} มม. แล้ว (น้ำหนักและความแข็งตามเหล็กกล่อง)</small>` : `<small>ยังคิดเป็นเหล็กตันตามที่วาด — หนักและแข็งเกินจริงถ้าของจริงเป็นเหล็กกล่อง</small>`}</div>` : ""}
      ${asm0.length ? `<div class="warnbar"><b>ค่าที่โปรแกรมอ่านจากแบบไม่ได้ จึงใส่ค่าตั้งต้นให้ ${asm0.length} เรื่อง</b> — ผลจะขึ้น "ยังตรวจไม่ครบ" จนกว่าจะแก้หรือยืนยันค่าเหล่านี้:<ul>${asm0.map(a => `<li>${esc(a.t)}</li>`).join("")}</ul></div>` : ""}
      ${i.warnings.length ? `<div class="warnbar">ตรวจก่อนใช้ผล:<ul>${i.warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul></div>` : ""}
      <details><summary>ชิ้นส่วนที่อ่านได้จากแบบ</summary>
        <div class="scroll"><table class="fea-tbl"><thead><tr><th>โปรแกรมจัดเป็น</th><th class="num">จำนวน</th><th>หน้าตัดที่อ่านได้</th><th>ขนาดกรอบ (มม.)</th><th>ชื่อในแบบ</th><th class="num">กก.</th></tr></thead><tbody>${grp}</tbody></table></div>
        ${oth ? `<p class="note">ชิ้นส่วนอื่นที่หนักที่สุด: ${oth}</p>` : ""}</details>
      ${impBaseHtml()}
      <button class="btn" data-fea="impapply">${icon("study")}ใช้ค่านี้และวิเคราะห์</button>
      <button class="btn ghost" data-fea="impedit">${icon("mesh")}ใช้ค่านี้ แล้วแก้ในฟอร์มก่อน</button>
      <button class="btn ghost" data-fea="impclose">ยกเลิก</button>
      <p class="note">ตัวเลขหน้าตัดคือ สูง × กว้าง × หนา (มม.) รหัสในกรอบเทาคือค่าที่ใส่ในฟอร์ม</p></div>`;
  }

  // เปิดฟอร์มแล้วพาไปที่ช่องที่ต้องแก้
  function editAt(path) {
    openCmd("feaspec");
    const el = $(`#cmdBody [data-p="${path}"]`);
    if (!el) return;
    const d = el.closest("details");
    if (d) d.open = true;
    el.scrollIntoView({ block: "center" }); el.focus();
  }
  // ผู้ใช้ยืนยันว่าค่าตั้งต้นข้อนี้ตรงกับของจริง: ตัวเลขไม่เปลี่ยน จึงไม่ต้องคำนวณใหม่ แต่ผลที่บันทึกไว้ต้องบันทึกใหม่
  function confirmAssumed(i) {
    const r = st.res, q = r && (r.pending || [])[i];
    if (!q || q.key !== "assumed") return;
    r.pending.splice(i, 1);
    st.spec.assumed = (st.spec.assumed || []).filter(a => a.t !== q.text);
    if (!st.spec.assumed.length) delete st.spec.assumed;
    r.example = (st.spec.assumed || []).some(a => a.k === "example");
    if (r.ready) r.ready.items = (r.ready.items || []).filter(i => !(i.k === "assumed" && i.text === q.text) && !(i.k === "example" && !r.example));
    r.saved = false; st.touched = true; keep(); renderDocs();
    log(`ยืนยันค่าตั้งต้นแล้ว: ${q.text}`, "o");
  }
  // รุ่น 2.70: คำแนะนำเก็บค่าแบบทั้งชุดไว้ — ถ้าแบบบนจอไม่ใช่แบบที่ส่งให้ผู้ช่วยแล้ว (แก้ฟอร์ม/เปิดแบบอื่น) ต้องทิ้ง ไม่เช่นนั้นกด "ใช้" จะย้อนค่าที่แก้
  function advFresh() {
    if (st.adv && st.advSig && !st.work && st.advSig !== propSig()) { st.adv = null; st.advRun = null; log("ล้างคำแนะนำของผู้ช่วยแล้ว เพราะค่าแบบเปลี่ยนจากตอนที่คำนวณ — กดผู้ช่วยใหม่ได้", "w"); return false; }
    return true;
  }
  function applyAdvice() {
    if (!advFresh()) { toast("คำแนะนำนี้คิดจากค่าก่อนแก้ — กดผู้ช่วยใหม่อีกครั้ง", 6000); renderDocs(); return; }
    if (!st.adv || !st.adv.spec) return;
    // ใบสั่งงานช่าง (2.63): จำคำแนะนำที่กดใช้ + ค่าแบบก่อนแก้ไว้ ส่งไปเก็บกับฉบับตอน "บันทึกผล" (รายการตัดเหล็กเครื่องแม่ข่ายคิดเองจากแบบที่บันทึกจริง)
    const a = st.adv, prev = st.wo;
    if ((a.changes || []).length) {
      st.wo = { mode: a.mode, focus: a.focus, ball: a.ball, rounds: (prev ? prev.rounds : 0) + 1,
        changes: (prev ? prev.changes : []).concat(a.changes.map(x => { const d = x.detail || {}; return { part: x.part, from: x.from, to: x.to, how: x.how, detail: { what: d.what, where: d.where, check: d.check, draw: d.draw } }; })),
        notes: a.notes || [], rule_notes: a.rule_notes || [], base: prev ? prev.base : JSON.parse(JSON.stringify(st.spec)), fixed: a.spec,
        from_report: prev ? prev.from_report : (!st.dirty && st.id && st.res && st.res.saved && st.res.report_no) || "" };
    }
    st.spec = st.adv.spec; st.dirty = true; st.touched = true; st.adv = null; st.advRun = null; keep();
    log("ใช้ค่าที่ผู้ช่วยแนะนำแล้ว กำลังวิเคราะห์ใหม่" + (st.wo ? " · ใบสั่งงานช่างจะถูกเก็บกับฉบับเมื่อกด “บันทึกผล”" : ""), "o");
    run(false);
  }
  // 2.76: ผู้ใช้กดใช้ข้อเสนอบนการ์ดของผู้ช่วย AI และยืนยันแล้ว — ใส่แบบที่เซิร์ฟเวอร์ตรวจซ้ำแล้วลงหน้าจอ แล้ววิเคราะห์ใหม่ด้วยตัวคำนวณปกติ
  // (ไม่บันทึกลงทะเบียน · ฟอร์มที่เปิดค้างต้องปิดก่อน ไม่อย่างนั้นค่าบนฟอร์มจะถูกเขียนทับกลับมา)
  function applySpec(spec, note) {
    if (!spec || typeof spec !== "object" || !spec.kind) return false;
    if (working()) { toast(WAIT_TXT, 4000); return false; }
    if (formBody()) closeCmd();
    st.spec = spec; st.dirty = true; st.touched = true;
    st.wo = st.cap = st.adv = st.advRun = st.ccx = st.meas = st.mount = null; keep(); unpick();
    log(note || "ใช้ค่าที่ผู้ช่วย AI เสนอแล้ว กำลังวิเคราะห์ใหม่", "o");
    openDoc("fea");
    run(false);
    return true;
  }
  const ccxCheck = () => assist("กำลังให้ CalculiX แก้โมเดลเดียวกันเพื่อเทียบผล…", async () => {
    st.ccxInfo = await get("/api/fea/ccx");
    if (!st.ccxInfo.found) { st.ccx = { missing: true }; return; }
    st.ccx = await jobRun("/api/fea/ccx", { spec: st.spec, case: curCase() },
      { title: "กำลังเทียบผลกับ CalculiX", sub: swSub(), steps: SW_CCX, icon: "help", note: "CalculiX เป็นโปรแกรมภายนอก ระหว่างที่มันคำนวณจะไม่มีตัวเลขความคืบหน้าส่งกลับมา แถบจึงขยับตามเวลาโดยประมาณ" });
    swDone(`<b>เทียบเสร็จ</b> · ต่างกันสูงสุด ${f(st.ccx.max_diff_pct, 1)} %`);
    log(`CalculiX เทียบกับ RRS FEA (${st.ccx.title}): ต่างกันสูงสุด ${f(st.ccx.max_diff_pct, 1)} %`, st.ccx.agree === "poor" ? "w" : "o");
  });
  async function ccxPath(path) {
    st.ccxInfo = await post("/api/fea/ccx-path", { path });
    if (st.ccxInfo.found) { toast("พบ CalculiX แล้ว"); st.ccx = null; ccxCheck(); } else { toast("ไม่พบไฟล์ ccx ในตำแหน่งนี้", 5000); renderDocs(); }
  }
  async function inpDownload() {
    try {
      const r = await post("/api/fea/inp", { spec: st.spec, case: curCase() });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([r.text], { type: "text/plain" })); a.download = r.name;
      document.body.appendChild(a); a.click(); a.remove();
      log(`ส่งออก ${r.name} (เปิดใน PrePoMax หรือรันด้วย ccx ได้)`, "o");
    } catch (e) { toast(e.message, 6000); }
  }

  /* รายงานต้องเป็นของผลที่อยู่บนจอเสมอ: ผลยังไม่ได้บันทึก (หรือแก้ค่าแล้ว) = วิเคราะห์และบันทึกเป็นฉบับใหม่ก่อน แล้วจึงเปิด */
  // รุ่น 2.69: ใบพิมพ์ชนิดเดียวกันเปิดทับแท็บเดิม (ไม่เปิดแท็บใหม่ทุกครั้งที่กด)
  const openSheet = (url, name) => { const w = window.open(url, name); if (w) { try { w.focus(); } catch (e) { /* เบราว์เซอร์ไม่ยอม */ } } return w; };
  const isSaved = () => !!(st.res && st.res.saved && st.id && !st.dirty && !formBody());
  async function report() {
    if (!st.spec || st.busy) return;
    if (isSaved()) { openSheet(`/api/fea/report?id=${st.id}`, "rrs_report"); return; }
    // เปิดหน้าต่างทันทีที่กดปุ่ม (เปิดทีหลังจะถูกเบราว์เซอร์บล็อก) แล้วค่อยพาไปหน้ารายงานเมื่อบันทึกเสร็จ
    const w = window.open("", "_blank");
    if (w) w.document.write(`<title>รายงานคำนวณ</title><p style="font:15px sans-serif;padding:24px">กำลังวิเคราะห์และบันทึกผลล่าสุด แล้วจะเปิดรายงานให้…</p>`);
    const good = await go(true);
    if (good && st.res && st.res.saved) {
      const url = `/api/fea/report?id=${st.id}`;
      if (w) w.location.href = url; else toast(`บันทึกเป็น ${st.res.report_no} แล้ว — กด "รายงาน" อีกครั้งเพื่อเปิด`, 6000);
    } else if (w) w.close();
  }

  /* ---------------- รุ่น 2.61: เอกสารส่งฝ่ายผลิต · บันทึกผู้รับรองผูกกับฉบับ ----------------
     เอกสารออกจากฉบับที่บันทึกไว้เท่านั้น (ไม่บันทึกให้เอง เพราะการบันทึก = ฉบับใหม่ที่ยังไม่ได้รับรอง)
     สถานะ "รับรองแล้ว" มาจากบันทึกการรับรองเท่านั้น โปรแกรมไม่ได้ตัดสินเอง · ชื่อที่พิมพ์ไม่ใช่ลายมือชื่อ */
  async function packOpen() {
    if (!st.spec || st.busy) return;
    if (isSaved()) { openSheet(`/api/fea/pack?id=${st.id}`, "rrs_pack"); return; }
    const m = st.id && (st.models || []).find(x => x.id === st.id);
    if (!m) { toast("ยังไม่มีฉบับที่บันทึก — กด \"บันทึกผล\" ก่อน เอกสารส่งฝ่ายผลิตออกจากฉบับที่บันทึกไว้เท่านั้น", 7000); return; }
    const v = await ask({ title: "ค่าบนจอยังไม่ได้บันทึก",
      text: `เอกสารส่งฝ่ายผลิตออกจากฉบับที่บันทึกไว้เท่านั้น — ฉบับล่าสุดของแบบนี้คือ R${m.rev} ซึ่งอาจไม่ตรงกับค่าบนจอ`,
      buttons: [["", "ยกเลิก"], ["go", `เปิดเอกสารของ R${m.rev}`, "primary"]] });
    if (v === "go") openSheet(`/api/fea/pack?id=${st.id}`, "rrs_pack");
  }
  function formDlg({ title, body, ok, send }) {
    return new Promise(res => {
      const d = document.createElement("dialog");
      d.className = "ask appr";
      d.innerHTML = `<h3>${esc(title)}</h3>${body}<p class="appr-err" data-appr-err hidden></p>
        <div class="ask-btns"><button class="btn ghost" data-appr-no>ยกเลิก</button><button class="btn" data-appr-ok>${esc(ok)}</button></div>`;
      document.body.appendChild(d);
      const done = v => { d.close(); d.remove(); res(v); };
      const err = $("[data-appr-err]", d), okb = $("[data-appr-ok]", d);
      $("[data-appr-no]", d).onclick = () => done(null);
      okb.onclick = async () => {
        okb.disabled = true;
        try { done(await send(d)); }
        catch (x) { err.textContent = x.message; err.hidden = false; okb.disabled = false; }
      };
      d.addEventListener("cancel", e => { e.preventDefault(); done(null); });
      d.showModal();
    });
  }
  const today = () => { const d = new Date(), p = n => String(n).padStart(2, "0"); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`; };
  const APPR_NOTE = "ชื่อที่พิมพ์ไม่ใช่ลายมือชื่อ — หลักฐานจริงคือเอกสารที่ลงลายมือชื่อ · บันทึกนี้แก้หรือลบไม่ได้ ถ้าจะเปลี่ยนต้องถอนการรับรอง ซึ่งเพิ่มเป็นแถวใหม่ในประวัติ";
  async function apprDone(out, text) {
    if (st.res) st.res.approval = out.approval;
    await loadModels(); renderDocs();
    log(text, "o"); toast(text, 5000);
  }
  async function approveOpen() {
    const r = st.res;
    if (!r || !isSaved()) { toast("บันทึกผลก่อน แล้วจึงบันทึกการรับรองของฉบับนั้น", 5000); return; }
    const rd = readyNow(r), no = rd ? rd.items.filter(i => i.sev === "open").length : 0, t = today();
    const out = await formDlg({ title: `บันทึกการรับรอง — ${r.report_no}`, ok: "บันทึกการรับรอง",
      body: `<p>ผู้รับรองคือผู้ที่ตรวจรายงานฉบับนี้แล้วและรับผิดชอบการใช้ผล · โปรแกรมบันทึกเฉพาะว่าใครรับรองฉบับไหน เมื่อไร</p>
        <label class="appr-f">ชื่อผู้รับรอง<input data-appr-by maxlength="80" autocomplete="off"></label>
        <label class="appr-f">วันที่รับรอง<input type="date" data-appr-date value="${t}" max="${t}"></label>
        <label class="appr-f">${no ? `เหตุผลที่รับรองทั้งที่ยังมีเรื่องค้าง ${no} เรื่อง (ต้องกรอก)` : "หมายเหตุ (ถ้ามี)"}<textarea data-appr-note rows="3" maxlength="500"></textarea></label>
        <p class="note">${APPR_NOTE}</p>`,
      send: d => {
        const by = $("[data-appr-by]", d).value.trim(), date = $("[data-appr-date]", d).value, note = $("[data-appr-note]", d).value.trim();
        if (by.length < 2) throw new Error("กรอกชื่อผู้รับรอง");
        if (!date) throw new Error("เลือกวันที่รับรอง");
        if (date > t) throw new Error("วันที่รับรองเป็นวันในอนาคต");
        if (no && note.length < 5) throw new Error(`ฉบับนี้ยังมีเรื่องค้าง ${no} เรื่อง — พิมพ์เหตุผลที่รับรองทั้งที่ยังค้าง`);
        return post("/api/fea/approve", { id: st.id, rev: r.rev, by, date, note });
      } });
    if (out) await apprDone(out, `บันทึกการรับรอง ${r.report_no} แล้ว — โดย ${out.approval ? out.approval.by : ""}`);
  }
  async function withdrawOpen() {
    const ap = apprOf();
    if (!ap) { toast("แบบนี้ไม่มีการรับรองที่มีผลอยู่", 4000); return; }
    const out = await formDlg({ title: `ถอนการรับรอง — ${ap.report_no}`, ok: "ถอนการรับรอง",
      body: `<p>การรับรองที่มีผลอยู่: ฉบับ R${ap.rev} โดย ${esc(ap.by)} วันที่ ${esc(ap.date)} · การถอนเพิ่มเป็นแถวใหม่ในประวัติ แถวรับรองเดิมยังอยู่</p>
        <label class="appr-f">ชื่อผู้ถอนการรับรอง<input data-appr-by maxlength="80" autocomplete="off"></label>
        <label class="appr-f">เหตุผลที่ถอน (ต้องกรอก)<textarea data-appr-note rows="3" maxlength="500"></textarea></label>`,
      send: d => {
        const by = $("[data-appr-by]", d).value.trim(), note = $("[data-appr-note]", d).value.trim();
        if (by.length < 2) throw new Error("กรอกชื่อผู้ถอนการรับรอง");
        if (note.length < 5) throw new Error("พิมพ์เหตุผลที่ถอนการรับรอง");
        return post("/api/fea/withdraw", { id: st.id, by, note });
      } });
    if (out) await apprDone(out, `ถอนการรับรอง ${ap.report_no} แล้ว`);
  }

  /* ------------------------------ Ribbon ------------------------------ */
  const mode = m => () => { setMode(m); if (activeDoc === "fea") renderDocs(); else openDoc("fea"); };
  function setMode(m) {
    st.view.mode = m;
    if (m !== "util" && st.view.case === ENV && st.res) st.view.case = worstCase();
  }
  const ribbon = {
    label: "โครงสร้าง FEA", groups: [
      { name: "แบบใหม่", btns: [
        { label: "นำเข้าจาก ZW3D", icon: "import", ic: "green", tip: "นำเข้าไฟล์แบบ .stp ที่ส่งออกจาก ZW3D — โปรแกรมอ่านขนาดพื้น ตำแหน่งคาน หน้าตัด และความหนาให้เอง (ลากไฟล์มาวางในหน้านี้ก็ได้)", run: importPick },
        { label: "กระบะดั้มพ์", icon: "body", ic: "blue", tip: "กระบะดั้มพ์: ตรวจตอนวิ่งและตอนเริ่มยก", run: () => newModel("dump") },
        { label: "พื้นเรียบ", icon: "shell", ic: "steel", tip: "กระบะพื้นเรียบ: นั่งบนจุดยึดกับแชสซี", run: () => newModel("flat") },
        { label: "หางลาก", icon: "link", ic: "amber", tip: "หางลาก: หัวลาก ชุดเพลา แรงกดลูกบอล", run: () => newModel("trailer") }] },
      { name: "กำหนดค่า", btns: [
        { label: "ขนาดและโครง", icon: "mesh", ic: "steel", tip: "ขนาดพื้น หน้าตัดคาน ความหนา น้ำหนักบรรทุก จุดรองรับ", run: () => openCmd("feaspec") }] },
      { name: "วิเคราะห์", btns: [
        { label: "วิเคราะห์", icon: "study", ic: "green", tip: "สร้าง Mesh แก้สมการ และตัดสินผลทุกกรณีโหลด", run: () => go(false) },
        { label: "บันทึกผล", icon: "export", ic: "blue", tip: "วิเคราะห์แล้วบันทึกลงทะเบียนแบบ พร้อมออกเลขรายงาน", run: () => go(true) },
        { label: "บันทึกเป็นแบบใหม่", icon: "export", ic: "steel", tip: "เก็บค่าบนจอเป็นแบบใหม่ในทะเบียน (สำเนา) โดยไม่แตะแบบเดิม — ใช้ทำรุ่นย่อย หรือลองแก้แล้วเทียบกับของเดิม", run: saveCopy }] },
      { name: "ผู้ช่วย", btns: [
        { label: "แนะนำตำแหน่งชุดยก", icon: "link", ic: "green", tip: "ให้โปรแกรมหาตำแหน่งสลักหูยก จุดหมุนบนเฟรมล่าง และบานพับท้าย จากกระบะ น้ำหนักบรรทุก กระบอก และมุมยกที่ต้องการ (กระบะดั้มพ์) — ข้อมูลช่วยตัดสินใจ ไม่ใช่ผลตัดสิน", run: () => openDoc("feamount") },
        { label: "บรรทุกได้สูงสุด", icon: "cargo", ic: "amber", tip: "หาน้ำหนักบรรทุกสูงสุดที่ทุกรายการตรวจยังผ่าน", run: capacity },
        { label: "แก้แบบให้ผ่าน", icon: "help", ic: "violet", tip: "ให้โปรแกรมหาทางแก้ให้ผ่านทุกข้อ ด้วยเหล็กที่มีในสต็อกเท่านั้น โดยเพิ่มน้ำหนักน้อยที่สุด (แบบที่ยังไม่ผลิต)", run: () => advise("redesign") },
        { label: "เสริมของที่ผลิตแล้ว", icon: "link", ic: "amber", tip: "ใช้กับกระบะที่สร้างเสร็จแล้วและตรวจไม่ผ่าน: โปรแกรมหาวิธีเชื่อมเหล็กจากสต็อกเสริมเข้าไป (ประกบใต้คาน เชื่อมคานคู่ แทรกคานขวาง) โดยไม่รื้อชิ้นเดิม · หางลากที่แรงกดลูกบอลไม่ผ่าน: บอกให้ตัดย้ายชุดเพลาไปตำแหน่งที่ถูก", run: () => advise("retrofit") },
        { label: "ข้อเสนอทางเลือก", icon: "sheet", ic: "blue", tip: "เมื่อยังผ่านไม่ครบ: น้ำหนักบรรทุกพิกัดที่แนะนำ ลดจากเดิมเท่าไร และเกณฑ์ที่ต้องขอปรับ — สำหรับเสนอผู้บริหารและปรึกษาลูกค้า (พิมพ์ใบเสนอได้)", run: () => propOpen() },
        { label: "สต็อกเหล็ก", icon: "material", ic: "steel", tip: "รายการเหล็กที่มีในสต็อก ซึ่งผู้ช่วยแก้แบบเลือกใช้ได้", run: stockOpen },
        { label: "ตรวจซ้ำ CalculiX", icon: "report", ic: "green", tip: "ให้ตัวแก้ CalculiX (ตัวเดียวกับที่ PrePoMax ใช้) แก้โมเดลเดียวกันแล้วเทียบผล", run: ccxCheck }] },
      { name: "ผลลัพธ์", btns: [
        { label: "เทียบเกณฑ์ %", icon: "matrix", ic: "green", tip: "สีเขียว-เหลือง-แดง: ความเค้นเทียบเกณฑ์ออกแบบ (ความเค้นที่ยอมให้ = จุดคราก ÷ ค่าความปลอดภัย) · 100 % ยังไม่ถึงจุดคราก · สีม่วง = ผลคำนวณถึงหรือเกินจุดครากของชิ้นนั้น", run: mode("util"), on: () => st.view.mode === "util" },
        { label: "ความเค้น", icon: "stress", tip: "สีตามความเค้น (MPa) ที่น้ำหนักคูณตัวคูณแรงกระแทกของกรณีนั้น", run: mode("stress"), on: () => st.view.mode === "stress" },
        { label: "ระยะยุบ", icon: "disp", ic: "blue", tip: "สีตามระยะยุบลง (มม.) ที่น้ำหนักใช้งานจริง ไม่คูณตัวคูณ — ค่าเดียวกับตารางผล", run: mode("disp"), on: () => st.view.mode === "disp" },
        { label: "รูปทรง", icon: "none", ic: "steel", tip: "รูปทรงอย่างเดียว", run: mode("none"), on: () => st.view.mode === "none" }] },
      { name: "เอกสาร", btns: [
        { label: "รายงานคำนวณ", icon: "sheet", ic: "steel", tip: "รายงานพิมพ์ได้ของผลที่อยู่บนจอ — ถ้ายังไม่ได้บันทึก โปรแกรมบันทึกเป็นฉบับใหม่ให้ก่อนเปิด", run: report },
        { label: "เอกสารส่งผลิต", icon: "sheet", ic: "green", tip: "ชุดเอกสารส่งฝ่ายผลิตของฉบับที่บันทึกไว้: ใบสรุปผลการคำนวณ (บอกว่ารับรองแล้วหรือยัง และเหตุที่ยังใช้ผลิตไม่ได้) + รายการเหล็กโครงหลัก — ไม่ใช่ใบเบิกเหล็ก และไม่ได้ตรวจรอยเชื่อม", run: packOpen },
        { label: "ค่าที่ต้องวัดจริง", icon: "list", ic: "amber", tip: "แท็บรายการค่าที่ต้องไปวัดจากชิ้นงานและคันจริง แยกตามผู้วัด: ฝ่ายผลิต/ช่าง (ขนาดและตำแหน่งที่ยังไม่ได้กรอกหรือยังเป็นค่าตั้งต้น) · ข้อมูลรถ · ฝ่ายตรวจสอบ (วัดเทียบค่าที่โปรแกรมคาด) — พิมพ์เป็นใบวัดแยกฝ่ายได้", run: () => openDoc("featm") },
        { label: "วิเคราะห์เชิงลึก", icon: "sheet", ic: "amber", tip: "แท็บผลวิเคราะห์เชิงลึกของผลบนจอ: ความล้า · รอยเชื่อม · การโก่งเดาะ · เฟรมล่างและจุดยึดกับแชสซี · แรงพลวัต (เบรก เข้าโค้ง กระแทก) · ของบรรทุกเคลื่อนตัวตอนเท · จำลองการไหลของวัสดุ (ดั้มพ์) — เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน", run: () => openDoc("feaadv") },
        { label: "ทะเบียนแบบ", icon: "list", ic: "steel", tip: "แบบที่วิเคราะห์และบันทึกไว้ทั้งหมด", run: () => { loadModels().then(() => openDoc("feamodels")); } },
        { label: "ส่งออกงาน", icon: "export", ic: "green", tip: "ส่งออกแบบบนจอเป็นไฟล์เดียว (.rrsjob.json) เพื่อส่งให้เครื่องอื่นเปิดต่อ — มีค่าของแบบเท่านั้น ไม่มีผลคำนวณ ภาพแบบ ZW3D และรูปถ่าย", run: jobExport },
        { label: "นำเข้างาน", icon: "import", ic: "steel", tip: "เปิดไฟล์งาน (.rrsjob.json) ที่ส่งออกจากเครื่องอื่น — โปรแกรมตรวจค่าแล้วเปิดในฟอร์ม ยังไม่บันทึกจนกว่าจะกด บันทึกผล", run: jobImportPick },
        { label: "คู่มือ", icon: "help", ic: "blue", tip: "วิธีใช้ วิธีอ่านผล และสิ่งที่โปรแกรมไม่ได้ตรวจ (F1)", run: () => openHelp() }] },
    ],
  };

  /* ------------------------- อ่านค่าที่พิมพ์ในฟอร์ม -------------------------
   * ค่าที่อ่านไม่ออกต้องแจ้งที่ช่องนั้น ห้ามเดาแล้วคำนวณต่อ: "2,5" เคยถูกอ่านเป็น 25 และช่องว่างเคยถูกใช้ค่าเดิมแบบเงียบ ๆ */
  const TH_DIGIT = "๐๑๒๓๔๕๖๗๘๙";
  const ascii = t => String(t ?? "").replace(/[๐-๙]/g, d => TH_DIGIT.indexOf(d)).replace(/[\u00a0\u202f]/g, " ").replace(/[−–]/g, "-").replace(/，/g, ",").trim();
  const PLAIN = /^[-+]?(\d+\.?\d*|\.\d+)$/;
  function pnum(text) {
    const t = ascii(text).replace(/\s+/g, "");
    if (t === "") return { empty: true };
    if (PLAIN.test(t)) return { v: parseFloat(t) };
    if (/^[-+]?\d{1,3}(,\d{3})+(\.\d+)?$/.test(t)) return { v: parseFloat(t.replace(/,/g, "")) };      // 1,800 = หนึ่งพันแปดร้อย
    if (/^[-+]?\d+,\d+$/.test(t)) return { err: `"${ascii(text)}" อ่านไม่ได้ — ทศนิยมใช้จุด เช่น ${t.replace(",", ".")}` };
    return { err: `"${ascii(text)}" ไม่ใช่ตัวเลข` };
  }
  /* รายการตัวเลข คั่นด้วยเว้นวรรคหรือจุลภาค · "27, 783, 1,675" อ่านเป็น 27 · 783 · 1675
   * จุลภาคในตัวเลขนับเป็นหลักพันเมื่อค่าที่ได้ไม่เกิน max (เช่น ความยาวพื้น) ไม่อย่างนั้นถือเป็นตัวคั่น */
  function plist(text, max = Infinity) {
    const out = [], bad = [];
    for (const raw of ascii(text).split(/[\s;]+/)) {
      const tok = raw.replace(/^,+|,+$/g, "");
      if (!tok) continue;
      const th = /^[-+]?\d{1,3}(,\d{3})+(\.\d+)?$/.test(tok) ? parseFloat(tok.replace(/,/g, "")) : NaN;
      if (isFinite(th) && Math.abs(th) <= max) { out.push(th); continue; }
      for (const q of tok.split(",")) { if (q === "") continue; if (PLAIN.test(q)) out.push(parseFloat(q)); else bad.push(q); }
    }
    return bad.length ? { err: `"${bad[0]}" ไม่ใช่ตัวเลข` } : { v: out };
  }
  const LIST = {            // ช่องรายการ: [หน่วยนับ, ต้องเรียงจากหน้าไปท้าย, ค่ามากสุดที่เป็นไปได้มาจากช่องใด]
    "cross.x": ["ตำแหน่ง", true, "L"], "lower.x": ["ตำแหน่ง", true, "L"], "mounts.x": ["ตำแหน่ง", true, "L"], "lift.cyl_y": ["ตำแหน่ง", false, "W"],
    "tow.brace_x": ["ตำแหน่ง", true, "L"], "tow.clamp_x": ["ตำแหน่ง", true, "L"],
  };
  function readList(el, body) {
    const [word, asc, lim] = LIST[el.dataset.p] || ["ค่า", false, ""];
    const mx = lim ? pnum(($(`[data-p="${lim}"]`, body) || {}).value).v || st.spec[lim] : Infinity;
    const r = plist(el.value, mx || Infinity);
    if (r.err) return r;
    if (asc && r.v.some((v, i) => i && v <= r.v[i - 1]))
      return { err: `อ่านได้ ${r.v.map(n0).join(" · ")} ซึ่งไม่เรียงจากหน้าไปท้าย — พิมพ์ตัวเลขคั่นด้วยเว้นวรรค และไม่ใส่จุลภาคในเลขหลักพัน` };
    return { v: r.v, echo: r.v.length ? `อ่านได้ ${r.v.length} ${word}: ${r.v.map(n0).join(" · ")}` : "" };
  }
  function fldMsg(el, msg) {
    const host = el.closest(".fld") || el.parentElement;
    let out = $(".fld-err", host);
    el.classList.toggle("bad", !!msg);
    if (!msg) { if (out) out.remove(); return; }
    if (!out) { out = document.createElement("small"); out.className = "fld-err"; host.appendChild(out); }
    out.textContent = msg;
  }
  // ดั้มพ์ (รุ่น 2.36): คานขวางเพิ่มเฉพาะตัว — ช่วงที่คานกิน · ชุดยก
  const SPAN_WORD = { full: "เต็ม", in: "ใน", out: "ยื่น" };
  const SPAN_TXT = { full: "เต็มความกว้างพื้น", in: "ระหว่างคานยาว", out: "คานยื่นจากคานยาวถึงขอบพื้น ซ้าย-ขวา" };
  const LIFT_TYPE = { cyl: "กระบอกดันตรง", scissor: "ชุดยกแบบกรรไกร/คานงัดใต้พื้น" };
  const specSig = o => JSON.stringify(o, (k, v) => (v === null || v === "" || (k === "structural" && v === true) || (k === "mesh_asked") || (Array.isArray(v) && !v.length) ? undefined : v));

  // รุ่น 2.57: ตัวเลือกของคลังชุดยก/คลังกระบอก · own = แบบนี้มีชุดยกฝังอยู่ (อาจไม่มีในคลังของเครื่องนี้ เช่น งานที่นำเข้าจากเครื่องอื่น)
  const libRows = kind => ((st.lib || {})[kind === "kit" ? "kits" : "cyls"]) || [];
  const libLabel = (kind, it) => kind === "kit"
    ? `${it.name} · แขนล่าง ${n0((it.kit || {}).low)} · แผ่นแขนบน ${n0((it.kit || {}).ac)} มม.${it.rated_kg ? ` · พิกัด ${n0(it.rated_kg)} กก.` : ""}`
    : `${it.name}${it.bore ? ` · Ø${n0(it.bore)}${it.rod ? `/${n0(it.rod)}` : ""}` : ""}${it.min != null ? ` · หดสุด ${n0(it.min)}` : ""}${it.stroke != null ? ` · ชัก ${n0(it.stroke)}` : ""}`;
  function libOpts(kind, cur, own = false) {
    const rows = libRows(kind), has = !!cur && rows.some(it => it.name === cur);
    return `<option value="">${kind === "kit" ? "— ไม่ใช้ชุดยกจากคลัง (กรอกตำแหน่งสลักเองทุกจุด) —" : rows.length ? "— เลือกกระบอกจากคลัง —" : "— คลังกระบอกยังว่าง —"}</option>`
      + (own && !has ? `<option value="__own__" selected>${esc(cur || "ชุดยกไม่มีชื่อ")} (อยู่ในแบบนี้ · ไม่มีในคลังของเครื่องนี้)</option>` : "")
      + rows.map(it => `<option value="${esc(it.name)}" ${it.name === cur ? "selected" : ""}>${esc(libLabel(kind, it))}</option>`).join("");
  }

  /* ------------------------------ ฟอร์ม ------------------------------ */
  function form() {
    const s = st.spec, k = s.kind;
    // ช่องตัวเลขเป็นช่องข้อความ: ช่องชนิด number ทิ้งค่าที่พิมพ์ผิด (เช่น 2,5) เป็นช่องว่างโดยไม่บอก จึงตรวจเองแล้วแจ้งที่ช่อง
    const N = (p, unit = "") => `<div class="unit"><input type="text" inputmode="decimal" autocomplete="off" class="mono" data-p="${p}" data-t="num" value="${gp(s, p) ?? ""}">${unit ? `<span>${unit}</span>` : ""}</div>`;
    const T = (p, ph = "") => `<input type="text" data-p="${p}" data-t="txt" value="${esc(gp(s, p) ?? "")}" placeholder="${esc(ph)}">`;
    const X = (p, ph = "box 100x50x3.2") => `<div class="secf"><div class="sec-row"><input type="text" data-p="${p}" data-t="sec" value="${esc(gp(s, p) ?? "")}" placeholder="${esc(ph)}"><button type="button" class="btn sm ghost" data-secpick title="เลือกจากเหล็กในสต็อก หรือกรอกขนาดทีละช่อง">เลือก…</button></div><small class="sec-hint" data-hint="${p}"></small><div class="sec-pick" hidden></div></div>`;
    const Ls = (p, unit = "mm") => `<div><div class="unit"><input type="text" autocomplete="off" class="mono" data-p="${p}" data-t="list" value="${esc((gp(s, p) || []).join("  "))}"><span>${unit}</span></div><small class="sec-hint" data-echo="${p}"></small></div>`;
    // วัสดุ: เหล็กที่โรงงานมีอยู่ขึ้นก่อน เกรดอื่นแยกกลุ่มและบอกชัดว่าต้องสั่งพิเศษ (เลือกเกรดสูงแล้ว "ผ่าน" ใช้ไม่ได้ถ้าผลิตด้วยเหล็กในสต็อก)
    const M = p => {
      const cur = gp(s, p) || "SS400", names = Object.keys(st.mats);
      const o = m => `<option ${m === cur ? "selected" : ""} value="${esc(m)}">${esc(m)} · ${st.mats[m] ? st.mats[m].fy : "?"} MPa</option>`;
      const inS = names.filter(m => st.grades.includes(m)), out = names.filter(m => !st.grades.includes(m));
      if (!names.includes(cur)) out.unshift(cur);
      return `<select data-p="${p}" data-t="txt" data-mat><optgroup label="เหล็กในสต็อก">${inS.map(o).join("")}</optgroup>
        ${out.length ? `<optgroup label="ไม่มีในสต็อก — ต้องสั่งพิเศษ">${out.map(o).join("")}</optgroup>` : ""}</select>`;
    };
    const B = (p, lab, dflt = true) => `<label class="chk"><input type="checkbox" data-p="${p}" data-t="bool" ${(gp(s, p) ?? dflt) ? "checked" : ""}> ${lab}</label>`;
    const has = p => { const v = gp(s, p); return v != null && typeof v === "object"; };
    // วางน้ำหนักส่วนที่ไม่อยู่ในโมเดลที่ไหน (2.12): ผนัง/ตู้/ฝา อยู่รอบขอบ ไม่ได้แผ่ทั่วพื้น
    const XA = (p, dflt) => { const cur = gp(s, p) || dflt;
      return `<select data-p="${p}" data-t="txt">${Object.entries(EXTRA_AT).map(([k, t]) => `<option value="${k}" ${k === cur ? "selected" : ""}>${esc(t)}</option>`).join("")}</select>`; };
    const XI = () => `<div class="fld full"><textarea rows="2" data-extras placeholder="เช่น 80  4800  6000  ท้าย">${(s.extra_items || []).map(it =>
      [it.kg, it.x0 ?? "", it.x1 ?? "", EXTRA_WORD[it.at || "floor"] || it.at].join("  ").replace(/\s+/g, "  ")).join("\n")}</textarea>
      <small>บรรทัดละรายการ: กก. · ระยะเริ่ม · ระยะสิ้นสุด (ห่างจากหน้า มม.) · วางที่ ${Object.values(EXTRA_WORD).join("/")} — เช่น ประตูท้าย 80 กก. ที่ 4800–6000 ขอบท้าย</small></div>`;
    const opt = (p, lab) => `<label class="chk"><input type="checkbox" data-opt="${p}" ${has(p) ? "checked" : ""}> ${lab}</label>`;

    const asm = (s.assumed || []).filter(a => a && a.t);
    let h = asm.length ? `<div class="warnbar assume-bar"><b>ช่องพื้นเหลือง ${asm.length} เรื่อง เป็นค่าตั้งต้นที่โปรแกรมใส่ให้</b> ไม่ได้อ่านจากแบบ — แก้ให้ตรงของจริง
        <ul>${asm.map(a => `<li>${esc(a.t)}</li>`).join("")}</ul>
        <label class="chk"><input type="checkbox" data-assumed-ok> ตรวจแล้ว ค่าในช่องพื้นเหลืองถูกต้องตามของจริงทุกช่อง</label></div>` : "";
    h += sec("ทั่วไป",
      fld("ชื่อแบบ", T("name"))
      + fld("ลูกค้า (ขึ้นในรายงาน)", T("customer", "เว้นว่างได้")) + fld("เลขที่งาน / SO", T("so_no", "เว้นว่างได้"))
      + fld("ผู้คำนวณ", T("by", "ชื่อผู้กรอกและตรวจค่า"))
      + fld("สถานะงาน", `<select data-p="stage" data-t="txt"><option value="">— ยังไม่ระบุ —</option>${Object.entries(STAGE).map(([k_, t_]) => `<option value="${k_}" ${s.stage === k_ ? "selected" : ""}>${t_}</option>`).join("")}</select>`)
      + fld("ความยาวพื้น", N("L", "mm", 10)) + fld("ความกว้างพื้น", N("W", "mm", 10))
      + fld("น้ำหนักบรรทุกพิกัด", N("payload_kg", "kg", 50))
      + (k !== "trailer" ? fld("น้ำหนักส่วนที่ไม่อยู่ในโมเดล", N("extra_kg", "kg", 10)) + fld("วางน้ำหนักนี้ที่", XA("extra_at", k === "dump" ? "floor" : "ring"))
        + fld("น้ำหนักเพิ่มเฉพาะช่วง (ไม่บังคับ)", XI(), "full") : "")
      + fld("ตัวคูณแรงกระแทกขณะวิ่ง", N("df", "", 0.1))
      + (k === "dump" ? fld("ตัวคูณตอนเริ่มยก", N("df_lift", "", 0.1)) : "")
      + fld("ขนาด Mesh (รับ 20–200 · ใช้ตัดสินแบบ: ไม่เกิน 75)", N("mesh", "mm", 5)));
    const wv = gp(s, "floor.weld") || "continuous", wmode = typeof wv === "object" ? "pitch" : wv;
    const WELD = `<div class="unit"><select data-weld>${[["continuous", "เชื่อมตลอดแนวคาน"], ["pitch", "เชื่อมเป็นช่วง ๆ ทุก …"], ["none", "วางเฉย ๆ ไม่ได้เชื่อม"]].map(([k_, t_]) =>
      `<option value="${k_}" ${k_ === wmode ? "selected" : ""}>${t_}</option>`).join("")}</select>
      <input type="text" inputmode="decimal" class="mono" data-weld-pitch value="${typeof wv === "object" ? wv.pitch : ""}" placeholder="ระยะ" ${wmode === "pitch" ? "" : "hidden"}><span>${wmode === "pitch" ? "mm" : ""}</span></div>`;
    h += sec("แผ่นพื้น",
      fld("ความหนา", N("floor.t", "mm", 0.1)) + fld("วัสดุ", M("floor.mat"))
      + fld("แผ่นพื้นกับคานใต้พื้น", WELD)
      + fld("", B("floor.structural", "เชื่อมติดโครง (ช่วยรับแรงดัด)"), "full")
      + `<p class="cmd-note">ดูจากแบบหรือของจริงว่าแผ่นพื้นเชื่อมกับคานอย่างไร — เชื่อมเป็นช่วง/ไม่เชื่อม คานขวางรับแรงมากขึ้น (ทุกจุดที่คานตัดกันนับว่าเชื่อมเสมอ) · ไม่ติ๊ก "เชื่อมติดโครง" = แผ่นพื้นไม่ช่วยรับแรงดัดเลย</p>`);
    h += sec("คานขวาง / กระดูกรองพื้น",
      fld("หน้าตัด", X("cross.sec", "hat 60x60x3")) + fld("วัสดุ", M("cross.mat"))
      + fld("ตำแหน่งคานขวางแต่ละตัว (ห่างจากหน้า)", Ls("cross.x"), "full")
      + fld("ระยะห่างเท่ากัน", N("cross.pitch", "mm")) + fld("ตัวแรกห่างจากหน้า", N("cross.first", "mm"))
      + `<p class="cmd-note" data-crossnote>มีรายการตำแหน่ง = วางคานตามรายการ · เว้นรายการว่าง หรือแก้ "ระยะห่างเท่ากัน" = วางคานห่างเท่ากันตลอดพื้น</p>`);
    h += sec("คานยาว",
      fld("หน้าตัด", X("rails.sec")) + fld("วัสดุ", M("rails.mat"))
      + fld("ระยะห่างสองเส้น", N("rails.spacing", "mm", 10))
      + fld("คานยาวเริ่มที่ (ห่างจากหน้าพื้น)", `<div class="unit"><input type="text" inputmode="decimal" autocomplete="off" class="mono" data-p="rails.x0" data-t="num" value="${gp(s, "rails.x0") ?? ""}" placeholder="ว่าง = หน้าพื้น"><span>mm</span></div>`)
      + fld("คานยาวสิ้นสุดที่ (ห่างจากหน้าพื้น)", `<div class="unit"><input type="text" inputmode="decimal" autocomplete="off" class="mono" data-p="rails.x1" data-t="num" value="${gp(s, "rails.x1") ?? ""}" placeholder="ว่าง = ท้ายพื้น"><span>mm</span></div>`)
      + fld("", B("rails.stacked", "คานขวางวางบนคานยาว (ไม่ติ๊ก = ระดับเดียวกัน)"), "full")
      + `<p class="cmd-note" data-railspan>จุดเริ่ม/สิ้นสุดเว้นว่าง = คานยาวตลอดความยาวพื้น · กรอกเมื่อคานยาวสั้นกว่าพื้น (พื้นยื่นเลยคานยาวด้านหน้าหรือท้าย) — จุดยึด ฐานรอง บานพับ จุดยก และชุดเพลาของหางลากต้องอยู่ในช่วงคานยาว</p>`);
    h += sec("คานกลางใต้พื้น และคานขอบพื้น",
      fld("คานกลางตามยาว (ว่าง = ไม่มี)", X("spine.sec", "hat 76x86x1.5")) + fld("วัสดุคานกลาง", M("spine.mat"))
      + fld("คานขอบข้าง (ว่าง = ไม่มี)", X("edge.sec", "channel 75x40x3"))
      + fld("คานปิดหัว", X("edge.front", "ว่าง = เหมือนขอบข้าง")) + fld("คานปิดท้าย", X("edge.rear", "ว่าง = เหมือนขอบข้าง"))
      + fld("วัสดุคานขอบ", M("edge.mat"))
      + fld("คานยาวคู่ในใต้พื้น (ว่าง = ไม่มี)", X("inner.sec", "box 100x50x3")) + fld("คู่ในห่างกัน", N("inner.spacing", "mm"))
      + fld("คานขวางล่าง ระดับคานยาว (ว่าง = ไม่มี)", X("lower.sec", "box 100x50x2.3"))
      + fld("ตำแหน่งคานขวางล่าง (ห่างจากหน้า)", Ls("lower.x"), "full")
      + `<p class="cmd-note">คานยาวคู่ใน = คานตามยาวซ้าย-ขวาของคานกลาง แนบใต้พื้น · คานขวางล่าง = คานขวางที่สอดระหว่างคานยาวหลักสองเส้น รับคานคู่ในจากด้านล่าง (ใช้เมื่อคานขวางบนวางบนคานยาว)
        ${s.lower && s.lower.secs ? `<br><b>จากแบบที่นำเข้า คานขวางล่างแต่ละตัวมีขนาดต่างกัน:</b> ${esc([...new Set(s.lower.secs)].join(" · "))} — โปรแกรมใช้ขนาดรายตัว · ถ้าแก้หน้าตัดหรือตำแหน่งในฟอร์มนี้ จะใช้ขนาดเดียวทุกตัว` : ""}</p>`, !!(s.inner || s.lower));
    if (k === "dump") {
      const more = (s.cross && s.cross.more) || [], ribs = s.ribs || [];
      h += sec("โครงใต้พื้นของกระบะดั้มพ์: คานขวางเฉพาะตัว · กระดูกพื้นตามยาว · เฟรมล่าง",
        fld("", B("cross.between_rails", "คานขวางชุดหลักอยู่ระหว่างคานยาวเท่านั้น (ไม่ยื่นถึงขอบพื้น)", false), "full")
        + fld("คานขวางเพิ่มเฉพาะตัว / คานยื่นรับขอบพื้น", `<textarea rows="${Math.min(8, Math.max(2, more.length))}" data-more placeholder="เช่น 500  channel 85x35x2.5  ยื่น">${esc(more.map(q =>
            [q.x, q.sec, SPAN_WORD[q.span || "full"] || q.span].join("  ")).join("\n"))}</textarea>
          <small>บรรทัดละตัว: ระยะจากหน้า (มม.) · หน้าตัด · ช่วง — ${Object.entries(SPAN_WORD).map(([k2, w]) => `${w} = ${SPAN_TXT[k2]}`).join(" / ")}</small>`, "full")
        + fld("กระดูกพื้นตามยาว (ชิ้นตามยาวแนบใต้พื้นที่ไม่ใช่คานยาว เช่น คานรับชุดยก)", `<textarea rows="${Math.min(8, Math.max(2, ribs.length))}" data-ribs placeholder="เช่น channel 100x50x5  224  0  1056">${esc(ribs.map(q =>
            [q.sec, q.y, q.x0, q.x1].join("  ")).join("\n"))}</textarea>
          <small>บรรทัดละแนว: หน้าตัด · ห่างจากแนวกลางพื้น (0 = แนวกลางเส้นเดียว · มากกว่า 0 = คู่ซ้าย-ขวา) · เริ่มที่ · สิ้นสุดที่ (ห่างจากหน้า มม.)</small>`, "full")
        + fld("กระบะนั่งบนเฟรมล่าง เริ่มที่", N("sub.x0", "mm")) + fld("ถึง", N("sub.x1", "mm"))
        + `<p class="cmd-note">ส่วนนี้มาจากแบบที่นำเข้า (รุ่น 2.36) หรือกรอกเองได้ · เว้นช่วงเฟรมล่างว่าง = กระบะนั่งตลอดแนวคานยาว
          · คานยาวของเฟรมล่างและแรงที่จุดยึดกับแชสซีตอนยก ตรวจอย่างง่ายเมื่อกรอกหัวข้อ "เฟรมล่างตอนยก · เทบนพื้นเอียง" (ชิ้นส่วนชุดยก สลัก/หูบานพับ และจุดหมุนบนเฟรมล่างตรวจอย่างง่าย ดูหัวข้อ "ขนาดชิ้นส่วนของชุดยก")</p>`, !!(more.length || ribs.length || s.sub));
    }
    if (k !== "trailer") {
      h += sec("ฝาข้าง หน้าโปร ฝาท้าย",
        fld("", opt("sides", "มีฝาข้าง"), "full")
        + fld("ฝาข้าง สูง", N("sides.h", "mm", 10)) + fld("ฝาข้าง หนา", N("sides.t", "mm", 0.1))
        + fld("ขอบบนฝา", X("sides.top", "box 50x50x2.3")) + fld("เสาฝา", X("sides.post", "box 50x25x2.3"))
        + fld("ระยะเสา", N("sides.post_pitch", "mm", 50))
        + fld("", B("sides.structural", "ฝาข้างเชื่อมติดพื้น (ไม่ติ๊ก = เปิดได้ คิดแต่น้ำหนัก)"), "full")
        + (k === "dump" ? fld("ฝาข้างเปิดได้ หนักรวมสองข้าง (ว่าง = ประมาณจากขนาด)", N("sides.kg", "kg")) : "")
        + fld("", opt("front", "มีหน้าโปร"), "full")
        + fld("หน้าโปร สูง", N("front.h", "mm", 10)) + fld("หน้าโปร หนา", N("front.t", "mm", 0.1))
        + fld("ขอบบนหน้าโปร (ว่าง = ไม่มี)", X("front.top", "box 50x50x2.3"))
        + (k === "dump" ? fld("", opt("tail", "มีฝาท้าย (คิดแต่น้ำหนัก)"), "full")
          + fld("ฝาท้าย สูง", N("tail.h", "mm", 10)) + fld("ฝาท้าย หนา", N("tail.t", "mm", 0.1))
          + fld("ฝาท้าย หนัก (ว่าง = ประมาณจากขนาด)", N("tail.kg", "kg")) : ""), false);
    }
    if (k === "dump") {
      h += sec("ชุดยกดั้มพ์",
        fld("แบบชุดยก", `<select data-p="lift.type" data-t="txt">${Object.entries(LIFT_TYPE).map(([v, w]) =>
          `<option value="${v}" ${(gp(s, "lift.type") || "cyl") === v ? "selected" : ""}>${esc(w)}</option>`).join("")}</select>`)
        + fld("ชุดยกจากคลัง (ชุดยกรุ่นเดียวกันที่ติดตั้งหลายคัน — เลือกแล้วกรอกแค่ตำแหน่งติดตั้งของคันนี้)",
          `<div class="lib-row"><select data-lib-pick="kit">${libOpts("kit", (gp(s, "lift.kit") || {}).name, !!gp(s, "lift.kit"))}</select>
            <button type="button" class="btn sm ghost" data-lib-del="kit" title="ลบชุดยกที่เลือกออกจากคลังของเครื่องนี้ (แบบที่ใช้ชุดยกนี้อยู่ไม่เปลี่ยน)">ลบจากคลัง</button></div>
          <div class="lib-row"><input type="text" data-lib-name="kit" value="${esc((gp(s, "lift.kit") || {}).name || "")}" placeholder="ตั้งชื่อชุดยก เช่น ชุดยก 3 ตัน">
            <button type="button" class="btn sm" data-lib-save="kit" title="เก็บระยะสลักของชุดแขน ขนาดชิ้นส่วน และพิกัดของชุดยกคันนี้เข้าคลัง เพื่อใช้กับคันอื่น">บันทึกชุดยกของคันนี้เข้าคลัง</button></div>
          <input type="hidden" data-p="lift.kit" data-t="json" value="${esc(gp(s, "lift.kit") ? JSON.stringify(gp(s, "lift.kit")) : "")}">
          <small class="lib-note" data-lib-note="kit"></small>`, "full")
        + fld("บานพับท้าย ห่างจากหน้า", N("lift.hinge_x", "mm", 10))
        + fld("หัวกระบอก ห่างจากหน้า", N("lift.cyl_x", "mm", 10))
        + fld("ตำแหน่งกระบอกตามขวาง", Ls("lift.cyl_y"))
        + fld("คานรับหัวกระบอก", X("lift.cyl_sec"))
        + fld("มุมเอียงของตัวกระบอกตอนกระบะวางราบ (ใช้คิดแรงตอนเริ่มยก · ไม่ใช่มุมยกของกระบะ)", N("lift.cyl_angle", "° จากแนวนอน", 1))
        + fld("พิกัดน้ำหนักบรรทุกของชุดยก (เช่น ชุดยก 3 ตัน = 3000)", N("lift.rated_kg", "kg", 100))
        + fld("กระบอกรับได้ / แรงยกแนวดิ่งที่ชุดยกรับได้ (ถ้ามี)", N("lift.cyl_cap_kg", "kg", 100))
        + `<p class="cmd-note"><b>ชุดยกแบบกรรไกร/คานงัดใต้พื้น:</b> ช่อง "หัวกระบอก" = จุดที่ชุดยกดันกระบะ (เพลาตัวบนของชุดยก) · "ตำแหน่งกระบอกตามขวาง" = แนวที่แรงยกเข้าโครง (เช่น คานรับชุดยกซ้าย-ขวา)
          · "พิกัดน้ำหนักบรรทุกของชุดยก" = น้ำหนักบรรทุกที่ผู้ผลิตชุดยกบอกว่ายกได้ เทียบกับน้ำหนักบรรทุกตรง ๆ
          · "แรงยกแนวดิ่งที่ชุดยกรับได้" กรอกเมื่อผู้ผลิตให้ค่าแรงที่จุดยกมา เทียบกับแรงยกแนวดิ่งที่จุดยกตอนเริ่มยก (ไม่ใช้มุมกระบอก) เว้นว่างได้ · เว้น "คานรับหัวกระบอก" ว่างเมื่อแรงยกเข้าที่กระดูกพื้นตามยาวหรือคานยาวโดยตรง</p>`);
      // รุ่น 2.38: กลไกชุดยกแบบกรรไกร — ตำแหน่งสลักตอนกระบะวางราบ → แรงกระบอก แรงแขน แรงลงเฟรมล่างตอนเริ่มยก
      const P2 = (a, b) => `<div class="unit">${N(a)}${N(b, "mm")}</div>`;
      h += sec("กลไกชุดยกแบบกรรไกร: ตำแหน่งสลักและกระบอก (ไม่บังคับ)",
        `<div class="hsk" data-hsk></div><p class="cmd-note">กรอกตำแหน่งสลักตอนกระบะวางราบ มองจากด้านข้าง: ช่องแรก = ห่างจากขอบหน้าพื้น · ช่องหลัง = ต่ำกว่าท้องแผ่นพื้น (มม.)
          · สลักหูยกใช้ระยะจากหน้าในช่อง "หัวกระบอก ห่างจากหน้า" และบานพับใช้ช่อง "บานพับท้าย ห่างจากหน้า" ด้านบน
          · กรอกครบ = โปรแกรมคิดแรงกระบอกที่ต้องใช้ แรงในแขนล่าง แรงที่หูยก และแรงลงเฟรมล่าง ตอนเริ่มยก · เว้นว่างทั้งหมด = ไม่คิด</p>`
        + fld("สลักหูยกของกระบะ ต่ำกว่าท้องพื้น", N("lift.mech.top_d", "mm"))
        + fld("สลักบานพับท้าย ต่ำกว่าท้องพื้น", N("lift.mech.hinge_d", "mm"))
        + fld("จุดหมุนบนเฟรมล่าง (โคนกระบอก + โคนแขนล่าง)", P2("lift.mech.base_x", "lift.mech.base_d"))
        + fld("สลักหัวเข่า (แขนล่างต่อแขนบน)", P2("lift.mech.knee_x", "lift.mech.knee_d"))
        + fld("สลักปลายก้านกระบอก (บนแขนบน)", P2("lift.mech.rod_x", "lift.mech.rod_d"))
        + `<p class="cmd-note">ข้อมูลกระบอก (ลูกสูบ ก้าน ความยาวหดสุด ระยะชัก ความดัน) กรอกในหัวข้อถัดไป "กระบอกไฮดรอลิกของคันนี้"
          · กำลังของสลัก แผ่นแขนบน แขนล่าง หูยก และการชนระหว่างยก ดูหัวข้อ "ขนาดชิ้นส่วนของชุดยก"</p>`, false);
      // รุ่น 2.48: กระบอกไฮดรอลิกของคันนี้ — แต่ละคันอาจติดตั้งกระบอกต่างรุ่นกัน กรอกตามแบบของกระบอก (drawing) · ใช้วิเคราะห์ระยะชัก
      h += sec("กระบอกไฮดรอลิกของคันนี้: ลูกสูบ ก้าน ระยะชัก ความดัน (กรอกตามแบบของกระบอกที่ติดตั้ง)",
        `<div class="hsk" data-csk></div><p class="cmd-note">กรอกตามแบบของกระบอกที่ติดตั้งในคันนี้ (แต่ละคันอาจใช้กระบอกต่างรุ่นกัน) · ความยาว = ระยะศูนย์สลักโคนกระบอกถึงศูนย์สลักปลายก้าน
          (ในแบบกระบอกมักเขียน Min / Max) · <b>กรอก 2 ใน 3 ช่อง</b> ของ หดสุด · ระยะชัก · ยืดสุด โปรแกรมคิดช่องที่เหลือให้ · เว้นว่างได้ทุกช่อง</p>`
        + fld("กระบอกจากคลัง (เลือกแล้วโปรแกรมเติมช่องของกระบอกให้)",
          `<div class="lib-row"><select data-lib-pick="cyl">${libOpts("cyl", gp(s, "lift.cyl_name"))}</select>
            <button type="button" class="btn sm ghost" data-lib-del="cyl" title="ลบกระบอกที่เลือกออกจากคลังของเครื่องนี้">ลบจากคลัง</button></div>
          <small class="lib-note" data-lib-note="cyl"></small>`, "full")
        + fld("ชื่อ/รุ่นของกระบอก (แสดงในผล · ใช้เป็นชื่อในคลัง)",
          `<div class="lib-row">${T("lift.cyl_name", "เช่น Ø100 ชัก 413")}
            <button type="button" class="btn sm" data-lib-save="cyl" title="เก็บลูกสูบ ก้าน ความดัน หดสุด ระยะชัก ยืดสุด ของกระบอกนี้เข้าคลัง เพื่อใช้กับคันอื่น">บันทึกกระบอกนี้เข้าคลัง</button></div>`, "full")
        + fld("ขนาดลูกสูบกระบอก (Bore · Ø ใน)", N("lift.bore", "mm"))
        + fld("Ø ก้านกระบอก (Rod)", N("lift.cyl_rod", "mm"))
        + fld("ความดันใช้งานของชุดไฮดรอลิก (Work Pressure · 16 MPa = 160 bar)", N("lift.pressure", "bar"))
        + fld("จำนวนกระบอก", N("lift.cyl_n", "ตัว"))
        + fld("ความยาวกระบอกหดสุด (สลักถึงสลัก · Min ในแบบกระบอก)", N("lift.cyl_min", "mm"))
        + fld("ระยะชักของกระบอก (Stroke)", N("lift.cyl_stroke", "mm"))
        + fld("ความยาวกระบอกยืดสุด (สลักถึงสลัก · Max ในแบบกระบอก)", N("lift.cyl_max", "mm"))
        + fld("มุมยกที่ต้องการ (ให้โปรแกรมบอกว่ากระบอกนี้ยกถึงไหม และต้องใช้ระยะชักเท่าไร)", N("lift.tilt_want", "°"))
        + fld("มุมยกที่ตัวหยุดจำกัดไว้ (ถ้ามีโซ่/สลิงจำกัดมุม หรือวาล์วตัดยก)", N("lift.tilt_stop", "°"))
        + fld("ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้นกระบะ (ไม่กรอก = ครึ่งความสูงฝาข้าง · ใช้คิดแรงตลอดช่วงยกและน้ำหนักลงเพลาตอนเท)", N("lift.load_cg_h", "mm"))
        + fld("อัตราไหลของปั๊มไฮดรอลิก (ถ้ารู้ · ใช้ประมาณเวลายก)", N("lift.pump_lpm", "ลิตร/นาที"))
        + `<p class="cmd-note">ใส่ขนาดลูกสูบและความดัน = เทียบแรงกระบอกที่ต้องใช้กับแรงที่กระบอกดันได้ (ผ่าน/ไม่ผ่าน) · ไม่ใส่ = แสดงแรงที่ต้องใช้เป็นข้อมูล
          · ใส่ความยาวกระบอก = โปรแกรมบอกมุมยกสุด ระยะชักที่ใช้และที่เหลือ ตรวจว่ากระบอกใส่ได้ตอนกระบะวางราบ และเตือนถ้าชุดแขนถึงขีดก่อนกระบอกสุดระยะชัก
          · ผลอยู่ในหัวข้อ "วิเคราะห์ระยะชักของกระบอก" ของหน้าผล (เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสินผ่าน/ไม่ผ่าน) · ต้องกรอกตำแหน่งสลักของกลไกชุดยกด้านบนก่อน</p>`, false);
      // รุ่น 2.46: ขนาดชิ้นส่วนของชุดยก — ใช้ตรวจกำลัง (สูตรมือ) และตรวจการชนระหว่างยก · เว้นว่าง = ค่าตั้งต้นของโปรแกรม
      const NP = (p, unit, ph) => `<div class="unit"><input type="text" inputmode="decimal" autocomplete="off" class="mono" data-p="${p}" data-t="num" value="${gp(s, p) ?? ""}" placeholder="${esc(ph)}">${unit ? `<span>${unit}</span>` : ""}</div>`;
      const MP = p => `<select data-p="${p}" data-t="txt"><option value="">ค่าตั้งต้น SS400 · 245 MPa</option>${Object.keys(st.mats).filter(m => !/^AL/.test(m)).map(m =>
        `<option ${gp(s, p) === m ? "selected" : ""} value="${esc(m)}">${esc(m)} · ${st.mats[m].fy} MPa</option>`).join("")}</select>`;
      const hp = gp(s, "lift.parts") || {};
      h += sec("ขนาดชิ้นส่วนของชุดยก: สลัก แผ่นแขน แขนล่าง หูยก (ใช้ตรวจกำลังและการชนระหว่างยก)",
        `<p class="cmd-note">ใช้กับชุดยกแบบกรรไกรที่กรอกตำแหน่งสลักครบ · <b>ช่องที่เว้นว่างใช้ค่าตั้งต้นของโปรแกรม</b> (ตัวเลขสีจางในช่อง — เป็นค่าทั่วไป ไม่ใช่ของจริง)
          และผลวิเคราะห์จะบอกว่าช่องไหนยังเป็นค่าตั้งต้น · วัดจากของจริงหรือดูแบบของผู้ผลิตชุดยก</p>`
        + fld("Ø สลัก (หูยก หัวเข่า จุดหมุนบนเฟรมล่าง)", NP("lift.parts.pin_d", "mm", "40"))
        + fld("Ø สลักปลายก้านกระบอก (ว่าง = เท่าสลักอื่น)", NP("lift.parts.pin_rod_d", "mm", "เท่า Ø สลัก"))
        + fld("วัสดุสลัก", MP("lift.parts.pin_mat"))
        + fld("แผ่นแขนบน หนา (ต่อแผ่น)", NP("lift.parts.plate_t", "mm", "10"))
        + fld("จำนวนแผ่นแขนบน", NP("lift.parts.plate_n", "แผ่น", "2"))
        + fld("ระยะจากศูนย์รูสลักถึงขอบแผ่นแขนบน", NP("lift.parts.plate_e", "mm", "0.75 × Ø สลัก"))
        + fld("หน้าตัดแขนล่าง", X("lift.parts.arm_sec", "box 50x30x3.2"))
        + fld("จำนวนแขนล่าง", NP("lift.parts.arm_n", "ตัว", "2"))
        + fld("หูยกของกระบะ หนา (ต่อแผ่น)", NP("lift.parts.lug_t", "mm", "12"))
        + fld("จำนวนแผ่นหูยก", NP("lift.parts.lug_n", "แผ่น", "2"))
        + fld("หูยก กว้างตรงรูสลัก", NP("lift.parts.lug_w", "mm", "2 × Ø สลัก"))
        + fld("วัสดุแผ่นแขนบน แขนล่าง หูยก", MP("lift.parts.mat"))
        + fld("Ø นอกของเสื้อกระบอก", NP("lift.parts.cyl_od", "mm", "1.15 × Ø ลูกสูบ"))
        + fld("ความกว้างรวมของชุดยก (นอกสุดถึงนอกสุด)", NP("lift.parts.width", "mm", "400"))
        + fld("เพลาหัวเข่าเป็นเพลายาวพาดข้ามแนวกระบอก", `<select data-p="lift.parts.knee_through" data-t="txt">${[["", "ไม่ทราบ (ภาพวาดเป็นสลักสั้น · ตรวจการชนเผื่อไว้)"], ["yes", "ใช่ — กระบอกแตะเพลา = มุมยกสุดของชุดแขน"], ["no", "ไม่ใช่ — สลักสั้นข้างละตัว"]].map(([v, w]) =>
          `<option value="${v}" ${(gp(s, "lift.parts.knee_through") || "") === v ? "selected" : ""}>${w}</option>`).join("")}</select>`)
        + fld("คานขวางของเฟรมล่างใต้ชุดยก: ระยะจากหน้า (ถ้ามี)", Ls("lift.parts.sub_cross_x"))
        + fld("หน้าตัดคานขวางของเฟรมล่าง", X("lift.parts.sub_cross_sec", "box 75x45x3.2"))
        + fld("หลังคานขวางของเฟรมล่าง ต่ำกว่าท้องพื้น (ว่าง = ชิดใต้คานยาว)", NP("lift.parts.sub_cross_d", "mm", "ใต้คานยาว"))
        + `<p class="cmd-note full" data-parts-hinge><b>บานพับท้าย และจุดหมุนของชุดยกบนเฟรมล่าง</b> (รุ่น 2.60) — แรงจากชุดยกลงสองจุดนี้ · ตรวจจากแรงสูงสุดตลอดช่วงยก</p>`
        + fld("Ø สลักบานพับท้าย", NP("lift.parts.hinge_pin_d", "mm", "30"))
        + fld("จำนวนชุดบานพับท้าย (แบ่งแรงเท่ากัน)", NP("lift.parts.hinge_n", "ชุด", "2"))
        + fld("หูบานพับ หนารวมด้านที่บางกว่า (ต่อชุด)", NP("lift.parts.hinge_t", "mm", "12"))
        + fld("หูบานพับ กว้างตรงรูสลัก", NP("lift.parts.hinge_w", "mm", "2 × Ø สลักบานพับ"))
        + fld("หูจุดหมุนบนเฟรมล่าง หนา (ต่อแผ่น)", NP("lift.parts.base_t", "mm", "10"))
        + fld("จำนวนแผ่นหูจุดหมุนบนเฟรมล่าง", NP("lift.parts.base_n", "แผ่น", "2"))
        + fld("หน้าตัดคานที่รับจุดหมุนของชุดยก (ว่าง = ไม่ตรวจคานนี้)", X("lift.parts.base_sec", ""))
        + fld("ช่วงคานที่รับจุดหมุน ระหว่างจุดรองรับ (ว่าง = ระยะห่างคานยาว)", NP("lift.parts.base_span", "mm", "ระยะห่างคานยาว"))
        + `<p class="cmd-note full" data-parts-weld><b>รอยเชื่อม — ข้อมูลให้วิศวกร ไม่ใช่ผลตรวจรอยเชื่อม</b>: กรอกความยาวรวมของรอยเชื่อม = โปรแกรมบอกแรงต่อความยาว (นิวตัน/มม.)
          · กรอกความเค้นเฉือนที่ยอมให้ด้วย = บอกขนาดคอและขารอยเชื่อมฉากต่ำสุดจากแรงเฉือนเฉลี่ย · <b>ค่าที่ยอมให้ต้องให้วิศวกรกำหนด โปรแกรมไม่มีค่าตั้งต้น</b></p>`
        + fld("ความเค้นเฉือนที่ยอมให้ของรอยเชื่อม (วิศวกรกำหนด)", NP("lift.parts.weld_allow", "MPa", "ไม่มีค่าตั้งต้น"))
        + fld("ความยาวรวมรอยเชื่อม หูยกกับโครงพื้น", NP("lift.parts.lug_weld", "mm", "ไม่กรอก = ไม่แสดง"))
        + fld("ความยาวรวมรอยเชื่อม หูบานพับ (ต่อชุด)", NP("lift.parts.hinge_weld", "mm", "ไม่กรอก = ไม่แสดง"))
        + fld("ความยาวรวมรอยเชื่อม หูจุดหมุนกับเฟรมล่าง", NP("lift.parts.base_weld", "mm", "ไม่กรอก = ไม่แสดง"))
        + `<p class="cmd-note"><b>ตรวจกำลัง</b> (ตอนเริ่มยก จากแรงกระบอก แรงแขนล่าง แรงที่หูยก): สลักรับแรงเฉือนสองหน้าตัด · แรงกดที่รูสลักของแผ่นแขนบนและหูยก
          · แรงดัดของแผ่นแขนบนที่หน้าตัดผ่านรูสลักปลายก้าน · แรงดึง/อัดของแขนล่าง (อัด = เทียบแรงโก่งด้วย) · แรงดึงของหูยกที่หน้าตัดผ่านรู
          — สูตรมืออย่างง่าย เกณฑ์ของโปรแกรมเอง (จุดคราก ÷ ค่าความปลอดภัย) ไม่ได้รับรองตามมาตรฐานใด · <b>ตรวจการชน</b>: ไล่มุมยกทุก 0.5° ในภาพด้านข้าง
          เทียบกระบอก แผ่นแขนบน แขนล่าง กับท้องแผ่นพื้น คานขวาง กระดูกพื้น คานยาวที่อยู่ในแนวความกว้างของชุดยก และคานขวางของเฟรมล่างที่กรอก
          · ผลทั้งสองเป็น<b>ข้อมูลและคำเตือน ไม่รวมในผลตัดสินผ่าน/ไม่ผ่าน</b> · <b>สลัก/หูบานพับท้าย และหู/คานรับจุดหมุนบนเฟรมล่าง</b> ตรวจจากแรงสูงสุดตลอดช่วงยก (สูตรมือ เป็นข้อมูลเช่นกัน)
          · ยังไม่ได้ตรวจรอยเชื่อม (มีเฉพาะข้อมูลแรงต่อความยาว) และความล้า · คานยาวของเฟรมล่างและแรงที่จุดยึดกับแชสซี ดูหัวข้อ "เฟรมล่างตอนยก · เทบนพื้นเอียง"</p>`,
        Object.keys(hp).length > 0);
      // รุ่น 2.64: เฟรมล่างตอนยก · จุดยึดกับแชสซี · เทบนพื้นเอียงข้าง/ของเยื้องข้าง — ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน
      h += sec("เฟรมล่างตอนยก · เทบนพื้นเอียง (ไม่บังคับ)",
        `<p class="cmd-note" data-tip64>ใช้กับชุดยกแบบกรรไกรที่กรอกตำแหน่งสลักครบ · แรงจากชุดยกและบานพับลงที่<b>เฟรมล่าง</b> แล้วส่งเข้าแชสซีที่<b>จุดยึด</b>
          — กรอกหน้าตัดคานยาวของเฟรมล่างและตำแหน่งจุดยึดอย่างน้อย 2 จุด โปรแกรมจึงคิดแรงดัดของเฟรมล่างและแรงกด/แรงดึงที่จุดยึดตลอดช่วงยก</p>`
        + fld("หน้าตัดคานยาวของเฟรมล่าง ต่อข้าง (ว่าง = ไม่ตรวจเฟรมล่าง)", X("lift.sub_sec", ""))
        + fld("วัสดุคานยาวของเฟรมล่าง", MP("lift.sub_mat"))
        + fld("จุดยึดเฟรมล่างกับแชสซี: ระยะจากหน้ากระบะ (อย่างน้อย 2 จุด)", Ls("lift.sub_mounts"))
        + fld("หลังคานยาวของเฟรมล่าง ต่ำกว่าท้องพื้น (ว่าง = ชิดใต้คานยาวของกระบะ)", NP("lift.sub_top_d", "mm", "ใต้คานยาว"))
        + `<p class="cmd-note full"><b>เทบนพื้นเอียงซ้าย–ขวา และของหนักเยื้องข้าง</b> — โปรแกรมบอกว่าบานพับข้างต่ำรับแรงเพิ่มเท่าไร และน้ำหนักลงล้อข้างต่ำกี่เปอร์เซ็นต์
          (ส่วนหลังต้องกรอกระยะล้อและความสูงท้องพื้นในหัวข้อ "รถที่ติดตั้ง") · <b>ไม่ใช่การรับรองว่าเทบนพื้นเอียงได้</b></p>`
        + fld("มุมเอียงข้างของพื้นที่จะตรวจ (ว่าง = มุมตัวอย่าง 5° ไม่ใช่เกณฑ์)", NP("lift.side_slope", "°", "ตัวอย่าง 5"))
        + fld("ของบรรทุกเยื้องจากแนวกลางกระบะ (ว่าง = ไม่เยื้อง)", NP("lift.load_off_y", "mm", "0"))
        + fld("ระยะห่างของบานพับท้ายคู่นอก (ว่าง = ระยะห่างคานยาว)", NP("lift.hinge_span", "mm", "ระยะห่างคานยาว"))
        + `<p class="cmd-note">คิดแบบสถิต ชิ้นส่วนแข็ง · เฟรมล่างถือว่าถ่ายแรงลงแชสซีที่จุดยึดเท่านั้น (ค่าแรงดัดเป็นขอบบน) สองข้างแบ่งแรงเท่ากัน
          · พื้นเอียง: ถือว่าชุดยกไม่ช่วยต้านการเอียงข้าง โมเมนต์เอียงทั้งหมดลงที่บานพับ (ขอบบน) รถแข็ง ไม่คิดแหนบและยางยุบ
          · <b>ไม่ได้ตรวจ</b>กำลังของยูโบลท์/แผ่นยึด แชสซีรถ และรอยเชื่อม · ผลเป็น<b>ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน</b></p>`,
        !!(gp(s, "lift.sub_sec") || gp(s, "lift.sub_mounts") || gp(s, "lift.side_slope") != null || gp(s, "lift.load_off_y") != null || gp(s, "lift.hinge_span") != null));
      h += sec("ฐานรองกระบะเป็นจุด (ไม่บังคับ)",
        fld("ตำแหน่งฐานรอง (ห่างจากหน้า)", Ls("mounts.x"), "full")
        + fld("ความแข็งฐานรอง ต่อจุด", N("mounts.k", "N/mm", 500))
        + `<p class="cmd-note">เว้นว่าง = กระบะนั่งบนเฟรมล่างตลอดแนวคานยาว (ตั้งต้น) · ถ้ากระบะวางบนแผ่นรอง/ยางเป็นจุด ๆ ให้ใส่ตำแหน่ง — คานยาวรับแรงมากขึ้นหลายเท่า · ความแข็งเว้นว่าง = ฐานรองแข็ง</p>`, !!(s.mounts && s.mounts.x));
      h += sec("ของหนักกดเป็นจุด และวัสดุเต็มขอบ",
        fld("น้ำหนักของชิ้นเดียว", N("point.kg", "kg", 50))
        + fld("พื้นที่กด ยาว × กว้าง", `<div class="unit">${N("point.a")}${N("point.b", "mm")}</div>`)
        + fld("ความหนาแน่นวัสดุ", N("bulk.rho", "kg/m³", 50)) + fld("สัมประสิทธิ์ดันข้าง", N("bulk.k", "", 0.05))
        + `<p class="cmd-note">ช่อง "น้ำหนักของชิ้นเดียว" ใช้บอกว่าพื้นรับของชิ้นเดียวได้กี่กิโลที่จุดอ่อนสุด (กรณี "ของหนักกดเป็นจุด" — เป็นข้อมูล ไม่ใช้ตัดสินแบบ)
          · ของที่รู้ตำแหน่งวางแน่นอน ให้กรอกในหัวข้อ "ของหนักวางตามตำแหน่ง" ด้านล่าง</p>`, false);
      h += sec("ของหนักวางตามตำแหน่ง (เครื่องจักร ถัง พาเลท — ไม่บังคับ)",
        palEd(s, "ของหนักชิ้น", `มีรายการ = เพิ่มกรณีตัดสิน "วิ่งบนถนน" และ "เริ่มยก" ที่ของหนักกดตามตำแหน่งนี้ (ไม่รวมวัสดุแผ่เต็มพื้น) และภาพ 3 มิติจะเปิดกรณีนี้ให้หลังวิเคราะห์ · ไม่มีรายการ = ไม่มีกรณีนี้`),
        !!(s.pallets && s.pallets.length));
    }
    if (k === "flat") {
      h += sec("จุดยึดกับแชสซี",
        fld("ตำแหน่งจุดยึด (ห่างจากหน้า)", Ls("mounts.x"), "full")
        + fld("ความแข็งจุดยึด ต่อจุด (ไม่บังคับ)", N("mounts.k", "N/mm", 500))
        + `<p class="cmd-note">เว้นว่าง = นั่งบนคานยาวตลอดแนว · ความแข็งเว้นว่าง = จุดยึดแข็ง ไม่ยุบ (ใส่เมื่อวัดได้จากการทดสอบบรรทุก: แรงที่จุดยึด ÷ ระยะยุบระหว่างคานยาวกับแชสซี)</p>`
        + fld("", opt("chassis", "มีข้อมูลแชสซีรถ (หน้าตัดราง ฐานล้อ ตำแหน่งเพลาหลัง)"), "full")
        + fld("หน้าตัดรางแชสซี", X("chassis.sec", "channel 150x60x4"))
        + fld("ฐานล้อ", N("chassis.wheelbase", "mm", 5))
        + fld("เพลาหลัง ห่างจากหน้ากระบะ", N("chassis.rear_axle_x", "mm", 5))
        + `<p class="cmd-note">ไม่มีข้อมูลแชสซี = ตัดสินที่จุดยึดแข็ง และแสดงความเค้นคานยาวเป็นช่วง ถึงค่าที่แชสซีรถอ่อนตัว (แชสซีสมมติ) ถ้าค่าบนเกินเกณฑ์ จะขึ้นว่า "ต้องมีข้อมูลแชสซี"</p>`);
      h += sec("พาเลท/ของหนักวางตามตำแหน่ง",
        palEd(s, "พาเลทใบ", `ไม่มีรายการ = พาเลท 1.2 × 1.0 ม. จำนวน ${Math.max(0, Math.floor((s.L || 0) / 1200))} ใบ วางเรียงกลางพื้น แบ่งน้ำหนักบรรทุกเท่ากัน — กรณี "พาเลท" ใช้ตัดสินแบบ`),
        !!(s.pallets && s.pallets.length));
      h += sec("พาเลท/ของหนักชิ้นเดียว",
        fld("น้ำหนัก", N("point.kg", "kg", 50))
        + fld("ขนาดรอย ยาว × กว้าง", `<div class="unit">${N("point.a")}${N("point.b", "mm")}</div>`), false);
    }
    if (k === "trailer") {
      h += sec("ชุดลากและเพลา",
        fld("หัวลาก (ลบ = อยู่หน้าตู้)", N("tow.coupling_x", "mm", 10))
        + fld("ศูนย์ชุดเพลา (โตงเตง) ห่างจากหน้าตู้", N("tow.axle_x", "mm", 5))
        + fld("หูแหนบหน้า-หลัง ห่างศูนย์ ±", N("tow.hanger_dx", "mm", 10))
        + fld("", B("tow.equalizer", "เพลาคู่มีโตงเตง — หูแหนบยึดคานยาว 3 จุด: หูหน้า · โตงเตงที่ศูนย์ · หูหลัง (ไม่ติ๊ก = 2 จุด หน้า-หลัง)", false), "full")
        + fld("คันลาก", X("tow.drawbar")) + fld("คันลากยึดคานยาวที่", N("tow.attach_x", "mm", 50)) + fld("แขนคันลากเริ่มแนบใต้คานยาวที่ (ว่าง = แขนตรง)", N("tow.lap_x", "mm", 5))
        + fld("คานขวางใต้คานยาว รับปลายคันลาก", X("tow.cross", "ว่าง = ไม่มี"))
        + fld("", B("tow.tongue", "มีคานกลางคันลาก (จากหัวลากตรงเข้าใต้ตู้)", false), "full")
        + fld("คานขวางหน้าของโครงคันลาก (ตรงจุดที่แขนมาถึงหน้าตู้)", X("tow.cross_front", "ว่าง = ไม่มี"))
        + fld("คานกลางโครงบน วางทับคานกลางคันลาก", X("tow.center", "ว่าง = ไม่มี"))
        + fld("ค้ำระหว่างแขนคันลาก", X("tow.brace_sec", "ว่าง = ไม่มี"))
        + fld("ตำแหน่งค้ำ (หน้าตู้ = ค่าลบ)", Ls("tow.brace_x"))
        + fld("ตำแหน่งแผ่นประกบคันลากกับโครงบน (ว่าง = เชื่อมตลอดแนวที่แนบ)", Ls("tow.clamp_x"), "full")
        + fld("น้ำหนักส่วนที่ไม่อยู่ในโมเดล", N("extra_kg", "kg", 10)) + fld("วางน้ำหนักนี้ที่", XA("extra_at", "ring"))
        + fld("ล้อ เพลา แหนบ", N("unsprung_kg", "kg", 10))
        + fld("น้ำหนักเพิ่มเฉพาะช่วง (ไม่บังคับ)", XI(), "full")
        + `<p class="cmd-note">ส่วนที่ไม่อยู่ในโมเดล = ตู้ ผนัง ประตู หลังคา ไฟ ฯลฯ ใส่ตามที่วางจริง (ตั้งต้น: รอบขอบพื้น) · ล้อ เพลา แหนบ ไม่ลงบนโครง แต่นับในน้ำหนักชั่ง</p>`
        + (s.box && s.box.from_file ? `<p class="cmd-note">ตู้จากแบบ ${n0(s.box.kg)} กก. อยู่ในน้ำหนักเพิ่มเฉพาะช่วง (บรรทัด "รอบขอบ" ช่วง 0–${n0(s.L)}) ไม่ได้อยู่ในน้ำหนักส่วนที่ไม่อยู่ในโมเดล จึงไม่นับซ้ำ</p>` : ""));
      const bxOn = s.box && s.box.enabled !== false;
      h += sec("ผนังตู้ (คิดเป็นโครงสร้าง)",
        fld("", s.box ? B("box.enabled", "คิดผนังตู้สองข้างเป็นโครงสร้าง (ไม่ติ๊ก = คิดเป็นน้ำหนักอย่างเดียว)", !s.box.from_file)
                     : opt("box", "มีผนังตู้สองข้าง — คิดเป็นโครงสร้าง"), "full")
        + fld("ผนังสูง (พื้นถึงขอบบน)", N("box.h", "mm")) + fld("แผ่นผนังหนา", N("box.skin_t", "mm"))
        + fld("เสาผนัง (ว่าง = ไม่มี)", X("box.post", "box 40x40x2")) + fld("ระยะเสา", N("box.pitch", "mm"))
        + fld("ขอบบนผนัง (ว่าง = ไม่มี)", X("box.top", "box 50x50x2.3")) + fld("วัสดุ", M("box.mat"))
        + fld("คิดผนังแบบ", `<select data-p="box.skin_shear" data-t="txt">${Object.entries(BOX_SHEAR).map(([k_, t_]) =>
            `<option value="${k_}" ${k_ === (gp(s, "box.skin_shear") || "skin") ? "selected" : ""}>${esc(t_)}</option>`).join("")}</select>`, "full")
        + fld("ตัวคูณความแข็งแผ่นผนัง (0.00001–1)", N("box.skin_E_factor", ""))
        + `<p class="cmd-note">ผนังข้างยืนบนขอบพื้นสองข้าง: เสาเป็นคานตั้ง ขอบบนเป็นคานตามยาว แผ่นผนังเป็นแผ่น — น้ำหนักของผนังส่วนนี้หักออกจากรายการน้ำหนักตู้/ส่วนที่ไม่อยู่ในโมเดลให้เอง ไม่นับซ้ำ
          · ยังไม่ได้ปรับเทียบ = ตัดสินที่เสา + ขอบบน (ปลอดภัยไว้ก่อน) และแสดง<b>ขอบเขต</b>เมื่อแผ่นผนังช่วยรับเต็มที่ (ตัวคูณ 1) — ช่วงนี้ไม่ใช่คำตัดสิน
          · ตัวคูณได้จากการปรับเทียบ "ผนังตู้" กับท้ายตกที่วัดจากหางจริง ไม่ต้องกรอกเอง${s.calib && s.calib.box ? " · <b>ปรับเทียบแล้ว</b>" : ""}</p>`, !!bxOn);
      h += sec("พาเลท/ของหนักวางตามตำแหน่ง", palEd(s, "พาเลทใบ", ""));
      h += sec("ข้อกำหนดน้ำหนัก",
        fld("น้ำหนักรวมสูงสุด", N("rules.gross_max", "kg", 50)) + fld("น้ำหนักเปล่าสูงสุด", N("rules.tare_max", "kg", 50))
        + fld("แรงกดลูกบอล ต่ำสุด–สูงสุด (% ของน้ำหนักรวม · ไม่กรอก = มาตรฐาน 10–15)", `<div class="unit">${N("rules.ball_min")}${N("rules.ball_max", "%")}</div>`)
        + fld("ท้ายตกไม่เกิน", N("rules.tail_drop", "mm", 1)));
    } else {
      h += sec("รถที่ติดตั้ง (น้ำหนักลงเพลา)",
        fld("เลือกรุ่นรถ", `<select data-veh><option value="">— กรอกเอง —</option>${st.vehicles.map(v =>
          `<option value="${v.id}" ${gp(s, "vehicle.name") === v.name ? "selected" : ""}>${esc(v.name)}</option>`).join("")}</select>`)
        + fld("ชื่อรุ่น", T("vehicle.name"))
        + fld("ฐานล้อ", N("vehicle.wheelbase", "mm", 5))
        + fld("เพลาหน้า → หน้ากระบะ", N("vehicle.body_x0", "mm", 5))
        + fld("รถเปล่า ลงเพลาหน้า", N("vehicle.kerb_front", "kg", 5))
        + fld("รถเปล่า ลงเพลาหลัง", N("vehicle.kerb_rear", "kg", 5))
        + fld("GVM", N("vehicle.gvm", "kg", 50))
        + fld("พิกัดเพลาหน้า / หลัง", `<div class="unit">${N("vehicle.gawr_f")}${N("vehicle.gawr_r", "kg")}</div>`)
        + fld("คนขับ+ผู้โดยสาร", N("vehicle.crew_kg", "kg", 10))
        + fld("เฟรมล่าง+ชุดไฮดรอลิก", N("vehicle.kit_kg", "kg", 10))
        + (s.kind === "dump" ? fld("ระยะกึ่งกลางล้อซ้าย–ขวา (เพลาหลัง · ใช้คิดเสถียรภาพตอนเท)", N("vehicle.track", "mm", 5))
          + fld("ความสูงท้องพื้นกระบะจากพื้นดิน (ตอนบรรทุก)", N("vehicle.floor_h", "mm", 5))
          + fld("ความสูงจุดศูนย์ถ่วงของรถเปล่าจากพื้นดิน (ไม่รู้ = เว้นว่าง โปรแกรมสมมติ 0.7 × ความสูงท้องพื้น)", N("vehicle.cg_h", "mm", 5)) : "")
        + fld("", `<label class="chk"><input type="checkbox" data-saveveh> บันทึกเป็นข้อมูลรุ่นรถ</label>`, "full")
        + `<p class="cmd-note">กรอกฐานล้อ ระยะหน้ากระบะ และน้ำหนักรถเปล่า (จากใบชั่ง) ให้ครบ จึงจะคำนวณน้ำหนักลงเพลา</p>`, false);
    }
    // รุ่น 2.67: วิเคราะห์เชิงลึก 6 หัวข้อ (ความล้า · รอยเชื่อม · โก่งเดาะ · เฟรมล่าง · แรงพลวัต · ของบรรทุกเคลื่อนตัว) — ทุกช่องไม่บังคับ
    {
      const AP = (k, unit, ph) => `<div class="unit"><input type="text" inputmode="decimal" autocomplete="off" class="mono" data-p="adv.${k}" data-t="num" value="${gp(s, "adv." + k) ?? ""}" placeholder="${esc(ph)}">${unit ? `<span>${unit}</span>` : ""}</div>`;
      const dump = s.kind === "dump";
      h += sec("วิเคราะห์เชิงลึก: ความล้า · รอยเชื่อม · แรงพลวัต · ของเคลื่อนตัว (ไม่บังคับ)",
        `<p class="cmd-note" data-adv-form>ผลอยู่ในแท็บ <b>“วิเคราะห์เชิงลึก”</b> (ปุ่มบนแถบเครื่องมือ) — ความล้า รอยเชื่อม การโก่งเดาะ เฟรมล่าง/จุดยึด แรงพลวัต และของบรรทุกเคลื่อนตัว
          · ช่องที่เว้นว่างใช้ค่าอ้างอิงหรือตัวอย่างของโปรแกรมและบอกไว้ในผล · ทั้งหมดเป็น<b>ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน</b></p>`
        + fld("ความล้า: เที่ยวบรรทุก–ขนถ่ายต่อวัน", AP("trips_day", "เที่ยว", "ตัวอย่าง 10"))
        + fld("ความล้า: วันทำงานต่อปี", AP("days_year", "วัน", "ตัวอย่าง 300"))
        + fld("ความล้า: อายุใช้งานที่ต้องการ", AP("years", "ปี", "ตัวอย่าง 10"))
        + fld("ความล้า: ชั้นรายละเอียดของรอยต่อ (ช่วงความเค้นที่ 2 ล้านรอบ)", AP("fat", "MPa", "อ้างอิง 71"))
        + fld("รอยเชื่อม: ความเค้นเฉือนที่ยอมให้ (วิศวกรกำหนด)", AP("weld_allow", "MPa", "ไม่มีค่าตั้งต้น"))
        + fld("รอยเชื่อม: ชั้นรายละเอียดความล้าของคอรอยเชื่อม (ช่วงความเค้นที่ 2 ล้านรอบ)", AP("fat_weld", "MPa", "อ้างอิง 36"))
        + (dump ? fld("รอยเชื่อม: ขารอยเชื่อมหูยก", AP("lug_leg", "mm", ""))
          + fld("รอยเชื่อม: ขารอยเชื่อมหูบานพับ", AP("hinge_leg", "mm", ""))
          + fld("รอยเชื่อม: ขารอยเชื่อมหูจุดหมุนบนเฟรมล่าง", AP("base_leg", "mm", "")) : "")
        + fld("รอยเชื่อม: ความยาวรอยเชื่อมคานขวางกับคานยาว ต่อจุดต่อ", AP("cross_weld", "mm", ""))
        + fld("รอยเชื่อม: ขารอยเชื่อมคานขวางกับคานยาว", AP("cross_leg", "mm", ""))
        + (s.kind !== "trailer" ? fld("จุดยึดกับแชสซี: จำนวนสลักเกลียวต่อจุดยึด" + (dump ? " ต่อข้าง" : ""), AP("sub_bolt_n", "ตัว", ""))
          + fld("จุดยึดกับแชสซี: Ø สลักเกลียว", AP("sub_bolt_d", "mm", "")) : "")
        + fld("แรงพลวัต: ความหน่วงตอนเบรก", AP("brake_g", "g", "อ้างอิง 0.8"))
        + fld("แรงพลวัต: ความเร่งด้านข้างตอนเข้าโค้ง", AP("corner_g", "g", "อ้างอิง 0.5"))
        + fld("แรงพลวัต: ความสูงจุดศูนย์ถ่วงของของบรรทุกเหนือพื้น", AP("load_cg_h", "mm", dump ? "ครึ่งความสูงฝาข้าง" : "ตัวอย่าง 500"))
        + (dump ? fld("ของเคลื่อนตัว: มุมยกที่วัสดุเริ่มไหล", AP("flow_start", "°", "ตัวอย่าง 30"))
          + fld("ของเคลื่อนตัว: มุมยกที่วัสดุไหลหมด", AP("flow_end", "°", "ตัวอย่าง 45"))
          + fld("ของเคลื่อนตัว: ของติดค้างไม่ไหลออก", AP("stick_pct", "%", "0"))
          + fld("จำลองการไหล: เวลายกกระบะจากวางราบถึงมุมยกสุด", AP("lift_s", "วินาที", "ตัวอย่าง 20")) : "")
        + `<p class="cmd-note">ชั้นรายละเอียดความล้า 71 MPa (ชิ้นส่วน) และ 36 MPa (คอรอยเชื่อม) = ค่าอ้างอิงยืมจาก EN 1993-1-9 · ความเร่ง 0.8 g / 0.5 g = ค่าอ้างอิงยืมจากแนวปฏิบัติการผูกรัดสินค้า EN 12195-1
          (ไม่ได้รับรองตามมาตรฐาน) · โปรแกรมไม่มีค่าที่ยอมให้ของรอยเชื่อมและสลักเกลียวเป็นค่าตั้งต้น · สูตรมืออย่างง่าย ให้วิศวกรเป็นผู้ตัดสิน</p>`,
        !!(s.adv && Object.keys(s.adv).length));
    }
    h += sec("เกณฑ์ตัดสิน",
      fld("ค่าความปลอดภัยเทียบกำลังคราก", N("limits.sf", "", 0.1))
      + fld("แผ่นพื้นยุบ ช่วง /", N("limits.floor_ratio", "", 10))
      + fld("คานแอ่น ช่วง /", N("limits.beam_ratio", "", 10))
      + fld("ปลายยื่นตก ระยะยื่น /", N("limits.cantilever_ratio", "", 5)), false);
    return h + `<p class="cmd-note" style="padding:0 10px 10px"><b>ช่องหน้าตัดเหล็ก:</b> กด <b>เลือก…</b> ข้างช่อง เพื่อเลือกขนาดที่มีในสต็อก หรือเลือกชนิดเหล็กแล้วกรอกขนาดทีละช่อง
      โปรแกรมเขียนรหัสให้เอง และบอกใต้ช่องว่าเป็นเหล็กอะไร มีในสต็อกหรือไม่ · พิมพ์รหัสเองก็ได้ รูปแบบ <code>ชนิด ขนาด</code> เช่น
      <code>box 100x50x3.2</code> · <code>c 180x70x20x3</code> · <code>channel 100x50x5</code> ·
      <code>hat 60x60x3</code> · <code>flat 50x6</code> · <code>angle 50x50x4</code> · เติม <code>@90</code> = วางนอน · <code>@180</code> = คว่ำ (ตัวยูปากลง) · <code>@m</code> = กลับด้าน (รางหรือฉากที่หันปาก/ขานอนออกนอกกระบะ)
      · เหล็กกล่องคิดมุมโค้งรัศมีนอก 2 เท่าความหนาให้เอง ถ้าวัดได้ต่างให้เติม <code>r6</code> (มุมนอก 6 มม.) หรือ <code>r0</code> = มุมฉาก
      · สองชิ้นเชื่อมคู่กัน: <code>box 100x50x3 + box 75x38x3 ^62.5 >44</code> (^ = ชิ้นที่สองสูงกว่า, > = เยื้องข้าง มม.)</p>`;
  }

  /* อ่านฟอร์ม → { s: ค่าทั้งแบบ, errs: [[ช่อง, ข้อความ]] } · มีข้อผิดพลาดแม้ช่องเดียว = ไม่วิเคราะห์ */
  function collect(body) {
    const s = JSON.parse(JSON.stringify(st.spec)), errs = [], off = new Set();
    $$("[data-opt]", body).forEach(el => {
      const p = el.dataset.opt;
      if (!el.checked) { setp(s, p, null); off.add(p); }
      else if (gp(s, p) == null) setp(s, p, {});
    });
    let pitchEmpty = null;
    $$("[data-p]", body).forEach(el => {
      const p = el.dataset.p, t = el.dataset.t, root = p.split(".")[0];
      if (off.has(root)) return;                                  // ส่วนที่ปิดไว้
      if (t === "num") {
        const r = pnum(el.value);
        if (r.err) { errs.push([el, r.err]); return; }
        if (r.empty) {
          if (p.startsWith("lift.mech.") || p.startsWith("lift.parts.") || p === "lift.bore" || p === "lift.pressure" || p === "lift.cyl_n" || p === "lift.cyl_min" || p === "lift.cyl_max" || p === "lift.cyl_stroke" || p === "lift.cyl_rod" || p === "lift.tilt_want" || p === "lift.pump_lpm" || p === "lift.tilt_stop" || p === "lift.rated_kg" || p === "lift.cyl_cap_kg" || p === "lift.side_slope" || p === "lift.load_off_y" || p === "lift.hinge_span" || p === "lift.sub_top_d" || p === "lift.load_cg_h" || p === "tow.lap_x") setp(s, p, null);
          else if (root === "adv") { if (gp(s, p) != null) setp(s, p, null); }   // รุ่น 2.67: ว่าง = ค่าอ้างอิง/ตัวอย่างของโปรแกรม
          else if (root === "vehicle" || p === "mounts.k" || root === "chassis" || root === "sub" || p === "sides.kg" || p === "tail.kg") setp(s, p, null);
          else if (p === "cross.pitch") pitchEmpty = el;
          else if (root === "box") setp(s, p, null);                // ว่าง = ค่าตั้งต้น
          else if (p === "rails.x0" || p === "rails.x1") setp(s, p, null);   // รุ่น 2.71: ว่าง = คานยาวตลอดความยาวพื้น
          else if (p === "rules.ball_min" || p === "rules.ball_max") setp(s, p, null);   // ว่าง = มาตรฐาน 10 / 15 % (2.14)
          else if (gp(st.spec, p) != null && p !== "cross.first") errs.push([el, "ช่องนี้ว่าง — ใส่ตัวเลข"]);
          return;
        }
        setp(s, p, r.v);
      } else if (t === "bool") setp(s, p, el.checked);
      else if (t === "json") {                                    // รุ่น 2.57: ชุดยกจากคลัง (lift.kit) เก็บเป็นก้อนในช่องซ่อน
        let v = null;
        if (el.value.trim()) {
          try { v = JSON.parse(el.value); }
          catch (e) { errs.push([$('[data-lib-pick="kit"]', body) || el, "ข้อมูลชุดยกจากคลังเสีย — เลือกชุดยกจากคลังใหม่"]); return; }
        }
        setp(s, p, v);
      } else if (t === "list") {
        const r = readList(el, body);
        if (r.err) { errs.push([el, r.err]); return; }
        setp(s, p, r.v.length ? r.v : null);
      } else if (t === "sec") {
        if (el.value.trim() === "") {
          if (p === "spine.sec") s.spine = null;
          else if (p === "chassis.sec") setp(s, p, null);
          else if (p.startsWith("lift.parts.") || p === "lift.sub_sec") setp(s, p, null);
          else if (["edge.sec", "edge.front", "edge.rear", "lift.cyl_sec", "tow.cross", "tow.cross_front", "tow.center", "tow.brace_sec", "front.top", "inner.sec", "lower.sec"].includes(p) || p.startsWith("sides.")) setp(s, p, null);
          else if (root === "box") { if (gp(st.spec, p) !== undefined) setp(s, p, null); }   // ผนังตู้ใหม่ เว้นว่าง = ค่าตั้งต้น · ลบหน้าตัดเดิม = ไม่มี
          else if (gp(st.spec, p) != null) errs.push([el, "ช่องนี้ว่าง — ใส่หน้าตัด เช่น box 100x50x3.2"]);
          return;
        }
        setp(s, p, el.value.trim());
      } else if (["customer", "so_no", "by", "stage"].includes(p)) { const v = el.value.trim(); if (v) s[p] = v; else delete s[p]; }
      else setp(s, p, el.value);
    });
    if (pitchEmpty && !(s.cross.x && s.cross.x.length)) errs.push([pitchEmpty, "ใส่ระยะห่างคานขวาง หรือกรอกรายการตำแหน่งด้านบน"]);
    const xi = $("[data-extras]", body);
    if (xi) {
      const rows = [], bad = [], W2K = Object.fromEntries(Object.entries(EXTRA_WORD).map(([k, w]) => [w, k]));
      xi.value.split("\n").forEach((line, i) => {
        const w = line.trim().split(/\s+/).filter(Boolean);
        if (!w.length) return;
        const at = w.length > 3 ? (W2K[w[3]] || (EXTRA_AT[w[3]] ? w[3] : null)) : "floor";
        const r = plist(w.slice(0, 3).join(" "));
        if (r.err || r.v.length !== 3 || !at || w.length > 4) bad.push(`บรรทัด ${i + 1}: ${r.err || (!at ? `ไม่รู้จักตำแหน่ง "${w[3]}"` : `อ่านได้ ${w.length} ค่า`)}`);
        else {
          const it = { kg: r.v[0], x0: r.v[1], x1: r.v[2], at }, old = (st.spec.extra_items || [])[rows.length];
          // รายการเดิมที่ไม่ได้แก้ (เช่น น้ำหนักตู้จากแบบ) คงชื่อรายการและที่มาไว้ — ใช้ในตารางน้ำหนักและขั้นคิดผนังตู้
          if (old && +old.kg === it.kg && +(old.x0 ?? NaN) === it.x0 && +(old.x1 ?? NaN) === it.x1 && (old.at || "floor") === at)
            for (const k of ["label", "src"]) if (old[k] != null) it[k] = old[k];
          rows.push(it);
        }
      });
      if (bad.length) errs.push([xi, `${bad.join(" · ")} — บรรทัดละ: กก. · ระยะเริ่ม · ระยะสิ้นสุด · วางที่ (${Object.values(EXTRA_WORD).join("/")})`]);
      else s.extra_items = rows;
    }
    const mo = $("[data-more]", body);
    if (mo && s.cross) {
      const rows = [], bad = [], W2S = Object.fromEntries(Object.entries(SPAN_WORD).map(([k2, w]) => [w, k2]));
      mo.value.split("\n").forEach((line, i) => {
        const w = line.trim().split(/\s+/).filter(Boolean);
        if (!w.length) return;
        const x = pnum(w[0]), last = w[w.length - 1], span = W2S[last] || (SPAN_WORD[last] ? last : null);
        const secTxt = w.slice(1, span ? -1 : undefined).join(" ");
        if (x.err || x.empty || !secTxt) bad.push(`บรรทัด ${i + 1}: ${x.err || (!secTxt ? "ไม่มีหน้าตัด" : "ไม่มีระยะ")}`);
        else if (!span && w.length >= 4 && !/\d/.test(last)) bad.push(`บรรทัด ${i + 1}: ไม่รู้จักช่วง "${last}"`);
        else {
          const it = { x: x.v, sec: secTxt, span: span || "full" }, old = ((st.spec.cross || {}).more || [])[rows.length];
          if (old && old.mat != null && +old.x === it.x) it.mat = old.mat;
          rows.push(it);
        }
      });
      if (bad.length) errs.push([mo, `${bad.join(" · ")} — บรรทัดละ: ระยะจากหน้า · หน้าตัด · ช่วง (${Object.values(SPAN_WORD).join("/")})`]);
      else s.cross.more = rows.length ? rows : null;
    }
    const rbx = $("[data-ribs]", body);
    if (rbx) {
      const rows = [], bad = [];
      rbx.value.split("\n").forEach((line, i) => {
        const w = line.trim().split(/\s+/).filter(Boolean);
        if (!w.length) return;
        const r = w.length >= 4 ? plist(w.slice(-3).join(" ")) : { err: "ต้องมี หน้าตัด · ระยะจากแนวกลาง · เริ่ม · สิ้นสุด" };
        if (r.err || r.v.length !== 3) bad.push(`บรรทัด ${i + 1}: ${r.err || "อ่านตัวเลข 3 ค่าท้ายบรรทัดไม่ได้"}`);
        else {
          const it = { sec: w.slice(0, -3).join(" "), y: r.v[0], x0: r.v[1], x1: r.v[2] }, old = (st.spec.ribs || [])[rows.length];
          if (old && old.mat != null && old.sec === it.sec) it.mat = old.mat;
          rows.push(it);
        }
      });
      if (bad.length) errs.push([rbx, `${bad.join(" · ")} — บรรทัดละ: หน้าตัด · ห่างจากแนวกลาง · เริ่มที่ · สิ้นสุดที่`]);
      else s.ribs = rows.length ? rows : null;
    }
    if (s.sub && s.sub.x0 == null && s.sub.x1 == null) s.sub = null;
    if (s.lift && s.lift.mech && Object.values(s.lift.mech).every(v => v == null || v === "")) delete s.lift.mech;      // ไม่ได้กรอกกลไกชุดยก
    if (s.lift) ["bore", "pressure", "cyl_n"].forEach(k => { if (s.lift[k] == null) delete s.lift[k]; });
    if (s.lift && s.lift.parts) {                           // ขนาดชิ้นส่วนของชุดยก (2.46): ช่องว่าง = ค่าตั้งต้น ไม่เก็บ
      Object.keys(s.lift.parts).forEach(k => { if (s.lift.parts[k] == null || s.lift.parts[k] === "") delete s.lift.parts[k]; });
      if (!Object.keys(s.lift.parts).length) delete s.lift.parts;
    }
    if (s.cross && s.cross.between_rails === false) delete s.cross.between_rails;      // ไม่ติ๊ก = ค่าตั้งต้น ไม่ถือว่าแก้แบบหลังนำเข้า
    const ped = $("[data-pal-ed]", body);
    if (ped) {
      const rows = [], word = ped.dataset.palWord, [fl, fw] = palSize(ped, body);
      let bad = false;
      $$("[data-pal-row]", ped).forEach((row, i) => {
        const el = k => $(`[data-pal="${k}"]`, row), v = {};
        for (const [k] of PAL_F) {
          const r = pnum(el(k).value);
          if (r.err) { errs.push([el(k), `${word}ที่ ${i + 1}: ${r.err}`]); bad = true; return; }
          if (!r.empty) v[k] = r.v;
        }
        const miss = Object.keys(PAL_NEED).find(k => v[k] == null);
        if (miss) { errs.push([el(miss), `${word}ที่ ${i + 1}: ยังไม่ได้กรอก${PAL_NEED[miss]} — กรอกให้ครบ หรือกด "ลบ" ถ้าไม่ใช้รายการนี้`]); bad = true; return; }
        if (!(v.a > 0 && v.b > 0)) { errs.push([el(v.a > 0 ? "b" : "a"), `${word}ที่ ${i + 1}: ขนาดรอยกดต้องมากกว่า 0 มม.`]); bad = true; return; }
        const y = v.y || 0;
        if (fl > 0 && fw > 0 && (v.x - v.a / 2 < -0.5 || v.x + v.a / 2 > fl + 0.5 || Math.abs(y) + v.b / 2 > fw / 2 + 0.5)) {
          errs.push([el(Math.abs(y) + v.b / 2 > fw / 2 + 0.5 ? "y" : "x"), `${word}ที่ ${i + 1}: วางเกินพื้น (กรอบสีแดงในภาพ) — ย้ายให้อยู่บนพื้นยาว ${n0(fl)} กว้าง ${n0(fw)} มม. ทั้งชิ้น`]);
          bad = true; return;
        }
        rows.push(Object.assign({ kg: v.kg, x: v.x, a: v.a, b: v.b }, y ? { y } : {}));
      });
      if (bad) { /* แจ้งที่ช่องแล้ว */ }
      else if (rows.length || s.kind !== "dump") s.pallets = rows;
      else delete s.pallets;        // ดั้มพ์: ไม่มีรายการ = ไม่มีกรณีของหนักตามตำแหน่ง (ไม่ถือว่าแก้แบบหลังนำเข้า)
    }
    const wsel = $("[data-weld]", body);
    if (wsel) {
      s.floor = s.floor || {};
      if (wsel.value === "pitch") {
        const pe = $("[data-weld-pitch]", body), r = pnum(pe.value);
        if (r.err || r.empty || !(r.v > 0)) errs.push([pe, r.err || "ใส่ระยะห่างจุดเชื่อม (มม. ศูนย์ถึงศูนย์)"]);
        else s.floor.weld = { pitch: r.v };
      } else s.floor.weld = wsel.value;
    }
    if (s.mounts && !(s.mounts.x || []).length) s.mounts = s.kind === "flat" ? s.mounts : null;
    if (s.chassis && !s.chassis.sec && !s.chassis.wheelbase && !s.chassis.rear_axle_x) s.chassis = null;
    if (s.edge && !s.edge.sec && !s.edge.front && !s.edge.rear) s.edge = null;
    if (s.spine && !s.spine.sec) s.spine = null;           // เหลือแต่วัสดุ = ไม่มีคานกลาง (ไม่ถือว่าแก้แบบหลังนำเข้า)
    if (s.inner && !s.inner.sec) s.inner = null;
    if (s.inner && !(s.inner.spacing > 0)) errs.push([$('[data-p="inner.spacing"]', body), "ใส่ระยะห่างระหว่างคานยาวคู่ใน (วัดกึ่งกลางถึงกึ่งกลาง)"]);
    if (s.lower && !(s.lower.sec && (s.lower.x || []).length)) s.lower = null;
    // ขนาดคานขวางล่างรายตัวจากแบบ: ใช้ได้ตราบที่หน้าตัดและตำแหน่งยังเป็นของเดิม
    const l0 = st.spec.lower || {};
    if (s.lower && s.lower.secs && (s.lower.sec !== l0.sec || JSON.stringify(s.lower.x) !== JSON.stringify(l0.x))) delete s.lower.secs;
    // ค้ำระหว่างแขนคันลาก: ต้องมีทั้งหน้าตัดและตำแหน่ง · ขนาดรายตัวจากแบบใช้ได้ตราบที่หน้าตัดและตำแหน่งยังเป็นของเดิม
    if (s.tow) {
      const t0 = st.spec.tow || {};
      if (!(s.tow.brace_sec && (s.tow.brace_x || []).length)) { s.tow.brace_sec = null; s.tow.brace_x = null; s.tow.brace_secs = null; }
      else if (s.tow.brace_secs && (s.tow.brace_sec !== t0.brace_sec || JSON.stringify(s.tow.brace_x) !== JSON.stringify(t0.brace_x))) s.tow.brace_secs = null;
    }
    // น้ำหนักเฟรมล่าง/ชุดยกที่อ่านจากแบบ (kit_kg) ต้องอยู่ต่อแม้ยังไม่ได้กรอกข้อมูลรถ (รุ่น 2.36)
    if (s.vehicle && !s.vehicle.name && !s.vehicle.wheelbase && !(s.vehicle.kit_kg > 0)) s.vehicle = null;
    // ค่าตั้งต้นที่ยังไม่ได้ยืนยัน: แก้ค่าช่องนั้นแล้ว หรือติ๊กว่าตรวจแล้ว = ถือว่ายืนยัน
    if (Array.isArray(s.assumed)) {
      const all = $("[data-assumed-ok]", body), same = p => JSON.stringify(gp(s, p) ?? null) === JSON.stringify(gp(st.spec, p) ?? null);
      s.assumed = all && all.checked ? [] : s.assumed.filter(a => (a.p || []).every(same));
      if (!s.assumed.length) delete s.assumed;
    }
    return { s, errs };
  }
  function takeSync(body) {
    $$(".bad", body).forEach(el => fldMsg(el, ""));
    const { s, errs } = collect(body);
    if (errs.length) {
      errs.forEach(([el, msg]) => fldMsg(el, msg));
      const first = errs[0][0], box = first.closest("details");
      if (box) box.open = true;
      first.scrollIntoView({ block: "center" }); first.focus();
      throw new Error(errs.length === 1 ? `ยังวิเคราะห์ไม่ได้: ${errs[0][1]}` : `ยังวิเคราะห์ไม่ได้ — มี ${errs.length} ช่องที่ต้องแก้ (ช่องขอบแดงในฟอร์ม)`);
    }
    // รุ่น 2.42: แก้รายการของหนัก/พาเลทตามตำแหน่ง → หลังวิเคราะห์เปิดกรณีนั้นในภาพ 3 มิติ ให้เห็นว่าของวางตรงไหน
    if ((s.pallets || []).length && JSON.stringify(s.pallets) !== JSON.stringify((st.spec && st.spec.pallets) || [])) st.palShow = true;
    if (specSig(s) !== specSig(st.spec)) { st.spec = s; st.dirty = true; st.touched = true; keep(); }
    return s;
  }
  async function commit(body) {
    const s = takeSync(body);
    const sv = $("[data-saveveh]", body);
    if (sv && sv.checked && s.vehicle && s.vehicle.name) {
      await post("/api/vehicle", s.vehicle);
      st.vehicles = (await get("/api/vehicles")).vehicles;
      sv.checked = false;
    }
    return s;
  }

  const hintT = {};
  function hint(el) {
    const out = el.closest(".secf").querySelector(".sec-hint");
    if (!out) return;
    clearTimeout(hintT[el.dataset.p]);
    if (!el.value.trim()) { out.textContent = ""; el._sec = null; return; }
    hintT[el.dataset.p] = setTimeout(async () => {
      const asked = el.value;
      try {
        const r = await get(`/api/fea/section?spec=${encodeURIComponent(asked)}`);
        if (el.value !== asked) return;
        el._sec = r;
        out.className = "sec-hint";
        const sc = r.ys || r.zs ? ` · <span title="ศูนย์เฉือน = จุดที่แรงผ่านแล้วหน้าตัดไม่บิด วัดจากศูนย์ถ่วงของหน้าตัด — รางอยู่นอกเอว ฉากอยู่ที่มุมพับ · โปรแกรมใช้กับชิ้นที่เชื่อมติดใต้พื้น: คานขวาง ขอบ คานกลาง คานซอย และคานยาวเหล็กฉากที่ไม่ได้ซ้อนใต้คานขวาง (วางแนวเอว/ขาตั้งตรงตำแหน่งที่กรอก คิดระยะศูนย์เฉือนตามแนวนอน) · คานยาวที่ซ้อนใต้คานขวาง คานยาวแบบราง ชิ้นผนัง และชิ้นที่วางนอน คิดแบบเดิม">ศูนย์เฉือนห่างศูนย์ถ่วง ${f(Math.hypot(r.ys || 0, r.zs || 0), 1)} มม.</span>` : "";
        out.innerHTML = `<b>${esc(r.label)}</b>${f(r.kg_m, 2)} กก./ม. · I ${f(r.Iy / 1e4, 1)} ซม.⁴ · Z ${f(r.Zy / 1e3, 1)} ซม.³${sc}`
          + (r.stock === false ? `<span class="off">ไม่มีในสต็อก: ${esc(r.stock_note)}</span>` : r.stock ? `<span class="in">มีในสต็อก</span>` : "");
      } catch (e) {
        if (el.value !== asked) return;
        el._sec = null; out.className = "sec-hint bad"; out.textContent = "อ่านหน้าตัดไม่ได้ — กด เลือก… เพื่อกรอกขนาดทีละช่อง";
      }
    }, 250);
  }
  /* แผงเลือกหน้าตัด: เลือกขนาดที่มีในสต็อก หรือเลือกชนิดเหล็กแล้วกรอกขนาดทีละช่อง — โปรแกรมเขียนรหัสลงช่องให้ */
  const SECK = {            // ชนิด: [ชื่อ, [[ค่า, ป้าย, ไม่บังคับ]…] เรียงตามลำดับในรหัส]
    box: ["เหล็กกล่อง", [["h", "สูง"], ["b", "กว้าง"], ["t", "หนา"], ["r", "รัศมีมุมนอก (เว้นว่าง = 2 เท่าความหนา · 0 = มุมฉาก)", true]]],
    hat: ["กระดูกพับตัวยู (พับจากแผ่น)", [["h", "สูง"], ["b", "กว้าง"], ["t", "หนา"], ["flange", "ปีกยื่นข้างละ (ไม่มี = เว้นว่าง)", true]]],
    channel: ["เหล็กราง / C ไม่มีขอบ", [["h", "สูง"], ["b", "ปีกกว้าง"], ["t", "หนา"]]],
    c: ["C พับมีขอบ", [["h", "สูง"], ["b", "ปีกกว้าง"], ["lip", "ขอบพับ"], ["t", "หนา"]]],
    angle: ["เหล็กฉาก", [["h", "ขาตั้ง"], ["b", "ขานอน"], ["t", "หนา"]]],
    flat: ["เหล็กแบน", [["h", "สูง"], ["t", "หนา"]]],
    pipe: ["ท่อกลม", [["d", "เส้นผ่านศูนย์กลางนอก"], ["t", "หนา"]]],
    ibeam: ["เหล็กไอ / เอช", [["h", "สูง"], ["b", "ปีกกว้าง"], ["tw", "เอวหนา"], ["tf", "ปีกหนา"]]],
  };
  const FROM_PLATE = ["hat", "channel", "c", "angle", "flat"];
  // ตำแหน่งวางน้ำหนักส่วนที่ไม่อยู่ในโมเดล — ตรงกับ body.EXTRA_AT (ไม่มี "จุดเดียว": ใช้กับรายการเฉพาะจุดผ่าน API)
  const EXTRA_AT = { ring: "รอบขอบพื้นทั้งสี่ด้าน (ผนัง/โครงตู้ ฝา บานพับ)", sides: "ขอบพื้นซ้าย-ขวา", front: "ขอบหน้า",
    rear: "ขอบท้าย (ประตู ฝาท้าย)", rails: "ตามแนวคานยาว", floor: "แผ่ทั่วพื้น" };
  const EXTRA_WORD = { ring: "รอบขอบ", sides: "ข้าง", front: "หน้า", rear: "ท้าย", rails: "คานยาว", floor: "พื้น" };
  const FLIPS = ["hat", "channel", "c", "angle"];                 // หน้าตัดที่คว่ำแล้วต่างจากเดิม (2.12: '@180')
  // หน้าตัดที่กลับด้านซ้าย-ขวาแล้วต่างจากเดิม (2.73: '@m'): ฉากทุกแบบ · รางตั้ง · ตัวยูวางนอน
  const mirOk = v => v.kind === "angle" || ((v.kind === "channel" || v.kind === "c") && !v.rot) || (v.kind === "hat" && v.rot);
  function secPanel(el) {
    const box = $(".sec-pick", el.closest(".secf"));
    if (!box.hidden) { box.hidden = true; return; }
    const cur = (el._sec && el._sec.pieces) || [], one = cur.length === 1 ? cur[0] : null;
    const v = { kind: one ? one.kind : "box", d: one ? { ...one.dims } : {}, rot: !!(one && one.rot), flip: !!(one && one.flip), mir: !!(one && one.mir) };
    const stk = st.stockList || { plates: [], tubes: [] };
    const put = () => {
      const vals = [];
      let rad = "";
      for (const [k, , optional] of SECK[v.kind][1]) {
        const r = pnum(String(v.d[k] ?? ""));
        if (r.empty && optional) continue;
        if (k === "r") { if (r.err || !(r.v >= 0)) return; rad = ` r${r.v}`; continue; }   // รัศมีมุมเขียนต่อท้าย: box 100x50x3 r6
        if (r.err || r.empty || !(r.v > 0)) return;
        vals.push(r.v);
      }
      el.value = `${v.kind} ${vals.join("x")}${rad}${v.rot ? "@90" : ""}${v.flip && FLIPS.includes(v.kind) ? "@180" : ""}${v.mir && mirOk(v) ? "@m" : ""}`;
      el.dispatchEvent(new Event("input", { bubbles: true }));
    };
    const draw = () => {
      box.innerHTML = `${cur.length > 1 ? `<p class="sec-note">ช่องนี้เป็นหน้าตัดประกอบ ${cur.length} ชิ้น — เลือกจากแผงนี้จะแทนด้วยชิ้นเดียว ถ้าต้องการคงหลายชิ้นให้แก้ที่ช่องรหัสด้านบน</p>` : ""}
        <label>เหล็กกล่อง/ท่อที่มีในสต็อก<select data-sk-stock><option value="">— เลือกขนาด —</option>${stk.tubes.map(t => `<option value="${esc(t.sec)}">${esc(t.label)}</option>`).join("")}</select></label>
        <div class="sec-or">หรือกรอกขนาดเอง</div>
        <label>ชนิดเหล็ก<select data-sk-kind>${Object.entries(SECK).map(([k, q]) => `<option value="${k}" ${k === v.kind ? "selected" : ""}>${q[0]}</option>`).join("")}</select></label>
        <div class="sec-dims">${SECK[v.kind][1].map(([k, lab]) => `<label>${lab}<span class="unit"><input type="text" inputmode="decimal" autocomplete="off" class="mono" data-sk-d="${k}" value="${esc(v.d[k] ?? "")}"><span>mm</span></span></label>`).join("")}</div>
        ${FROM_PLATE.includes(v.kind) ? `<div class="sec-chips"><span>ความหนาแผ่นที่มีในสต็อก (กดเพื่อใช้)</span>${stk.plates.map(t => `<button type="button" class="${+v.d.t === t ? "on" : ""}" data-sk-t="${t}">${t}</button>`).join("")}</div>` : ""}
        <label class="chk"><input type="checkbox" data-sk-rot ${v.rot ? "checked" : ""}> วางนอน (หมุน 90°)</label>
        ${FLIPS.includes(v.kind) ? `<label class="chk" title="ตัวยูที่ปากคว่ำลง (ท้องแนบใต้พื้น) · ฉากหรือรางที่ขานอนอยู่บน"><input type="checkbox" data-sk-flip ${v.flip ? "checked" : ""}> คว่ำ (ปากลง)</label>` : ""}
        ${mirOk(v) ? `<label class="chk" title="ปกติโปรแกรมวางรางและฉากของชิ้นรอบนอกและคานตามยาวให้เอว (ขาตั้ง) หันออกนอกกระบะทั้งสองข้าง ปากหรือขานอนหันเข้าใน · คานขวางหันเอวไปทางท้าย — ติ๊กเมื่อของจริงหันกลับกัน แล้วดูผลในภาพ 3D"><input type="checkbox" data-sk-mir ${v.mir ? "checked" : ""}> กลับด้าน (หันปาก/ขานอนออกนอก)</label>` : ""}
        <div class="sec-btns"><button type="button" class="btn sm" data-sk-close>เสร็จ</button>
          <button type="button" class="btn sm ghost" data-sk-clear title="ใช้กับช่องที่เขียนว่า ว่าง = ไม่มี">ล้างช่อง (ไม่มีชิ้นนี้)</button></div>`;
      $("[data-sk-stock]", box).onchange = e => { if (e.target.value) { el.value = e.target.value; el.dispatchEvent(new Event("input", { bubbles: true })); box.hidden = true; } };
      $("[data-sk-kind]", box).onchange = e => { v.kind = e.target.value; draw(); put(); };
      $$("[data-sk-d]", box).forEach(i => i.oninput = () => { v.d[i.dataset.skD] = i.value; put(); });
      $$("[data-sk-t]", box).forEach(b => b.onclick = () => { v.d.t = +b.dataset.skT; draw(); put(); });
      $("[data-sk-rot]", box).onchange = e => { v.rot = e.target.checked; draw(); put(); };
      const fl = $("[data-sk-flip]", box);
      if (fl) fl.onchange = e => { v.flip = e.target.checked; put(); };
      const mi = $("[data-sk-mir]", box);
      if (mi) mi.onchange = e => { v.mir = e.target.checked; put(); };
      $("[data-sk-close]", box).onclick = () => { box.hidden = true; el.focus(); };
      $("[data-sk-clear]", box).onclick = () => { el.value = ""; el.dispatchEvent(new Event("input", { bubbles: true })); box.hidden = true; };
    };
    draw(); box.hidden = false;
  }

  /* รุ่น 2.58: ภาพช่วยกรอก — ภาพด้านข้างของชุดยก (จุดไหนคือช่องไหน) และภาพวัดความยาวกระบอก
   * วาดตามค่าที่กรอก (กรอกไม่ครบ = ภาพตัวอย่าง) · คลิกจุดในภาพ = ไปช่องของจุดนั้น · คลิกช่อง = จุดในภาพถูกเน้นพร้อมเส้นบอกระยะ
   * เป็นแผนภาพ ไม่ตามมาตราส่วน (แนวดิ่งขยาย) และเป็นรูปทั่วไป ไม่ใช่รูปชิ้นส่วนจริงของผู้ผลิตรายใด */
  const SK_PT = {
    C: { nm: "สลักหูยกของกระบะ (หัวกระบอก)", short: "หูยก", x: "lift.cyl_x", z: "lift.mech.top_d" },
    H: { nm: "สลักบานพับท้าย", short: "บานพับ", x: "lift.hinge_x", z: "lift.mech.hinge_d" },
    D: { nm: "จุดหมุนบนเฟรมล่าง (โคนกระบอก + โคนแขนล่าง)", short: "จุดหมุนล่าง", x: "lift.mech.base_x", z: "lift.mech.base_d" },
    A: { nm: "สลักหัวเข่า (แขนล่างต่อแผ่นแขนบน)", short: "หัวเข่า", x: "lift.mech.knee_x", z: "lift.mech.knee_d" },
    B: { nm: "สลักปลายก้านกระบอก (บนแผ่นแขนบน)", short: "ปลายก้าน", x: "lift.mech.rod_x", z: "lift.mech.rod_d" } };
  const SK_EX = { C: [800, 40], H: [1700, 150], D: [980, 160], A: [200, 150], B: [380, 42] };     // ผังตัวอย่างทั่วไป (ไม่ใช่ของชุดยกรุ่นใด)
  function sketchSvg(P, cur, example) {
    const W = 300, HT = 150, mx = 16, y0 = 26, yb = HT - 22;
    const xs = Object.values(P).map(q => q[0]), zs = Object.values(P).map(q => q[1]);
    const x0 = Math.min(0, ...xs), x1 = Math.max(...xs) + 60, zmax = Math.max(60, ...zs);
    const sx = (W - 2 * mx) / Math.max(x1 - x0, 1), sz = Math.min(sx * 4, (yb - 16 - y0) / zmax);
    const r1 = v => Math.round(v * 10) / 10, X = v => r1(mx + (v - x0) * sx), Y = v => r1(y0 + Math.max(v, -20) * sz);
    const pt = k => `${X(P[k][0])},${Y(P[k][1])}`;
    const bx = P.D[0] + (P.B[0] - P.D[0]) * 0.62, bz = P.D[1] + (P.B[1] - P.D[1]) * 0.62;        // เสื้อกระบอกยาวราว 62 % ของระยะสลัก
    let h = `<svg viewBox="0 0 ${W} ${HT}" role="img" aria-label="ภาพด้านข้างของชุดยก">`
      + `<rect x="${X(0)}" y="${y0 - 5}" width="${r1(X(P.H[0] + 40) - X(0))}" height="5" style="fill:var(--ink-3)" opacity=".6"/>`
      + `<text x="${X(0)}" y="${y0 - 10}" class="sk-t">หน้า ◀</text><text x="${X(P.H[0] + 40)}" y="${y0 - 10}" class="sk-t" text-anchor="end">▶ ท้าย</text>`
      + `<text x="${r1((X(0) + X(P.H[0] + 40)) / 2)}" y="${y0 - 10}" class="sk-t" text-anchor="middle">ท้องแผ่นพื้น</text>`
      + `<line x1="${X(P.H[0])}" y1="${y0}" x2="${X(P.H[0])}" y2="${Y(P.H[1])}" style="stroke:var(--ink-3)" stroke-width="2.5"/>`
      + `<line x1="${X(P.C[0])}" y1="${y0}" x2="${X(P.C[0])}" y2="${Y(P.C[1])}" style="stroke:var(--ink-3)" stroke-width="2.5"/>`
      + `<polygon points="${pt("A")} ${pt("B")} ${pt("C")}" style="fill:var(--accent-soft);stroke:var(--accent)" stroke-width="1.5" stroke-linejoin="round"/>`
      + `<line x1="${X(P.D[0])}" y1="${Y(P.D[1])}" x2="${X(P.A[0])}" y2="${Y(P.A[1])}" style="stroke:var(--ink-2)" stroke-width="3.5" stroke-linecap="round"/>`
      + `<line x1="${X(P.D[0])}" y1="${Y(P.D[1])}" x2="${X(bx)}" y2="${Y(bz)}" style="stroke:var(--amber)" stroke-width="5.5" stroke-linecap="round"/>`
      + `<line x1="${X(bx)}" y1="${Y(bz)}" x2="${X(P.B[0])}" y2="${Y(P.B[1])}" style="stroke:var(--amber)" stroke-width="2" stroke-linecap="round"/>`;
    if (cur && P[cur]) {                                  // เส้นบอกระยะของจุดที่กำลังกรอก: ↔ ห่างจากหน้า · ↕ ต่ำกว่าท้องพื้น (ภาพตัวอย่างไม่แสดงตัวเลข)
      const px = X(P[cur][0]), py = Y(P[cur][1]), right = px > W * 0.6;
      h += `<g class="sk-dim"><line x1="${X(0)}" y1="${yb}" x2="${px}" y2="${yb}"/><line x1="${X(0)}" y1="${y0}" x2="${X(0)}" y2="${yb + 3}"/><line x1="${px}" y1="${y0}" x2="${px}" y2="${yb + 3}"/>`
        + `<text x="${r1((X(0) + px) / 2)}" y="${yb + 13}" text-anchor="middle">↔${example ? "" : " " + n0(P[cur][0])}</text>`
        + `<text x="${right ? px - 11 : px + 11}" y="${r1(Math.max((y0 + py) / 2 + 4, y0 + 11))}" text-anchor="${right ? "end" : "start"}">↕${example ? "" : " " + n0(P[cur][1])}</text></g>`;
    }
    Object.keys(SK_PT).forEach(k => {
      h += `<g class="sk-pt${cur === k ? " on" : ""}" data-pt="${k}"><title>${esc(SK_PT[k].nm)} — คลิกเพื่อไปช่องกรอก</title><circle cx="${X(P[k][0])}" cy="${Y(P[k][1])}" r="8"/>`
        + `<text x="${X(P[k][0])}" y="${r1(Y(P[k][1]) + 3.6)}" text-anchor="middle">${k}</text></g>`;
    });
    return h + (example ? `<text x="${W - 4}" y="${HT - 3}" class="sk-t" text-anchor="end">ภาพตัวอย่าง</text>` : "") + "</svg>";
  }
  function cylSvg(v) {
    const t = (k, unit = " มม.") => (v[k] != null ? ` ${n0(v[k])}${unit}` : "");
    const eye = (x, y) => `<circle cx="${x}" cy="${y}" r="6.5" class="sk-eye"/><circle cx="${x}" cy="${y}" r="1.8" style="fill:var(--ink)"/>`;
    const cyl = (y, xe) => eye(20, y) + `<rect x="27" y="${y - 9}" width="123" height="18" rx="2" class="sk-barrel"/><rect x="150" y="${y - 3.5}" width="${xe - 150 - 6}" height="7" class="sk-rod"/>` + eye(xe, y);
    const dim = (y, xa, xb, y1, txt, k) => `<g class="sk-dim sk-cf" data-cf="${k}"><line x1="${xa}" y1="${y}" x2="${xb}" y2="${y}"/><line x1="${xa}" y1="${y1}" x2="${xa}" y2="${y + 3}"/><line x1="${xb}" y1="${y1}" x2="${xb}" y2="${y + 3}"/>`
      + `<text x="${(xa + xb) / 2}" y="${y + 12}" text-anchor="middle">${txt}</text></g>`;
    return `<svg viewBox="0 0 300 136" role="img" aria-label="ภาพวัดความยาวกระบอก">`
      + `<text x="4" y="11" class="sk-t">วัดจากศูนย์สลักโคนกระบอก ถึงศูนย์สลักปลายก้าน</text>`
      + cyl(30, 175) + dim(47, 20, 175, 30, `หดสุด (Min)${t("min")}`, "lift.cyl_min")
      + dim(47, 175, 270, 30, `ระยะชัก${t("stroke")}`, "lift.cyl_stroke")
      + cyl(82, 270) + dim(99, 20, 270, 60, `ยืดสุด (Max)${t("max")}`, "lift.cyl_max")
      + `<g class="sk-cf" data-cf="lift.bore"><text x="20" y="130" class="sk-l">Ø ลูกสูบ (Bore)${t("bore")}</text></g>`
      + `<g class="sk-cf" data-cf="lift.cyl_rod"><text x="172" y="130" class="sk-l">Ø ก้าน (Rod)${t("rod")}</text></g></svg>`;
  }
  function sketchWire(body) {
    const host = $("[data-hsk]", body), chost = $("[data-csk]", body);
    const q = p => $(`[data-p="${p}"]`, body);
    const val = p => { const el = q(p), r = el ? pnum(el.value) : { empty: true }; return r.err || r.empty ? null : r.v; };
    const go = p => { const el = q(p); if (!el) return; const d = el.closest("details"); if (d) d.open = true; el.scrollIntoView({ block: "center" }); el.focus(); if (el.select) el.select(); };
    if (host) {
      let cur = null;
      const draw = () => {
        const P = {}; let miss = false;
        Object.entries(SK_PT).forEach(([k, d]) => { const x = val(d.x), z = val(d.z); if (x == null || z == null) miss = true; else P[k] = [x, z]; });
        const kq = q("lift.mech.knee_x"), lib = !!(kq && kq.readOnly);              // ใช้ชุดยกจากคลัง: สลัก A, B โปรแกรมวางให้ตอนวิเคราะห์
        const sane = !miss && P.C[0] < P.H[0] && Object.values(P).every(w => w[0] >= 0 && w[0] <= 20000 && w[1] >= -50 && w[1] <= 3000);
        host.dataset.hsk = sane ? "real" : "example";
        host.innerHTML = sketchSvg(sane ? P : SK_EX, cur, !sane)
          + `<div class="sk-leg">${Object.entries(SK_PT).map(([k, d]) => `<button type="button" data-pt="${k}" class="${cur === k ? "on" : ""}" title="${esc(d.nm)}"><b>${k}</b> ${d.short}</button>`).join("")}</div>`
          + `<small class="sk-cur">${cur ? `<b>${cur}</b> = ${esc(SK_PT[cur].nm)} · ↔ ห่างจากหน้า${sane ? ` ${n0(P[cur][0])} มม.` : ""} · ↕ ต่ำกว่าท้องพื้น${sane ? ` ${n0(P[cur][1])} มม.` : ""}`
            : "มองจากด้านข้าง ไม่ตามมาตราส่วน (แนวดิ่งขยาย) · คลิกจุดในภาพเพื่อไปช่องกรอกของจุดนั้น"}${sane ? ""
            : lib ? " · ภาพตัวอย่าง: ใช้ชุดยกจากคลัง สลัก A และ B โปรแกรมวางให้ตอนวิเคราะห์"
            : miss ? " · ภาพตัวอย่าง: กรอกครบทุกจุดแล้วภาพจะวาดตามค่าที่กรอก"
            : " · ภาพตัวอย่าง: ค่าที่กรอกยังวาดไม่ได้ (ตรวจว่าหูยกอยู่หน้าบานพับ และค่าไม่ติดลบ)"}</small>`;
        $$("[data-pt]", host).forEach(g => g.onclick = () => { cur = g.dataset.pt; go(SK_PT[cur].x); draw(); });
      };
      Object.entries(SK_PT).forEach(([k, d]) => [d.x, d.z].forEach(p => {
        const el = q(p); if (!el) return;
        el.addEventListener("focus", () => { if (cur !== k) { cur = k; draw(); } });
        el.addEventListener("input", draw);
      }));
      draw();
    }
    if (chost) {
      const CF = { bore: "lift.bore", rod: "lift.cyl_rod", min: "lift.cyl_min", stroke: "lift.cyl_stroke", max: "lift.cyl_max" };
      const draw = () => {
        chost.innerHTML = cylSvg(Object.fromEntries(Object.entries(CF).map(([k, p]) => [k, val(p)])));
        $$("[data-cf]", chost).forEach(g => g.onclick = () => go(g.dataset.cf));
      };
      Object.values(CF).forEach(p => { const el = q(p); if (el) { el.addEventListener("input", draw); el.addEventListener("change", () => setTimeout(draw, 0)); } });
      const cs = $('[data-lib-pick="cyl"]', body); if (cs) cs.addEventListener("change", () => setTimeout(draw, 0));
      draw();
    }
  }

  /* รุ่น 2.57: คลังชุดยก และคลังกระบอก ในฟอร์ม
   * ชุดยก: เลือกจากคลัง = เก็บขนาดประจำตัวของชุดยกไว้ในแบบ (lift.kit) ผู้ใช้กรอกเฉพาะตำแหน่งติดตั้งของคันนี้
   * สลักหัวเข่าและสลักปลายก้านกระบอก โปรแกรม (ฝั่งคำนวณ) คิดให้ตอนกด ✓ · กระบอก: เลือกจากคลัง = เติมช่องของกระบอก */
  function libWire(body) {
    const q = p => $(`[data-p="${p}"]`, body);
    const setv = (p, v) => {
      const el = q(p); if (!el) return;
      el.value = v == null ? "" : Array.isArray(v) ? v.join("  ") : String(v);
      fldMsg(el, ""); el.dispatchEvent(new Event("input", { bubbles: true }));
    };
    const numOf = p => { const el = q(p), r = el ? pnum(el.value) : { empty: true }; return r.err || r.empty ? null : r.v; };
    const KNEE = ["lift.mech.knee_x", "lift.mech.knee_d", "lift.mech.rod_x", "lift.mech.rod_d"];
    const PLACE = ["lift.cyl_x", "lift.mech.top_d", "lift.mech.base_x", "lift.mech.base_d"];
    const kSel = $('[data-lib-pick="kit"]', body), kIn = q("lift.kit"), kName = $('[data-lib-name="kit"]', body), kNote = $('[data-lib-note="kit"]', body);
    const cSel = $('[data-lib-pick="cyl"]', body), cName = q("lift.cyl_name"), cNote = $('[data-lib-note="cyl"]', body);
    const say = (el, msg, bad) => { if (el) { el.textContent = msg; el.classList.toggle("bad", !!bad); } };
    if (kSel && kIn) {
      const kitCur = () => { try { return kIn.value.trim() ? JSON.parse(kIn.value) : null; } catch (e) { return null; } };
      const lock = () => {
        const kit = kitCur();
        KNEE.forEach(p => { const el = q(p); if (el) { el.readOnly = !!kit; el.classList.toggle("lib-ro", !!kit); el.placeholder = kit ? "คิดให้ตอนกด ✓" : ""; } });
        if (kNote) {
          kNote.classList.remove("bad");
          kNote.innerHTML = kit ? `ใช้ชุดยก <b>${esc(kit.name || "ไม่มีชื่อ")}</b> — แขนล่าง ${n0(kit.low)} · แผ่นแขนบน: หัวเข่า–หูยก ${n0(kit.ac)} · หัวเข่า–ปลายก้าน ${n0(kit.ab)} · ปลายก้าน–หูยก ${n0(kit.bc)} มม.
            <br><b>กรอกเฉพาะตำแหน่งติดตั้งของคันนี้:</b> หัวกระบอก (หูยก) ห่างจากหน้า · สลักหูยกต่ำกว่าท้องพื้น · จุดหมุนบนเฟรมล่าง (ในหัวข้อ "กลไกชุดยกแบบกรรไกร") — สลักหัวเข่าและสลักปลายก้านกระบอก โปรแกรมคิดให้ตอนกด ✓`
            : libRows("kit").length ? "" : "คลังชุดยกยังว่าง — กรอกตำแหน่งสลักของชุดยกคันนี้ให้ครบ ตั้งชื่อ แล้วกด \"บันทึกชุดยกของคันนี้เข้าคลัง\" คันต่อไปที่ใช้ชุดยกรุ่นเดียวกันจะเลือกจากคลังได้";
        }
      };
      const redraw = () => { const kit = kitCur(); kSel.innerHTML = libOpts("kit", kit ? kit.name : "", !!kit); };
      lock();
      // ย้ายตำแหน่งติดตั้งขณะใช้ชุดยกจากคลัง: ค่าสลักหัวเข่า/ปลายก้านที่แสดงอยู่เป็นของตำแหน่งเดิม — ล้างไว้ให้โปรแกรมคิดใหม่
      PLACE.forEach(p => { const el = q(p); if (el) el.addEventListener("input", e => { if (e.isTrusted && kitCur()) KNEE.forEach(k => { const x = q(k); if (x) x.value = ""; }); }); });
      kSel.onchange = () => {
        if (kSel.value === "__own__") return;
        if (!kSel.value) { kIn.value = ""; lock(); return; }
        const it = libRows("kit").find(x => x.name === kSel.value);
        if (!it) return;
        kIn.value = JSON.stringify(it.kit);
        const ty = q("lift.type");
        if (ty && ty.value !== "scissor") { ty.value = "scissor"; ty.dispatchEvent(new Event("change", { bubbles: true })); }
        const ref = it.ref || {}, cx = numOf("lift.cyl_x");
        const fill = (p, v) => {                          // เติมเฉพาะช่องที่ยังว่าง จากคันที่บันทึกชุดยกนี้เข้าคลัง — พื้นเหลือง = ต้องตรวจกับคันนี้
          const el = q(p);
          if (!el || el.value.trim() || v == null || !isFinite(v)) return;
          setv(p, Math.round(v * 100) / 100);
          const b = el.closest(".fld"); if (b) { b.classList.add("assume"); b.title = "เติมจากคันที่บันทึกชุดยกนี้เข้าคลัง — ตรวจกับคันนี้ก่อนใช้ผล"; }
        };
        fill("lift.mech.top_d", ref.top_d); fill("lift.mech.base_d", ref.base_d);
        if (cx != null && ref.base_dx != null) fill("lift.mech.base_x", cx + ref.base_dx);
        Object.entries(it.parts || {}).forEach(([k, v]) => setv(`lift.parts.${k}`, v));
        if (it.rated_kg) setv("lift.rated_kg", it.rated_kg);
        KNEE.forEach(p => setv(p, ""));
        if (kName) kName.value = it.name;
        lock();
        const d = (q("lift.mech.top_d") || kSel).closest("details"); if (d) d.open = true;
      };
      const kSave = $('[data-lib-save="kit"]', body);
      if (kSave) kSave.onclick = async () => {
        const nm = (kName ? kName.value : "").trim();
        if (!nm) { say(kNote, "ตั้งชื่อชุดยกในช่องด้านซ้ายก่อนบันทึกเข้าคลัง", true); if (kName) kName.focus(); return; }
        if (libRows("kit").some(x => x.name.toLowerCase() === nm.toLowerCase())) {
          const a = await ask({ title: "มีชุดยกชื่อนี้ในคลังแล้ว", text: `บันทึกทับ "${nm}" ในคลังด้วยค่าชุดยกของคันบนจอ — แบบที่บันทึกไว้แล้วซึ่งใช้ชุดยกนี้ไม่เปลี่ยน`,
            buttons: [["ok", "บันทึกทับ", "primary"], ["", "ยกเลิก"]] });
          if (a !== "ok") return;
        }
        try {
          const r = await post("/api/fea/lib", { kind: "kit", name: nm, lift: libLift(body) });
          st.lib = { kits: r.kits || [], cyls: r.cyls || [] }; redraw(); lock();
          say(kNote, `บันทึกชุดยก "${r.saved}" เข้าคลังแล้ว — คันอื่นที่ใช้ชุดยกรุ่นนี้ เลือกจากช่อง "ชุดยกจากคลัง" แล้วกรอกแค่ตำแหน่งติดตั้ง`);
          toast(`บันทึกชุดยก "${r.saved}" เข้าคลังแล้ว`); log(`คลังชุดยก: ${r.replaced ? "บันทึกทับ" : "เพิ่ม"} "${r.saved}"`, "o");
        } catch (e) { say(kNote, e.message, true); toast(e.message, 8000); }
      };
      const kDel = $('[data-lib-del="kit"]', body);
      if (kDel) kDel.onclick = async () => {
        const it = libRows("kit").find(x => x.name === kSel.value);
        if (!it) { say(kNote, "เลือกชุดยกในคลังที่จะลบก่อน", true); return; }
        const a = await ask({ title: "ลบชุดยกออกจากคลัง", text: `ลบ "${it.name}" ออกจากคลังของเครื่องนี้ — แบบที่ใช้ชุดยกนี้อยู่ (รวมแบบบนจอ) ยังเก็บขนาดของชุดยกไว้ในตัวแบบ จึงไม่เปลี่ยน`,
          buttons: [["ok", "ลบจากคลัง", "primary"], ["", "ยกเลิก"]] });
        if (a !== "ok") return;
        try {
          const r = await del(`/api/fea/lib?kind=kit&name=${encodeURIComponent(it.name)}`);
          st.lib = { kits: r.kits || [], cyls: r.cyls || [] }; redraw(); lock();
          toast(`ลบชุดยก "${it.name}" ออกจากคลังแล้ว`); log(`คลังชุดยก: ลบ "${it.name}"`, "w");
        } catch (e) { say(kNote, e.message, true); toast(e.message, 8000); }
      };
    }
    if (cSel) {
      const CF = { bore: "lift.bore", rod: "lift.cyl_rod", pressure: "lift.pressure", min: "lift.cyl_min", stroke: "lift.cyl_stroke", max: "lift.cyl_max" };
      const redraw = () => { cSel.innerHTML = libOpts("cyl", cName ? cName.value.trim() : ""); };
      if (!libRows("cyl").length) say(cNote, "คลังกระบอกยังว่าง — กรอกข้อมูลกระบอกด้านล่าง ตั้งชื่อ/รุ่น แล้วกด \"บันทึกกระบอกนี้เข้าคลัง\" คันต่อไปเลือกจากคลังได้");
      cSel.onchange = () => {
        const it = libRows("cyl").find(x => x.name === cSel.value);
        if (!it) return;
        Object.entries(CF).forEach(([k, p]) => { if (k !== "pressure" || it[k] != null) setv(p, it[k] ?? ""); });   // ความดันเป็นของชุดไฮดรอลิก: รายการที่ไม่ได้เก็บไว้ = คงค่าเดิม
        if (cName) { cName.value = it.name; fldMsg(cName, ""); }
        say(cNote, `เติมข้อมูลกระบอก "${it.name}" จากคลังแล้ว${it.pressure == null ? " (ความดันใช้งานคงค่าเดิมของคันนี้)" : ""} — กด ✓ เพื่อวิเคราะห์ด้วยกระบอกนี้`);
      };
      const cSave = $('[data-lib-save="cyl"]', body);
      if (cSave) cSave.onclick = async () => {
        const nm = (cName ? cName.value : "").trim();
        if (!nm) { if (cName) { fldMsg(cName, "ตั้งชื่อ/รุ่นของกระบอกก่อนบันทึกเข้าคลัง"); cName.focus(); } return; }
        const item = {}; let err = "";
        Object.entries(CF).forEach(([k, p]) => { const el = q(p), r = el ? pnum(el.value) : { empty: true }; if (r.err) { err = err || r.err; fldMsg(el, r.err); } else if (!r.empty) item[k] = r.v; });
        if (err) { say(cNote, "แก้ช่องของกระบอกที่ยังอ่านค่าไม่ได้ก่อนบันทึกเข้าคลัง", true); return; }
        if (libRows("cyl").some(x => x.name.toLowerCase() === nm.toLowerCase())) {
          const a = await ask({ title: "มีกระบอกชื่อนี้ในคลังแล้ว", text: `บันทึกทับ "${nm}" ในคลังด้วยค่ากระบอกบนจอ`, buttons: [["ok", "บันทึกทับ", "primary"], ["", "ยกเลิก"]] });
          if (a !== "ok") return;
        }
        try {
          const r = await post("/api/fea/lib", { kind: "cyl", name: nm, item });
          st.lib = { kits: r.kits || [], cyls: r.cyls || [] }; redraw();
          say(cNote, `บันทึกกระบอก "${r.saved}" เข้าคลังแล้ว`);
          toast(`บันทึกกระบอก "${r.saved}" เข้าคลังแล้ว`); log(`คลังกระบอก: ${r.replaced ? "บันทึกทับ" : "เพิ่ม"} "${r.saved}"`, "o");
        } catch (e) { say(cNote, e.message, true); toast(e.message, 8000); }
      };
      const cDel = $('[data-lib-del="cyl"]', body);
      if (cDel) cDel.onclick = async () => {
        const it = libRows("cyl").find(x => x.name === cSel.value);
        if (!it) { say(cNote, "เลือกกระบอกในคลังที่จะลบก่อน", true); return; }
        const a = await ask({ title: "ลบกระบอกออกจากคลัง", text: `ลบ "${it.name}" ออกจากคลังของเครื่องนี้ — ค่ากระบอกที่กรอกในแบบต่าง ๆ ไม่เปลี่ยน`, buttons: [["ok", "ลบจากคลัง", "primary"], ["", "ยกเลิก"]] });
        if (a !== "ok") return;
        try {
          const r = await del(`/api/fea/lib?kind=cyl&name=${encodeURIComponent(it.name)}`);
          st.lib = { kits: r.kits || [], cyls: r.cyls || [] }; redraw();
          say(cNote, `ลบกระบอก "${it.name}" ออกจากคลังแล้ว`); log(`คลังกระบอก: ลบ "${it.name}"`, "w");
        } catch (e) { say(cNote, e.message, true); toast(e.message, 8000); }
      };
    }
  }
  // ค่าชุดยกตามที่เห็นในฟอร์มตอนนี้ (ยังไม่ต้องกด ✓) — ใช้ตอนบันทึกชุดยกเข้าคลัง · ช่องที่อ่านไม่ได้ = ว่าง ให้ฝั่งคำนวณบอกว่าขาดอะไร
  function libLift(body) {
    const lf = JSON.parse(JSON.stringify((st.spec && st.spec.lift) || {}));
    $$('[data-p^="lift."]', body).forEach(el => {
      const p = el.dataset.p.slice(5), t = el.dataset.t; let v;
      if (t === "num") { const r = pnum(el.value); v = r.err || r.empty ? null : r.v; }
      else if (t === "list") { const r = readList(el, body); v = r.err || !r.v.length ? null : r.v; }
      else if (t === "json") { try { v = el.value.trim() ? JSON.parse(el.value) : null; } catch (e) { v = null; } }
      else v = el.value.trim() || null;
      setp(lf, p, v);
    });
    return lf;
  }

  const cmds = {
    feaspec: {
      title: "ขนาดและโครงสร้าง", icon: "mesh", ic: "steel",
      prompt: "กรอกขนาด หน้าตัด และน้ำหนักบรรทุกตามแบบจริง แล้วกด ✓ เพื่อวิเคราะห์",
      html() { this.title = `${KIND[st.spec.kind]} — ขนาดและโครงสร้าง`; return form(); },
      typed: () => formTyped(),              // 2.70: ปิดฟอร์มด้วย ✕/Esc ขณะมีค่าที่พิมพ์ค้าง ต้องถามก่อน
      wire(body) {
        $$("[data-t=sec]", body).forEach(el => { hint(el); el.addEventListener("input", () => { fldMsg(el, ""); hint(el); }); });
        $$("[data-secpick]", body).forEach(b => b.onclick = () => secPanel($("[data-t=sec]", b.closest(".secf"))));
        $$("[data-t=num]", body).forEach(el => {
          el.addEventListener("input", () => fldMsg(el, ""));
          el.addEventListener("change", () => { const r = pnum(el.value); fldMsg(el, r.err || ""); });
        });
        const echo = el => {
          const r = readList(el, body), out = $(`[data-echo="${el.dataset.p}"]`, body);
          fldMsg(el, r.err || "");
          if (out) out.textContent = r.err ? "" : r.echo;
        };
        $$("[data-t=list]", body).forEach(el => { echo(el); el.addEventListener("input", () => echo(el)); });
        {   // รุ่น 2.48: กระบอก — กรอก 2 ใน 3 ช่อง (หดสุด · ระยะชัก · ยืดสุด) โปรแกรมคิดช่องที่เหลือให้
          const cq = k => $(`[data-p="lift.cyl_${k}"]`, body), cv = el => { const r = el && pnum(el.value); return r && !r.err && !r.empty ? r.v : null; };
          // ช่องที่โปรแกรมคิดให้: ทำเครื่องหมายไว้ (สีต่าง) — คลิกเข้าช่องแล้วเลือกทั้งค่าให้ พิมพ์ทับได้ทันที ไม่ไปต่อท้ายค่าที่คิดให้ (รุ่น 2.57)
          const put = (el, x) => { if (el && x > 0) { el.value = String(Math.round(x * 100) / 100); fldMsg(el, ""); el.dataset.auto = "1"; el.classList.add("auto-val"); el.title = "โปรแกรมคิดให้จากอีกสองช่อง — พิมพ์ทับได้"; } };
          const unauto = el => { delete el.dataset.auto; el.classList.remove("auto-val"); el.removeAttribute("title"); };
          const cm = cq("min"), cs = cq("stroke"), cx = cq("max");
          if (cm && cs && cx) {                             // คงสองช่องที่ผู้ใช้แก้ล่าสุด แล้วคิดช่องที่สาม (รุ่น 2.55: ไม่เขียนทับช่องที่เพิ่งพิมพ์)
            const F = { min: cm, stroke: cs, max: cx }; let last = [];
            const calc = (ed) => {
              last = [ed, ...last.filter(x => x !== ed)].slice(0, 2);
              const third = ["min", "stroke", "max"].filter(x => !last.includes(x));
              // แก้มาช่องเดียว: หดสุด/ระยะชัก → คิดยืดสุด · ยืดสุด → คิดระยะชัก (ถ้ามีหดสุด) ไม่งั้นคิดหดสุด
              const tgt = third.length === 1 ? third[0] : ed === "max" ? (cv(cm) != null ? "stroke" : "min") : cv(ed === "min" ? cs : cm) != null ? "max" : cv(cx) != null ? (ed === "min" ? "stroke" : "min") : null;
              if (!tgt) return;
              const a = cv(cm), k = cv(cs), b = cv(cx);
              if (tgt === "max" && a != null && k != null) put(cx, a + k);
              else if (tgt === "stroke" && a != null && b != null) put(cs, b - a);
              else if (tgt === "min" && b != null && k != null) put(cm, b - k);
            };
            Object.entries(F).forEach(([nm, el]) => {
              el.addEventListener("change", () => calc(nm));
              el.addEventListener("input", e => { if (e.isTrusted) unauto(el); });
              el.addEventListener("focus", () => { if (el.dataset.auto) setTimeout(() => { if (document.activeElement === el && el.dataset.auto) el.select(); }, 0); });
            });
          }
        }
        libWire(body);
        sketchWire(body);
        const ped =$("[data-pal-ed]", body);
        if (ped) palInit(ped, body);
        const xi = $("[data-extras]", body);
        if (xi) xi.addEventListener("input", () => fldMsg(xi, ""));
        // แก้ระยะห่างเท่ากัน = ผู้ใช้ต้องการวางคานห่างเท่ากัน รายการตำแหน่งเดิมต้องไม่ทับค่านี้
        const cx = $('[data-p="cross.x"]', body), cn = $("[data-crossnote]", body);
        ["cross.pitch", "cross.first"].forEach(p => {
          const el = $(`[data-p="${p}"]`, body);
          if (el && cx) el.addEventListener("input", () => {
            if (!cx.value.trim()) return;
            cx.value = ""; echo(cx);
            if (cn) { cn.classList.add("flash"); cn.textContent = "ล้างรายการตำแหน่งแล้ว — โปรแกรมจะวางคานขวางห่างเท่ากันตามระยะที่กรอก"; }
          });
        });
        // ช่องที่ยังเป็นค่าตั้งต้น (ไม่ได้อ่านจากแบบ): พื้นเหลือง และเปิดหัวข้อที่ช่องนั้นอยู่
        (st.spec.assumed || []).forEach(a => (a.p || []).forEach(p => {
          const el = $(`[data-p="${p}"]`, body), box = el && el.closest(".fld");
          if (!box) return;
          box.classList.add("assume"); box.title = a.t;
          const d = box.closest("details"); if (d) d.open = true;
        }));
        // เลือกเหล็กนอกสต็อก: เตือนที่ช่องทันที
        const matWarn = el => fldMsg(el, st.grades.includes(el.value) ? "" : `${el.value} ไม่มีในสต็อก — ผลจะใช้ได้เมื่อสั่งเหล็กเกรดนี้มาผลิตจริงเท่านั้น`);
        $$("[data-mat]", body).forEach(el => { matWarn(el); el.classList.remove("bad"); el.addEventListener("change", () => { matWarn(el); el.classList.remove("bad"); }); });
        const ws = $("[data-weld]", body);                // เชื่อมเป็นช่วง: เปิดช่องระยะห่างจุดเชื่อม
        if (ws) ws.onchange = () => {
          const pe = $("[data-weld-pitch]", body), on = ws.value === "pitch";
          pe.hidden = !on; pe.nextElementSibling.textContent = on ? "mm" : "";
          if (on) pe.focus();
        };
        const v = $("[data-veh]", body);
        if (v) v.onchange = () => {
          const row = st.vehicles.find(x => String(x.id) === v.value);
          if (!row) return;
          for (const k of ["name", "wheelbase", "body_x0", "kerb_front", "kerb_rear", "gvm", "gawr_f", "gawr_r", "crew_kg", "kit_kg"]) {
            const el = $(`[data-p="vehicle.${k}"]`, body);
            if (el) el.value = row[k] ?? "";
          }
        };
      },
      async ok(_v, body) {
        await commit(body);
        st.dirty = true;
        return !(await run(false));          // วิเคราะห์ไม่สำเร็จ = เปิดฟอร์มค้างไว้ให้แก้
      },
    },
  };

  /* --------------------------- ภาพ 3 มิติ --------------------------- */
  const STOPS = [[43, 95, 217], [25, 182, 201], [95, 208, 104], [242, 212, 61], [226, 59, 46]];
  // เหลืองที่ 90 % = เกณฑ์ "ก้ำกึ่ง" เดียวกับผลตรวจ · แดงเกิน 100 %
  const USTOPS = [[0, [46, 158, 91]], [0.6, [120, 190, 80]], [0.9, [240, 196, 50]], [1.0, [226, 83, 46]], [1.4, [150, 18, 40]]];
  const rgb = (a, b, k) => `rgb(${Math.round(a[0] + (b[0] - a[0]) * k)},${Math.round(a[1] + (b[1] - a[1]) * k)},${Math.round(a[2] + (b[2] - a[2]) * k)})`;
  function pal(t) {
    t = Math.max(0, Math.min(1, t)) * (STOPS.length - 1);
    const i = Math.min(STOPS.length - 2, Math.floor(t));
    return rgb(STOPS[i], STOPS[i + 1], t - i);
  }
  function palU(u) {                         // เขียว = เหลือเผื่อมาก · เหลือง = ใกล้เกณฑ์ · แดง = เกินเกณฑ์
    if (!(u > 0)) return rgb(USTOPS[0][1], USTOPS[0][1], 0);
    for (let i = 1; i < USTOPS.length; i++)
      if (u <= USTOPS[i][0]) return rgb(USTOPS[i - 1][1], USTOPS[i][1], (u - USTOPS[i - 1][0]) / (USTOPS[i][0] - USTOPS[i - 1][0]));
    return rgb(USTOPS[4][1], USTOPS[4][1], 0);
  }
  let proj = null, raf = 0;
  const redraw = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(() => draw()); };

  function caseData(M) {
    if (st.view.case !== ENV) return M.cases[st.view.case];
    if (!M._env) M._env = { u: new Float32Array(M.xyz.length), vm: M.env.vm || null, beam_stress: M.env.beam_stress || null,
                            nu: M.env.nu, bu: M.env.bu, hot: M.env.hot || [], env: true };
    return M._env;
  }
  /* รุ่น 2.65: เล่นภาพแบบลงน้ำหนักจริง — ค่อย ๆ ลงน้ำหนักจนเต็ม ค้าง แล้วปลดออก (ไม่ใช่ภาพสั่นไปมา)
   * การคำนวณเป็นเชิงเส้น: รูปทรงที่เสียรูปและค่าสีที่น้ำหนัก k เท่า = k × ค่าที่น้ำหนักเต็ม */
  const PLAY_T = [2.8, 1.3, 1.7, 0.7];           // วินาที: ลงน้ำหนัก · ค้างที่เต็ม · ปลดออก · พัก
  function playAt(sec) {
    const T = PLAY_T[0] + PLAY_T[1] + PLAY_T[2] + PLAY_T[3], ss = x => x * x * (3 - 2 * x);
    let s = ((sec % T) + T) % T;
    if (s < PLAY_T[0]) return { k: ss(s / PLAY_T[0]), ph: "load" };
    s -= PLAY_T[0];
    if (s < PLAY_T[1]) return { k: 1, ph: "hold" };
    s -= PLAY_T[1];
    if (s < PLAY_T[2]) return { k: 1 - ss(s / PLAY_T[2]), ph: "unload" };
    return { k: 0, ph: "rest" };
  }
  const PLAY_PH = { load: "กำลังลงน้ำหนัก", hold: "รับน้ำหนักเต็ม", unload: "กำลังปลดน้ำหนัก", rest: "ยังไม่ลงน้ำหนัก" };
  const fmtX = x => (x >= 100 ? Math.round(x).toLocaleString("th-TH") : x >= 10 ? x.toFixed(0) : x.toFixed(1));
  function fieldOf(M, C, mode) {
    const nn = M.xyz.length / 3;
    if (mode === "util") return { node: C.nu, beam: C.bu, max: 1, unit: "%", title: "เทียบเกณฑ์ออกแบบ", util: true };
    if (mode === "stress") {
      let mx = 0;
      for (const x of C.vm) if (x > mx) mx = x;
      for (const x of C.beam_stress) if (x > mx) mx = x;
      return { node: C.vm, beam: C.beam_stress, max: mx, unit: "MPa", title: C.gf && C.gf !== 1 ? `ความเค้น ที่น้ำหนัก ×${C.gf}` : "ความเค้น" };
    }
    if (mode === "disp") {
      // ระยะยุบลงในแนวดิ่ง ที่น้ำหนักใช้งาน (ค่าจากโปรแกรมหารตัวคูณแล้ว) — ตรงกับ "ระยะยุบสูงสุด" ในตาราง
      const d = new Float32Array(nn);
      let mx = 0;
      for (let i = 0; i < nn; i++) { d[i] = Math.max(0, -C.u[3 * i + 2]); if (d[i] > mx) mx = d[i]; }
      return { node: d, beam: M.beams.map(b => Math.max(d[b[0]], d[b[1]])), max: mx, unit: "มม.", title: "ระยะยุบ (น้ำหนักใช้งาน)", disp: true };
    }
    return null;
  }
  const fmtVal = (F, x) => (F.util ? `${upct(x)} %` : `${f(x, F.max < 10 || F.disp ? 2 : 0)} ${F.unit}`);

  /* สีเหล็กในโหมดรูปทรง และสีชิ้นส่วนประกอบภาพ */
  const GCOL = { floor: [178, 186, 196], side: [186, 193, 202], front: [182, 189, 198], cross: [122, 136, 152], rail: [86, 100, 118],
                 edge: [112, 124, 140], spine: [104, 118, 134], inner: [96, 110, 128], lower: [92, 106, 122], rib: [100, 114, 132], drawbar: [78, 92, 110], cyl: [200, 128, 44], top: [98, 112, 128], post: [108, 120, 136],
                 box_skin: [196, 204, 214], box_post: [104, 118, 136], box_top: [94, 108, 126] };
  const DCOL = { tyre: [40, 42, 46], rim: [196, 200, 206], axle: [72, 78, 88], spring: [58, 62, 70], hitch: [52, 58, 66],
                 hanger: [96, 104, 116], equalizer: [150, 98, 40] };
  const LIGHT = (() => { const v = [-0.35, -0.45, 0.82], n = Math.hypot(...v); return v.map(x => x / n); })();
  const rgbA = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k];
  function palA(t) {
    t = Math.max(0, Math.min(1, t)) * (STOPS.length - 1);
    const i = Math.min(STOPS.length - 2, Math.floor(t));
    return rgbA(STOPS[i], STOPS[i + 1], t - i);
  }
  // รุ่น 2.66: ม่วง = ผลคำนวณถึงหรือเกินจุดครากของชิ้นนั้น (เทียบเกณฑ์ ÷ ค่าความปลอดภัย ≥ 100 %) — ไม่ใช่ 150 % ตายตัว
  const YCOL = [124, 58, 196];
  const palUY = sf => u => (u >= sf - 1e-9 ? YCOL : palUA(u));
  const yieldBar = sf => {                   // แถบสีของแผงคำอธิบาย: ช่วงม่วงเริ่มที่จุดคราก (= ค่าความปลอดภัย × 100 % ของเกณฑ์)
    const top = sf * 1.12, at = u => `${Math.min(100, u / top * 100).toFixed(1)}%`, c = a => `rgb(${a.join(",")})`;
    return `linear-gradient(90deg,${USTOPS.slice(0, 4).map(([u, a]) => `${c(a)} ${at(u)}`).join(",")},${c(palUA(sf))} ${at(sf)},${c(YCOL)} ${at(sf)},${c(YCOL)} 100%)`;
  };
  function palUA(u) {
    if (!(u > 0)) return USTOPS[0][1];
    for (let i = 1; i < USTOPS.length; i++)
      if (u <= USTOPS[i][0]) return rgbA(USTOPS[i - 1][1], USTOPS[i][1], (u - USTOPS[i - 1][0]) / (USTOPS[i][0] - USTOPS[i - 1][0]));
    return USTOPS[4][1];
  }
  const shade = (c, k) => `rgb(${Math.round(c[0] * k)},${Math.round(c[1] * k)},${Math.round(c[2] * k)})`;
  const crs = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const unit = a => { const n = Math.hypot(a[0], a[1], a[2]) || 1; return [a[0] / n, a[1] / n, a[2] / n]; };

  function prep(M) {                         // คำนวณครั้งเดียวต่อโมเดล: แกนหน้าตัดของคาน และแนวตั้งฉากของแผ่น
    if (M._prep) return M._prep;
    const X = M.xyz, ax = new Float32Array(M.beams.length * 9);
    M.beams.forEach((b, i) => {
      const a = b[0] * 3, c = b[1] * 3;
      const ex = unit([X[c] - X[a], X[c + 1] - X[a + 1], X[c + 2] - X[a + 2]]);
      let ey = crs(b.length > 11 ? [b[9], b[10], b[11]] : [0, 0, 1], ex);
      if (Math.hypot(...ey) < 1e-6) { ey = crs([1, 0, 0], ex); if (Math.hypot(...ey) < 1e-6) ey = crs([0, 1, 0], ex); }
      ey = unit(ey);
      ax.set([...ex, ...ey, ...crs(ex, ey)], i * 9);
    });
    const qn = new Float32Array(M.quads.length * 3);
    M.quads.forEach((q, i) => {
      const d1 = [0, 1, 2].map(k => X[3 * q[2] + k] - X[3 * q[0] + k]), d2 = [0, 1, 2].map(k => X[3 * q[3] + k] - X[3 * q[1] + k]);
      qn.set(unit(crs(d1, d2)), i * 3);
    });
    return (M._prep = { ax, qn });
  }

  /* ------------------ รูปทรงจริงจากไฟล์ ZW3D (ภาพ 3 มิติหลังนำเข้าแบบ) ------------------ */
  const CADG = { edge_front: "edge", edge_rear: "edge", long: "cadother", mount: "cadother", other: "cadother", wheel: "decor",
                 sub: "cadother", hinge: "cadother" };           // เฟรมล่าง · หูบานพับ (ดั้มพ์จากแบบ รุ่น 2.36): ไม่อยู่ในโมเดลคำนวณ
  const cadGroup = r => CADG[r] || r;
  const SHELLR = { floor: 1, front: 1, side: 1, tail: 1 };       // แผ่น: โหมดผลลัพธ์ใช้สีจาก Mesh ของโมเดลแทน
  // กลุ่มของชิ้นในแบบเทียบกับโมเดลที่เปิดอยู่: แผ่นที่โมเดลไม่ได้คิดกำลัง (ฝาข้างเปิดได้ ฝาท้าย หน้ากระบะที่ไม่ใช่หน้าโปร)
  // เป็น "ชิ้นอื่นในแบบ" — ตอนดูผลยังเห็นเป็นชิ้นสีเทา ไม่หายไปจากภาพ และซ่อนได้ด้วยปุ่มเดียวกัน (รุ่น 2.36)
  const cadGrpOf = (CM, M) => {
    if (CM._gm !== M) {
      CM._gm = M;
      CM._g = CM.grp.map((gn, si) => (SHELLR[CM.m.solids[si].r] && gn !== "decor" && !(M.quad_groups || []).includes(gn) ? "cadother" : gn));
    }
    return CM._g;
  };
  const CADGREY = [172, 178, 186];
  let cadWant = "";                          // รหัสภาพที่ขอไปแล้ว (กันขอซ้ำระหว่างรอหรือเมื่อไม่มีไฟล์)
  function cadPrep(m) {
    const np = m.ps.length, V = Float32Array.from(m.v), RI = Uint32Array.from(m.ri);
    const i0 = new Uint32Array(m.rl.length + 1), r0 = new Uint32Array(np + 1);
    let a = 0;
    m.rl.forEach((n, k) => { i0[k] = a; a += n; }); i0[m.rl.length] = a;
    a = 0;
    m.rn.forEach((n, k) => { r0[k] = a; a += n; }); r0[np] = a;
    const cen = new Float32Array(np * 3), size = new Float32Array(np), cls = new Int8Array(np), nrm = new Float32Array(np * 3);
    const half = m.tf / 2 + 0.5;
    for (let p = 0; p < np; p++) {
      const s = i0[r0[p]], e = i0[r0[p] + 1], lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9], c = [0, 0, 0];
      for (let k = s; k < e; k++) for (let d = 0; d < 3; d++) { const x = V[RI[k] * 3 + d]; c[d] += x; if (x < lo[d]) lo[d] = x; if (x > hi[d]) hi[d] = x; }
      for (let d = 0; d < 3; d++) cen[p * 3 + d] = c[d] / (e - s);
      size[p] = Math.hypot(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]);
      // ชั้นการวาด: ใต้พื้น / ระดับพื้น / เหนือพื้น — ผิวที่แนบใต้ท้องพื้น (ปีกบนของคาน) ต้องอยู่ชั้นใต้พื้น ไม่งั้นโผล่ทะลุแผ่นพื้น
      cls[p] = m.solids[m.ps[p]].r === "floor" ? 0 : hi[2] <= half ? -1 : lo[2] >= -half ? 1 : 0;
      const n = unit([m.pn[p * 3], m.pn[p * 3 + 1], m.pn[p * 3 + 2]]);
      nrm.set(n, p * 3);
    }
    const sorted = Float32Array.from(size).sort(), b = m.box, nv = V.length / 3;
    return { id: m.id, file: m.file, m, V, RI, RE: Uint8Array.from(m.re), i0, r0, cen, size, cls, nrm, np,
             grp: m.solids.map(x => cadGroup(cadWheel(x) ? "wheel" : x.r)), fastMin: np > 9000 ? sorted[np - 6000] : 0,
             bb: { c: [(b[0] + b[3]) / 2, (b[1] + b[4]) / 2, (b[2] + b[5]) / 2], r: Math.hypot(b[3] - b[0], b[4] - b[1], b[5] - b[2]) / 2 || 1 },
             sx: new Float32Array(nv), sy: new Float32Array(nv), key: new Float64Array(np) };
  }
  function cadWheel(x) {
    if (x.r === "wheel") return true;
    if (x.r !== "other" || !x.b) return false;
    const b = x.b, dx = b[3] - b[0], dy = b[4] - b[1], dz = b[5] - b[2];
    return dx >= 400 && dx <= 1400 && Math.abs(dx - dz) <= 0.08 * dx && dy <= 0.7 * dx && b[5] < 150;
  }
  async function cadEnsure() {
    const c = st.spec && st.spec.cad;
    if (!c || !c.id || (st.cad && st.cad.id === c.id) || cadWant === c.id) return;
    cadWant = c.id;
    try { st.cad = cadPrep(await get(`/api/fea/cad?id=${encodeURIComponent(c.id)}`)); st.cadMiss = ""; }
    catch (e) { st.cad = null; st.cadMiss = c.id; }
    if (st.spec && st.spec.cad && st.spec.cad.id === c.id) renderDocs();
  }
  const cadHas = () => !!(st.cad && st.spec && st.spec.cad && st.cad.id === st.spec.cad.id);
  const cadOn = () => cadHas() && st.view.cad !== false;
  /* ค่าผลของท่อนผิวคานแต่ละท่อน = ค่าสูงสุดของชิ้นคานในโมเดลที่อยู่ช่วงเดียวกัน (จุดที่เกินเกณฑ์ไม่ถูกเฉลี่ยหาย) */
  function cadField(CM, M, F, key) {
    if (CM._fM === M && CM._fk === key) return CM._fv;
    const X = M.xyz, nb = M.beams.length, m = CM.m;
    if (!M._bm) {
      M._bm = new Float32Array(nb * 3);
      M.beams.forEach((b, i) => { for (let d = 0; d < 3; d++) M._bm[3 * i + d] = (X[3 * b[0] + d] + X[3 * b[1] + d]) / 2 + b[5 + d]; });
    }
    const bm = M._bm, val = new Float32Array(CM.np).fill(-1);
    const cand = m.solids.map(sd => {
      const gi = M.beam_groups.indexOf(cadGroup(sd.r));
      if (gi < 0 || SHELLR[sd.r]) return null;
      const bx = sd.b, inb = [], all = [];
      for (let i = 0; i < nb; i++) {
        if (M.beams[i][2] !== gi) continue;
        all.push(i);
        if (bm[3 * i] >= bx[0] - 60 && bm[3 * i] <= bx[3] + 60 && bm[3 * i + 1] >= bx[1] - 60 && bm[3 * i + 1] <= bx[4] + 60 && bm[3 * i + 2] >= bx[2] - 60 && bm[3 * i + 2] <= bx[5] + 60) inb.push(i);
      }
      const ext = [bx[3] - bx[0], bx[4] - bx[1], bx[5] - bx[2]];
      return { list: inb.length ? inb : all, far: !inb.length, axis: ext.indexOf(Math.max(...ext)) };
    });
    for (let p = 0; p < CM.np; p++) {
      const c = cand[m.ps[p]];
      if (!c || !c.list.length) continue;
      const s = CM.i0[CM.r0[p]], e = CM.i0[CM.r0[p] + 1], ax = c.axis;
      let a0 = 1e9, a1 = -1e9;
      for (let k = s; k < e; k++) { const x = CM.V[CM.RI[k] * 3 + ax]; if (x < a0) a0 = x; if (x > a1) a1 = x; }
      let best = -1, near = -1, nd = 1e18;
      for (const i of c.list) {
        const t = bm[3 * i + ax];
        if (!c.far && t >= a0 - 30 && t <= a1 + 30 && F.beam[i] > best) best = F.beam[i];
        const d = c.far ? (bm[3 * i] - CM.cen[3 * p]) ** 2 + (bm[3 * i + 1] - CM.cen[3 * p + 1]) ** 2 + (bm[3 * i + 2] - CM.cen[3 * p + 2]) ** 2
                        : Math.abs(t - (a0 + a1) / 2);
        if (d < nd) { nd = d; near = i; }
      }
      val[p] = best >= 0 ? best : near >= 0 ? F.beam[near] : -1;
    }
    CM._fM = M; CM._fk = key; CM._fv = val;
    return val;
  }

  /* ภาพสำหรับรายงาน: วาดมุมมาตรฐานลง canvas นอกจอ (พื้นขาว สีธีมสว่าง) แล้วเก็บไว้กับฉบับที่บันทึก */
  function shots() {
    if (!st.res || !st.res.mesh) return [];
    const root = document.documentElement, th = root.getAttribute("data-theme"), keepV = JSON.stringify(st.view), out = [];
    root.setAttribute("data-theme", "light");
    try {
      for (const [title, yaw, el] of [["มองจากด้านบน", -0.65, 0.55], ["มองจากใต้ท้อง (โครงคานและจุดรองรับ)", -0.65, -0.5]]) {
        Object.assign(st.view, { case: ENV, mode: "util", yaw, el, zf: 1, pan: [0, 0], xray: false, mesh: false, anim: false, hide: {}, cad: false });
        const cv = document.createElement("canvas");
        cv._w = 1100; cv._h = 660;
        draw(cv);
        const g = cv.getContext("2d");
        g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.globalCompositeOperation = "destination-over";
        g.fillStyle = "#fff"; g.fillRect(0, 0, cv.width, cv.height);
        out.push({ title, data: cv.toDataURL("image/jpeg", 0.85) });
      }
    } catch (e) { /* ไม่มีภาพ = รายงานยังออกได้ */ }
    Object.assign(st.view, JSON.parse(keepV));
    if (th) root.setAttribute("data-theme", th); else root.removeAttribute("data-theme");
    return out;
  }
  async function saveShots(r) {
    try {
      const images = shots();
      if (images.length) await post("/api/fea/images", { id: r.id, rev: r.rev, images });
    } catch (e) { log(`เก็บภาพสำหรับรายงานไม่สำเร็จ (${e.message}) — รายงานฉบับนี้จะไม่มีภาพ`, "w"); }
  }

  const PATH_GRP = { "tow.joint": "drawbar", "floor.t": "floor", "floor.mat": "floor", "cross.sec": "cross", "cross.n": "cross", "cross.x": "cross",
    "rails.sec": "rail", "rails.spacing": "rail", "spine.sec": "spine", "edge.sec": "edge", "edge.front": "edge", "edge.rear": "edge",
    "inner.sec": "inner", "lower.sec": "lower", "lower.x": "lower", "sides.top": "top", "sides.post": "post", "sides.t": "side",
    "front.top": "top", "front.t": "front", "lift.cyl_sec": "cyl", "tow.drawbar": "drawbar", "tow.cross": "drawbar", "tow.cross_front": "drawbar", "tow.center": "drawbar", "tow.brace_sec": "drawbar", "tow.brace_x": "drawbar",
    "tow.axle_x": "decor", "tow.hanger_dx": "decor", "tow.equalizer": "decor",
    "box.post": "box_post", "box.pitch": "box_post", "box.top": "box_top", "box.skin_t": "box_skin", "box.h": "box_post" };
  const UNDER = { cross: 1, rail: 1, spine: 1, inner: 1, lower: 1, rib: 1, drawbar: 1, cyl: 1, decor: 1 };
  const DIMC = [200, 205, 212], HLC = "#1565d8";
  const across = (a, c) => Math.abs(a[0] - c[0]) < 1 && Math.abs(a[1] - c[1]) > 1;      // ท่อนตามแนวขวาง
  const PATH_SEL = {
    "front.top": (a, c, M) => across(a, c) && a[0] < M._L / 2, "sides.top": (a, c) => !across(a, c),
    "tow.cross": (a, c) => across(a, c), "tow.drawbar": (a, c) => !across(a, c),
  };
  function partBox(M, g, path) {
    const X = M.xyz, lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9], mids = [], bs = new Set(), qs = new Set();
    if (M._L == null) { let mx = 0; for (let i = 0; i < X.length; i += 3) mx = Math.max(mx, X[i]); M._L = mx; }
    const sel = PATH_SEL[path];
    const add = (p, mid) => { for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], p[k]); hi[k] = Math.max(hi[k], p[k]); } if (mid) mids.push(p); };
    const node = i => [X[3 * i], X[3 * i + 1], X[3 * i + 2]];
    if (g === "decor") for (const d of M.decor || []) { add(d.p); add(d.q); mids.push(d.p.map((a, k) => (a + d.q[k]) / 2)); }
    M.quads.forEach((q, i) => {
      if (M.quad_groups[q[4]] !== g) return;
      const a = node(q[0]), c = node(q[2]);
      qs.add(i); add(a); add(c); add(a.map((x, k) => (x + c[k]) / 2), true);
    });
    M.beams.forEach((b, i) => {
      if (M.beam_groups[b[2]] !== g) return;
      const a = node(b[0]).map((x, k) => x + b[5 + k]), c = node(b[1]).map((x, k) => x + b[5 + k]);
      if (sel && !sel(a, c, M)) return;
      bs.add(i); add(a); add(c); add(a.map((x, k) => (x + c[k]) / 2), true);
    });
    if (!mids.length) return null;
    const c = lo.map((a, k) => (a + hi[k]) / 2);
    // หมุดชี้ชิ้นจริง: ท่อนที่อยู่ใกล้กลางกลุ่มที่สุด (กลางกลุ่มของคานขวางหลายตัวอาจเป็นช่องว่างระหว่างคาน)
    let pin = mids[0], best = 1e18;
    for (const m of mids) { const d = (m[0] - c[0]) ** 2 + (m[1] - c[1]) ** 2 + (m[2] - c[2]) ** 2; if (d < best) { best = d; pin = m; } }
    return { c, r: Math.max(150, Math.hypot(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) / 2), pin, bs, qs, sub: !!sel, lo, hi };
  }
  function pickPart(path, label) {
    const v = st.view, g = PATH_GRP[path], M = st.res && st.res.mesh, bx = g && M ? partBox(M, g, path) : null;
    if (!bx) { v.pick = v.focus = null; return false; }
    Object.assign(v, { pick: g, pickPath: path, pickLabel: label || GL[g] || g, focus: bx, pan: [0, 0], zf: 1, anim: false,
                       el: UNDER[g] ? -0.5 : 0.55, yaw: Math.abs(v.yaw) < 0.25 || Math.abs(v.yaw) > 1.3 ? -0.65 : v.yaw });
    v.hide[g] = false;
    if (g === "decor") v.hide.decor = false;
    return true;
  }
  function unpick() { Object.assign(st.view, { pick: null, pickPath: null, focus: null, marks: null, zf: 1, pan: [0, 0] }); }
  /* ---------- ชี้ตำแหน่งที่ต้องแก้บนโมเดล (รุ่น 2.22): ให้ผู้เขียนแบบเห็นว่าทางแก้แต่ละข้อคือชิ้นไหนของคัน ----------
     ชิ้นที่ต้องแก้ = สีน้ำเงิน ชิ้นอื่นจาง · ตำแหน่งใหม่ (คานที่แทรก ศูนย์ชุดเพลาใหม่) = เส้นแดงพร้อมระยะจากขอบหน้าพื้น */
  function locOf(x) {
    const M = st.res && st.res.mesh, g = PATH_GRP[x.path];
    if (!M || !g || !partBox(M, g, x.path)) return null;
    const d = (x.detail || {}).draw || {}, marks = [];
    const span = partBox(M, "cross") || partBox(M, "floor") || partBox(M, g, x.path);
    const y0 = span.lo[1], y1 = span.hi[1];
    if (x.path === "cross.x" && d.type === "plan") {
      const z = (partBox(M, "cross") || span).c[2];
      for (const xx of d.new || []) marks.push({ p: [xx, y0, z], q: [xx, y1, z], t: `${n0(xx)}` });
    }
    if (x.path === "tow.axle_x" && d.type === "axle") {
      const z = partBox(M, "decor").c[2];
      marks.push({ p: [d.a0, y0, z], q: [d.a0, y1, z], t: `เดิม ${n0(d.a0)}`, old: 1 });
      marks.push({ p: [d.a1, y0, z], q: [d.a1, y1, z], t: `ศูนย์ชุดเพลาใหม่ ${n0(d.a1)} มม.` });
    }
    const fl = partBox(M, "floor") || span, ym = (fl.lo[1] + fl.hi[1]) / 2;      // บอกด้านหน้า/ท้ายของพื้น — ระยะทุกค่าวัดจากขอบหน้า
    marks.push({ tag: 1, p: [fl.lo[0], ym, fl.c[2]], t: "◀ ขอบหน้าพื้น (0)" }, { tag: 1, p: [fl.hi[0], ym, fl.c[2]], t: `ขอบท้าย (${n0(fl.hi[0] - fl.lo[0])}) ▶` });
    const label = x.path === "cross.x" ? "คานขวาง — เพิ่ม/จัดตำแหน่งตามเส้นแดง" : x.path === "tow.axle_x" ? "ชุดเพลา — ย้ายไปที่เส้นแดง" : x.part;
    return { path: x.path, g, label, marks };
  }
  // ภาพนิ่งสองมุม: ทั้งคัน (ชิ้นนี้อยู่ตรงไหน) และภาพขยายที่ชิ้น — วาดจากโมเดลของแบบปัจจุบัน
  function locShots(x, paper) {              // paper = ภาพสำหรับใบพิมพ์: สีชุดสว่าง พื้นขาว
    const L = locOf(x);
    if (!L) return [];
    const v = st.view, keep = { ...v, hide: { ...v.hide }, pan: [...v.pan] }, out = [];
    const root = document.documentElement, th = root.getAttribute("data-theme");
    if (paper) root.setAttribute("data-theme", "light");
    try {
      const under = !!UNDER[L.g];
      for (const [title, whole, el] of [[`ทั้งคัน มองจาก${under ? "ใต้ท้อง" : "ด้านบน"}`, true, under ? -0.5 : 0.55], [`ภาพขยาย มองจากอีกด้าน (${under ? "ใต้ท้อง" : "ด้านบน"})`, false, under ? -0.62 : 0.62]]) {
        Object.assign(v, { case: ENV, mode: "none", xray: false, mesh: false, anim: false, hide: { bal: true }, cad: false });
        pickPart(L.path, L.label);
        Object.assign(v, { yaw: whole ? -0.65 : 0.8, el, zf: 1, pan: [0, 0], marks: L.marks });
        const cv = document.createElement("canvas");
        cv._w = paper ? 540 : 760; cv._h = paper ? 320 : 440; cv._pick = true; cv._whole = whole; cv._plain = true;      // ใบพิมพ์: ภาพเล็กลง ตัวหนังสือบนภาพจึงอ่านได้เมื่อย่อลงกระดาษ
        draw(cv);
        if (paper) {
          const g = cv.getContext("2d");
          g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.globalCompositeOperation = "destination-over";
          g.fillStyle = "#fff"; g.fillRect(0, 0, cv.width, cv.height);
        }
        out.push({ title, data: paper ? cv.toDataURL("image/jpeg", 0.88) : cv.toDataURL("image/png") });
      }
    } catch (e) { /* ไม่มีภาพ = ยังกดเปิดในภาพ 3 มิติได้ */ }
    if (paper) { if (th) root.setAttribute("data-theme", th); else root.removeAttribute("data-theme"); }
    Object.keys(v).filter(k => !(k in keep)).forEach(k => { v[k] = undefined; });
    Object.assign(v, keep);
    return out;
  }
  function locHtml(x, i) {
    const imgs = locShots(x), L = locOf(x);
    if (!L) return `<p class="note">ชิ้นนี้ไม่มีในภาพโมเดลของแบบปัจจุบัน</p>`;
    return `<div class="fx-loc-imgs">${imgs.map(m => `<figure><img src="${m.data}" alt="${esc(m.title)}"><figcaption>${esc(m.title)}</figcaption></figure>`).join("")}</div>
      <p class="fx-loc-leg"><span><i class="hl"></i>ชิ้นที่ต้องแก้: <b>${esc(L.label)}</b></span>${L.marks.some(m => !m.old && !m.tag) ? `<span><i class="nw"></i>ตำแหน่งใหม่ (ระยะจากขอบหน้าพื้น มม.)</span>` : ""}${L.marks.some(m => m.old) ? `<span><i class="od"></i>ตำแหน่งเดิม</span>` : ""}<span><i class="dm"></i>ชิ้นอื่น (ไม่ต้องแก้ในข้อนี้)</span>
        <button class="btn sm ghost" data-fx-goto="${i}" title="ไปที่ภาพ 3 มิติของหน้าผล — หมุน ขยาย และดูมุมอื่นได้ · หน้าต่างนี้ย่อไปอยู่ด้านข้าง ไม่ปิด (กด ขยายเต็ม เพื่อกลับมา)">หมุนดูในภาพ 3 มิติ ▶</button></p>
      <p class="note">ภาพจากโมเดลของแบบปัจจุบัน (ก่อนแก้) — ใช้บอกว่าต้องแก้ชิ้นไหน ตรงไหนของคัน · ขนาดและระยะให้ยึดตัวเลขในข้อนี้</p>`;
  }
  function locGoto(x) {
    const L = locOf(x);
    if (!L) return;
    if (pickPart(L.path, L.label)) st.view.marks = L.marks;
    renderDocs(); showView();
    dlgSide(true);                                            // 2.74: หน้าต่างผู้ช่วยย่อไปอยู่ข้างภาพ ไม่ปิด
  }
  // ผลใหม่ของแบบเดิม: กรอบชิ้นที่เลือกต้องอ่านจากโมเดลใหม่ (ขนาดอาจเปลี่ยน) · ชิ้นนั้นไม่มีแล้ว = เลิกเลือก
  function repick(M) {
    const v = st.view;
    if (!v.pick) return;
    const bx = M ? partBox(M, v.pick, v.pickPath) : null;
    if (bx) v.focus = bx; else unpick();
  }

  function draw(off) {
    if (!(off instanceof HTMLCanvasElement)) off = null;
    const cv = off || $("#feaCanvas");
    if (!cv || !st.res || !st.res.mesh) return;
    const M = st.res.mesh, C = caseData(M);
    if (!C) return;
    const v = st.view, isEnv = v.case === ENV, plain = !!(off && off._plain), mode = plain ? "none" : isEnv ? "util" : v.mode;
    const dpr = off ? 1 : window.devicePixelRatio || 1, w = off ? off._w : cv.clientWidth, h = off ? off._h : cv.clientHeight;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
    const g = cv.getContext("2d");
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    const nn = M.xyz.length / 3, X = M.xyz, U = C.u;
    if (!M._b) {
      const lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
      for (let i = 0; i < nn; i++) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], X[3 * i + k]); hi[k] = Math.max(hi[k], X[3 * i + k]); }
      M._b = { c: lo.map((a, k) => (a + hi[k]) / 2), r: Math.hypot(hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2]) / 2 || 1 };
    }
    const CM = cadOn() ? st.cad : null, BB = CM ? CM.bb : M._b;
    const P = prep(M), foc = (!off || off._pick) && v.pick && v.focus ? v.focus : null, whole = !!(off && off._whole), cen = foc && !whole ? foc.c : BB.c;
    let umax = 0;
    for (let i = 0; i < U.length; i++) { const a = Math.abs(U[i]); if (a > umax) umax = a; }
    // ขนาดจริง (×1) = วาดการเสียรูปเท่าของจริง ไม่ขยาย · ปกติขยายให้เห็นทิศทางการเสียรูป (บอกจำนวนเท่าข้างแถบเลื่อน)
    const full = umax > 0 ? (v.real ? 1 : v.amp * 0.06 * 2 * M._b.r / umax) : 0;
    const playing = v.anim && !isEnv && full > 0 && !CM;
    const pl = !playing ? { k: 1, ph: "" } : v.animK != null ? { k: Math.max(0, Math.min(1, +v.animK)), ph: +v.animK >= 1 ? "hold" : "load" }
      : playAt((performance.now() - (v.t0 || 0)) / 1000);
    // โหมดรูปทรง = รูปจริงก่อนรับน้ำหนัก (ไม่ขยายการเสียรูป) เว้นแต่กำลังเล่นภาพเคลื่อนไหว
    const amp = CM ? 0 : full * (playing ? pl.k : mode === "none" ? 0 : 1);
    const cyw = Math.cos(v.yaw), syw = Math.sin(v.yaw), ce = Math.cos(v.el), se = Math.sin(v.el);
    const zoom = v.zf * 0.46 * Math.min(w, h * 1.3) / (foc && !whole ? Math.min(BB.r, Math.max(foc.r * 1.1, BB.r / 2.4)) : BB.r);      // ภาพเตี้ย-กว้าง (จอโน้ตบุ๊ก): ต้องเห็นทั้งคัน ไม่ล้นขอบล่าง
    const ox = w / 2 + v.pan[0], oy = h / 2 + v.pan[1];
    // เวกเตอร์ → จอ [x, y, ความลึก] (ความลึกมาก = ไกลจากผู้มอง)
    const SV = (x, y, z) => { const xr = x * cyw - y * syw, yr = x * syw + y * cyw; return [xr * zoom, -(yr * se + z * ce) * zoom, yr * ce - z * se]; };
    const SP = (x, y, z) => { const a = SV(x - cen[0], y - cen[1], z - cen[2]); a[0] += ox; a[1] += oy; return a; };
    const px = new Float32Array(nn), py = new Float32Array(nn), pd = new Float32Array(nn);
    for (let i = 0; i < nn; i++) {
      const a = SP(X[3 * i] + U[3 * i] * amp, X[3 * i + 1] + U[3 * i + 1] * amp, X[3 * i + 2] + U[3 * i + 2] * amp);
      px[i] = a[0]; py[i] = a[1]; pd[i] = a[2];
    }
    const F0 = fieldOf(M, C, mode), css = getComputedStyle(document.documentElement);
    // ระหว่างเล่น: ค่าสีตามน้ำหนักที่ลงแล้ว (สเกลสีคงเดิม = ค่าที่น้ำหนักเต็ม)
    const F = playing && F0 && pl.k < 1 ? { ...F0, node: Array.from(F0.node, x => x * pl.k), beam: Array.from(F0.beam, x => x * pl.k) } : F0;
    const ink = css.getPropertyValue("--ink-3").trim() || "#888";
    const sfY = (M && M.sf) || 1.5;                          // เทียบเกณฑ์ ÷ sfY = เทียบจุดคราก
    const colA = F ? (F.util ? palUY(sfY) : (x => palA(x / (F.max || 1)))) : null;
    const camAbove = se >= 0, fine = v.mesh && !!F;
    // พื้น (z = 0) เป็นระนาบแบ่ง: มองจากบน วาดของใต้พื้นก่อน · มองจากใต้ วาดของบนพื้นก่อน — แผ่นพื้นจึงบังคานได้ถูกต้อง
    const layer = below => (below === camAbove ? 0 : 1) * 1e7;
    // ภาพจากไฟล์แบบ: สามชั้น ใต้พื้น · แผ่นพื้น · เหนือพื้น (ลำดับกลับเมื่อมองจากใต้ท้อง)
    const lay3 = c => (camAbove ? c + 1 : 1 - c) * 1e7;
    const lit = (n, two) => { let d = n[0] * LIGHT[0] + n[1] * LIGHT[1] + n[2] * LIGHT[2]; if (two && d < 0) d = -d * 0.35; return 0.5 + 0.5 * d; };
    const kShade = hl => (F ? 0.80 + 0.20 * hl : 0.56 + 0.44 * hl);
    const items = [];                        // [คีย์เรียง, จุด, สีเติม, สีเส้น, ความทึบ, จุดรูกลวง]
    const mk = { val: -1, x: 0, y: 0, part: "" };
    const alphaS = v.xray ? 0.3 : 1;
    // ชิ้นที่เลือกจากต้นไม้: ชิ้นอื่นจางเป็นสีเทา ค่าสูงสุดบนภาพนับเฉพาะชิ้นที่เลือก
    const pick = foc && !playing ? v.pick : null, dimA = 0.13;
    const dimG = gname => !!pick && gname !== pick;
    // ภาพจากไฟล์แบบที่ไม่มีชิ้นกลุ่มนี้ (เช่น ขอบบนฝา เสาฝา คานรับกระบอก): วาดคานของโมเดลคำนวณเฉพาะชิ้นที่เลือกแทน
    const pickBeam = !!pick && !!CM && !CM.grp.includes(pick);

    if (!CM || F) M.quads.forEach((q, i) => {
      const gname = M.quad_groups[q[4]];
      if (v.hide[gname]) return;
      const n = [P.qn[3 * i], P.qn[3 * i + 1], P.qn[3 * i + 2]];
      const nd = SV(n[0], n[1], n[2])[2];
      const hl = lit(nd > 0 ? [-n[0], -n[1], -n[2]] : n, false);
      let c;
      const dim = dimG(gname);
      if (F) {
        // เฉดตามค่าสูงสุดของสี่มุมในโหมดใช้กำลัง (จุดที่เกินเกณฑ์ต้องไม่ถูกเฉลี่ยให้หาย)
        const a = F.node[q[0]], b = F.node[q[1]], cc = F.node[q[2]], d = F.node[q[3]];
        c = colA(F.util ? Math.max(a, b, cc, d) : (a + b + cc + d) / 4);
        if (!dim) for (let k = 0; k < 4; k++) if (F.node[q[k]] > mk.val) { mk.val = F.node[q[k]]; mk.x = px[q[k]]; mk.y = py[q[k]]; mk.part = gname; }
      } else c = GCOL[gname] || GCOL.floor;
      if (dim) c = DIMC;
      const fill = shade(c, kShade(hl));
      const zc = (X[3 * q[0] + 2] + X[3 * q[2] + 2]) / 2;
      items.push([(CM ? lay3(gname === "floor" ? 0 : zc < -1e-6 ? -1 : 1) : layer(zc < -1e-6)) - (pd[q[0]] + pd[q[1]] + pd[q[2]] + pd[q[3]]) / 4,
                  [px[q[0]], py[q[0]], px[q[1]], py[q[1]], px[q[2]], py[q[2]], px[q[3]], py[q[3]]],
                  fill, fine ? ink : fill, dim ? dimA : gname === "box_skin" ? (F ? 0.55 : v.xray ? 0.15 : 0.32) : alphaS, null, fine ? 0.35 : gname === "box_skin" ? 0 : 1]);
    });
    // ผนังตู้แบบเสา + ขอบบน (2.13): แผ่นผนังไม่อยู่ในการคำนวณ — วาดจาง ๆ ให้เห็นรูปตู้ ซ่อนได้ที่ปุ่ม "แผ่นผนังตู้"
    const BG = M.box_ghost;
    if (BG && !v.hide.box_skin && !CM) BG.lines.forEach(line => {
      for (let k = 0; k + 1 < line.length; k++) {
        const a = line[k], b = line[k + 1];
        const pa = [px[a], py[a]], pb = [px[b], py[b]];
        const ta = SP(X[3 * a] + U[3 * a] * amp, X[3 * a + 1] + U[3 * a + 1] * amp, X[3 * a + 2] + U[3 * a + 2] * amp + BG.h);
        const tb = SP(X[3 * b] + U[3 * b] * amp, X[3 * b + 1] + U[3 * b + 1] * amp, X[3 * b + 2] + U[3 * b + 2] * amp + BG.h);
        const fill = shade(GCOL.box_skin, 0.9);
        items.push([layer(false) - (pd[a] + pd[b] + ta[2] + tb[2]) / 4, [pa[0], pa[1], pb[0], pb[1], tb[0], tb[1], ta[0], ta[1]],
                    fill, fill, dimG("box_skin") ? dimA * 0.5 : 0.2, null, 0]);
      }
    });

    // แท่งหน้าตัดสี่เหลี่ยมระหว่างสองจุด: ด้านข้าง 4 ด้าน + ปลายเปิด (วาดเฉพาะด้านที่หันเข้าหาผู้มอง)
    function prism(A, B, exW, eyW, ezW, r, c, lay, capA, capB, bias, al = alphaS, sk = null) {
      const ey = SV(eyW[0], eyW[1], eyW[2]), ez = SV(ezW[0], ezW[1], ezW[2]);
      const y0 = r[2] - r[0] / 2, y1 = r[2] + r[0] / 2, z0 = r[3] - r[1] / 2, z1 = r[3] + r[1] / 2;
      const pt = (E, y, z) => [E[0] + y * ey[0] + z * ez[0], E[1] + y * ey[1] + z * ez[1], E[2] + y * ey[2] + z * ez[2]];
      const a = [pt(A, y0, z0), pt(A, y1, z0), pt(A, y1, z1), pt(A, y0, z1)], b = [pt(B, y0, z0), pt(B, y1, z0), pt(B, y1, z1), pt(B, y0, z1)];
      const sides = [[0, 1, [-ezW[0], -ezW[1], -ezW[2]], -ez[2]], [1, 2, eyW, ey[2]], [2, 3, ezW, ez[2]], [3, 0, [-eyW[0], -eyW[1], -eyW[2]], -ey[2]]];
      for (const [i, j, n, nd] of sides) {
        if (nd >= 0 && !v.xray) continue;
        const fill = shade(c, kShade(lit(n, false)));
        items.push([lay - (a[i][2] + a[j][2] + b[i][2] + b[j][2]) / 4 - bias, [a[i][0], a[i][1], a[j][0], a[j][1], b[j][0], b[j][1], b[i][0], b[i][1]],
                    fill, sk || shade(c, 0.5), al, null, sk ? 0.9 : 0.35, sk ? 1.1 : 0]);
      }
      const ed = B[2] - A[2];
      for (const [on, E, nd, n] of [[capA, a, -ed, [-exW[0], -exW[1], -exW[2]]], [capB, b, ed, exW]]) {
        if (!on || (nd >= 0 && !v.xray)) continue;
        let hole = null;
        const t = r[4];
        if (t > 0 && r[0] > 2.5 * t && r[1] > 2.5 * t) {
          const O = E === a ? A : B;
          hole = [[y0 + t, z0 + t], [y1 - t, z0 + t], [y1 - t, z1 - t], [y0 + t, z1 - t]].flatMap(([y, z]) => pt(O, y, z).slice(0, 2));
        }
        items.push([lay - (E[0][2] + E[1][2] + E[2][2] + E[3][2]) / 4 - bias - 0.5, E.flatMap(q => [q[0], q[1]]),
                    shade(c, kShade(lit(n, false)) * 1.04), sk || shade(c, 0.5), al, hole, sk ? 0.9 : 0.5, sk ? 1.1 : 0]);
      }
    }

    const bseg = [];                          // ท่อนคานบนจอ ให้เมาส์ชี้แล้วอ่านค่าของคานได้
    M.beams.forEach((b, i) => {
      const gname = M.beam_groups[b[2]];
      if (v.hide[gname]) return;
      const o = SV(b[5], b[6], b[7]);
      const A = [px[b[0]] + o[0], py[b[0]] + o[1], pd[b[0]] + o[2]], B = [px[b[1]] + o[0], py[b[1]] + o[1], pd[b[1]] + o[2]];
      const dim = dimG(gname) || (!!pick && foc.sub && !foc.bs.has(i));
      if (!dim) bseg.push([A[0], A[1], B[0], B[1], i]);
      const c = dim ? DIMC : F ? colA(F.beam[i]) : (GCOL[gname] || GCOL.rail);
      if (F && !dim && F.beam[i] > mk.val) { mk.val = F.beam[i]; mk.x = (A[0] + B[0]) / 2; mk.y = (A[1] + B[1]) / 2; mk.part = gname; }
      if (CM && !(pickBeam && !dim)) return;  // ภาพจากไฟล์แบบวาดคานด้วยรูปทรงจริงแทน
      const k = i * 9, ax = P.ax;
      const exW = [ax[k], ax[k + 1], ax[k + 2]], eyW = [ax[k + 3], ax[k + 4], ax[k + 5]], ezW = [ax[k + 6], ax[k + 7], ax[k + 8]];
      const zc = (X[3 * b[0] + 2] + X[3 * b[1] + 2]) / 2 + b[7];
      const below = zc < -1e-6;
      // เสาที่แนบผนัง: ดันลำดับวาดไปทางด้านที่เสาอยู่ จะได้ไม่สลับกับแผ่นผนัง
      const bias = !below && (b[5] || b[6]) ? Math.sign(o[2]) * -60 : 0;
      const rects = M.secs && M.secs[b[8]] ? M.secs[b[8]].rects : [[b[4], b[3], 0, 0, 0, 0]];
      const cap = b.length > 12 ? b[12] : 0;
      for (const r of rects) prism(A, B, exW, eyW, ezW, r, c, CM ? lay3(below ? -1 : 1) : layer(below), cap & 1, cap & 2, bias, dim ? dimA : alphaS, pick && !dim ? HLC : null);
    });

    // ชิ้นส่วนประกอบภาพ: ล้อ เพลา แหนบ หัวลาก (ไม่อยู่ในการคำนวณ)
    const cadWh = !!CM && CM.grp.includes("decor"), cadTyre = cadWh && (!M.decor || !M.decor.length || !!M.decor_cad);
    if (M.decor && !v.hide.decor) for (const d of M.decor) {
      if (CM && d.p[0] < 0 && d.q[0] < 0) continue;     // หัวลาก/ขาตั้งอยู่ในไฟล์แบบแล้ว
      if (cadTyre && (d.c === "tyre" || d.c === "rim")) continue;
      const dimD = dimG("decor"), aD = dimD ? dimA : alphaS;
      const c = dimD ? DIMC : DCOL[d.c] || DCOL.axle, A = SP(...d.p), B = SP(...d.q);
      const exW = unit([d.q[0] - d.p[0], d.q[1] - d.p[1], d.q[2] - d.p[2]]);
      let eyW = crs([0, 0, 1], exW);
      if (Math.hypot(...eyW) < 1e-6) eyW = crs([1, 0, 0], exW);
      eyW = unit(eyW);
      const ezW = crs(exW, eyW), lay = CM ? lay3(-1) : layer(true);
      if (d.t === "box") { prism(A, B, exW, eyW, ezW, [d.w, d.h, 0, 0, 0, 0], c, lay, 1, 1, 0, aD, pick && !dimD ? HLC : null); continue; }
      const N = d.r > 100 ? 26 : 12, ring = [], nrm = [];
      for (let k = 0; k < N; k++) {
        const t = 2 * Math.PI * k / N, cs = Math.cos(t), sn = Math.sin(t);
        const n = [eyW[0] * cs + ezW[0] * sn, eyW[1] * cs + ezW[1] * sn, eyW[2] * cs + ezW[2] * sn];
        nrm.push(n); ring.push(SV(n[0] * d.r, n[1] * d.r, n[2] * d.r));
      }
      for (let k = 0; k < N; k++) {
        const k2 = (k + 1) % N, n = unit([nrm[k][0] + nrm[k2][0], nrm[k][1] + nrm[k2][1], nrm[k][2] + nrm[k2][2]]);
        if (ring[k][2] + ring[k2][2] >= 0 && !v.xray) continue;
        const fill = shade(c, 0.5 + 0.6 * lit(n, false));
        items.push([lay - (A[2] + B[2] + ring[k][2] + ring[k2][2]) / 2,
                    [A[0] + ring[k][0], A[1] + ring[k][1], A[0] + ring[k2][0], A[1] + ring[k2][1], B[0] + ring[k2][0], B[1] + ring[k2][1], B[0] + ring[k][0], B[1] + ring[k][1]],
                    fill, fill, aD, null, 1]);
      }
      const ed = B[2] - A[2];
      for (const [E, nd, n] of [[A, -ed, [-exW[0], -exW[1], -exW[2]]], [B, ed, exW]]) {
        if (nd >= 0 && !v.xray) continue;
        const fill = shade(c, 0.5 + 0.6 * lit(n, false));
        items.push([lay - E[2] + (nd < 0 ? 0.6 : 0), ring.flatMap(q => [E[0] + q[0], E[1] + q[1]]), fill, shade(c, 0.6), aD, null, 0.6]);
      }
    }

    items.sort((a, b) => a[0] - b[0]);
    g.lineJoin = "round"; g.lineCap = "round";
    // ---- ท่อนผิวจากไฟล์แบบ: ฉายจุด คัดด้านที่หันเข้าหาผู้มอง เรียงจากไกลมาใกล้ แล้ววาดสลับกับแผ่นของโมเดล
    let vis = null, ci = 0, piece = null;
    if (CM) {
      const m = CM.m, VV = CM.V, nV = VV.length / 3, sx = CM.sx, sy = CM.sy, RI = CM.RI, RE = CM.RE, key = CM.key;
      for (let i = 0; i < nV; i++) {
        const x = VV[3 * i] - cen[0], y = VV[3 * i + 1] - cen[1], z = VV[3 * i + 2] - cen[2];
        const xr = x * cyw - y * syw, yr = x * syw + y * cyw;
        sx[i] = xr * zoom + ox; sy[i] = -(yr * se + z * ce) * zoom + oy;
      }
      const vals = F ? cadField(CM, M, F, `${v.case}|${mode}`) : null;
      const fast = !!v.fast && CM.fastMin > 0, NR = CM.nrm, CN = CM.cen;
      vis = [];
      const CG = cadGrpOf(CM, M);
      for (let p = 0; p < CM.np; p++) {
        const si = m.ps[p];
        if (v.hide[CG[si]] || (cadWh && !cadTyre && CG[si] === "decor") || (F && SHELLR[m.solids[si].r] && CG[si] !== "cadother") || (fast && CM.size[p] < CM.fastMin)) continue;
        if (!(m.pf[p] & 2) && !v.xray && (NR[3 * p] * syw + NR[3 * p + 1] * cyw) * ce - NR[3 * p + 2] * se >= 0) continue;
        const x = CN[3 * p] - cen[0], y = CN[3 * p + 1] - cen[1], z = CN[3 * p + 2] - cen[2];
        key[p] = lay3(CM.cls[p]) - ((x * syw + y * cyw) * ce - z * se);
        vis.push(p);
      }
      vis.sort((a, b) => key[a] - key[b]);
      piece = p => {
        const si = m.ps[p], fl = m.pf[p], n = [NR[3 * p], NR[3 * p + 1], NR[3 * p + 2]];
        let c, al = alphaS;
        const dim = dimG(CG[si]);
        if (CG[si] === "decor") c = F || m.pc[p] < 0 ? DCOL.tyre : m.cols[m.pc[p]];   // ล้อในแบบ: ยางสีเข้ม ไม่จางเป็นชิ้นสีเทา
        else if (F) {
          if (vals[p] >= 0) c = colA(F.util ? vals[p] : vals[p] / (F.max || 1));
          else { c = [198, 202, 208]; al = alphaS * 0.6; }
        } else c = m.pc[p] >= 0 ? m.cols[m.pc[p]] : (GCOL[CG[si]] || CADGREY);
        if (dim) { c = DIMC; al = dimA; }
        else if (CG[si] === "box") al *= v.xray ? 0.5 : 0.22;       // ตู้: โปร่งให้เห็นโครงล่างข้างใน (2.13)
        const two = fl & 2 ? (n[0] * syw + n[1] * cyw) * ce - n[2] * se > 0 : false;
        const fill = shade(c, kShade(lit(two ? [-n[0], -n[1], -n[2]] : n, false)));
        const ra = CM.r0[p], rb = CM.r0[p + 1];
        g.beginPath();
        for (let r = ra; r < rb; r++) {
          const s = CM.i0[r], e = CM.i0[r + 1];
          g.moveTo(sx[RI[s]], sy[RI[s]]);
          for (let k = s + 1; k < e; k++) g.lineTo(sx[RI[k]], sy[RI[k]]);
          g.closePath();
        }
        g.globalAlpha = al; g.fillStyle = fill;
        if (rb - ra > 1) g.fill("evenodd"); else g.fill();
        if (fast) return;
        g.strokeStyle = fill; g.lineWidth = 0.8; g.stroke();          // ปิดรอยต่อระหว่างท่อนที่ตัด
        if (fl & 1 || CM.size[p] * zoom < 7) return;
        g.beginPath();                                                 // เส้นขอบจริงของผิว
        for (let r = ra; r < rb; r++) {
          const s = CM.i0[r], e = CM.i0[r + 1];
          for (let k = s; k < e; k++) if (RE[k]) { const b = RI[k + 1 < e ? k + 1 : s]; g.moveTo(sx[RI[k]], sy[RI[k]]); g.lineTo(sx[b], sy[b]); }
        }
        if (pick && !dim) { g.globalAlpha = 0.9; g.strokeStyle = HLC; g.lineWidth = 1.1; }
        else { g.globalAlpha = al * 0.42; g.strokeStyle = shade(c, 0.42); g.lineWidth = 0.6; }
        g.stroke();
      };
    }
    for (const it of items) {
      if (vis) while (ci < vis.length && CM.key[vis[ci]] <= it[0]) piece(vis[ci++]);
      const p = it[1];
      g.beginPath(); g.moveTo(p[0], p[1]);
      for (let k = 2; k < p.length; k += 2) g.lineTo(p[k], p[k + 1]);
      g.closePath();
      g.globalAlpha = it[4]; g.fillStyle = it[2]; g.fill();
      g.globalAlpha = it[4] * it[6]; g.strokeStyle = it[3]; g.lineWidth = it[7] || (it[3] === it[2] ? 1.2 : 0.6); g.stroke();
      if (it[5]) {                           // รูกลวงของเหล็กกล่องที่ปลายเปิด
        const q = it[5];
        g.beginPath(); g.moveTo(q[0], q[1]);
        for (let k = 2; k < 8; k += 2) g.lineTo(q[k], q[k + 1]);
        g.closePath(); g.globalAlpha = it[4]; g.fillStyle = "#1b222b"; g.fill();
      }
    }
    if (vis) while (ci < vis.length) piece(vis[ci++]);
    g.globalAlpha = 1;

    // ของบรรทุกที่วางเป็นจุด/พาเลทของกรณีนี้ — กรอบโปร่งบนพื้น
    const info = st.res.cases.find(c => c.key === v.case);
    if (M.patches && !v.hide.load) for (const pt of M.patches) {
      // ภาพรวมทุกกรณี (2.42): แสดงกรอบของหนัก/พาเลทที่กรอกตำแหน่งไว้ด้วย — เดิมต้องเลือกกรณีนั้นก่อนจึงเห็น
      if (!(isEnv ? pt.name.startsWith("pallet") && !!(st.spec.pallets || []).length
        : v.case === "point" ? pt.name === "point" : v.case.startsWith("pallet") && pt.name.startsWith("pallet"))) continue;
      const hgt = Math.min(900, 0.6 * Math.min(pt.x1 - pt.x0, pt.y1 - pt.y0));
      const cn = z => [[pt.x0, pt.y0], [pt.x1, pt.y0], [pt.x1, pt.y1], [pt.x0, pt.y1]].map(([x, y]) => SP(x, y, z));
      const lo = cn(2), hi = cn(camAbove ? hgt : 2);
      g.strokeStyle = "#1f5fbf"; g.fillStyle = "rgba(47,111,214,.16)"; g.lineWidth = 1.4; g.setLineDash([5, 4]);
      const poly = q => { g.beginPath(); q.forEach((a, k) => (k ? g.lineTo(a[0], a[1]) : g.moveTo(a[0], a[1]))); g.closePath(); };
      poly(lo); g.fill(); g.stroke();
      if (camAbove) { poly(hi); g.fill(); g.stroke(); for (let k = 0; k < 4; k++) { g.beginPath(); g.moveTo(lo[k][0], lo[k][1]); g.lineTo(hi[k][0], hi[k][1]); g.stroke(); } }
      g.setLineDash([]);
      const cxp = (hi[0][0] + hi[2][0]) / 2, cyp = (hi[0][1] + hi[2][1]) / 2, txt = `${n0(pt.kg)} กก.`;
      g.font = "600 12px 'IBM Plex Sans Thai', sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
      g.lineWidth = 3; g.strokeStyle = "rgba(255,255,255,.85)"; g.strokeText(txt, cxp, cyp);
      g.fillStyle = "#174a96"; g.fillText(txt, cxp, cyp); g.textAlign = "left";
    }
    // จุดรองรับของกรณีนี้
    const sup = info ? (M.supports[info.support] || []) : [];
    const stepS = sup.length > 60 ? Math.ceil(sup.length / 40) : 1;
    g.fillStyle = "#1c9a57"; g.strokeStyle = "#fff"; g.lineWidth = 1;
    sup.forEach(([n], i) => {
      if (i % stepS) return;
      g.beginPath(); g.moveTo(px[n], py[n]); g.lineTo(px[n] - 6, py[n] + 11); g.lineTo(px[n] + 6, py[n] + 11); g.closePath(); g.fill(); g.stroke();
    });
    let balLg = true;                                        // แผงคำอธิบายสีมีขนาดแล้วตอนวางป้ายหรือยัง
    const BL = st.res.balance, balOn = !!BL && !v.hide.bal && !playing && !pick, used = [];   // ป้ายที่วางแล้ว (กันป้ายทับกัน)
    if (pick && (v.marks || []).length) {                   // ตำแหน่งใหม่ที่ทางแก้กำหนด (คานที่แทรก · ศูนย์ชุดเพลา): เส้นแดง + ระยะ
      g.font = "600 12px 'IBM Plex Sans Thai', sans-serif"; g.textBaseline = "middle"; g.textAlign = "left";
      v.marks.forEach((m, i) => {
        if (m.tag) {
          const a = SP(...m.p), tw = g.measureText(m.t).width + 10, bx = Math.min(Math.max(a[0] - tw / 2, 4), w - tw - 4), by = Math.min(Math.max(a[1] - 10, 4), h - 24);
          g.globalAlpha = 0.92; g.fillStyle = "#16202a"; g.beginPath(); g.roundRect ? g.roundRect(bx, by, tw, 20, 3) : g.rect(bx, by, tw, 20); g.fill();
          g.globalAlpha = 1; g.fillStyle = "#fff"; g.fillText(m.t, bx + 5, by + 10.5); used.push([bx, by, tw, 20]);
          return;
        }
        const a = SP(...m.p), b = SP(...m.q), col = m.old ? "#7b8794" : "#d32f2f";
        g.globalAlpha = 1; g.strokeStyle = "#fff"; g.lineWidth = 6; g.setLineDash([]);
        g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
        g.strokeStyle = col; g.lineWidth = 3.5; g.setLineDash(m.old ? [7, 5] : []);
        g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke(); g.setLineDash([]);
        const e = a[1] > b[1] ? a : b, tw = g.measureText(m.t).width + 10, bx = Math.min(Math.max(e[0] - tw / 2, 4), w - tw - 4), by = Math.min(e[1] + 8 + (i % 3) * 22, h - 24);
        g.fillStyle = col; g.beginPath(); g.roundRect ? g.roundRect(bx, by, tw, 20, 3) : g.rect(bx, by, tw, 20); g.fill();
        g.fillStyle = "#fff"; g.fillText(m.t, bx + 5, by + 10.5); used.push([bx, by, tw, 20]);
      });
    }
    if (pick) {
      const a = SP(...foc.pin), txt = `${off && off._plain ? "ชิ้นที่ต้องแก้" : "ชิ้นที่เลือก"}: ${v.pickLabel}`;
      g.font = "600 13px 'IBM Plex Sans Thai', sans-serif";
      const tw = g.measureText(txt).width + 16, bx = Math.min(Math.max(a[0] - tw / 2, 6), w - tw - 6), by = a[1] - 70 >= 8 ? a[1] - 70 : Math.min(a[1] + 46, h - 34);
      g.globalAlpha = 1; g.strokeStyle = HLC; g.lineWidth = 2;
      g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(bx + tw / 2, by); g.stroke();
      g.fillStyle = "#fff"; g.beginPath(); g.arc(a[0], a[1], 6, 0, 7); g.fill(); g.lineWidth = 3; g.stroke();
      g.fillStyle = HLC; g.beginPath(); g.roundRect ? g.roundRect(bx, by, tw, 24, 4) : g.rect(bx, by, tw, 24); g.fill(); used.push([bx, by, tw, 24]);
      g.fillStyle = "#fff"; g.textBaseline = "middle"; g.textAlign = "left"; g.fillText(txt, bx + 8, by + 12.5);
    }
    // หมุดชี้จุดที่ค่าสูงสุด
    if (F && mk.val > 0 && (!playing || pl.ph === "hold")) {
      const yMk = F.util && mk.val >= sfY - 1e-9;
      const txt = `${F.util ? "เทียบเกณฑ์สูงสุด" : F.disp ? "ยุบมากสุด" : "สูงสุด"}${pick ? "ในชิ้นนี้" : ""} ${fmtVal(F, mk.val)}${F.util ? ` · ${upct(mk.val / sfY)} % ของจุดคราก${yMk ? " (ถึงจุดคราก)" : ""}` : ""} · ${GL[mk.part] || mk.part}`;
      g.font = "600 12px 'IBM Plex Sans Thai', sans-serif";
      const tw = g.measureText(txt).width + 14, bx = Math.min(Math.max(mk.x + 16, 6), w - tw - 6), by = Math.max(mk.y - 40, 8);
      g.strokeStyle = "#16202a"; g.lineWidth = 1.5;
      g.beginPath(); g.moveTo(mk.x, mk.y); g.lineTo(bx + 10, by + 22); g.stroke();
      g.fillStyle = "#fff"; g.beginPath(); g.arc(mk.x, mk.y, 5, 0, 7); g.fill(); g.stroke();
      g.fillStyle = yMk ? "#6a2fb0" : F.util && mk.val > 1 ? "#b3261e" : "#16202a";
      g.beginPath(); g.roundRect ? g.roundRect(bx, by, tw, 22, 3) : g.rect(bx, by, tw, 22); g.fill();
      g.fillStyle = "#fff"; g.textBaseline = "middle"; g.fillText(txt, bx + 7, by + 11.5); used.push([bx, by, tw, 22]);
    }
    // ตัวตัดสินไม่ใช่ความเค้น (ระยะยุบ/แอ่น หรือข้อกำหนดน้ำหนัก): สีบนภาพเป็นสีเขียวได้ทั้งที่แบบไม่ผ่าน จึงต้องบอกบนภาพ
    const R = st.res, gov = isEnv ? R.worst : ((R.cases.find(x => x.key === v.case) || {}).worst || null);
    const govs = [gov, ...(isEnv ? R.rules.filter(k => k.status === "fail" && !(gov && gov.kind === "rule" && gov.what === k.what)) : [])]
      .filter(k => k && k.kind !== "stress" && (k.status === "fail" || k.status === "marginal") && !(balOn && k.kind === "rule" && /ลูกบอล/.test(k.what)));
    if (govs.length && !playing && !plain) {
      g.font = "600 12px 'IBM Plex Sans Thai', sans-serif"; g.textBaseline = "middle"; g.textAlign = "left";
      let row = 0;
      govs.slice(0, 3).forEach(k => {
        const red = k.status === "fail", col = red ? "#b3261e" : "#9a6a00";
        const txt = `${red ? "ไม่ผ่าน" : "ก้ำกึ่ง"}: ${k.label} — ${k.what} ${upct(k.util)} %`;
        const tw = g.measureText(txt).width + 14;
        const mx = /x=(-?[\d.]+)/.exec(k.where || ""), my = /y=(-?[\d.]+)/.exec(k.where || "");
        let bx = 10, by = 10 + 26 * row;
        if (k.kind === "defl" && mx) {                       // มีตำแหน่ง: ปักหมุดที่จุดนั้น
          const a = SP(+mx[1], my ? +my[1] : 0, 0);
          bx = Math.min(Math.max(a[0] - tw - 16, 6), w - tw - 6); by = Math.min(Math.max(a[1] - 52 - 26 * row, 8), h - 30);
          g.strokeStyle = col; g.lineWidth = 1.5;
          g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(bx + tw - 10, by + 22); g.stroke();
          g.fillStyle = "#fff"; g.beginPath(); g.arc(a[0], a[1], 6, 0, 7); g.fill(); g.lineWidth = 2.5; g.stroke();
        } else row++;                                        // ข้อกำหนดน้ำหนัก: ป้ายมุมบนซ้าย
        g.fillStyle = col;
        g.beginPath(); g.roundRect ? g.roundRect(bx, by, tw, 22, 3) : g.rect(bx, by, tw, 22); g.fill();
        g.fillStyle = "#fff"; g.fillText(txt, bx + 7, by + 11.5); used.push([bx, by, tw, 22]);
      });
    }
    // หางลาก: น้ำหนักและแรงกดลูกบอลบนภาพ — ลูกศรแรงที่ลูกบอล จุดศูนย์ถ่วง ชุดเพลา และตำแหน่งเพลาที่แนะนำ (2.15)
    if (balOn) {
      const br = balRow(BL, v.case), tn = (M.supports.tow || []).find(q => String(q[1]).includes("ลูกบอล"));
      const zc = tn ? X[3 * tn[0] + 2] : 0, uv = SV(0, 0, 1), ul = Math.hypot(uv[0], uv[1]) / zoom;
      const ux = ul > 0.2 ? uv[0] / (ul * zoom) : 0, uy = ul > 0.2 ? uv[1] / (ul * zoom) : -1, flatV = ul <= 0.2;   // มองจากบนตรง ๆ: ไม่มีทิศขึ้นลง
      const bad = br.state !== "ok", colB = bad ? "#b3261e" : "#1c7a4a", INK = "#16202a", fxA = (BL.fixes || []).find(q => q.kind === "axle");
      g.font = "600 12px 'IBM Plex Sans Thai', sans-serif"; g.textBaseline = "middle"; g.textAlign = "left"; g.setLineDash([]);
      // ลูกศรแรงที่จุด p ยาว len: above = อยู่เหนือจุด · toP = หัวลูกศรชี้เข้าหาจุด → คืนปลายด้านไกล (ที่วางป้าย)
      const force = (p, len, above, toP, col, dash) => {
        const k = above ? 1 : -1, far = [p[0] + ux * len * k, p[1] + uy * len * k], hd = toP ? p : far, tl = toP ? far : p;
        g.strokeStyle = "#fff"; g.lineWidth = 5; g.beginPath(); g.moveTo(tl[0], tl[1]); g.lineTo(hd[0], hd[1]); g.stroke();
        g.strokeStyle = col; g.fillStyle = col; g.lineWidth = 2.6; if (dash) g.setLineDash([6, 4]);
        g.beginPath(); g.moveTo(tl[0], tl[1]); g.lineTo(hd[0], hd[1]); g.stroke(); g.setLineDash([]);
        if (flatV) { g.beginPath(); g.arc(p[0], p[1], 5, 0, 7); g.fill(); return [p[0], p[1] - 14 * k]; }
        const dxh = (hd[0] - tl[0]) / len, dyh = (hd[1] - tl[1]) / len;
        g.beginPath(); g.moveTo(hd[0], hd[1]); g.lineTo(hd[0] - dxh * 11 - dyh * 6, hd[1] - dyh * 11 + dxh * 6); g.lineTo(hd[0] - dxh * 11 + dyh * 6, hd[1] - dyh * 11 - dxh * 6); g.closePath(); g.fill();
        return far;
      };
      const lgEl = off ? null : $("#feaLegend"), cvr = lgEl && cv.getBoundingClientRect(), lgr = lgEl && lgEl.offsetHeight > 20 ? lgEl.getBoundingClientRect() : null;
      if (lgr) used.push([lgr.left - cvr.left, lgr.top - cvr.top, lgr.width, lgr.height]);
      balLg = !!lgr || !lgEl;
      const hits = (x, y, tw) => used.some(q => x < q[0] + q[2] + 4 && x + tw + 4 > q[0] && y < q[1] + q[3] + 3 && y + 25 > q[1]);
      // ป้าย: วางใกล้ปลายลูกศรที่สุดที่ไม่ทับป้ายอื่น/แผงคำอธิบายสี (เลื่อนขึ้นลงก่อน แล้วค่อยเลื่อนข้าง) — เลื่อนไกลมีเส้นโยง
      const plate = (a, txt, col, above) => {
        const tw = g.measureText(txt).width + 14, x0 = a[0] - tw / 2, y0 = above ? a[1] - 26 : a[1] + 4, cand = [];
        for (let ky = -8; ky <= 8; ky++) for (let kx = -12; kx <= 12; kx++)
          cand.push([kx * 28, ky * 26, Math.abs(kx) * 18 + Math.abs(ky) * 26 + ((ky > 0) === above && ky ? 10 : 0)]);
        cand.sort((p, q) => p[2] - q[2]);
        let bx = Math.min(Math.max(x0, 6), w - tw - 6), by = Math.min(Math.max(y0, 6), h - 28);
        for (const [dx, dy] of cand) {
          const x = x0 + dx, y = y0 + dy;
          if (x >= 6 && x <= w - tw - 6 && y >= 6 && y <= h - 28 && !hits(x, y, tw)) { bx = x; by = y; break; }
        }
        if (Math.hypot(bx - x0, by - y0) > 30) { g.strokeStyle = col; g.lineWidth = 1.2; g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(Math.min(Math.max(a[0], bx + 8), bx + tw - 8), by + (by > a[1] ? 0 : 22)); g.stroke(); }
        g.fillStyle = col; g.beginPath(); g.roundRect ? g.roundRect(bx, by, tw, 22, 3) : g.rect(bx, by, tw, 22); g.fill();
        g.fillStyle = "#fff"; g.fillText(txt, bx + 7, by + 11.5); used.push([bx, by, tw, 22]);
      };
      const BSH = { empty: "หางเปล่า", uniform: "บรรทุกเต็ม", pallet: "พาเลท" };
      const pB = SP(BL.xc, 0, zc), pA = SP(BL.axle_x, 0, zc), pG = SP(Math.min(Math.max(br.cg_x, 0), BL.L), 0, 0);
      // จุดศูนย์ถ่วง: น้ำหนักบนโครงกดลงที่จุดนี้
      const eG = force(pG, 84, true, true, INK);
      g.fillStyle = "#fff"; g.strokeStyle = INK; g.lineWidth = 1.5; g.beginPath(); g.arc(pG[0], pG[1], 5.5, 0, 7); g.fill(); g.stroke();
      plate(eG, `น้ำหนักบนโครง ${n0(br.sprung_kg)} กก. ▼`, INK, true);
      // ชุดเพลา: น้ำหนักลงล้อ
      const eA = force(pA, 40, false, false, INK);
      plate(eA, `ลงเพลา ${n0(br.axle_kg)} กก.`, INK, false);
      // ลูกบอล: กดลง (ปกติ) หรือถูกยกขึ้น (ติดลบ)
      const eB = force(pB, 50, true, br.ball_kg >= 0, colB);
      plate(eB, `${br.key !== v.case ? `${BSH[br.key] || br.name}: ` : ""}แรงกดลูกบอล ${n0(br.ball_kg)} กก. (${f(br.ball_pct, 1)} %) ${bad ? "✕" : "✓"}`, colB, true);
      if (fxA) {                                              // ตำแหน่งชุดเพลาที่แนะนำ
        const pN = SP(fxA.to, 0, zc), eN = force(pN, 66, false, false, "#1c7a4a", true);
        g.fillStyle = "#fff"; g.strokeStyle = "#1c7a4a"; g.lineWidth = 2; g.beginPath(); g.arc(pN[0], pN[1], 5, 0, 7); g.fill(); g.stroke();
        plate(eN, `แนะนำ: ย้ายเพลามาที่ ${n0(fxA.to)} มม.`, "#1c7a4a", false);
      }
    }
    if (off) return;
    // ป้ายระหว่างเล่น: น้ำหนักที่ลงแล้วกี่ % · ค่าสูงสุดขณะนั้น · ภาพขยายกี่เท่า
    if (playing && !plain) {
      const pc = Math.round(pl.k * 100), l1 = `${PLAY_PH[pl.ph] || ""} ${pc} %`;
      const l2 = (F && mk.val > 0 ? `${F.util ? "เทียบเกณฑ์สูงสุด" : F.disp ? "ยุบมากสุด" : "ความเค้นสูงสุด"}ขณะนี้ ${fmtVal(F, mk.val)} · ` : "")
        + (v.real ? "รูปทรงขนาดจริง ×1" : `ภาพขยายการเสียรูป ×${fmtX(full)}`);
      g.font = "600 13px 'IBM Plex Sans Thai', sans-serif";
      const w1 = g.measureText(l1).width;
      g.font = "12px 'IBM Plex Sans Thai', sans-serif";
      const bw = Math.max(210, w1 + 24, g.measureText(l2).width + 24), bx = Math.max(6, (w - bw) / 2), by = 8, bh = 58;
      g.globalAlpha = 0.9; g.fillStyle = "#16202a"; g.beginPath(); g.roundRect ? g.roundRect(bx, by, bw, bh, 6) : g.rect(bx, by, bw, bh); g.fill(); g.globalAlpha = 1;
      g.fillStyle = "#fff"; g.textAlign = "left"; g.textBaseline = "middle";
      g.font = "600 13px 'IBM Plex Sans Thai', sans-serif"; g.fillText(l1, bx + 12, by + 14);
      g.fillStyle = "rgba(255,255,255,.25)"; g.fillRect(bx + 12, by + 26, bw - 24, 6);
      g.fillStyle = pl.ph === "hold" ? "#ffd166" : "#7fd1ae"; g.fillRect(bx + 12, by + 26, (bw - 24) * pl.k, 6);
      g.fillStyle = "#dfe5ea"; g.font = "12px 'IBM Plex Sans Thai', sans-serif"; g.fillText(l2, bx + 12, by + 45);
      used.push([bx, by, bw, bh]);
    }
    const axl = $("[data-fea-ampx]");
    if (axl) axl.textContent = CM || !(full > 0) || (mode === "none" && !playing) ? "" : v.real ? "×1" : `×${fmtX(full)}`;
    draw.play = playing ? { k: pl.k, ph: pl.ph, mag: full, max: F ? mk.val : null } : null;
    proj = { px, py, F, nn, C, X, isEnv, bseg, M };
    const lg = $("#feaLegend");
    let anyY = false;                                        // ภาพนี้มีจุด/คานที่ถึงจุดครากหรือไม่ (จากค่าที่วาด)
    if (F && F.util) { for (const x of F.node) if (x >= sfY - 1e-9) { anyY = true; break; } if (!anyY) for (const x of F.beam) if (x >= sfY - 1e-9) { anyY = true; break; } }
    draw.yield = F && F.util ? anyY : null;
    if (lg) {
      const note = CM ? `ภาพจากไฟล์ ${esc(CM.file)}${F ? " · ชิ้นสีเทา = ไม่อยู่ในโมเดลคำนวณ (คิดเป็นน้ำหนัก)" : ""}${M.decor && M.decor.length && !v.hide.decor ? ` · เพลา แหนบ หูแหนบ โตงเตง${cadTyre ? "" : " ล้อ"} วาดตามตำแหน่งในฟอร์ม (ภาพประกอบ)` : ""}` : isEnv ? "ค่าสูงสุดจากทุกกรณีโหลดที่ใช้ตัดสิน" : mode === "none" && !playing ? `รูปจริงก่อนรับน้ำหนัก${M.decor && M.decor.length ? " · ล้อ เพลา แหนบ เป็นภาพประกอบ" : ""}` : `ภาพขยายการเสียรูป ×${full >= 10 ? Math.round(full) : f(full, 1)}`;
      // แผงสีแคบ (ไม่บังโมเดล): หัวข้อ แถบสี สเกล และคำอธิบายสั้น · หมายเหตุยาวอยู่บรรทัดล่างสุดของภาพ
      lg.innerHTML = !F ? `<small>${CM ? "รูปทรงและสีตามแบบ" : "สีเหล็กตามชิ้นส่วน"}</small>` : F.util
        ? `<b>${F.title}</b><div class="bar util" style="background:${yieldBar(sfY)}"></div><div class="sc"><span>0</span><span>60 %</span><span>100</span><span data-yield-at>${Math.round(sfY * 100)} % = จุดคราก</span></div>
           <small data-util-legend="${anyY ? "yield" : "ok"}">เขียว = เหลือเผื่อ · เหลือง = ใกล้เกณฑ์ (ก้ำกึ่ง) · แดง = เกินเกณฑ์ออกแบบ${anyY ? "" : " (ยังไม่ถึงจุดคราก)"} · ม่วง = ถึงหรือเกินจุดคราก${anyY ? " — <b>มีบริเวณที่ถึงจุดครากในภาพนี้</b>" : ""}</small>`
        : `<b>${F.title} (${F.unit})</b><div class="bar"></div>
           <div class="sc"><span>0</span><span>${f(F.max / 2, F.max < 10 || F.disp ? 2 : 0)}</span><span>${f(F.max, F.max < 10 || F.disp ? 2 : 0)}</span></div>${F.disp ? "<small>ยุบลงเทียบจุดรองรับ ไม่คูณตัวคูณแรงกระแทก</small>" : ""}`;
      const nt = $("#feaNote");
      if (nt) nt.innerHTML = note;
    }
    if (playing) redraw();
    else if (!balLg) { if ((draw.retry = (draw.retry || 0) + 1) <= 2) redraw(); }   // วาดครั้งแรกแผงคำอธิบายสียังว่าง: วาดอีกรอบให้ป้ายหลบแผง (ไม่เกิน 2 รอบ)
    else draw.retry = 0;
  }

  /* ค่าใต้เมาส์: จุดต่อของแผ่น (ภายใน 12 px) และคานที่ใกล้ที่สุด (ภายใน 12 px) — ค่าที่หนักกว่าแสดงก่อน
     ระยะยุบเป็นค่าที่น้ำหนักใช้งาน (ตรงกับตาราง) · ความเค้นเป็นค่าที่น้ำหนักคูณตัวคูณของกรณีนั้น */
  function probeHtml(mx, my) {
    if (!proj) return "";
    const C = proj.C, X = proj.X, M = proj.M, sf = (M && M.sf) || 1.5;
    let best = -1, bd = 144;
    for (let i = 0; i < proj.nn; i++) { const d = (proj.px[i] - mx) ** 2 + (proj.py[i] - my) ** 2; if (d < bd) { bd = d; best = i; } }
    let bb = -1, bdb = 144;
    for (const [ax, ay, bx, by, i] of proj.bseg || []) {
      const dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy;
      const t = L2 > 0 ? Math.max(0, Math.min(1, ((mx - ax) * dx + (my - ay) * dy) / L2)) : 0;
      const d = (ax + t * dx - mx) ** 2 + (ay + t * dy - my) ** 2;
      if (d < bdb) { bdb = d; bb = i; }
    }
    if (best < 0 && bb < 0) return "";
    const gfx = C.gf && C.gf !== 1 ? ` (×${C.gf})` : "";
    const items = [];
    if (bb >= 0 && C.bu && C.bu.length) {
      const u = C.bu[bb], gname = M.beam_groups[M.beams[bb][2]];
      items.push([u, `<b>${esc(GL[gname] || gname)}</b>: เทียบเกณฑ์ ${upct(u)} %`
        + (C.beam_stress ? ` · ${f(C.beam_stress[bb], 1)} MPa${gfx} (${upct(u / sf)} % ของจุดคราก)` : "")]);
    }
    if (best >= 0) {
      if (!C._hot) C._hot = new Set(C.hot || []);
      if (!C._link) C._link = new Set(C.link || []);
      const vm = C.vm ? C.vm[best] : 0, masked = C._hot.has(best) && vm > 0;
      const why = C._link.has(best) ? "ใกล้จุดต่อคาน ค่าขึ้นกับ Mesh ไม่นำมาตัดสิน" : "จุดรองรับ ไม่นำมาตัดสิน";
      if (masked) items.push([-1, `แผ่น: ความเค้น ${f(vm, 1)} MPa${gfx} <i>(${why})</i>`]);
      else if (vm > 0 || C.nu[best] > 0) items.push([C.nu[best], `แผ่น: เทียบเกณฑ์ ${upct(C.nu[best])} %` + (C.vm ? ` · ${f(vm, 1)} MPa${gfx}` : "")]);
    }
    items.sort((a, b) => b[0] - a[0]);
    const n = best >= 0 ? best : M.beams[bb][0];
    const head = `x ${f(X[3 * n], 0)} · y ${f(X[3 * n + 1], 0)} · z ${f(X[3 * n + 2], 0)}`;
    const dz = proj.isEnv || best < 0 ? "" : `<br>ยุบ ${f(Math.max(0, -C.u[3 * best + 2]), 2)} มม. (น้ำหนักใช้งาน)`;
    return head + items.map(t => "<br>" + t[1]).join("") + dz;
  }

  function wireCanvas(cv) {
    const v = st.view;
    let drag = null;
    cv.addEventListener("pointerdown", e => { cv.setPointerCapture(e.pointerId); drag = { x: e.clientX, y: e.clientY, pan: e.shiftKey || e.button === 2 }; cv.classList.add("drag"); });
    cv.addEventListener("pointerup", () => { drag = null; cv.classList.remove("drag"); if (v.fast) { v.fast = false; redraw(); } });
    cv.addEventListener("contextmenu", e => e.preventDefault());
    cv.addEventListener("pointermove", e => {
      if (drag) {
        const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
        drag.x = e.clientX; drag.y = e.clientY;
        if (drag.pan) { v.pan[0] += dx; v.pan[1] += dy; }
        else { v.yaw += dx * 0.008; v.el = Math.max(-1.55, Math.min(1.55, v.el + dy * 0.008)); }
        v.fast = true;                       // ระหว่างลาก: ภาพจากไฟล์แบบวาดเฉพาะผิวใหญ่ ปล่อยเมาส์แล้ววาดเต็ม
        redraw(); return;
      }
      const pr = $("#feaProbe");
      if (!proj || !pr) return;
      const r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
      const html = probeHtml(mx, my);
      if (!html) { pr.hidden = true; return; }
      pr.hidden = false; pr.innerHTML = html;
      const pw = pr.offsetWidth, ph = pr.offsetHeight;      // ใกล้ขอบขวา/ล่าง: ย้ายป้ายไปอีกด้านของเมาส์ ไม่ให้ตกขอบภาพ
      pr.style.left = (mx + 14 + pw > r.width ? Math.max(4, mx - 14 - pw) : mx + 14) + "px";
      pr.style.top = (my + 10 + ph > r.height ? Math.max(4, my - 10 - ph) : my + 10) + "px";
    });
    cv.addEventListener("pointerleave", () => { const pr = $("#feaProbe"); if (pr) pr.hidden = true; });
    let wt = 0;
    cv.addEventListener("wheel", e => {
      e.preventDefault(); v.zf = Math.max(0.3, Math.min(12, v.zf * (e.deltaY < 0 ? 1.12 : 0.89)));
      v.fast = true; clearTimeout(wt); wt = setTimeout(() => { v.fast = false; redraw(); }, 220);
      redraw();
    }, { passive: false });
  }

  /* ----------------------------- หน้าเอกสาร ----------------------------- */
  function checksTable(rows) {
    if (!rows.length) return `<div class="empty">ไม่มีรายการตรวจ</div>`;
    return `<div class="scroll"><table class="fea-tbl"><thead><tr><th>ชิ้นส่วน</th><th>รายการตรวจ</th><th class="num">ค่าที่ได้</th>
      <th class="num">เกณฑ์</th><th title="ค่าที่ได้ ÷ เกณฑ์ออกแบบ · ความเค้น: เกณฑ์ = จุดคราก ÷ ค่าความปลอดภัย">เทียบเกณฑ์</th><th>ผล</th></tr></thead><tbody>${rows.map(c => {
      const d = c.unit === "มม." ? 2 : c.unit === "%" ? 1 : 0;
      const pct = c.limit && c.status !== "info" ? upct(c.util) : null;
      const fy = c.kind === "stress" && c.fy ? `<br><small title="ความเค้น ÷ จุดคราก (ไม่หารค่าความปลอดภัย)">= ${upct(c.value / c.fy)} % ของจุดคราก</small>` : "";
      const lim = c.limit ? `${c.lower != null ? f(c.lower, d) + "–" : ""}${f(c.limit, d)} ${esc(c.unit)}` : "—";
      return `<tr title="${esc(c.where || "")}"><td>${esc(c.label)}</td><td>${esc(c.what)}${c.kind === "rule" && c.where ? ` <small>(${esc(c.where)})</small>` : ""}${c.sub ? `<br><small class="sub">${esc(c.sub)}</small>` : ""}${c.basis ? `<small class="calib ${c.basis === "ชั่งจริง" ? "" : "todo"}" title="${esc(c.basis_note || "")}">น้ำหนัก: ${esc(c.basis)}</small>` : ""}${c.calib ? `<small class="calib ${c.calib.ok ? "" : "todo"}">${esc(c.calib.text)}</small>` : ""}</td>
        <td class="num">${f(c.value, d)} ${esc(c.unit)}${fy}</td><td class="num">${lim}</td>
        <td>${pct == null ? "—" : `<div class="ubar ${tagc(c.status)}"><i style="width:${Math.min(100, pct)}%"></i><span>${pct}%</span></div>`}</td>
        <td>${tag(c.status)}</td></tr>`;
    }).join("")}</tbody></table></div>`;
  }

  // ---------------------------------------------------------------- การ์ดสถานะงาน (2.20)
  // "งานนี้ส่งวิศวกรรับรองเพื่อสั่งผลิตได้หรือยัง — ถ้ายัง ต้องทำอะไรต่อ" · รายการมาจากเซิร์ฟเวอร์ (service.fea_ready)
  // คำตัดสินคิดจากรายการเท่านั้น หน้าจอจึงคิดซ้ำได้ทันทีเมื่อผู้ใช้ตอบเรื่องค้าง โดยไม่ต้องวิเคราะห์ใหม่
  const stageOf = () => (st.spec && STAGE[st.spec.stage] ? st.spec.stage : null);
  const RDY_EST = { k: "est", sev: "note", act: "", p: [], text: "น้ำหนักเป็นค่าประมาณจากโมเดล (ยังไม่มีของให้ชั่ง) — ชั่งคันแรกแล้วเทียบอีกครั้ง" };
  const RDY_WEIGH = { k: "weigh", sev: "open", act: "meas", p: [], text: "คันนี้ผลิตแล้วแต่น้ำหนักยังเป็นค่าประมาณ — ชั่งคันจริงแล้วบันทึกในผลวัดจริง" };
  function readyNow(r) {
    const rd = r && r.ready;
    if (!rd) return null;
    const stage = stageOf();
    let items = (rd.items || []).filter(i => !(i.k === "stage" && stage))
      .map(i => i.k === "est" && stage === "built" ? RDY_WEIGH : i.k === "weigh" && stage !== "built" ? RDY_EST : i);
    const saved = r.saved && st.id && !st.dirty;
    if (st.dirty) items = [{ k: "dirty", sev: "open", act: "run", p: [], text: "แก้ค่าแล้ว ยังไม่ได้วิเคราะห์ใหม่ — รายการด้านล่างเป็นผลของค่าก่อนแก้" }, ...items];
    else if (!saved) items = [...items, { k: "save", sev: "open", act: "save", p: [],
      text: st.id ? `ผลบนจอนี้ยังไม่ได้บันทึก (ฉบับล่าสุดในทะเบียนคือ ${r.report_no})` : "ผลนี้ยังไม่ได้บันทึก จึงยังไม่มีเลขรายงาน" }];
    const sev = new Set(items.map(i => i.sev));
    const state = sev.has("nodata") ? "nodata" : sev.has("block") ? "fail" : sev.has("open") ? "open" : "pass";
    return { ...rd, items, state, stage };
  }
  const fixBtn = stage => stage === "built" ? ["retro", "หาทางเสริมให้ผ่าน"] : stage === "new" ? ["adv", "หาทางแก้ให้"] : null;
  const RDY_BTN = { prop: ["prop", "ลดพิกัด / ขอปรับเกณฑ์"], edit: ["edit", "แก้ค่า"], meas: ["meas", "บันทึกผลวัดจริง"],
                    save: ["save", "บันทึกและออกเลขรายงาน"], run: ["run", "วิเคราะห์ใหม่"] };
  const RDY_STAGE = cls => Object.entries(STAGE).map(([k, t]) => `<button class="btn ${cls}" data-rdy-stage="${k}">${t}</button>`).join("");
  function readyHtml(r) {
    const rd = readyNow(r);
    if (!rd) return "";
    const built = rd.stage === "built", cnt = k => rd.items.filter(i => i.sev === k).length;
    const nb = cnt("block"), no = cnt("open"), dis = st.busy || st.work ? "disabled" : "";
    const head = rd.state === "nodata" ? "ยังตอบไม่ได้ — ยังเป็นค่าตัวอย่างของโปรแกรม"
      : rd.state === "fail" ? (built ? "คันนี้ยังไม่ผ่านการคำนวณที่พิกัดนี้ — ต้องเสริม หรือลดพิกัด" : `ยังสั่งผลิตไม่ได้ — ไม่ผ่าน ${nb} เรื่อง`) + (no ? ` · เรื่องค้าง ${no} เรื่อง` : "")
      : rd.state === "open" ? `ผ่านการคำนวณ — ยังเหลือเรื่องค้าง ${no} เรื่อง`
      : built ? "โครงเหล็กผ่านการคำนวณ — ส่งวิศวกรตรวจคันจริงและรับรอง" : "ผ่านการคำนวณครบทุกข้อ — ส่งวิศวกรรับรองก่อนสั่งผลิต";
    const big = ([a, t]) => `<button class="btn" data-fea="${a}" ${dis}>${t} ▶</button>`;
    const fx = fixBtn(rd.stage);
    let prim, alt = "";
    if (st.dirty) prim = big(RDY_BTN.run);
    else if (rd.state === "nodata") prim = big(["edit", "กรอกค่าจริง"]);
    else if (rd.state === "fail") {
      const b = rd.items.find(i => i.sev === "block");
      if (b.act === "prop") prim = big(RDY_BTN.prop);
      else {
        prim = fx ? big(fx) : `<span class="rdy-ask">งานนี้ผลิตไปแล้วหรือยัง</span> ${RDY_STAGE("")}`;
        alt = `<span class="rdy-alt">ทางอื่น: <button class="btn sm ghost" data-fea="prop" ${dis}>ลดพิกัด / ขอปรับเกณฑ์</button></span>`;
      }
    } else if (rd.state === "open") {
      // เรื่อง "เฉียดเกณฑ์" เป็นเรื่องที่วิศวกรพิจารณา ไม่มีปุ่มให้กดแก้ — ปุ่มหลักไปที่เรื่องค้างที่ทำต่อได้ก่อน
      const o = rd.items.find(i => i.sev === "open" && i.act !== "see");
      prim = !o ? big(["report", "พิมพ์รายงานให้วิศวกรพิจารณา"])
        : o.act === "stage" ? `<span class="rdy-ask">งานนี้ผลิตไปแล้วหรือยัง</span> ${RDY_STAGE("")}`
        : o.act === "editat" ? `<button class="btn" data-fea-fix="${esc(o.p[0] || "")}">แก้ค่า: ${esc(o.text.split(" — ")[0].slice(0, 46))} ▶</button>`
        : big(RDY_BTN[o.act] || RDY_BTN.edit);
    } else prim = big(["report", "พิมพ์รายงานให้วิศวกรรับรอง"]);
    // รุ่น 2.61: "รับรองแล้ว" ขึ้นเมื่อฉบับบนจอ = ฉบับที่มีบันทึกการรับรอง และค่าบนจอตรงกับที่บันทึกไว้เท่านั้น
    const ap = (r.id && r.id === st.id && r.approval) || null, savedNow = isSaved();
    const mine = !!(ap && savedNow && ap.rev === r.rev);
    const canAppr = savedNow && !mine && !r.example && (rd.state === "pass" || rd.state === "open");
    let apLine = "";
    if (mine) {
      apLine = `<div class="rdy-appr" data-rdy-appr="current">ผลคำนวณ: ${head}${ap.note ? ` · หมายเหตุของผู้รับรอง: ${esc(ap.note)}` : ""}<br><small>ชื่อที่พิมพ์ไม่ใช่ลายมือชื่อ — หลักฐานจริงคือเอกสารที่ลงลายมือชื่อ · แก้ค่าแล้วบันทึก = ฉบับใหม่ที่ยังไม่ได้รับรอง</small></div>`;
      prim = big(["pack", "เอกสารส่งฝ่ายผลิต"]);
      alt = `<span class="rdy-alt"><button class="btn sm ghost" data-fea="report" ${dis}>รายงานคำนวณ</button> <button class="btn sm ghost" data-fea="unappr" ${dis}>ถอนการรับรอง</button></span>`;
    } else {
      if (ap) apLine = `<div class="rdy-appr other" data-rdy-appr="other">ฉบับที่รับรองคือ R${ap.rev} (โดย ${esc(ap.by)} วันที่ ${esc(ap.date)}) — ${savedNow ? `ฉบับบนจอ (R${r.rev})` : "ค่าบนจอ (ยังไม่ได้บันทึก)"} ยังไม่ได้รับรอง
        <button class="btn sm ghost" data-fea="unappr" ${dis}>ถอนการรับรอง R${ap.rev}</button></div>`;
      if (canAppr) alt += `<button class="btn sm" data-fea="appr" ${dis} title="บันทึกว่าใครรับรองฉบับนี้ เมื่อไร — ชื่อที่พิมพ์ ไม่ใช่ลายมือชื่อ">บันทึกการรับรองฉบับนี้</button>`;
    }
    const pend = r.pending || [];
    const btns = i => {
      let h = "";
      if (i.case) h += `<button class="btn sm ghost" data-fea-pick="${esc(i.case)}">ดูบนภาพ</button>`;
      if (i.act === "editat" && i.p[0]) h += `<button class="btn sm ghost" data-fea-fix="${esc(i.p[0])}">แก้ค่า</button>`;
      if (i.k === "assumed") { const n = pend.findIndex(q => q.key === "assumed" && q.text === i.text);
        if (n >= 0) h += `<button class="btn sm ghost" data-fea-pend="${n}" title="ยืนยันว่าค่าตั้งต้นนี้ตรงกับของจริงแล้ว">ค่านี้ถูกแล้ว</button>`; }
      if (i.act === "stage") h += RDY_STAGE("sm ghost");
      if (i.act === "fix" && fx) h += `<button class="btn sm ghost" data-fea="${fx[0]}" ${dis}>${fx[1]}</button>`;
      if (RDY_BTN[i.act]) h += `<button class="btn sm ghost" data-fea="${RDY_BTN[i.act][0]}" ${dis}>${RDY_BTN[i.act][1]}</button>`;
      return h ? `<span class="pend-btns">${h}</span>` : "";
    };
    const SV = { nodata: ["i", "ค่าตัวอย่าง"], block: ["✕", "ขวาง"], open: ["!", "ค้าง"], note: ["·", "หมายเหตุ"] };
    const li = rd.items.map(i => `<li class="rdy-${i.sev}" data-rdy-k="${esc(i.k)}"><span class="rdy-ic" title="${SV[i.sev][1]}">${SV[i.sev][0]}</span><span>${esc(i.text)} ${btns(i)}</span></li>`).join("");
    const crit = (rd.criteria || []).map(c => `<tr class="${c.changed ? "chg" : ""}"><td>${esc(c.name)}</td><td class="num">${esc(c.value)}</td><td class="num">${esc(c.default || "—")}</td><td>${esc(c.origin)}${c.note ? `<br><small>${esc(c.note)}</small>` : ""}</td><td>${esc(c.status)}</td></tr>`).join("");
    // รุ่น 2.24: การ์ดย่อเป็นค่าเริ่มต้น (หัวข้อ + ปุ่มไปต่อ + สรุปบรรทัดเดียว) ให้เห็นภาพโมเดลทันที — กดเปิดดูรายการเต็มได้ และจำไว้ระหว่างใช้งาน
    const nn = cnt("note"), nd = cnt("nodata");
    const sum = [nd ? `ค่าตัวอย่าง ${nd} เรื่อง` : "", nb ? `ขวาง ${nb} เรื่อง` : "", no ? `ค้าง ${no} เรื่อง` : "", nn ? `หมายเหตุ ${nn} ข้อ` : ""].filter(Boolean).join(" · ");
    const first = rd.items.find(i => i.sev === "block") || rd.items.find(i => i.sev === "nodata") || rd.items.find(i => i.sev === "open");
    return `<div class="rdy ${rd.state}${mine ? " approved" : ""}" data-rdy="${rd.state}">
      <div class="rdy-head"><span class="rdy-mark">${mine ? "✓" : { nodata: "i", fail: "✕", open: "!", pass: "✓" }[rd.state]}</span>
        <div><b data-rdy-head>${mine ? `รับรองแล้ว · ฉบับ R${ap.rev} · โดย ${esc(ap.by)} · วันที่ ${esc(ap.date)}` : head}</b><small>${KIND[r.kind]}${st.spec.so_no ? ` · SO ${esc(st.spec.so_no)}` : ""} · สถานะงาน: <span data-rdy-stage-now>${rd.stage ? STAGE[rd.stage] : "ยังไม่ได้ระบุ"}</span>${rd.stage ? ` <a href="#" data-rdy-stage="">เปลี่ยน</a>` : ""}</small></div></div>
      <div class="rdy-act" data-rdy-act>${prim}${alt}</div>${apLine}
      <details class="rdy-more" data-rdy-more${st.rdyOpen ? " open" : ""}><summary><b>${sum || "รายละเอียด"}</b>${first ? ` <span class="rdy-first">— ${esc(first.text.split(" — ")[0])}</span>` : ""} <span class="rdy-tog"></span></summary>
      ${li ? `<ul class="rdy-list">${li}</ul>` : ""}
      <div class="rdy-foot"><span data-rdy-basis>${esc(rd.basis || "")}</span>
        <details class="rdy-crit"><summary>ดูเกณฑ์ที่ใช้ตัดสิน และที่มาของแต่ละข้อ</summary>
          <div class="scroll"><table class="fea-tbl"><thead><tr><th>เกณฑ์</th><th class="num">ค่าของงานนี้</th><th class="num">ค่าตั้งต้น</th><th>ที่มา</th><th>สถานะ</th></tr></thead><tbody>${crit}</tbody></table></div>
          <p class="note">ที่มามีสี่ชั้น: ข้อกำหนดลูกค้า · ค่าอ้างอิงยืมจากมาตรฐานอื่น (ไม่ได้รับรองตามมาตรฐาน) · ผลทดสอบของโรงงาน · ดุลยพินิจวิศวกร รอพิสูจน์ — แถวพื้นเหลือง = แก้ต่างจากค่าตั้งต้น · แก้เกณฑ์ได้ในฟอร์ม หัวข้อ "เกณฑ์ตัดสิน" (เป็นงานของวิศวกร)</p></details>
        <span data-rdy-unchecked><b>${esc(rd.unchecked || "")}</b> · ${esc(rd.scope || "")}</span></div></details></div>`;
  }
  // ตอบสถานะงานบนการ์ด: ตัวเลขไม่เปลี่ยน จึงไม่ต้องวิเคราะห์ใหม่ แต่เป็นส่วนหนึ่งของฉบับ ต้องบันทึกใหม่
  function setStage(v) {
    if (!st.spec) return;
    if (STAGE[v]) st.spec.stage = v; else delete st.spec.stage;
    if (st.res) { if (st.res.spec) { if (STAGE[v]) st.res.spec.stage = v; else delete st.res.spec.stage; } st.res.saved = false; }
    st.touched = true; keep(); renderDocs();
    log(STAGE[v] ? `สถานะงาน: ${STAGE[v]}` : "ล้างสถานะงาน — เลือกใหม่บนการ์ด", "o");
  }
  // ปุ่ม "หาทางแก้ให้" บนคำตอบที่ไม่ผ่าน: เลือกวิธีตามสถานะงาน ถ้ายังไม่ตอบ ให้ตอบก่อน
  function fixGo() {
    const s = stageOf();
    if (s) return advise(s === "built" ? "retrofit" : "redesign");
    showView("[data-rdy]"); toast("ตอบบนการ์ดด้านบนก่อนว่า งานนี้ผลิตไปแล้วหรือยัง — โปรแกรมจะเลือกวิธีแก้ให้ถูก", 6000);
  }

  const QIC = { pass: "✓", marginal: "!", fail: "✕", info: "i" };
  function answersHtml(r) {
    if (!r.answers || !r.answers.length) return "";
    return `<div class="qa">${r.answers.map(a => `<div class="qa-item ${tagc(a.status)} ${a.case && a.case === st.view.case ? "here" : ""}" ${a.case ? `data-fea-pick="${a.case}" title="คลิกเพื่อดูกรณีนี้บนภาพ"` : ""}>
      <span class="qa-ic">${QIC[a.status] || "i"}</span><div><b>${esc(a.q)}</b><p>${esc(a.a)}</p>${a.detail ? `<small>${esc(a.detail)}</small>` : ""}
      ${a.case ? `<em class="qa-see">${a.case === st.view.case ? "กำลังแสดงบนภาพ" : "คลิกเพื่อดูบนภาพ"}</em>` : ""}
      ${a.status === "fail" && r.ready ? `<span class="qa-btns">${a.key !== "weight" || (r.kind === "trailer" && a.detail && a.detail.includes("ลูกบอล")) ? `<button class="btn sm" data-qa-act="fix">${(fixBtn(stageOf()) || ["", "หาทางแก้ให้"])[1]}</button>` : ""}<button class="btn sm ghost" data-qa-act="prop">ลดพิกัด / ขอปรับเกณฑ์</button></span>` : ""}</div></div>`).join("")}</div>`;
  }

  function assistHtml(r) {
    advFresh();
    const dis = st.busy || st.work ? "disabled" : "";
    let h = `<div class="assist"><b>ผู้ช่วย</b>
      <button class="btn ghost" data-fea="cap" ${dis}>${icon("cargo")}บรรทุกได้สูงสุดเท่าไร</button>
      <button class="btn ghost" data-fea="adv" ${dis} title="แบบที่ยังไม่ผลิต: เปลี่ยนขนาดชิ้นส่วนได้ ใช้เฉพาะเหล็กในสต็อก">${icon("help")}แก้แบบให้ผ่าน</button>
      <button class="btn ghost" data-fea="retro" ${dis} title="งานที่ผลิตแล้ว: เสริมเหล็กจากสต็อกโดยไม่รื้อชิ้นเดิม · หางลาก: ตัดย้ายชุดเพลาได้">${icon("link")}เสริมของที่ผลิตแล้ว</button>
      <button class="btn ghost" data-fea="advs" ${dis} title="ระบบแยก: แก้ให้ความแข็งแรงผ่านอย่างเดียว น้ำหนักโครงและน้ำหนักบรรทุกไม่มีเกณฑ์ตัดสิน (แสดงน้ำหนักเป็นข้อมูล) · ${stageOf() === "built" ? "คันที่ผลิตแล้ว: เสริมเหล็ก" : "เปลี่ยนขนาดชิ้นส่วนได้ — ถ้าเป็นคันที่ผลิตแล้วให้ตอบสถานะงานก่อน"}">${icon("help")}ผู้ช่วยความแข็งแรง${st.spec && st.spec.kind === "trailer" ? " (ย้ายชุดเพลาได้)" : ""}</button>
      ${st.spec && st.spec.kind === "trailer" ? `<button class="btn ghost" data-fea="advsb" ${dis} title="แบบที่ 2 ของผู้ช่วยความแข็งแรง: คงตำแหน่งชุดเพลาไว้ตามแบบ เสริมเฉพาะเหล็ก · แรงกดลูกบอลไม่ใช่เกณฑ์ตัดสิน แสดงเป็นข้อมูลเหมือนน้ำหนัก">${icon("help")}ผู้ช่วยความแข็งแรง (คงชุดเพลา)</button>` : ""}
      <button class="btn ghost" data-fea="prop" ${dis} title="เมื่อยังผ่านไม่ครบ: น้ำหนักบรรทุกพิกัดที่แนะนำ และเกณฑ์ที่ต้องขอปรับ — สำหรับเสนอผู้บริหารและปรึกษาลูกค้า">${icon("sheet")}ข้อเสนอทางเลือก</button>
      <button class="btn ghost" data-fea="stock" ${dis}>${icon("material")}สต็อกเหล็ก</button>
      <button class="btn ghost" data-fea="meas" ${dis} title="บันทึกผลชั่ง/วัดของคันที่ผลิตจริง แล้วเทียบกับค่าที่โปรแกรมคำนวณ">${icon("result")}ผลวัดจริง</button>
      <button class="btn ghost" data-fea="ccx" ${dis}>${icon("report")}ตรวจซ้ำด้วย CalculiX</button>
      <small class="assist-note"><b>แก้แบบให้ผ่าน</b> = แบบที่ยังไม่ผลิต เปลี่ยนขนาดชิ้นส่วนได้ · <b>เสริมของที่ผลิตแล้ว</b> = งานที่สร้างเสร็จแล้ว เชื่อมเหล็กเพิ่มโดยไม่รื้อของเดิม · ทั้งสองใช้เฉพาะเหล็กใน "สต็อกเหล็ก"</small>
      ${st.prog ? `<span id="feaProg" class="prog">${progHtml()}</span>${st.advRun && !st.dlg ? `<button class="btn ghost sm" data-fea="advdlg">หน้าต่างผู้ช่วย</button>` : ""}` : st.work ? `<span class="working">${esc(st.work)}</span>` : ""}${(st.prog || st.work) ? jobStopBtn() : ""}</div>`;
    h += stockHtml();
    h += measHtml();
    const c = st.cap;
    if (c) {
      const gov = c.governed ? ` · ตัวจำกัดคือ ${esc(c.governed.label)} — ${esc(c.governed.what)} ในกรณี${esc(c.governed.case)}` : "";
      const band = c.payload_min > 0 ? ` · ต้องบรรทุกอย่างน้อย ${n0(c.payload_min)} กก. แรงกดลูกบอลจึงไม่น้อยเกินไป` : "";
      const bad = (c.confirm_fails || []).map(q => `<br>· ${esc(q.label)} — ${esc(q.what)} (${esc(q.case)}) ${upct(q.util)} %`).join("");
      h += !(c.payload_max > 0)
        ? `<div class="failbar">แบบนี้ยังไม่ผ่านแม้ลดน้ำหนักบรรทุก${c.governed ? ` — ติดที่ ${esc(c.governed.label)}: ${esc(c.governed.what)}` : ""} ให้กด "แก้แบบให้ผ่าน"</div>`
        : c.status_at_max === "fail"
          ? `<div class="warnbar">ประมาณได้ ${n0(c.payload_max)} กก. แต่คำนวณยืนยันที่ค่านี้แล้ว <b>ยังมีรายการไม่ผ่าน</b> — ยังใช้ตัวเลขนี้ไม่ได้${bad}${gov}</div>`
          : `<div class="infobar">แบบนี้บรรทุกได้สูงสุดประมาณ <b>${n0(c.payload_max)} กก.</b> คำนวณยืนยันที่ค่านี้แล้ว ทุกรายการตรวจยังผ่าน${c.status_at_max === "marginal" ? " (รายการที่จำกัดใกล้เต็มเกณฑ์)" : ""} (พิกัดที่ตั้งไว้ ${n0(c.rated)} กก.)${band}${gov}</div>`;
    }
    const a = st.adv;
    if (a) {
      const dk = a.after.body_kg - a.before.body_kg, fb = a.fallback;
      h += `<div class="panel adv"><h3>${a.focus === "strength" ? (a.ball === "info" ? "ผู้ช่วยความแข็งแรง (คงชุดเพลา · ไม่คิดเกณฑ์น้ำหนักและแรงกดลูกบอล)" : "ผู้ช่วยความแข็งแรง (ไม่คิดเกณฑ์น้ำหนัก)") : "ผู้ช่วยแก้แบบด้วยเหล็กในสต็อก"} <small>(${MODE_TH[a.mode] || ""})</small> — ก่อนแก้: ${tag(a.before.status)} → หลังแก้: ${tag(a.after.status)}
        <button class="btn ghost sm" data-fea="advdlg">${icon("result")}เปิดหน้าต่างสรุปผู้ช่วย</button></h3>`;
      if (!a.changes.length) h += `<p>${a.before.status === "fail" ? "ลองครบทุกทางเลือกจากเหล็กในสต็อกแล้ว ยังไม่มีทางที่ทำให้ดีขึ้น" : "แบบนี้ผ่านอยู่แล้ว ไม่ต้องแก้"}</p>`;
      else h += `<div class="scroll"><table class="fea-tbl"><thead><tr><th>ชิ้นส่วน</th><th>ของเดิม</th><th>สิ่งที่ต้องทำ</th><th>เพราะ</th></tr></thead><tbody>
          ${a.changes.map(x => `<tr class="${x.kind === "trim" ? "trim" : ""}"><td>${esc(x.part)}</td><td>${esc(x.from)}</td>
            <td>${esc(x.how || "เปลี่ยนเป็น")}<br><b>${esc(x.to)}</b>${x.sec ? `<br><code>${esc(x.sec)}</code>` : ""}</td><td>${esc(x.why)}</td></tr>`).join("")}
          </tbody></table></div>
          <p>รายการไม่ผ่าน ${a.before.fails} → <b>${a.after.fails}</b> · น้ำหนักโครง ${n0(a.before.body_kg)} → <b>${n0(a.after.body_kg)} กก.</b> (${dk >= 0 ? "+" : ""}${n0(dk)} กก.)
          ${a.after.min_sf ? ` · ค่าความปลอดภัยต่ำสุด ${sf2(a.after.min_sf)}` : ""} · คำนวณยืนยัน ${a.runs} รอบ ${a.seconds} วินาที</p>
          ${workHtml(a)}<button class="btn" data-fea="apply">ใช้แบบที่แก้แล้ว และวิเคราะห์ใหม่</button>`;
      if (a.notes.length) h += `<div class="warnbar">ยังเหลือที่เหล็กในสต็อกแก้ไม่ได้:<ul>${a.notes.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`;
      if ((a.rule_notes || []).length) h += `<div class="infobar"><b>ข้อกำหนดน้ำหนัก (ข้อเสนอแนะแยกจากการแก้ความแข็งแรง):</b><ul>${a.rule_notes.map(x => `<li>${esc(x)}</li>`).join("")}</ul>${a.weight && a.weight.plan && !a._plan ? "มีข้อเสนอแนะให้น้ำหนักผ่านด้วย — เปิดหน้าต่างสรุปผู้ช่วยเพื่อดู" : ""}</div>`;
      if (fb) h += `<div class="infobar">${fb.payload_max > 0 && fb.status_at_max !== "fail"
        ? `ทางที่เป็นไปได้: ใช้แบบที่แก้แล้วนี้ และลดน้ำหนักบรรทุกพิกัดจาก ${n0(fb.rated)} เหลือ <b>${n0(fb.payload_max)} กก.</b> คำนวณยืนยันแล้ว รายการที่ขึ้นกับน้ำหนักบรรทุกผ่านทั้งหมด${fb.payload_min > 0 ? ` (ต้องบรรทุกอย่างน้อย ${n0(fb.payload_min)} กก.)` : ""}${fb.governed ? ` (ตัวจำกัด: ${esc(fb.governed.label)} — ${esc(fb.governed.what)})` : ""}`
        : fb.payload_max > 0 ? `ลดน้ำหนักบรรทุกเหลือ ${n0(fb.payload_max)} กก. แล้วคำนวณยืนยัน ยังมีรายการไม่ผ่าน`
        : "แม้ลดน้ำหนักบรรทุกก็ยังมีรายการที่ไม่ผ่าน"}
        ${(fb.fixed || []).map(q => `<br>· ${esc(q.what)} ${n0(q.value)} ${esc(q.unit)} เกินเกณฑ์ ${n0(q.limit)} ${esc(q.unit)} โดยไม่ขึ้นกับน้ำหนักบรรทุก — ต้องทบทวนเกณฑ์นี้หรือน้ำหนักส่วนประกอบอื่น`).join("")}</div>`;
      h += `<p class="note">ใช้เฉพาะเหล็กในสต็อก: แผ่น ${esc(a.stock.plates.join(", "))} มม. · ท่อ ${esc(a.stock.tubes.map(t => t.replace("box ", "")).join(", "))} · ไม่เปลี่ยนเกรดเหล็ก
        · ทุกขั้นคำนวณไฟไนต์เอลิเมนต์ยืนยันแล้ว และเลือกทางที่เพิ่มน้ำหนักน้อยที่สุด · รอยเชื่อมเสริมต้องเชื่อมตลอดแนวหรือเชื่อมเว้นระยะตามที่วิศวกรกำหนด
        <br>ทางแก้ที่ผลิตได้จริง: คงชนิดเหล็กเดิม (ท่อกล่องไม่เปลี่ยนเป็นรางพับ) · ลึกขึ้นไม่เกิน 50 มม. · ชิ้นพับหนาไม่เกิน ${esc(a.stock.bend_t || 6)} มม. และยาวไม่เกิน ${n0(a.stock.brake_len || 3000)} มม.
        · เสริมได้ชั้นเดียว · คานขวางห่างเท่ากัน ไม่ถี่กว่า 250 มม. (งานเสริมแทรกในช่องเดิมได้ถึง 175 มม.)</p></div>`;
    }
    const x = st.ccx;
    if (x && x.missing) {
      h += `<div class="panel"><h3>ตรวจซ้ำด้วย CalculiX</h3><p>ยังไม่พบตัวแก้ CalculiX ในเครื่องนี้ — วางตำแหน่ง <b>โฟลเดอร์ PrePoMax</b> (ข้างในมี <code>Solver\\ccx_dynamic.exe</code>) หรือไฟล์ ccx แล้วกดบันทึก</p>
        <div class="row"><input type="text" id="ccxPath" placeholder="เช่น D:\\PrePoMax v3.0.1 dev" value="${esc((st.ccxInfo && st.ccxInfo.setting) || "")}">
        <button class="btn" data-fea="ccxpath">บันทึกและตรวจ</button></div></div>`;
    } else if (x) {
      const word = { good: "ตรงกันดี", fair: "ใกล้เคียง", poor: "ต่างกันมาก ควรตรวจโมเดล" }[x.agree];
      h += `<div class="panel"><h3>ตรวจซ้ำด้วย CalculiX — ${esc(x.title)} <span class="tag ${x.agree === "good" ? "pass" : x.agree === "fair" ? "warn" : "fail"}">${word}</span></h3>
        <div class="scroll"><table class="fea-tbl"><thead><tr><th>รายการ</th><th class="num">RRS FEA</th><th class="num">CalculiX</th><th class="num">ต่างกัน</th></tr></thead><tbody>
        ${x.rows.map(q => `<tr${q.info ? ' class="muted"' : ""}><td>${esc(q.what)}</td><td class="num">${f(q.rrs, q.unit === "มม." ? 3 : 1)} ${q.unit}</td><td class="num">${f(q.ccx, q.unit === "มม." ? 3 : 1)} ${q.unit}</td><td class="num">${q.info ? "ไม่นำมาเทียบ" : `${q.diff_pct >= 0 ? "+" : ""}${f(q.diff_pct, 1)} %`}</td></tr>`).join("")}
        </tbody></table></div>
        <p class="note">CalculiX แก้โมเดลเดียวกัน (${n0(x.nodes)} จุดต่อ เอลิเมนต์ S8R/B32R) ใน ${x.seconds} วินาที · โหลดชุดเดียวกัน · แรงและระยะไม่คูณตัวคูณแรงกระแทก ความเค้นคูณแล้ว (เหมือนตารางผลตรวจ)
        · ความเค้นแผ่นพื้นเทียบที่ผิวแผ่น ณ จุดเกาส์ ห่างจุดต่อเกิน 100 มม. (ยอดที่จุดต่อขึ้นกับขนาด Mesh จึงไม่นำมาเทียบ)
        · คานสั้นที่รับแรงเฉือนมาก CalculiX จะแข็งกว่าเล็กน้อยเพราะคิดให้ปีกคานช่วยรับแรงเฉือน${x.note ? ` · ${esc(x.note)}` : ""}</p>
        <button class="btn ghost sm" data-fea="inp">ดาวน์โหลดไฟล์ .inp ของกรณีนี้</button></div>`;
    }
    return h;
  }

  function doc() {
    const s = st.spec;
    if (!s) return `<div class="empty">กำลังโหลด…</div>`;
    if (s.cad) cadEnsure();
    const r = st.res;
    const btns = `<div class="fea-btns">
      <button class="btn ghost" data-fea="imppick" title="นำเข้าไฟล์แบบ .stp ที่ส่งออกจาก ZW3D">${icon("import")}นำเข้าจาก ZW3D</button>
      <button class="btn ghost" data-fea="edit">${icon("mesh")}แก้ค่า</button>
      <button class="btn" data-fea="run" ${st.busy ? "disabled" : ""}>${icon("study")}${st.busy ? "กำลังคำนวณ…" : "วิเคราะห์"}</button>${st.busy ? jobStopBtn() : ""}
      <button class="btn ghost" data-fea="save" ${st.busy ? "disabled" : ""}>${icon("export")}บันทึกผล</button>
      <button class="btn ghost" data-fea="report">${icon("sheet")}รายงาน</button></div>`;
    if (!r) {
      return `<div class="pg-head"><div><h2>${esc(s.name || KIND[s.kind])}</h2>
        <p>${KIND[s.kind]} · พื้น ${n0(s.L)} × ${n0(s.W)} มม. หนา ${s.floor.t} มม. · บรรทุก ${n0(s.payload_kg)} กก.</p></div>${btns}</div>
        ${impHtml()}<div class="empty">${st.busy ? "กำลังสร้าง Mesh และแก้สมการ…" : "ยังไม่ได้วิเคราะห์ — กด <b>วิเคราะห์</b> หรือ <b>แก้ค่า</b> ตามแบบจริงก่อน"}</div>
        <div class="infobar">ใช้งาน 3 ขั้น: <b>1</b> เลือกชนิดงานบนแถบด้านบน · <b>2</b> กรอกขนาด หน้าตัด และน้ำหนักบรรทุกตามแบบ แล้วกด ✓
        · <b>3</b> อ่านคำตอบ สีเขียว = ผ่าน เหลือง = ใกล้เกณฑ์ แดง = ต้องแก้ — ไม่ต้องตั้ง Mesh จุดรองรับ หรือโหลดเอง
        ค่าตั้งต้นเป็นตัวอย่าง ต้องแก้ให้ตรงแบบจริงก่อนใช้ผล
        · มีแบบใน ZW3D อยู่แล้ว: ส่งออกเป็น <b>.stp</b> แล้วลากไฟล์มาวางในหน้านี้ โปรแกรมกรอกค่าให้เอง
        · <a href="#" data-help-open="start">เปิดคู่มือการใช้งาน</a></div>`;
    }
    const v = st.view, isEnv = v.case === ENV, c = isEnv ? null : (r.cases.find(x => x.key === v.case) || r.cases[0]);
    const mode = isEnv ? "util" : v.mode;
    const sf = r.min_sf, w = r.worst, M = r.mesh;
    const pend = r.pending || [], offs = r.offstock || [];
    const saved = r.saved && st.id && !st.dirty;
    const repTxt = saved ? `รายงาน ${esc(r.report_no)}` : st.id ? `<b class="unsaved">ผลบนจอนี้ยังไม่ได้บันทึก</b> (ฉบับล่าสุดในทะเบียนคือ ${esc(r.report_no)})` : `<b class="unsaved">ยังไม่ได้บันทึก</b>`;
    const head = `<div class="pg-head"><div><h2>${esc(r.name)} ${tag(r.status)}${pend.length && r.status !== "fail" ? ` <span class="tag warn" title="ผลนี้ยังไม่ใช่คำตอบสุดท้าย ดูรายการด้านล่าง">ยังตรวจไม่ครบ ${pend.length} ข้อ</span>` : ""}${st.dirty ? ` <span class="tag warn">แก้ค่าแล้ว ยังไม่ได้วิเคราะห์ใหม่</span>` : ""}</h2>
      <p>${s.customer ? `ลูกค้า ${esc(s.customer)} · ` : ""}${KIND[r.kind]} · พื้น ${n0(s.L)} × ${n0(s.W)} มม. หนา ${s.floor.t} มม. · บรรทุก ${n0(s.payload_kg)} กก. · ${repTxt}</p>
      <p class="sub">${n0(r.model.nodes)} จุดต่อ · ${n0(r.model.dof)} องศาอิสระ · Mesh ${r.model.mesh} มม. · ${r.seconds} วินาที</p></div>${btns}</div>`;
    const card = !!r.ready;
    const pendHtml = (r.example && !card ? `<div class="failbar"><b>ค่าตัวอย่าง ไม่ใช่แบบจริง — ห้ามใช้อ้างอิงการผลิต</b>
        · ค่าในช่องพื้นเหลืองเป็นตัวอย่างของโปรแกรม แก้ให้ตรงแบบที่จะผลิต หรือกด "ค่านี้ถูกแล้ว" ทีละเรื่องเมื่อตรวจแล้ว</div>` : "")
      + (r.mesh_note && !card ? `<div class="warnbar">${esc(r.mesh_note)}</div>` : "")
      + (r.mesh_clamp_note ? `<div class="warnbar" data-mesh-clamp>${esc(r.mesh_clamp_note)}</div>` : "")
      + (r.floor_mesh_note ? `<div class="warnbar">${esc(r.floor_mesh_note)}</div>` : "")
      + (r.adv && r.adv.warn && r.adv.warn.length ? `<div class="warnbar" data-adv-warn="${r.adv.warn.length}"><b>วิเคราะห์เชิงลึก:</b> มีคำเตือน ${r.adv.warn.length} ข้อ (ความล้า รอยเชื่อม การโก่งเดาะ เฟรมล่าง แรงพลวัต ของบรรทุกเคลื่อนตัว) — ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน <button class="btn sm" data-adv-open>เปิดแท็บวิเคราะห์เชิงลึก ▶</button></div>` : "")
      + (r.yield ? `<div class="failbar" data-yield-warn="${r.yield.rows.length}"><b>ถึงจุดคราก:</b> ${esc(r.yield.text)}<br><small>${esc(r.yield.note)} · บนภาพโหมด “เทียบเกณฑ์ %” บริเวณนี้เป็นสีม่วง</small></div>` : "")
      + ((r.buckle && r.buckle.warn) || []).map(w => `<div class="warnbar" data-buckle-warn><b>ผนังบางโก่งเฉพาะที่:</b> ${esc(w)} <small>(ข้อมูลและคำเตือน ไม่รวมในผลตัดสิน)</small></div>`).join("")
      + (r.hoist_warn || []).map(w => `<div class="warnbar" data-hoist-warn="${esc(w.k)}"><b>ชุดยก:</b> ${esc(w.t)}</div>`).join("")
      + (r.hoist_check || []).map(w => `<div class="warnbar" data-hoist-check="${esc(w.k)}"><b>ชุดยก:</b> ${esc(w.t)}</div>`).join("")
      + strokeHtml(r)
      + liftHtml(r)
      + ((r.hoist_todo || []).length ? `<div class="infobar" data-hoist-todo><b>ชุดยก — ต้องกรอกเพิ่ม ${r.hoist_todo.length} ช่อง:</b> ผลตรวจกำลังของสลัก แผ่นแขนบน แขนล่าง หูยก บานพับท้าย จุดหมุนบนเฟรมล่าง และผลตรวจการชนระหว่างยก
          ยังใช้<b>ค่าตั้งต้นของโปรแกรม</b> (ไม่ใช่ค่าจริงของงานนี้) ในช่อง: ${r.hoist_todo.map(q => `${esc(q.label)} <span class="mono">(ใช้ ${esc(String(q.used))})</span>`).join(" · ")}
          — แก้แบบ หัวข้อ "ขนาดชิ้นส่วนของชุดยก" กรอกค่าจากของจริงหรือแบบของผู้ผลิตชุดยก แล้ววิเคราะห์ใหม่
          <button class="btn sm" data-fea-fix="lift.parts.${esc(r.hoist_todo[0].k)}">ไปช่องกรอก ▶</button></div>` : "")
      + (r.weld_mesh_note ? `<div class="warnbar">${esc(r.weld_mesh_note)}</div>` : "")
      + (r.chassis_note ? `<div class="warnbar"><b>${esc(r.chassis_note)}</b></div>` : "")
      + (r.box_note ? `<div class="${r.box && r.box.calibrated ? "infobar" : "warnbar"}" data-box-note><b>${esc(r.box_note)}</b></div>` : "")
      + ((r.assumptions || []).length ? `<div class="cmd-note asm-list" data-fea-asm><b>สมมติฐานในการคำนวณ (ปรับให้ตรงของจริงได้เมื่อวัดหรือตรวจแบบแล้ว):</b>
        <ul>${r.assumptions.map(a => `<li>${esc(a.t)}</li>`).join("")}</ul></div>` : "")
      + (offs.length && !card ? `<div class="failbar"><b>คำนวณด้วยเหล็ก ${esc(offs.join(", "))} ซึ่งไม่มีในสต็อก</b> — ผลนี้ใช้ได้เมื่อสั่งเหล็กเกรดนี้มาผลิตจริงเท่านั้น
        ถ้าจะผลิตด้วยเหล็กในสต็อก (${esc(st.grades.join(", "))}) ให้กด <b>แก้ค่า</b> เปลี่ยนวัสดุแล้ววิเคราะห์ใหม่ · ซื้อเกรดนี้เป็นประจำ: เพิ่มใน "สต็อกเหล็ก"</div>` : "")
      + (pend.length && !card ? `<div class="warnbar pend"><b>ยังตรวจไม่ครบ ${pend.length} ข้อ — ${r.status === "fail" ? "นอกจากรายการที่ไม่ผ่าน ยังมีค่าที่ต้องตรวจ" : `ผล "${STL[r.status]}" นี้ยังไม่ใช่คำตอบสุดท้าย`}</b>
        <ul>${pend.map((q, i) => `<li>${esc(q.text)} <span class="pend-btns">${q.p && q.p.length ? `<button class="btn sm ghost" data-fea-fix="${esc(q.p[0])}">แก้ค่า</button>` : ""}${q.key === "assumed" ? `<button class="btn sm ghost" data-fea-pend="${i}" title="ยืนยันว่าค่าตั้งต้นนี้ตรงกับของจริงแล้ว">ค่านี้ถูกแล้ว</button>` : ""}</span></li>`).join("")}</ul></div>` : "");
    const stats = `<div class="stats">
      <div class="stat ${r.status}"><b style="font-family:var(--sans)">${STL[r.status]}</b><small>${w ? `${esc(w.label)}: ${esc(w.what)} ${upct(w.util)} % ของเกณฑ์` : "ผลรวม"}</small></div>
      <div class="stat ${sf ? (sf.value >= sf.required ? "pass" : "fail") : ""}"><b>${sf ? sf2(sf.value) : "—"}</b><small>ค่าความปลอดภัยต่ำสุด (เกณฑ์ ≥ ${s.limits.sf})${sf ? ` · ${esc(sf.label)}` : ""}</small></div>
      <div class="stat"><b>${n0(r.mass.body_kg)} กก.</b><small>น้ำหนักโครงสร้างในโมเดล</small></div>
      <div class="stat"><b>${n0(s.payload_kg)} กก.</b><small>น้ำหนักบรรทุกพิกัดที่ตรวจ</small></div></div>`;
    const parts = M ? [...M.quad_groups, ...(M.box_ghost && !M.quad_groups.includes("box_skin") ? ["box_skin"] : []),
                       ...M.beam_groups.filter(gp_ => !M.quad_groups.includes(gp_))] : [];
    const top = [...r.cases.filter(x => !x.advisory).flatMap(x => x.checks.filter(k => k.status !== "info").map(k => ({ ...k, title: x.title }))), ...r.rules.filter(k => k.status !== "info").map(k => ({ ...k, title: "ข้อกำหนดน้ำหนัก" }))]
      .sort((a, b) => b.util - a.util).slice(0, 6);
    const side = isEnv
      ? `<h3>ภาพรวมทุกกรณี ${tag(r.status)}</h3>
         <p class="note">ภาพแสดงค่าที่หนักที่สุดของแต่ละจุดจากทุกกรณีโหลดที่ใช้ตัดสิน หมุดชี้จุดที่ใกล้เกณฑ์มากที่สุด · สีบนภาพคือความเค้นเทียบเกณฑ์ออกแบบ (100 % ยังไม่ถึงจุดคราก) — ถ้าแบบไม่ผ่านเพราะระยะยุบหรือข้อกำหนดน้ำหนัก จะมีป้ายสีแดงบอกบนภาพ</p>
         <table class="fea-tbl"><thead><tr><th>6 รายการที่ใกล้เกณฑ์มากสุด</th><th>เทียบเกณฑ์</th></tr></thead><tbody>
         ${top.map(k => `<tr class="pick" ${k.case !== "rules" ? `data-fea-pick="${k.case}"` : ""}><td>${esc(k.label)} — ${esc(k.what)}<br><small>${esc(k.title)}</small></td>
           <td><div class="ubar ${tagc(k.status)}"><i style="width:${Math.min(100, upct(k.util))}%"></i><span>${upct(k.util)}%</span></div></td></tr>`).join("")}
         </tbody></table>`
      : `<h3>${esc(c.title)} ${tag(c.status)}</h3>
        <p class="note">${esc(c.note)} · จุดรองรับ: ${SUP[c.support] || c.support}</p>
        <table class="fea-tbl"><tbody>
          <tr><td>น้ำหนักรวมบนโครง</td><td class="num">${n0(c.total_kg)} กก.</td></tr>
          ${c.reactions.map(x => `<tr><td>ลง${esc(x.label)}</td><td class="num">${n0(x.kg)} กก.</td></tr>`).join("")}
          <tr><td>ระยะยุบสูงสุด (น้ำหนักใช้งาน รวมน้ำหนักตัวรถเอง)${c.max_dz_at ? `<br><small>ที่ x ${n0(c.max_dz_at[0])} · y ${n0(c.max_dz_at[1])} มม. เทียบพื้นที่ไม่ขยับ</small>` : ""}</td><td class="num" data-fea-maxdz>${dzTxt(c.max_dz_range, c.max_dz, c.max_dz_mode, true)}</td></tr>
          ${c.max_dz_live != null && c.max_dz_at ? `<tr class="gauge"><td><b>ไดอัลเกจที่จุดนี้ควรอ่านได้</b><br><small>วัดของจริงที่ x ${n0(c.max_dz_at[0])} · y ${n0(c.max_dz_at[1])} มม.: <b>ตั้งเกจเป็นศูนย์ตอนตัวรถเปล่า</b> (ยังไม่วางของ) ขาเกจยึดพื้นโรงงาน แล้ววางของ —
            เกจอ่านเฉพาะส่วนที่ของทำให้ยุบเพิ่ม ไม่รวมที่ยุบจากน้ำหนักตัวรถเอง · ตรงกับค่าโปรแกรมในตารางเทียบผลวัด ("เทียบพื้น/โครงวัดที่ไม่ขยับ")</small></td>
            <td class="num" data-fea-maxdz-live>${dzTxt(c.max_dz_live_range, c.max_dz_live, c.max_dz_mode, false)}</td></tr>` : ""}</tbody></table>
        ${c.trailer ? `<div class="${r.balance && c.factor === 1 && (c.trailer.ball_pct < r.balance.pmin || c.trailer.ball_pct > r.balance.pmax) ? "failbar" : "infobar"}">น้ำหนักรวม ${n0(c.trailer.gross_kg)} กก. · แรงกดลูกบอล <b>${n0(c.trailer.ball_kg)} กก. (${f(c.trailer.ball_pct, 1)} %)</b>${c.trailer.ball_kg < 0 ? " — หัวลากถูกยก" : ""} · ลงชุดเพลา ${n0(c.trailer.axle_kg)} กก.${r.balance ? ` <button class="btn sm ghost" data-bal-go>ดูรูปและวิธีแก้</button>` : ""}</div>` : ""}
        ${c.trailer && c.trailer.joint && c.trailer.joint.bolted ? (() => {
          const J = c.trailer.joint.rows, at = j => `x ${n0(j.x)} / y ${n0(j.y)}: <b>${j.kg > 0 ? "+" : ""}${n0(j.kg)}</b>`;
          const cl = J.filter(j => j.kind !== "seat"), se = J.filter(j => j.kind === "seat"), op = se.filter(j => j.open).length;
          const push = se.filter(j => !j.open && j.kg < -0.5).sort((a, b) => a.kg - b.kg);
          return `<div class="cmd-note" data-tow-joint>แรงที่รอยต่อคันลากกับโครงบน (กก. · บวก = ถูกดึงแยก · ลบ = กดเข้าหากัน · รวมตัวคูณของกรณีนี้แล้ว)<br>
            <b>แผ่นประกบ:</b> ${cl.map(at).join(" · ")}<br>
            <b>ผิวสัมผัส</b> (รับแรงกดอย่างเดียว): ${push.length ? push.slice(0, 6).map(at).join(" · ") + (push.length > 6 ? ` · และอีก ${push.length - 6} จุด` : "") : "ไม่มีจุดที่กดกัน"}${se.length ? ` · แยกออก ${op} จาก ${se.length} จุด` : ""}
            — ใช้ตรวจสลักและแผ่นประกบเอง โปรแกรมไม่ตรวจให้</div>`; })() : ""}
        ${c.point ? `<div class="${c.point.dead_over ? "warnbar" : "infobar"}">ของชิ้นเดียวบนพื้นที่ ${n0(c.point.a)} × ${n0(c.point.b)} มม. กลางช่องคาน: พื้นรับได้ไม่เกิน <b>${fl10(c.point.allow_static_kg)} กก.</b> ตอนจอดนิ่ง (${fl10(c.point.allow_kg)} กก. ขณะวิ่ง)${c.point.governs ? ` · ตัวจำกัด: จอดนิ่ง${govTxt(c.point.governs)} · ขณะวิ่ง${govTxt(c.point.governs_road || c.point.governs)}` : ""}${c.point.dead_over ? `<br><b>พื้นยุบหรือเค้นเกินเกณฑ์แม้ยังไม่มีของ</b> — ตัวเลขนี้คิดเฉพาะส่วนที่ของเพิ่มขึ้น ต้องแก้พื้นก่อน` : ""}</div>` : ""}
        ${c.advisory ? `<div class="warnbar">กรณีนี้แสดงเป็นข้อมูล ไม่ใช้ตัดสินแบบ</div>` : ""}`;
    // จอเตี้ย: ภาพ 3 มิติอยู่ชิดขอบบนของหน้า เคียงข้างหัวเรื่อง การ์ดสถานะ และคำตอบ (ดู sideLay) · แถวปุ่มชิ้นส่วนพับไว้ก่อน
    const lay = v.side = sideLay(), lowH = lay === 2 && !v.max, fold = lowH && !v.chipsOpen, nHide = Object.keys(v.hide).filter(k => v.hide[k]).length;
    // จอเตี้ย: รายการชิ้นส่วนพับไว้ ปุ่มกาง ชิ้นที่เลือก และช่องเส้น Mesh ย้ายขึ้นไปอยู่แถวเครื่องมือ (ไม่เสียความสูงภาพอีกแถว)
    const togBtn = lowH ? `<button class="chip tog" data-fea-chips title="${fold ? "กางรายการชิ้นส่วน เพื่อเลือกว่าจะแสดงหรือซ่อนชิ้นใดบนภาพ" : "พับรายการชิ้นส่วน ให้ภาพสูงขึ้น"}">${fold ? `เลือกชิ้นส่วนที่แสดง${nHide ? ` (ซ่อนอยู่ ${nHide})` : ""} ▸` : "▾ พับรายการ"}</button>` : "";
    const pickBtn = v.pick && v.focus ? `<button class="chip pickon" data-fea-unpick title="เลิกเลือกชิ้น กลับไปดูทั้งคัน">✕ ${esc(v.pickLabel)} · แสดงทั้งหมด</button>` : "";
    const meshChk = right => `<label class="chk"${right ? ` style="margin-left:auto"` : ""}><input type="checkbox" data-fea-meshln ${v.mesh ? "checked" : ""}> เส้น Mesh</label>`;
    const view = `<div class="fea-view${v.max ? " max" : ""}">
        <div class="fea-bar">
          <select data-fea-case title="กรณีโหลด"><option value="${ENV}" ${isEnv ? "selected" : ""}>ภาพรวมทุกกรณี — จุดที่ใกล้เกณฑ์มากสุด</option>
            ${r.cases.map(x => `<option value="${x.key}" ${!isEnv && x.key === c.key ? "selected" : ""}>${esc(x.title)} — ${STL[x.status]}</option>`).join("")}</select>
          <span class="seg">${[["util", "เทียบเกณฑ์ %"], ["stress", "ความเค้น"], ["disp", "ระยะยุบ"], ["none", "รูปทรง"]].map(([k, l]) => `<button data-fea-mode="${k}" class="${mode === k ? "on" : ""}">${l}</button>`).join("")}</span>
          <span class="seg">${[["iso", "เฉียง"], ["under", "ใต้ท้อง"], ["side", "ข้าง"], ["top", "บน"], ["back", "ท้าย"]].map(([k, l]) => `<button data-fea-view="${k}">${l}</button>`).join("")}</span>
          <span class="seg"><button data-fea-anim class="${v.anim ? "on" : ""}" ${isEnv ? "disabled" : ""} title="เล่นภาพการลงน้ำหนัก: น้ำหนักค่อย ๆ ลงจนเต็ม ค้างไว้ แล้วปลดออก — รูปทรงและสีเปลี่ยนตามน้ำหนักที่ลงแล้ว">${v.anim ? "■ หยุด" : "▶ เล่น"}</button></span>
          ${r.spec && r.spec.kind === "dump" ? `<span class="seg"><button data-hoist-sim ${r.hoist ? "" : "disabled"} title="${r.hoist ? "ภาพจำลอง 3 มิติของการยกดั้มพ์: กระบะเอียง แขนกาง กระบอกยืด ตามตำแหน่งสลักที่กรอก" : "ต้องเป็นชุดยกแบบกรรไกรที่กรอกตำแหน่งสลักครบ (หัวข้อชุดยกในฟอร์ม) แล้วกดวิเคราะห์ใหม่ จึงจะดูภาพจำลองการยกได้"}">▶ จำลองการยก</button></span>` : ""}
          ${cadHas() ? `<span class="seg" title="ภาพจากไฟล์ ZW3D = รูปทรงจริงทุกชิ้นในแบบ · โมเดลคำนวณ = โครงที่โปรแกรมใช้คำนวณ">${[[1, "แบบจาก ZW3D"], [0, "โมเดลคำนวณ"]].map(([k, l]) => `<button data-fea-cad="${k}" class="${cadOn() === !!k ? "on" : ""}">${l}</button>`).join("")}</span>` : ""}
          <label class="chk"><input type="checkbox" data-fea-xray ${v.xray ? "checked" : ""}> โปร่ง</label>
          <label class="chk" title="ขยายการเสียรูปให้เห็นทิศทาง — ตัวเลข × คือภาพขยายกี่เท่าของจริง">ขยาย <input type="range" min="0" max="3" step="0.1" value="${v.amp}" data-fea-amp ${v.real ? "disabled" : ""}> <span class="mono" data-fea-ampx></span></label>
          <label class="chk" title="วาดการเสียรูปเท่าของจริง ไม่ขยาย (เหล็กยุบไม่กี่มิลลิเมตร ภาพจึงแทบไม่ขยับ — นั่นคือของจริง)"><input type="checkbox" data-fea-real ${v.real ? "checked" : ""}> ขนาดจริง</label>
          ${fold ? togBtn + pickBtn + meshChk(false) : ""}
          <span class="seg" style="margin-left:auto"><button data-fea-max class="${v.max ? "on" : ""}" title="${v.max ? "กลับไปดูคำตอบคู่กับภาพ (กด Esc ก็ได้)" : "ขยายภาพให้เต็มจอ ซ่อนส่วนอื่นไว้ชั่วคราว · กด Esc เพื่อย่อกลับ"}">${v.max ? "ย่อกลับ" : "ขยายเต็มจอ"}</button></span>
        </div>
        ${fold ? "" : `<div class="fea-bar chips">${fold ? "" : togBtn}<span>แสดงชิ้นส่วน:</span>${parts.map(pn => `<button class="chip ${v.hide[pn] ? "off" : ""}" data-fea-part="${pn}">${esc(GL[pn] || pn)}</button>`).join("")}${r.mesh && r.mesh.decor && r.mesh.decor.length ? `<button class="chip ${v.hide.decor ? "off" : ""}" data-fea-part="decor" title="ภาพประกอบ ไม่อยู่ในการคำนวณ">ล้อ/เพลา</button>` : ""}${cadOn() && st.cad.grp.includes("box") ? `<button class="chip ${v.hide.box ? "off" : ""}" data-fea-part="box" title="ตู้ในแบบ (ผนัง หลังคา ประตู เสา) แสดงแบบโปร่งให้เห็นโครงล่าง — ผนังข้างที่ติ๊กคิดเป็นโครงสร้างอยู่ในการคำนวณ ส่วนอื่นคิดเป็นน้ำหนักรอบขอบพื้น">ตู้</button>` : ""}${cadOn() ? `<button class="chip ${v.hide.cadother ? "off" : ""}" data-fea-part="cadother" title="ชิ้นในแบบที่ไม่ได้เป็นโครงสร้างในโมเดลคำนวณ คิดเป็นน้ำหนักอย่างเดียว">ชิ้นอื่นในแบบ</button>` : ""}
          ${r.balance ? `<button class="chip ${v.hide.bal ? "off" : ""}" data-fea-part="bal" title="ลูกศรและป้ายบนภาพ: จุดศูนย์ถ่วง แรงกดลูกบอล น้ำหนักลงชุดเพลา และตำแหน่งเพลาที่แนะนำ">น้ำหนัก / แรงกดลูกบอล</button>` : ""}
          ${pickBtn}
          ${meshChk(true)}</div>`}
        ${s.cad && r.cad_changed ? `<div class="warnbar cadnote">แก้แบบหลังนำเข้าแล้ว — ภาพจาก ZW3D ยังเป็นรูปเดิมในไฟล์ ${cadOn() ? "<b>ไม่รวมส่วนที่แก้ในโปรแกรม</b> · กด \"โมเดลคำนวณ\" เพื่อดูแบบที่ใช้ตัดสินผล" : "จึงแสดง <b>โมเดลคำนวณ</b> ซึ่งเป็นแบบที่ใช้ตัดสินผล"} · แก้ใน ZW3D แล้วนำเข้าไฟล์ใหม่เพื่อดูรูปทรงจริงของแบบที่แก้</div>`
          : s.cad && st.cadMiss === s.cad.id ? `<div class="warnbar cadnote">ไม่พบภาพแบบจาก ZW3D ในเครื่องนี้ จึงแสดงโมเดลคำนวณ — นำไฟล์ .stp เข้ามาใหม่ถ้าต้องการดูรูปทรงจริง</div>` : ""}
        <canvas id="feaCanvas"></canvas><div class="probe" id="feaProbe" hidden></div>
        <div class="fea-under"><div class="fea-legend" id="feaLegend"></div>
          <div class="fea-foot"><span class="fea-note" id="feaNote"></span><span class="fea-hint">ลากเพื่อหมุน · Shift+ลากเพื่อเลื่อน · ล้อเมาส์ซูม · ชี้เพื่อดูค่า · สามเหลี่ยมเขียว = จุดรองรับ</span></div></div>
      </div>`;
    const over = `${c ? `<div class="pg-sec"><h3>ผลตรวจกรณี: ${esc(c.title)}</h3>${checksTable(c.checks)}</div>` : ""}
      ${r.rules.length ? `<div class="pg-sec"><h3>ข้อกำหนดน้ำหนัก</h3>${checksTable(r.rules)}</div>` : ""}
      <div class="pg-sec"><h3>สรุปทุกกรณีโหลด</h3><div class="scroll"><table class="fea-tbl"><thead><tr><th>กรณี</th><th>จุดรองรับ</th>
        <th class="num">ตัวคูณ</th><th class="num">ยุบสูงสุด (น้ำหนักใช้งาน)</th><th>รายการที่ใกล้เกณฑ์สุด</th><th>ผล</th></tr></thead><tbody>
        ${r.cases.map(x => `<tr class="pick ${c && x.key === c.key ? "here" : ""}" data-fea-pick="${x.key}"><td>${esc(x.title)}</td><td>${SUP[x.support] || x.support}</td>
          <td class="num">${x.factor}</td><td class="num">${f(x.max_dz, 2)} มม.</td>
          <td>${x.worst ? `${esc(x.worst.label)} — ${esc(x.worst.what)} ${upct(x.worst.util)} %` : "—"}</td><td>${tag(x.status)}</td></tr>`).join("")}
        </tbody></table></div></div>
      <div class="pg-sec"><h3>น้ำหนักโครงสร้างในโมเดล</h3><div class="scroll"><table class="fea-tbl" style="max-width:420px"><tbody>
        ${r.mass.groups.map(g => `<tr><td>${esc(g.label)}</td><td class="num">${f(g.kg, 1)} กก.</td></tr>`).join("")}
        <tr><td><b>รวม</b></td><td class="num"><b>${f(r.mass.body_kg, 1)} กก.</b></td></tr>
        ${r.mass.steel_kg != null ? `<tr><td class="muted">— เหล็กที่คิดกำลัง</td><td class="num">${f(r.mass.steel_kg, 1)} กก.</td></tr>
        <tr><td class="muted">— ส่วนที่ไม่อยู่ในโมเดล (${esc((r.mass.extra || []).map(extraTxt).join(" · ") || "ไม่มี")})</td><td class="num">${f(r.mass.lump_kg, 1)} กก.</td></tr>` : ""}
        ${r.mass.unsprung_kg ? `<tr><td>ล้อ เพลา แหนบ (ไม่ลงบนโครง)</td><td class="num">${f(r.mass.unsprung_kg, 1)} กก.</td></tr>
        <tr><td><b>น้ำหนักเปล่าที่ควรชั่งได้</b></td><td class="num"><b>${f(r.mass.expected_scale_kg, 1)} กก.</b></td></tr>` : ""}
        ${r.mass.weigh ? `<tr><td><b>ชั่งจริง</b> <small>${esc([r.mass.weigh.no, r.mass.weigh.date].filter(Boolean).join(" · "))}${r.mass.weigh.ball != null ? ` · แรงกดลูกบอล ${n0(r.mass.weigh.ball)} กก.` : ""}${Math.abs(r.mass.weigh.steel_delta || 0) >= 0.5 ? ` · เหล็กเปลี่ยนจากตอนชั่ง ${r.mass.weigh.steel_delta > 0 ? "+" : ""}${f(r.mass.weigh.steel_delta, 1)} กก.` : ""}</small></td><td class="num">${f(r.mass.weigh.total, 1)} กก.</td></tr>`
          : `<tr><td colspan="2"><small class="muted">น้ำหนักเป็นค่าประมาณ (ยังไม่ชั่ง) — ชั่งของจริงแล้วบันทึกใน "ผลวัดจริง" เพื่อปรับเทียบ</small></td></tr>`}</tbody></table></div></div>
      <p class="note">วิเคราะห์สถิตเชิงเส้นด้วย RRS FEA (Shell MITC4 + คาน 3 มิติ) ตามค่าที่กรอก · "เทียบเกณฑ์" 100 % = ถึงความเค้นที่ยอมให้ (จุดคราก ÷ ${esc(s.limits.sf)}) ยังไม่ถึงจุดคราก · ระยะยุบเป็นค่าที่น้ำหนักใช้งาน ความเค้นคูณตัวคูณแรงกระแทกแล้ว · ไม่ได้ตรวจรอยเชื่อม สลัก น็อต ความล้า และการโก่งเดาะ
        · ความเค้นเฉพาะจุดที่จุดรองรับ และในรัศมี 100 มม. รอบจุดต่อคานบนแผ่นพื้น ไม่นำมาตัดสิน (สีเทาบนภาพ ค่านี้ขึ้นกับ Mesh ถ้าสงสัยให้วัดด้วย Strain gauge)
        · แผ่นพื้นที่ยุบมากกว่าราว 0.3 เท่าความหนา มีแรงดึงในแผ่นช่วยรับ: แสดงช่วงค่าที่คาดว่าจะวัดได้จริง (ตัดสินที่ค่าบน) คู่กับค่าเชิงเส้น (ปลอดภัยไว้ก่อน)
        · แบบใหม่หรือผลก้ำกึ่งควรยืนยันด้วยการทดสอบบรรทุกจริง</p>`;
    // จอกว้างพอ: คำตอบ (ซ้าย) กับภาพ 3 มิติ (ขวา) อยู่บนจอพร้อมกัน ภาพค้างอยู่ขณะเลื่อนอ่านคำตอบ · จอแคบ: เรียงลงมาเป็นแถวเดียว
    const ans = `<div class="fea-ans">${pendHtml}${answersHtml(r)}</div>`, sideHtml = `<div class="fea-side">${side}</div>`;
    return (lay ? `<div class="fea-top side" data-lay="${lay}"><div class="fea-left">${head}${impHtml()}${readyHtml(r)}${ans}${sideHtml}</div>${view}</div>`
      : head + impHtml() + readyHtml(r) + `<div class="fea-top">${ans}${view}${sideHtml}</div>`)
      + balHtml(r) + assistHtml(r) + stats + over;
  }

  // ภาพ 3 มิติอยู่นอกจอ (จอแคบ ภาพเรียงอยู่ใต้คำตอบ): เลื่อนให้เห็น
  function showView(sel = ".fea-view") {
    const pg = $("#docPage"), v = pg && $(sel, pg);
    if (!v) return;
    const a = v.getBoundingClientRect(), b = pg.getBoundingClientRect();
    if (a.top < b.top - 2 || a.bottom > b.bottom + 2) v.scrollIntoView({ block: a.height > b.height ? "start" : "nearest", behavior: "smooth" });
  }

  /* ต้นไม้ในแผงซ้ายเมื่ออยู่หน้า FEA: ขนาด ชิ้นส่วน ผลแต่ละกรณี และแบบที่บันทึก — คลิกเพื่อแก้ค่าหรือดูบนภาพ */
  const TREE_PARTS = [["cross.sec", "คานขวาง"], ["rails.sec", "คานยาว"], ["spine.sec", "คานกลาง"], ["edge.sec", "คานขอบข้าง"], ["inner.sec", "คานยาวคู่ใน"],
    ["lower.sec", "คานขวางล่าง"], ["sides.top", "ขอบบนฝา"], ["sides.post", "เสาฝา"], ["front.top", "ขอบบนหน้าโปร"], ["lift.cyl_sec", "คานรับหัวกระบอก"],
    ["tow.drawbar", "คันลาก"], ["tow.cross", "คานรับคันลาก"], ["tow.cross_front", "คานขวางหน้าคันลาก"], ["tow.brace_sec", "ค้ำแขนคันลาก"],
    ["tow.center", "คานกลางโครงบน"], ["box.post", "เสาผนังตู้"], ["box.top", "ขอบบนผนังตู้"]];
  // ผนังตู้หางลาก (2.13): แสดงเสาและขอบบนผนังในต้นไม้เฉพาะเมื่อคิดผนังเป็นโครงสร้าง (เสามีระยะห่างต่อท้าย)
  const boxOn = s => !!(s.kind === "trailer" && s.box && s.box.enabled !== false && s.box.skin_shear !== "none");
  const treeVal = (s, p) => p === "box.post" && s.box && s.box.pitch ? `${gp(s, p)} @${n0(s.box.pitch)}` : gp(s, p);
  function tree() {
    const s = st.spec, r = st.res;
    if (!s) return "";
    const tg = x => `<span class="badge tag ${tagc(x)}">${STL[x] || "—"}</span>`;
    const size = node("fea:e:L", "body", "พื้น ยาว × กว้าง", `${n0(s.L)}×${n0(s.W)}`, null, "", "ic-steel")
      + node("fea:e:floor.t", "shell", "แผ่นพื้น", `${esc(s.floor.t)} mm · ${esc(s.floor.mat || "SS400")}`, null, "", "ic-blue")
      + node("fea:e:payload_kg", "cargo", "น้ำหนักบรรทุกพิกัด", `${n0(s.payload_kg)} kg`, null, "", "ic-amber");
    const parts = TREE_PARTS.filter(([p]) => gp(s, p) && (!p.startsWith("box.") || boxOn(s)))
      .map(([p, lab]) => node("fea:e:" + p, "mesh", lab, esc(treeVal(s, p)), null, "", "ic-steel")).join("");
    const cases = r ? node("fea:c:" + ENV, "matrix", "ภาพรวมทุกกรณี", tg(r.status), null, st.view.case === ENV ? "here" : "", "ic-green")
      + r.cases.map(c => node("fea:c:" + c.key, "stress", esc(c.title), c.advisory ? "ข้อมูล" : tg(c.status), null, st.view.case === c.key ? "here" : "")).join("") : "";
    const saved = st.models.map(m => node("fea:m:" + m.id, "study", esc(m.name), tg(m.status), null, m.id === st.id ? "here" : "", "ic-blue")).join("");
    return node("fea:root", "study", `<b>${esc(s.name || KIND[s.kind])}</b>`, st.dirty && r ? "แก้ค่าแล้ว" : r ? tg(r.status) : "ยังไม่วิเคราะห์",
      node("fea:g:size", "folder", "ขนาดและน้ำหนัก (คลิกเพื่อแก้)", "", size, "", "ic-amber")
      + node("fea:g:parts", "folder", "ชิ้นส่วนโครง (คลิกเพื่อแก้)", "", parts, "", "ic-amber")
      + (r ? node("fea:g:cases", "folder", "ผลแต่ละกรณี (คลิกเพื่อดูบนภาพ)", "", cases, "", "ic-amber") : ""))
      + node("fea:g:saved", "list", "แบบที่บันทึกไว้", String(st.models.length), saved, "", "ic-steel");
  }
  function treeAct(id) {
    const m = /^fea:(\w):(.*)$/.exec(id);
    if (!m) { openDoc("fea"); return; }
    if (m[1] === "e") {
      const tp = TREE_PARTS.find(([p]) => p === m[2]), lab = tp ? `${tp[1]} ${gp(st.spec, tp[0]) || ""}`.trim()
        : m[2] === "floor.t" ? `แผ่นพื้น ${st.spec.floor.t} มม.` : "";
      const had = !!st.view.pick;
      if (pickPart(m[2], lab)) { openDoc("fea"); showView(); }
      else if (had) { unpick(); if (st.res) renderDocs(); }
      setTimeout(() => editAt(m[2]), 0);       // รอให้แผงซ้ายวาดเสร็จก่อน ไม่อย่างนั้นช่องที่เลือกจะหลุดโฟกัส
    }
    else if (m[1] === "c" && st.res) { st.view.case = m[2]; openDoc("fea"); showView(); }
    else if (m[1] === "m") openModel(+m[2]);
  }
  // สรุปสั้นของแบบบนจอ สำหรับแถบสถานะด้านล่าง
  function status() {
    const s = st.spec, r = st.res;
    if (!s) return null;
    return { name: s.name || KIND[s.kind], kind: KIND[s.kind], payload: n0(s.payload_kg), sf: r && r.min_sf ? sf2(r.min_sf.value) : "",
      cls: st.dirty || !r ? "warn" : r.status, label: !r ? "ยังไม่วิเคราะห์" : st.dirty ? "แก้ค่าแล้ว ยังไม่วิเคราะห์ใหม่" : STL[r.status],
      pending: r && !st.dirty ? (r.pending || []).length : 0 };
  }

  /* ใบสั่งงานช่างจากคำแนะนำของผู้ช่วย: สิ่งที่ต้องทำ รายการตัดเหล็ก และผังตำแหน่งคานขวาง */
  const workTable = w => `<table class="fea-tbl"><thead><tr><th>ชิ้นส่วน</th><th>งานที่ทำ</th><th>เหล็กที่ใช้</th><th class="num">จำนวน</th><th class="num">ยาวท่อนละ (มม.)</th><th class="num">รวม (ม.)</th><th class="num">กก.</th><th>ตำแหน่ง</th></tr></thead><tbody>
    ${w.rows.map(x => `<tr><td>${esc(x.part)}</td><td>${esc(x.action)}${x.note ? `<br><small>${esc(x.note)}</small>` : ""}</td><td><b>${esc(x.sec)}</b>${x.code ? `<br><code>${esc(x.code)}</code>` : ""}${x.full ? `<br><small>หน้าตัดทั้งชุด: <code>${esc(x.full)}</code></small>` : ""}</td>
      <td class="num">${x.qty}</td><td class="num">${n0(x.len)}</td><td class="num">${f(x.total_m, 2)}</td><td class="num">${f(x.kg, 1)}</td><td>${esc(x.where)}</td></tr>`).join("")}
    ${w.moves.map(t => `<tr><td colspan="8">${esc(t)}</td></tr>`).join("")}</tbody></table>`;
  const WORK_NOTE = `ความยาวเป็นความยาวในโมเดล ยังไม่หักหรือเผื่อรอยต่อ — วัดจากงานจริงก่อนตัด · ระยะ "จากหน้า" วัดจากขอบหน้าของพื้น`;
  function workHtml(a) {
    const w = a.work;
    if (!w || !(w.rows.length || w.moves.length)) return "";
    return `<details class="work" open><summary>รายการตัดเหล็กและตำแหน่ง สำหรับส่งช่าง — ${w.rows.length} รายการ รวมราว ${n0(w.total_kg)} กก.${w.pieces ? ` · ${w.pieces} ชิ้น` : ""}${w.weld_m ? ` · เชื่อมตลอดแนวราว ${f(w.weld_m, 1)} ม.` : ""}</summary>
      <div class="scroll">${workTable(w)}</div><p class="note">${WORK_NOTE}</p>
      <button class="btn ghost" data-fea="workprint">${icon("sheet")}พิมพ์ใบสั่งงานช่าง</button></details>`;
  }
  function workPrint() {
    const a = st.adv, s = st.spec;
    if (!a || !a.work) return;
    const win = window.open("", "_blank");
    if (!win) { toast("เบราว์เซอร์บล็อกหน้าต่างใหม่ — อนุญาตป๊อปอัปของหน้านี้แล้วกดอีกครั้ง", 6000); return; }
    const w = a.work, p = w.plan, sc = 700 / p.L, H = p.W * sc;
    const fresh = x => p.new.includes(x);
    // ภาพตำแหน่งบนโมเดลของแต่ละข้อ (รุ่น 2.23) — ชุดเดียวกับปุ่ม "แสดงตำแหน่งบนโมเดล" ในหน้าต่างผู้ช่วย
    const locs = a.changes.map(x => { try { return locShots(x, true); } catch (e) { return []; } });
    const anyLoc = locs.some(q => q.length), anyNew = a.changes.some(x => ["cross.x", "tow.axle_x"].includes(x.path));
    const svg = `<svg viewBox="-12 -74 724 ${Math.round(H + 100)}" xmlns="http://www.w3.org/2000/svg" style="width:100%;max-width:720px">
      <rect x="0" y="0" width="700" height="${H}" fill="#f4f6f8" stroke="#16202a" stroke-width="1.5"/>
      ${[-1, 1].map(k => `<line x1="${p.x0 * sc}" x2="${p.x1 * sc}" y1="${(p.W + k * p.rails) / 2 * sc}" y2="${(p.W + k * p.rails) / 2 * sc}" stroke="#1e3a55" stroke-width="4" opacity=".55"/>`).join("")}
      ${p.cross.map(x => `<line x1="${x * sc}" x2="${x * sc}" y1="0" y2="${H}" stroke="${fresh(x) ? "#b3261e" : "#55606c"}" stroke-width="${fresh(x) ? 3 : 1.5}" ${fresh(x) ? 'stroke-dasharray="8 4"' : ""}/>
        <text transform="translate(${x * sc + 4},-6) rotate(-60)" font-size="11" font-weight="${fresh(x) ? 700 : 400}" fill="${fresh(x) ? "#b3261e" : "#16202a"}">${n0(x)}</text>`).join("")}
      <text x="0" y="${H + 16}" font-size="12">◀ หน้า (0)</text><text x="700" y="${H + 16}" font-size="12" text-anchor="end">ท้าย (${n0(p.L)}) ▶</text></svg>`;
    win.document.write(`<!DOCTYPE html><html lang="th"><head><meta charset="utf-8"><title>ใบสั่งงานช่าง — ${esc(s.name || "")}</title><style>
      body{font-family:"IBM Plex Sans Thai","Noto Sans Thai",Tahoma,sans-serif;font-size:13px;color:#16202a;max-width:190mm;margin:12mm auto;line-height:1.5}
      h1{font-size:19px;margin:0} h2{font-size:14.5px;margin:16px 0 6px;border-bottom:1.5px solid #1e3a55}
      table{border-collapse:collapse;width:100%;font-size:12px} th,td{border:1px solid #c3cad3;padding:3px 6px;text-align:left;vertical-align:top}
      th{background:#eef1f5} .num{text-align:right;white-space:nowrap} code{font-size:11px;color:#55606c} small,.note{color:#55606c;font-size:11.5px}
      .head{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid #1e3a55;padding-bottom:6px}
      .warn{background:#fbefd9;border-left:5px solid #b06d06;padding:6px 10px;margin:8px 0}
      .sign{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-top:40px} .sign div{border-top:1px solid #16202a;padding-top:4px;text-align:center}
      .loc{display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:3px} .loc figure{margin:0;border:1px solid #c3cad3} .loc img{display:block;width:100%;height:auto}
      .loc figcaption{font-size:11px;color:#55606c;padding:2px 6px;border-top:1px solid #c3cad3} .locrow{break-inside:avoid}
      .leg i{display:inline-block;width:18px;height:6px;border-radius:2px;margin:0 4px 0 10px;vertical-align:middle}
      ${SK_CSS}
      @media print{body{margin:0} .noprint{display:none} tr{break-inside:avoid}}</style></head><body>
      <p class="noprint"><button onclick="print()">พิมพ์ / บันทึกเป็น PDF</button></p>
      <div class="head"><div><h1>ใบสั่งงานช่าง — ${a.mode === "retrofit" ? "เสริมของที่ผลิตแล้ว" : "แก้แบบก่อนผลิต"}</h1><div>${esc(s.name || "")}${s.customer ? `<br>ลูกค้า <b>${esc(s.customer)}</b>` : ""}${s.so_no ? `<br>เลขที่งาน / SO <b>${esc(s.so_no)}</b>` : ""}</div></div>
        <div style="text-align:right">วันที่ ${new Date().toLocaleDateString("th-TH")}<br>${KIND[s.kind]} พื้น ${n0(s.L)} × ${n0(s.W)} มม.</div></div>
      <div class="warn">${a.focus === "strength" ? `<b>ใบนี้มาจากผู้ช่วยความแข็งแรง — ไม่ได้ตรวจข้อกำหนดน้ำหนัก${a.ball === "info" ? "และแรงกดลูกบอล (คงตำแหน่งชุดเพลา)" : ""}</b><br>` : ""}<b>ผลหลังทำตามใบนี้${a.focus === "strength" ? " (ความแข็งแรง)" : ""}: ${STL[a.after.status] || ""}</b> (ก่อนทำ: ${STL[a.before.status] || ""}) · น้ำหนักโครง ${n0(a.before.body_kg)} → ${n0(a.after.body_kg)} กก.
        ${a.notes.length ? `<br>ยังเหลือที่เหล็กในสต็อกแก้ไม่ได้: ${a.notes.map(esc).join(" · ")}` : ""}${(a.rule_notes || []).length ? `<br>ข้อกำหนดน้ำหนัก (แยกจากการแก้ความแข็งแรง): ${a.rule_notes.map(esc).join(" · ")}` : ""}
        <br>ใบนี้มาจากคำแนะนำของผู้ช่วยในโปรแกรม RRS CAE และ<b>ยังไม่มีเลขรายงาน</b> — ก่อนสั่งผลิตให้กด "ใช้แบบที่แก้แล้ว" และ "บันทึกผล": โปรแกรมจะเก็บใบสั่งงานช่างกับฉบับที่บันทึก พิมพ์ซ้ำได้จาก "เอกสารส่งผลิต" พร้อมเลขรายงาน</div>
      <h2>1. สิ่งที่ต้องทำ</h2><p class="note">ระยะตามยาววัดจากขอบหน้าของพื้น (ด้าน${s.kind === "trailer" ? "หัวลาก" : "หัวรถ"}) ไปทางท้าย หน่วย มม.</p>
        <table><tr><th>ข้อ</th><th>ชิ้นส่วน</th><th>สิ่งที่ต้องทำ และตำแหน่ง</th><th>วิธีตรวจหลังทำ</th></tr>
        ${a.changes.map((x, i) => { const d = x.detail || {}; return `<tr><td>${i + 1}</td><td><b>${esc(x.part)}</b><br><small>เดิม: ${esc(x.from)}</small></td>
          <td><b>${esc(d.what || `${x.how || "เปลี่ยนเป็น"} ${x.to}`)}</b>${(d.where || []).length ? `<ul style="margin:3px 0 0;padding-left:16px">${d.where.map(w => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
          ${d.draw && d.draw.type === "section" ? `<div style="max-width:300px">${skDraw(d.draw)}</div>` : ""}</td><td>${esc(d.check || "")}</td></tr>
          ${d.draw && d.draw.type === "axle" ? `<tr><td></td><td colspan="3"><small>รูปข้อ ${i + 1} — มองจากด้านข้าง (หน่วย มม.)</small>${skDraw(d.draw)}</td></tr>` : ""}
          ${locs[i].length ? `<tr class="locrow" data-loc="${i}"><td></td><td colspan="3"><small>ตำแหน่งของข้อ ${i + 1} บนโมเดล — สีน้ำเงิน = ชิ้นที่ต้องแก้</small>
            <div class="loc">${locs[i].map(m => `<figure><img src="${m.data}" alt="${esc(m.title)}"><figcaption>${esc(m.title)}</figcaption></figure>`).join("")}</div></td></tr>` : ""}`; }).join("")}</table>
        ${anyLoc ? `<p class="note leg">ภาพตำแหน่ง:<i style="background:#1565d8"></i>ชิ้นที่ต้องแก้<i style="background:#c8cdd4"></i>ชิ้นอื่น${anyNew ? `<i style="background:#d32f2f"></i>ตำแหน่งใหม่ (ระยะจากขอบหน้าพื้น มม.)<i style="background:#7b8794"></i>ตำแหน่งเดิม` : ""}
          — ภาพจากโมเดลของแบบก่อนแก้ ใช้บอกว่าแก้ชิ้นไหน ตรงไหนของคัน · ขนาดและระยะให้ยึดตัวเลขในตาราง</p>` : ""}
      <h2>2. รายการตัดเหล็ก (รวมราว ${n0(w.total_kg)} กก.${w.pieces ? ` · ${w.pieces} ชิ้น` : ""}${w.weld_m ? ` · รอยเชื่อมตลอดแนวราว ${f(w.weld_m, 1)} ม. (สองข้างของชิ้นเสริม ไม่รวมรอยเชื่อมปลายชิ้น)` : ""})</h2>${workTable(w)}<p class="note">${WORK_NOTE}</p>
      <h2>3. ผังตำแหน่งคานขวาง (มองจากด้านบน ระยะจากหน้า มม.)</h2>${svg}
      <p class="note">เส้นตั้ง = คานขวาง ${p.cross.length} เส้น${p.new.length ? ` · <b style="color:#b3261e">เส้นประสีแดง = คานที่ต้องเพิ่ม ${p.new.length} เส้น</b>` : ""} · เส้นนอนหนา = คานยาว</p>
      <h2>4. ข้อกำหนดงานเชื่อม</h2><p>ชิ้นเสริมต้องเชื่อมตลอดแนวทั้งสองข้างให้เป็นเนื้อเดียวกับชิ้นเดิม · ขัดสีและสนิมออกก่อนเชื่อม · ใช้เหล็กตามขนาดและความหนาในตารางเท่านั้น
        ถ้าไม่มีในสต็อกให้แจ้งผู้สั่งงาน ห้ามใช้ขนาดอื่นแทนเอง · โปรแกรมไม่ได้ตรวจกำลังของรอยเชื่อม</p>
      <div class="sign"><div>ผู้สั่งงาน${s.by ? `<br>${esc(s.by)}` : ""}</div><div>ช่างผู้ทำ</div><div>ผู้ตรวจงาน</div></div></body></html>`);
    win.document.close();
  }

  const dt = t => esc(String(t || "").slice(0, 16).replace("T", " "));
  // ผลที่บันทึกด้วยโปรแกรมรุ่นก่อน 2.12: ตัวเลขในทะเบียน/ประวัติ/การเทียบเป็นวิธีคิดเดิม (รายงานพิมพ์แถบเดียวกัน)
  const OLDTAG = `<span class="tag warn" title="ผลที่บันทึกนี้คำนวณด้วยโปรแกรมรุ่นก่อน 2.12 ซึ่งวิธีคิดเปลี่ยนแล้ว — SF และผลอาจต่างจากที่คำนวณใหม่ เปิดแบบ กดวิเคราะห์ใหม่ และบันทึก ก่อนใช้อ้างอิง">คำนวณด้วยรุ่นก่อน 2.12 — วิเคราะห์ใหม่</span>`;
  function eventsHtml(m) {
    const ev = (st.evRows || {})[m.id] || [];
    if (!ev.length) return `<p class="note" data-appr-log="0">ยังไม่มีบันทึกการรับรองของแบบนี้ — เปิดแบบ แล้วกด "บันทึกการรับรองฉบับนี้" บนการ์ดสถานะงาน</p>`;
    return `<h4 class="appr-h">บันทึกการรับรอง</h4><table class="fea-tbl" data-appr-log="${ev.length}"><thead><tr><th>วันที่</th><th>รายการ</th><th>ฉบับ</th><th>ชื่อที่พิมพ์</th><th>เหตุผล / หมายเหตุ</th><th>บันทึกเมื่อ</th></tr></thead><tbody>
      ${ev.map(x => `<tr><td>${esc(x.date)}</td><td>${x.type === "approve" ? `<span class="tag appr">${esc(x.type_label)}</span>` : `<span class="tag warn">${esc(x.type_label)}</span>`}</td>
        <td>${esc(x.report_no)}</td><td>${esc(x.by)}</td><td>${esc(x.note || "—")}${x.type === "approve" && x.state === "open" ? " <small>(รับรองทั้งที่ยังมีเรื่องค้าง)</small>" : ""}</td><td>${dt(x.at)}</td></tr>`).join("")}</tbody></table>
      <p class="note">บันทึกนี้เพิ่มได้อย่างเดียว แก้หรือลบไม่ได้ · ชื่อที่พิมพ์ไม่ใช่ลายมือชื่อ — หลักฐานจริงคือเอกสารที่ลงลายมือชื่อ</p>`;
  }
  function revsHtml(m) {
    const rows = st.revRows[m.id];
    if (!rows) return `<p class="note">กำลังโหลดประวัติ…</p>`;
    return eventsHtml(m) + `<table class="fea-tbl"><thead><tr><th>เลขรายงาน</th><th>บันทึกเมื่อ</th><th>ผล</th><th class="num">SF ต่ำสุด</th><th class="num">โครง (กก.)</th><th class="num">บรรทุก (กก.)</th><th></th></tr></thead><tbody>
      ${rows.map(v => `<tr><td>${esc(v.report_no)}${v.rev === m.rev ? " <small>(ล่าสุด)</small>" : ""}${m.approval && m.approval.rev === v.rev ? ` <span class="tag appr">รับรองแล้ว</span>` : ""}</td><td>${dt(v.saved_at)}</td><td>${v.status ? tag(v.status) : "—"}${v.old_method ? ` ${OLDTAG}` : ""}</td>
        <td class="num">${v.min_sf ? sf2(v.min_sf) : "—"}</td><td class="num">${v.body_kg ? n0(v.body_kg) : "—"}</td><td class="num">${v.payload_kg ? n0(v.payload_kg) : "—"}</td>
        <td><a class="btn sm ghost" href="/api/fea/report?id=${m.id}&rev=${v.rev}" target="_blank">รายงาน</a>
          <a class="btn sm ghost" href="/api/fea/pack?id=${m.id}&rev=${v.rev}" target="_blank">เอกสารผลิต</a>
          ${v.work ? `<a class="btn sm ghost" href="/api/fea/workorder?id=${m.id}&rev=${v.rev}" target="_blank" data-fea-work="${v.rev}" title="ใบสั่งงานช่างจากผู้ช่วยแก้แบบที่เก็บกับฉบับนี้ (อยู่ในเอกสารผลิตด้วย)">ใบสั่งงานช่าง</a>` : ""}
          <a class="btn sm ghost" href="/api/fea/tomeasure?id=${m.id}&rev=${v.rev}" target="_blank" data-fea-tm="${v.rev}" title="ใบค่าที่ต้องวัดจริงของฉบับนี้: รายการที่ฝ่ายผลิต ช่าง และฝ่ายตรวจสอบต้องวัดจากของจริง มีช่องจดค่าที่วัดได้">ใบค่าที่ต้องวัด</a>
          <a class="btn sm ghost" href="/api/fea/testsheet?id=${m.id}&rev=${v.rev}" target="_blank" title="ใบจดค่าที่อ่านได้จากคันแรก พร้อมค่าที่โปรแกรมคาดของฉบับนี้">ใบทดสอบคันแรก</a>
          ${v.rev !== m.rev ? `<button class="btn sm ghost" data-fea-openrev="${m.id}:${v.rev}">เปิดฉบับนี้</button>
            <button class="btn sm ghost" data-fea-cmp="${m.id}:${v.rev}|${m.id}:${m.rev}">เทียบกับฉบับล่าสุด</button>` : ""}</td></tr>`).join("")}</tbody></table>
      <p class="note">ทุกครั้งที่กด "บันทึกผล" โปรแกรมเก็บเป็นฉบับใหม่ ฉบับเก่าไม่ถูกเขียนทับ · เปิดฉบับเก่าแล้วบันทึก = ฉบับใหม่ที่ใช้ค่าของฉบับเก่า${rows.length < m.rev ? ` · ฉบับที่บันทึกด้วยโปรแกรมก่อนรุ่น 2.10 เก็บไว้เฉพาะฉบับสุดท้าย` : ""}</p>`;
  }
  function cmpHtml() {
    const L = st.revList || [], key = v => `${v.id}:${v.rev}`;
    if (L.length < 2) return "";
    if (!st.cmpSel) {                       // ค่าเริ่มต้น: ฉบับก่อนหน้ากับฉบับล่าสุดของแบบที่บันทึกหลังสุด (รายการเรียงฉบับใหม่ก่อน)
      const m = st.models.find(x => L.filter(v => v.id === x.id).length > 1), mine = m ? L.filter(v => v.id === m.id) : L;
      st.cmpSel = [key(mine[1]), key(mine[0])];
    }
    const opts = sel => st.models.map(m => `<optgroup label="${esc(m.name)}">${L.filter(v => v.id === m.id).map(v =>
      `<option value="${key(v)}" ${key(v) === sel ? "selected" : ""}>${esc(v.report_no)} · ${dt(v.saved_at)} · ${STL[v.status] || "—"}</option>`).join("")}</optgroup>`).join("");
    let h = `<div class="panel cmp"><h3>เทียบสองฉบับ <small>ฉบับเก่ากับฉบับใหม่ของแบบเดียวกัน หรือคนละแบบก็ได้</small></h3>
      <div class="cmp-pick"><label>ก (ของเดิม)<select data-fea-cmpsel="0">${opts(st.cmpSel[0])}</select></label>
        <label>ข (ของใหม่)<select data-fea-cmpsel="1">${opts(st.cmpSel[1])}</select></label>
        <button class="btn" data-fea="cmprun">เทียบ</button></div>`;
    const c = st.cmp;
    if (c) {
      const pct = u => (u == null ? "—" : `${upct(u)} %`), cl = s_ => (s_ === "fail" ? "fail" : s_ === "marginal" ? "warn" : "");
      h += `<p><b>ก</b> = ${esc(c.a.name)} · ${esc(c.a.report_no)} (${dt(c.a.saved_at)})${c.a.old_method ? ` ${OLDTAG}` : ""} &nbsp;→&nbsp; <b>ข</b> = ${esc(c.b.name)} · ${esc(c.b.report_no)} (${dt(c.b.saved_at)})${c.b.old_method ? ` ${OLDTAG}` : ""}</p>
        ${c.version_note ? `<div class="warnbar">${esc(c.version_note)}</div>` : ""}
        <h4>ผล</h4><table class="fea-tbl"><thead><tr><th>รายการ</th><th>ก</th><th>ข</th><th class="num">เปลี่ยน</th></tr></thead><tbody>
          ${c.results.map(x => `<tr class="${x.a !== x.b ? "chg" : ""}"><td>${esc(x.label)}</td><td>${esc(x.a)}</td><td><b>${esc(x.b)}</b></td><td class="num">${esc(x.d || "")}</td></tr>`).join("")}</tbody></table>
        <h4>ค่าที่ต่างกัน ${c.spec.length} รายการ</h4>
        ${c.spec.length ? `<div class="scroll"><table class="fea-tbl"><thead><tr><th>รายการ</th><th>ก</th><th>ข</th></tr></thead><tbody>
          ${c.spec.map(x => `<tr class="chg"><td>${esc(x.label)}</td><td>${esc(x.a)}</td><td><b>${esc(x.b)}</b></td></tr>`).join("")}</tbody></table></div>` : `<p class="note">ค่าที่กรอกเหมือนกันทุกรายการ</p>`}
        <details><summary>เทียบเกณฑ์ออกแบบ รายรายการ (${c.checks.length} รายการที่ใกล้เกณฑ์มากที่สุด${c.more ? ` จากทั้งหมด ${c.checks.length + c.more}` : ""})</summary>
          <div class="scroll"><table class="fea-tbl"><thead><tr><th>กรณี</th><th>ชิ้นส่วน</th><th>รายการตรวจ</th><th class="num">ก</th><th class="num">ข</th></tr></thead><tbody>
          ${c.checks.map(x => `<tr><td>${esc(x.case)}</td><td>${esc(x.label)}</td><td>${esc(x.what)}</td><td class="num ${cl(x.sa)}">${pct(x.a)}</td><td class="num ${cl(x.sb)}"><b>${pct(x.b)}</b></td></tr>`).join("")}</tbody></table></div></details>`;
    }
    return h + "</div>";
  }
  async function cmpRun() {
    const [a, b] = (st.cmpSel || []).map(k => { const [id, rev] = k.split(":").map(Number); return { id, rev }; });
    if (!a || !b) return;
    if (a.id === b.id && a.rev === b.rev) { toast("เลือกสองฉบับที่ต่างกัน", 4000); return; }
    try { st.cmp = await post("/api/fea/compare", { a, b }); } catch (e) { st.cmp = null; toast(e.message, 6000); }
    renderDocs(); showView(".cmp");
  }

  // ป้ายรับรองในทะเบียน: มาจากบันทึกการรับรองเท่านั้น และบอกเสมอว่าเป็นฉบับไหน
  const apprTag = m => !m.approval ? ""
    : m.approval.current ? ` <span class="tag appr" data-appr-tag="current" title="โดย ${esc(m.approval.by)} วันที่ ${esc(m.approval.date)} — ชื่อที่พิมพ์ ไม่ใช่ลายมือชื่อ">รับรองแล้ว R${m.approval.rev}</span>`
    : ` <span class="tag warn" data-appr-tag="old" title="รับรองไว้ที่ R${m.approval.rev} โดย ${esc(m.approval.by)} — หลังจากนั้นมีการบันทึกฉบับใหม่">รับรองที่ R${m.approval.rev} · ฉบับล่าสุด R${m.rev} ยังไม่ได้รับรอง</span>`;
  function docModels() {
    const rows = st.models.map(m => `<tr><td><b>${esc(m.name)}</b>${m.customer ? `<br><small>ลูกค้า ${esc(m.customer)}</small>` : ""}</td><td>${KIND[m.kind] || m.kind}</td>
      <td class="num">${n0(m.payload_kg)}</td><td class="num">${n0(m.body_kg)}</td><td class="num">${m.min_sf ? sf2(m.min_sf) : "—"}</td>
      <td>${tag(m.status)}${apprTag(m)}${m.old_method ? ` ${OLDTAG}` : ""}${m.pending && m.status !== "fail" ? ` <span class="tag warn" title="มีค่าตั้งต้นที่ยังไม่ได้ยืนยัน หรือยังไม่ได้ตรวจน้ำหนักลงเพลา — เปิดแบบเพื่อดูรายการ">ยังตรวจไม่ครบ ${m.pending}</span>` : ""}${(m.offstock || []).length ? ` <span class="tag fail" title="คำนวณด้วยเหล็กที่ไม่มีในสต็อก">${esc(m.offstock.join(", "))} นอกสต็อก</span>` : ""}</td><td><code>${esc(m.report_no)}</code></td><td>${esc((m.updated_at || "").slice(0, 16).replace("T", " "))}</td>
      <td><button class="btn sm" data-fea-open="${m.id}">เปิด</button>
        <a class="btn sm ghost" href="/api/fea/report?id=${m.id}" target="_blank">รายงาน</a>
        <a class="btn sm ghost" href="/api/fea/pack?id=${m.id}" target="_blank" data-fea-pack="${m.id}" title="ชุดเอกสารส่งฝ่ายผลิตของฉบับล่าสุด: ใบสรุปผล (รับรองแล้วหรือยัง) + รายการเหล็กโครงหลัก">เอกสารผลิต</a>
        <button class="btn sm ghost ${st.revOpen === m.id ? "on" : ""}" data-fea-revs="${m.id}" title="ฉบับที่เคยบันทึกทั้งหมดของแบบนี้: เปิดดู พิมพ์รายงาน หรือเทียบกับฉบับล่าสุด">ประวัติ (${m.rev})</button>
        <button class="btn sm ghost" data-fea-copy="${m.id}" title="เปิดค่าของแบบนี้เป็นแบบใหม่ ไม่แตะแบบเดิม">ทำสำเนา</button>
        <button class="btn sm ghost" data-fea-job="${m.id}" title="ส่งออกแบบนี้เป็นไฟล์งานไฟล์เดียว (.rrsjob.json) ส่งให้เครื่องอื่นเปิดต่อได้">ส่งออก</button>
        <button class="btn sm ghost" data-fea-del="${m.id}">ลบ</button></td></tr>
      ${st.revOpen === m.id ? `<tr class="revs"><td colspan="9">${revsHtml(m)}</td></tr>` : ""}`).join("");
    return `<div class="pg-head"><div><h2>ทะเบียนแบบที่วิเคราะห์แล้ว</h2>
      <p>หนึ่งแถว = หนึ่งแบบกระบะ × รุ่นย่อย · ใช้ตอบว่าแบบนี้ผ่านการคำนวณหรือยังก่อนปล่อยงานผลิต</p></div>
      <div class="fea-btns"><button class="btn ghost" data-fea="jobpick" title="เปิดไฟล์งาน (.rrsjob.json) ที่ส่งออกจากเครื่องอื่น — เปิดในฟอร์มก่อน ยังไม่บันทึกจนกว่าจะกด บันทึกผล">${icon("import")}นำเข้างานจากไฟล์</button></div></div>
      ${rows ? `<div class="scroll"><table class="fea-tbl"><thead><tr><th>แบบ</th><th>ชนิด</th><th class="num">บรรทุก (กก.)</th><th class="num">โครง (กก.)</th>
        <th class="num">SF ต่ำสุด</th><th>ผล</th><th>เลขรายงาน</th><th>วิเคราะห์ล่าสุด</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
        : `<div class="empty">ยังไม่มีแบบที่บันทึก — วิเคราะห์แล้วกด "บันทึกผล"</div>`}${cmpHtml()}`;
  }

  /* ---------------- รุ่น 2.66: แท็บ "ค่าที่ต้องวัดจริง" ----------------
     รายการค่าที่ต้องไปวัดจากชิ้นงาน/คันจริง แยกตามผู้วัด (ฝ่ายผลิต/ช่าง · ข้อมูลรถ · ฝ่ายตรวจสอบ) จากผลบนจอ (res.tomeasure)
     เป็นรายการ ไม่ใช่ผลตัดสิน · ใบพิมพ์ออกจากฉบับที่บันทึกไว้เท่านั้น (เหมือนเอกสารส่งฝ่ายผลิต) */
  // ---------------------------------------------------------------- รุ่น 2.67: แท็บ "วิเคราะห์เชิงลึก" (6 หัวข้อ — ข้อมูลและคำเตือน)
  function docAdvanced() {
    const r = st.res, ad = r && r.adv, f = st.deep || (st.deep = { k: "" });
    const head = `<div class="pg-head"><div><h2>วิเคราะห์เชิงลึก</h2>
      <p>ความล้า · รอยเชื่อม · การโก่งเดาะ · เฟรมล่างและจุดยึดกับแชสซี · แรงพลวัต · ของบรรทุกเคลื่อนตัว · จำลองการไหลของวัสดุ (ดั้มพ์) — ต่อยอดจากผลวิเคราะห์บนจอ สูตรมืออย่างง่าย เป็นข้อมูลและคำเตือน ไม่รวมในผลตัดสิน</p></div>`;
    if (!ad) return `${head}</div><div class="empty" data-adv-empty>${st.spec ? "ยังไม่มีผลวิเคราะห์ของแบบบนจอ — กด \"วิเคราะห์\" ก่อน (ผลที่บันทึกไว้ก่อนรุ่น 2.67 ต้องวิเคราะห์ใหม่)" : "ยังไม่ได้เปิดแบบ — เปิดแบบจากทะเบียนแบบ หรือสร้างแบบใหม่ แล้วกด \"วิเคราะห์\""}</div>`;
    const stale = st.dirty || formBody();
    const tabs = [["", `ทั้ง ${ad.sections.length} หัวข้อ`], ...ad.sections.map(s => [s.k, s.title.replace(/\s*\(.*\)$/, "") + (s.warn.length ? ` ⚠${s.warn.length}` : "")])];
    let h = `${head}<div class="fea-btns"><button class="btn ghost" data-adv-form-go data-fea-fix="adv.trips_day">${icon("body")}กรอกค่าของหัวข้อนี้</button></div></div>
      ${stale ? `<div class="warnbar" data-adv-stale>ค่าบนจอถูกแก้หลังวิเคราะห์ครั้งล่าสุด — ผลนี้ยังเป็นของครั้งก่อน กด "วิเคราะห์" เพื่อปรับ</div>` : ""}
      ${r.example ? `<div class="warnbar">ค่าในแบบยังเป็นค่าตัวอย่างของโปรแกรม — ผลนี้ยังใช้กับของจริงไม่ได้</div>` : ""}
      <div class="tm-sum" data-adv-sum="${ad.warn.length}"><b>${esc(r.name || "")}</b> · คำเตือน <b>${ad.warn.length}</b> ข้อ · ยังต้องกรอกเพิ่ม <b>${ad.need.length}</b> รายการ — ${esc(ad.note)}</div>
      <div class="fea-bar tm-bar"><span class="seg">${tabs.map(([k, l]) => `<button data-adv-k="${k}" class="${f.k === k ? "on" : ""}">${esc(l)}</button>`).join("")}</span></div>`;
    for (const s of ad.sections) {
      if (f.k && f.k !== s.k) continue;
      h += `<h3 class="tm-h" data-adv-sec="${s.k}">${esc(s.title)}</h3>${s.intro ? `<p class="tm-note">${esc(s.intro)}</p>` : ""}`;
      h += s.warn.map(w => `<div class="warnbar" data-adv-w="${s.k}">${esc(w)}</div>`).join("");
      if (s.rows.length) h += `<div class="scroll"><table class="fea-tbl tm-tbl adv-tbl"><colgroup><col style="width:30%"><col style="width:20%"><col></colgroup>
        <thead><tr><th>รายการ</th><th>ผล</th><th>ที่มาและข้อสังเกต</th></tr></thead><tbody>
        ${s.rows.map(q => `<tr data-adv-row="${esc(q.key || "")}" data-adv-lvl="${q.lvl}"><td>${esc(q.what)}</td>
          <td class="mono"><b>${esc(q.v)}</b>${q.lvl === "warn" ? ` <span class="tag warn">เตือน</span>` : ""}</td><td><small>${esc(q.note)}</small></td></tr>`).join("")}
        </tbody></table></div>`;
      if (s.table) h += `<div class="scroll"><table class="fea-tbl adv-data" data-adv-table="${s.k}"><thead><tr>${s.table.head.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>
        ${s.table.rows.map(row => `<tr>${row.map(c => `<td class="${/^[-\d—]/.test(c) ? "num" : ""}">${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
      h += s.need.map(n => `<p class="tm-note" data-adv-need="${s.k}"><button class="btn sm ghost" data-fea-fix="${esc(n.p)}">กรอกค่า ▶</button> ${esc(n.t)}</p>`).join("");
      if (s.limits) h += `<p class="tm-note"><b>ข้อจำกัด:</b> ${esc(s.limits)}</p>`;
    }
    return h + `<p class="tm-note">โปรแกรมไม่ได้ตรวจรอยเชื่อม สลักเกลียว และความล้าตามมาตรฐานใด — ผลในแท็บนี้เป็นข้อมูลประกอบการพิจารณาของวิศวกร ไม่ใช่ผลรับรอง</p>`;
  }
  // ---------------------------------------------------------------- รุ่น 2.68: แนะนำตำแหน่งติดตั้งชุดยก
  const fmt = v => (v == null || v === "" || isNaN(+v) ? "—" : (+v).toLocaleString("th-TH", { maximumFractionDigits: 1 }));
  const MT_GOAL = [["force", "แรงกระบอกต่ำสุด"], ["tilt", "มุมยกสูงสุด"], ["stroke", "ใช้ระยะชักให้คุ้ม"]];
  const MT_PT = [["lug", "สลักหูยกของกระบะ"], ["base", "จุดหมุนบนเฟรมล่าง (โคนกระบอก)"], ["hinge", "บานพับท้าย"]];
  function mtState() {
    return st.mount || (st.mount = { o: { goal: "force", fix: { lug: false, base: false, hinge: true } }, res: null, busy: false, err: "" });
  }
  function mtSketch(c, L) {
    const k = c.sk, pts = Object.keys(k).filter(n => Array.isArray(k[n])).map(n => k[n]).concat([[0, 0], [L, 0]]);
    const x0 = Math.min(...pts.map(p => p[0])) - 160, x1 = Math.max(...pts.map(p => p[0])) + 160;
    const z0 = Math.min(...pts.map(p => p[1])) - 150, z1 = Math.max(...pts.map(p => p[1])) + 120;
    const P = p => `${(p[0] - x0).toFixed(0)},${(z1 - p[1]).toFixed(0)}`;
    const ln = (a, b, cls) => `<line class="${cls}" x1="${(a[0] - x0).toFixed(0)}" y1="${(z1 - a[1]).toFixed(0)}" x2="${(b[0] - x0).toFixed(0)}" y2="${(z1 - b[1]).toFixed(0)}"/>`;
    const dot = (p, cls, t) => `<circle class="${cls}" cx="${(p[0] - x0).toFixed(0)}" cy="${(z1 - p[1]).toFixed(0)}" r="30"><title>${t}</title></circle>`;
    const lab = (p, t, dy) => `<text x="${(p[0] - x0).toFixed(0)}" y="${(z1 - p[1] + dy).toFixed(0)}" text-anchor="middle">${t}</text>`;
    let g = ln([0, 0], [L, 0], "mt-floor");
    if (k.F1) g += ln(k.H, k.F1, "mt-up") + (k.C1 ? ln(k.D, k.C1, "mt-up") : "");
    if (k.A) g += ln(k.D, k.A, "mt-arm") + `<polygon class="mt-plate" points="${P(k.A)} ${P(k.B)} ${P(k.C)}"/>` + ln(k.D, k.B, "mt-cyl");
    else g += ln(k.D, k.C, "mt-cyl");
    g += dot(k.H, "mt-hinge", "บานพับท้าย") + dot(k.C, "mt-lug", "สลักหูยก") + dot(k.D, "mt-base", "จุดหมุนบนเฟรมล่าง");
    if (k.A) g += dot(k.A, "mt-pin", "สลักหัวเข่า") + dot(k.B, "mt-pin", "สลักปลายก้านกระบอก");
    if (k.C1) g += dot(k.C1, "mt-lug up", `สลักหูยกที่มุมยก ${k.deg}°`) + lab(k.C1, `${k.deg}°`, -50);
    g += lab(k.H, "บานพับ", 105) + lab(k.C, "หูยก", -50) + lab(k.D, "จุดหมุนล่าง", 105);
    return `<svg class="mt-sk" viewBox="0 0 ${(x1 - x0).toFixed(0)} ${(z1 - z0).toFixed(0)}" role="img" aria-label="ภาพด้านข้างของตำแหน่งติดตั้ง (หน้ารถอยู่ซ้าย)">${g}</svg>`;
  }
  function docMount() {
    const m = mtState(), o = m.o, s = st.spec, r = m.res;
    const head = `<div class="pg-head"><div><h2>แนะนำตำแหน่งติดตั้งชุดยก</h2>
      <p>ให้โปรแกรมหาตำแหน่ง สลักหูยก · จุดหมุนบนเฟรมล่าง · บานพับท้าย จากกระบะ น้ำหนักบรรทุก กระบอก และมุมยกที่ต้องการ — เป็นข้อมูลช่วยตัดสินใจ ไม่ใช่ผลตัดสิน</p></div>`;
    if (!s || s.kind !== "dump") return `${head}</div><div class="empty" data-mt-empty>ใช้ได้กับงานกระบะดั้มพ์ — เปิดหรือสร้างแบบกระบะดั้มพ์ก่อน</div>`;
    const lf = s.lift || {}, mc = lf.mech || {}, sc = lf.type === "scissor";
    const inp = (k, ph, unit) => `<div class="unit"><input type="text" inputmode="decimal" autocomplete="off" class="mono" data-mt="${k}" value="${esc(String(o[k] ?? ""))}" placeholder="${esc(ph == null ? "" : String(ph))}"><span>${unit}</span></div>`;
    const fld = (l, c) => `<div class="fld"><span>${l}</span>${c}</div>`;
    const pair = (a, pa, b, pb) => `<div class="mt-pair">${inp(a, pa, "มม.")}<i>ถึง</i>${inp(b, pb, "มม.")}</div>`;
    const stale = !!formBody(), old = !!r && m.sig !== specSig(s);
    let h = `${head}</div>
      ${stale ? `<div class="warnbar" data-mt-stale>ฟอร์มกำหนดค่ายังเปิดอยู่ — โปรแกรมใช้ค่าของแบบที่กด ✓ ครั้งล่าสุด</div>` : ""}
      <div class="tm-sum" data-mt-in><b>${esc(s.name || "")}</b> · พื้นยาว ${fmt(s.L)} มม. · น้ำหนักบรรทุก ${fmt(s.payload_kg)} กก.
        · ชุดยก: ${sc ? "แบบกรรไกร" + (lf.kit && lf.kit.name ? ` “${esc(lf.kit.name)}”` : "") : "กระบอกดันตรง"}
        · กระบอก: ${lf.cyl_min && lf.cyl_max ? `${esc(lf.cyl_name || "")} หดสุด ${fmt(lf.cyl_min)} ยืดสุด ${fmt(lf.cyl_max)} มม.` : `<b>ยังไม่ได้กรอกความยาวกระบอก</b>`}
        ${lf.bore && lf.pressure ? ` · ลูกสูบ Ø${fmt(lf.bore)} ที่ ${fmt(lf.pressure)} bar${lf.cyl_n > 1 ? ` × ${lf.cyl_n} ตัว` : ""}` : ""}
        <button class="btn sm ghost" data-fea-fix="lift.cyl_min">แก้ข้อมูลกระบอก ▶</button></div>
      <div class="mt-form" data-mt-form>
        ${fld("มุมยกที่ต้องการ", inp("want", lf.tilt_want ?? "เช่น 45", "°"))}
        <div class="fld"><span>สิ่งที่เน้น</span><span class="fea-bar"><span class="seg">${MT_GOAL.map(([k, l]) => `<button type="button" data-mt-goal="${k}" class="${o.goal === k ? "on" : ""}">${l}</button>`).join("")}</span></span></div>
        <div class="fld full"><span>ตำแหน่งที่ขยับได้ (ไม่ติ๊ก = ตายตัว ใช้ค่าในแบบ)</span><span class="mt-chk">${MT_PT.map(([k, l]) =>
          `<label class="chk"><input type="checkbox" data-mt-move="${k}" ${o.fix[k] ? "" : "checked"}> ${l}</label>`).join("")}</span></div>
        ${fld("ขอบเขตติดตั้ง: ระยะจากขอบหน้าพื้น (ช่วงหน้า–หลังที่สลักของชุดยกอยู่ได้)", pair("x_lo", 0, "x_hi", s.L))}
        ${fld("ความสูงที่มีให้ใต้ท้องพื้น (สลักต่ำสุดได้เท่านี้)", inp("d_max", "ไม่กรอก = โปรแกรมประมาณ", "มม."))}
        ${fld("สลักหูยก ต่ำกว่าท้องพื้น", inp("top_d", mc.top_d ?? "ต้องกรอก", "มม."))}
        ${fld("สลักบานพับ ต่ำกว่าท้องพื้น", inp("hinge_d", mc.hinge_d ?? "ต้องกรอก", "มม."))}
        ${o.fix.base ? "" : fld("จุดหมุนบนเฟรมล่าง ต่ำกว่าท้องพื้น (ช่วงระดับที่ติดตั้งได้)", pair("base_d_lo", mc.base_d ?? "ต้องกรอก", "base_d_hi", mc.base_d ?? "ต้องกรอก"))}
        ${o.fix.hinge ? "" : fld("บานพับท้าย: ระยะจากขอบหน้าพื้น (ช่วงที่ขยับได้)", pair("hinge_lo", lf.hinge_x != null ? lf.hinge_x - 300 : "", "hinge_hi", lf.hinge_x != null ? Math.min(lf.hinge_x + 300, s.L) : ""))}
      </div>
      <p class="tm-note">ช่องที่เว้นว่างใช้ค่าสีเทาในช่อง (ค่าของแบบบนจอ) · ระยะทุกค่ามองจากด้านข้างตอนกระบะวางราบ: ระยะจากขอบหน้าพื้น และระยะต่ำกว่าท้องแผ่นพื้น</p>
      <div class="fea-btns"><button class="btn" data-mt-run ${m.busy ? "disabled" : ""}>${icon("study")}${m.busy ? "กำลังหาตำแหน่ง…" : "หาตำแหน่งที่แนะนำ"}</button></div>
      ${m.err ? `<div class="failbar" data-mt-err>${esc(m.err)}</div>` : ""}`;
    if (!r) return h + `<p class="tm-note">โปรแกรมไล่ตำแหน่งในขอบเขตที่กรอก แล้วเลือกตำแหน่งที่กระบอกใส่ได้ตอนวางราบ ยืดถึงมุมยกที่ต้องการก่อนชุดแขนถึงขีด และแรงกระบอกไม่เกินแรงที่กระบอกดันได้
      · ยังไม่ได้ตรวจการชนกับคานขวาง/แชสซี และที่ยึดบนเฟรมล่างของตำแหน่งใหม่ — เติมลงฟอร์มแล้วต้องวิเคราะห์ใหม่ทุกครั้ง</p>`;
    const f0 = v => v == null ? "—" : fmt(Math.round(v)), f1 = v => v == null ? "—" : (Math.round(v * 10) / 10).toLocaleString("th-TH");
    const mv = v => v == null || Math.abs(v) < 0.5 ? "เท่าเดิม" : `${v > 0 ? "ไปทางท้าย" : "ไปทางหน้า"} ${f0(Math.abs(v))}`;
    const card = (c, title, i) => `<div class="mt-card" ${i != null ? `data-mt-cand="${i}"` : `data-mt-ref="${esc(title)}"`}>
      <div class="mt-card-h"><b>${esc(title)}</b>${c.peak_ratio ? ` <span class="tag ${c.peak_ratio <= 1 ? "pass" : "warn"}">แรงกระบอก ${c.peak_ratio.toFixed(2)} เท่าของตำแหน่งปัจจุบัน</span>` : ""}
        ${i != null && c.act && !old ? `<button class="btn sm" data-mt-apply="${i}">เติมตำแหน่งนี้ลงฟอร์ม ▶</button>` : ""}</div>
      <div class="mt-card-b">${mtSketch(c, r.L)}<div>
        <table class="fea-tbl adv-data"><tbody>
          <tr><td>สลักหูยก ห่างจากหน้า</td><td class="num">${f0(c.pos.cyl_x)} มม.</td><td>${c.move ? mv(c.move.lug) : ""}</td></tr>
          <tr><td>จุดหมุนบนเฟรมล่าง ห่างจากหน้า · ต่ำกว่าท้องพื้น</td><td class="num">${f0(c.pos.base_x)} · ${f0(c.pos.base_d)} มม.</td><td>${c.move ? mv(c.move.base) + (Math.abs(c.move.base_d) >= 0.5 ? ` · ${c.move.base_d > 0 ? "ต่ำลง" : "สูงขึ้น"} ${f0(Math.abs(c.move.base_d))}` : "") : ""}</td></tr>
          <tr><td>บานพับท้าย ห่างจากหน้า</td><td class="num">${f0(c.pos.hinge_x)} มม.</td><td>${c.move ? mv(c.move.hinge) : ""}</td></tr>
          ${c.pos.knee_x != null ? `<tr><td>สลักหัวเข่า · สลักปลายก้าน (โปรแกรมคิดจากขนาดชุดยก)</td><td class="num">${f0(c.pos.knee_x)} · ${f0(c.pos.knee_d)} / ${f0(c.pos.rod_x)} · ${f0(c.pos.rod_d)}</td><td></td></tr>` : ""}
          ${c.pos.cyl_angle != null ? `<tr><td>มุมกระบอกตอนเริ่มยก</td><td class="num">${f1(c.pos.cyl_angle)}°</td><td>โคนกระบอกอยู่${c.pos.base_side === "rear" ? "หลัง" : "หน้า"}หูยก</td></tr>` : ""}
          <tr><td>ระยะสลักของกระบอกตอนวางราบ</td><td class="num">${f0(c.flat)} มม.</td><td>เหลือจากหดสุด ${f0(Math.max(c.spare || 0, 0))} มม.</td></tr>
          <tr><td>มุมยกสุด</td><td class="num">${f1(c.tilt)}°</td><td>${c.tilt_by === "stroke" ? "กระบอกสุดระยะชัก" : c.tilt_by === "linkage" ? "ชุดแขนถึงขีดก่อน" : "กระบอกยังไม่สุดระยะชักแม้ยกถึงมุมนี้ (ไม่มีอะไรหยุดกระบะ)"}${c.lim_deg != null ? ` · ขีดของชุดแขน ${f0(c.lim_deg)}°` : ""}${c.over_deg ? ` · จุดศูนย์ถ่วงอยู่เหนือบานพับที่ประมาณ ${f0(c.over_deg)}°` : ""}</td></tr>
          <tr><td>แรงกระบอกสูงสุดในช่วงยก</td><td class="num">${f0(c.peak)} กก.</td><td>${c.peak != null ? `ที่ ${f0(c.peak_deg)}°${c.cap_pct != null ? ` · ${f0(c.cap_pct)} % ของแรงที่กระบอกดันได้` : ""}` : "ไม่ได้คิด"}</td></tr>
          ${c.used != null && r.goal !== "tilt" ? `<tr><td>ระยะชักที่ใช้ถึงมุมยก ${f0(c.end)}°</td><td class="num">${f0(100 * c.used)} %</td><td></td></tr>` : ""}
        </tbody></table>
        ${(c.fail_txt || []).map(t => `<div class="warnbar" data-mt-fail>${esc(t)}</div>`).join("")}
        ${c.near_len ? `<div class="warnbar" data-mt-near>กระบอกสุดระยะชักในช่วง 10 % สุดท้ายของระยะยืดที่ชุดแขนรับได้ — หน้าผลวิเคราะห์จะเตือนว่าใกล้ขีดของชุดแขน</div>` : ""}
        ${r.want && r.goal !== "tilt" && c.tilt != null && c.tilt_by !== "linkage" && c.tilt > r.want + 1 && !(c.fail_txt || []).length ? `<p class="tm-note">กระบอกยกเลยมุมที่ต้องการ (${r.want}°) — ต้องมีตัวหยุดมุมยก หรือยอมให้ยกถึง ${f0(c.tilt)}°</p>` : ""}
      </div></div></div>`;
    if (old) h += `<div class="warnbar" data-mt-old>ผลด้านล่างคิดจากค่าแบบก่อนการแก้ไขล่าสุด — กด "หาตำแหน่งที่แนะนำ" ใหม่ (ปุ่มเติมลงฟอร์มถูกซ่อนไว้จนกว่าจะหาใหม่)</div>`;
    h += `<div class="tm-sum" data-mt-sum="${r.cands.length}">เน้น <b>${esc(r.goal_txt)}</b>${r.want ? ` · มุมยกที่ต้องการ <b>${r.want}°</b>` : ""} · จุดตายตัว: ${esc(r.fixed_txt)}
      · ไล่ ${fmt(r.tried)} ตำแหน่ง พบที่ใช้ได้ ${fmt(r.feasible)} ตำแหน่งในรอบแรก (${r.seconds} วินาที)
      ${r.mass ? ` · น้ำหนักที่ยก ${f0(r.mass.kg)} กก. × ${r.mass.factor} (${esc(r.mass.case)})` : ""}${r.cyl.cap ? ` · กระบอกดันได้ ${f0(r.cyl.cap)} กก.` : ""}</div>`;
    h += r.notes.map(t => `<div class="warnbar" data-mt-note>${esc(t)}</div>`).join("");
    if (r.none) h += `<div class="failbar" data-mt-none>${esc(r.none)}</div>`;
    r.cands.forEach((c, i) => { h += card(c, `ตำแหน่งที่แนะนำ ${i + 1}`, i); });
    if (r.near) h += card(r.near, "ตำแหน่งที่ใกล้ใช้ได้ที่สุด (ยังไม่ผ่านทุกเงื่อนไข)");
    if (r.now) h += card(r.now, "ตำแหน่งปัจจุบันของแบบ");
    if (r.why.length) h += `<details class="mt-why"><summary>เหตุที่ตำแหน่งอื่นถูกตัดออก (นับจากรอบแรก)</summary><ul>${r.why.map(w => `<li>${esc(w.t)} — ${fmt(w.n)} ตำแหน่ง</li>`).join("")}</ul></details>`;
    return h + `<p class="tm-note"><b>ข้อจำกัด:</b> ${esc(r.limits)}</p>
      <p class="tm-note">ภาพด้านข้าง: หน้ารถอยู่ซ้าย · เส้นหนา = พื้นกระบะตอนวางราบ · เส้นประ = พื้นกระบะและแนวถึงสลักหูยกที่มุมยกสุดที่คิด · เส้นน้ำเงิน = กระบอก · เป็นแผนภาพ ไม่ใช่รูปชิ้นส่วนจริง</p>`;
  }
  async function mtRun() {
    const m = mtState();
    if (m.busy || !st.spec) return;
    m.busy = true; m.err = ""; renderDocs();
    const sp = st.spec, sig = specSig(sp);
    try {
      const res = await post("/api/fea/mount", { spec: sp, opts: m.o });
      if (st.mount !== m) return;                           // เปิดแบบอื่นระหว่างรอ: ผลนี้ไม่ใช่ของแบบบนจอ
      m.res = res; m.sig = sig;
    } catch (e) { m.err = e.message; m.res = null; }
    m.busy = false; renderDocs();
  }
  function mtApply(i) {
    const m = mtState(), c = m.res && m.res.cands[i];
    if (!c || !c.act) return;
    const ks = Object.keys(c.act);
    editAt(ks[0]);
    const body = $("#cmdBody");
    let n = 0;
    ks.forEach(k => {
      const el = body && $(`[data-p="${k}"]`, body);
      if (!el || el.readOnly) return;                     // ช่องที่ล็อก (ใช้ชุดยกจากคลัง): โปรแกรมคิดสลักนั้นจากตำแหน่งติดตั้งเอง
      el.value = String(Math.round(c.act[k] * 100) / 100); fldMsg(el, ""); n++;
      el.dispatchEvent(new Event("input", { bubbles: true }));
      const b = el.closest(".fld"), d = el.closest("details");
      if (b) { b.classList.add("assume"); b.title = "เติมจากตัวแนะนำตำแหน่งติดตั้ง — กด ✓ เพื่อวิเคราะห์ใหม่ แล้วตรวจการชนและที่ยึดของตำแหน่งใหม่"; }
      if (d) d.open = true;
    });
    toast(`เติมตำแหน่งที่แนะนำลงฟอร์มแล้ว ${n} ช่อง (ช่องพื้นเหลือง) — กด ✓ เพื่อวิเคราะห์ใหม่ แล้วตรวจการชนและที่ยึดของตำแหน่งใหม่`, 8000);
  }
  function mtWire(pg) {
    const m = mtState();
    $$("[data-mt]", pg).forEach(el => el.onchange = () => { const v = el.value.trim(); if (v === "") delete m.o[el.dataset.mt]; else m.o[el.dataset.mt] = v; });
    $$("[data-mt-goal]", pg).forEach(b => b.onclick = () => { m.o.goal = b.dataset.mtGoal; renderDocs(); });
    $$("[data-mt-move]", pg).forEach(b => b.onchange = () => { m.o.fix[b.dataset.mtMove] = !b.checked; renderDocs(); });
    $$("[data-mt-run]", pg).forEach(b => b.onclick = mtRun);
    $$("[data-mt-apply]", pg).forEach(b => b.onclick = () => mtApply(+b.dataset.mtApply));
  }
  const TM_SRC = { missing: ["ยังไม่ได้กรอก", "warn"], default: ["ค่าตั้งต้นของโปรแกรม", "warn"], assumed: ["ค่าสมมติ", "warn"], given: ["กรอกแล้ว — วัดยืนยัน", "info"],
                   expect: ["โปรแกรมคาด", "info"], open: ["จดค่าที่วัดได้", "info"] };
  const TM_NEED = ["missing", "default", "assumed"];
  function docToMeasure() {
    const r = st.res, tm = r && r.tomeasure, f = st.tm || (st.tm = { who: "", need: false });
    const head = `<div class="pg-head"><div><h2>ค่าที่ต้องวัดจริง</h2>
      <p>รายการค่าที่ต้องไปวัดจากชิ้นงานและคันจริง แยกตามผู้วัด — พิมพ์ส่งให้ฝ่ายผลิต ช่าง และฝ่ายตรวจสอบ แล้วนำค่าที่วัดได้กลับมากรอกในโปรแกรม · เป็นรายการ ไม่ใช่ผลตัดสิน</p></div>`;
    if (!tm) return `${head}</div><div class="empty" data-tm-empty>${st.spec ? "ยังไม่มีผลวิเคราะห์ของแบบบนจอ — กด \"วิเคราะห์\" ก่อน รายการนี้สร้างจากค่าของแบบและผลวิเคราะห์" : "ยังไม่ได้เปิดแบบ — เปิดแบบจากทะเบียนแบบ หรือสร้างแบบใหม่ แล้วกด \"วิเคราะห์\""}</div>`;
    const c = tm.count || {}, n = k => c[k] || 0;
    const btn = (w, l) => `<button class="btn ${w ? "ghost" : ""}" data-tm-print="${w}" title="เปิดใบพิมพ์ของฉบับที่บันทึกไว้ — มีช่อง “วัดได้” ให้จดค่า">${icon("sheet")}${l}</button>`;
    const tabs = [["", "ทั้งหมด"], ...tm.groups.map(g => [g.k, `${g.who} (${g.rows.length})`])];
    const stale = st.dirty || formBody();
    let h = `${head}<div class="fea-btns">${btn("", "พิมพ์ใบวัดทั้งหมด")}${tm.groups.map(g => btn(g.k, `พิมพ์: ${esc(g.who)}`)).join("")}</div></div>
      ${stale ? `<div class="warnbar" data-tm-stale>ค่าบนจอถูกแก้หลังวิเคราะห์ครั้งล่าสุด — รายการนี้ยังเป็นของผลครั้งก่อน กด "วิเคราะห์" เพื่อปรับรายการ</div>` : ""}
      ${r.example ? `<div class="warnbar">ค่าในแบบยังเป็นค่าตัวอย่างของโปรแกรม — ช่อง “ค่าในแบบ / โปรแกรมคาด” ยังใช้เทียบกับของจริงไม่ได้</div>` : ""}
      <div class="tm-sum" data-tm-sum="${tm.need}"><b>${esc(r.name || "")}</b> · ยังต้องการค่าจริง <b>${tm.need}</b> รายการ
        (ยังไม่ได้กรอก ${n("missing")} · ใช้ค่าตั้งต้นของโปรแกรม ${n("default")} · ค่าสมมติ ${n("assumed")} — นับรวมข้อที่ไม่บังคับด้วย)
        · วัดยืนยันขนาดที่กรอกแล้ว ${n("given")} · วัดเทียบค่าที่โปรแกรมคาด ${n("expect")} · จดค่าที่วัดได้ ${n("open")}</div>
      <div class="fea-bar tm-bar"><span class="seg">${tabs.map(([k, l]) => `<button data-tm-who="${k}" class="${f.who === k ? "on" : ""}">${esc(l)}</button>`).join("")}</span>
        <label class="chk"><input type="checkbox" data-tm-need ${f.need ? "checked" : ""}> เฉพาะที่ยังต้องการค่าจริง</label></div>`;
    let shown = 0;
    for (const g of tm.groups) {
      if (f.who && f.who !== g.k) continue;
      const rows = g.rows.filter(q => !f.need || TM_NEED.includes(q.src));
      if (!rows.length) continue;
      h += `<h3 class="tm-h" data-tm-group="${g.k}">${esc(g.who)}</h3><p class="tm-note">${esc(g.note)}</p>`;
      const secs = [...new Set(rows.map(q => q.sec))];
      for (const s of secs) {
        const rr = rows.filter(q => q.sec === s);
        shown += rr.length;
        h += `<div class="scroll"><table class="fea-tbl tm-tbl"><colgroup><col style="width:38px"><col><col style="width:24%"><col style="width:64px"><col style="width:170px"><col style="width:200px"></colgroup><thead><tr><th colspan="2">${esc(s)}</th><th>ค่าในแบบ / โปรแกรมคาด</th><th>หน่วย</th><th>ที่มา</th><th></th></tr></thead><tbody>
          ${rr.map((q, i) => `<tr data-tm-row="${esc(q.k)}" data-tm-src="${q.src}"><td class="num">${i + 1}</td>
            <td>${esc(q.what)}<br><small>${esc(q.how)}${q.note ? ` · ${esc(q.note)}` : ""}</small></td>
            <td class="mono">${q.now ? esc(q.now) : "—"}</td><td>${esc(q.unit)}</td>
            <td><span class="tag ${TM_SRC[q.src][1]}">${TM_SRC[q.src][0]}</span>${q.done ? `<br><small data-tm-done>มีผลวัดชนิดนี้แล้ว ${q.done} รายการ</small>` : ""}</td>
            <td class="tm-act">${q.p ? `<button class="btn sm ghost" data-fea-fix="${esc(q.p)}" title="ไปที่ช่องนี้ในฟอร์มเพื่อกรอกค่าที่วัดได้">กรอกค่า ▶</button>` : ""}
              ${q.meas ? `<button class="btn sm ghost" data-tm-meas title="เปิดหน้าผลวัดจริงของแบบนี้ เพื่อเพิ่มผลวัดของรายการนี้">บันทึกผลวัด ▶</button>` : ""}</td></tr>`).join("")}
          </tbody></table></div>`;
      }
    }
    if (!shown) h += `<div class="empty">ไม่มีรายการตามตัวกรองนี้</div>`;
    return h + `<p class="tm-note">ระยะตามแนวยาววัดจากขอบหน้าพื้นกระบะ ระยะดิ่งวัดจากท้องพื้น ตอนกระบะวางราบ · โปรแกรมไม่ได้ตรวจรอยเชื่อม สลักเกลียว ยูโบลต์ ความล้า และแชสซีของรถ — ตรวจด้วยคนตามมาตรฐานของโรงงาน
      · รายการนี้ไม่ใช่ใบตรวจรับ</p>`;
  }
  async function tmPrint(who) {
    if (!st.spec || st.busy) return;
    const url = `/api/fea/tomeasure?id=${st.id}${who ? `&who=${who}` : ""}`;
    if (isSaved()) { openSheet(url, "rrs_tm_" + (who || "all")); return; }
    const m = st.id && (st.models || []).find(x => x.id === st.id);
    if (!m) { toast("ยังไม่มีฉบับที่บันทึก — กด \"บันทึกผล\" ก่อน ใบค่าที่ต้องวัดจริงพิมพ์จากฉบับที่บันทึกไว้เท่านั้น", 7000); return; }
    const v = await ask({ title: "ค่าบนจอยังไม่ได้บันทึก",
      text: `ใบค่าที่ต้องวัดจริงพิมพ์จากฉบับที่บันทึกไว้เท่านั้น — ฉบับล่าสุดของแบบนี้คือ R${m.rev} ซึ่งอาจไม่ตรงกับรายการบนจอ`,
      buttons: [["", "ยกเลิก"], ["go", `เปิดใบของ R${m.rev}`, "primary"]] });
    if (v === "go") openSheet(url, "rrs_tm_" + (who || "all"));
  }

  function wire(pg) {
    const acts = { edit: () => openCmd("feaspec"), run: () => go(false), save: () => go(true), report, pack: packOpen, appr: approveOpen, unappr: withdrawOpen, cap: capacity, prop: () => propOpen(), adv: () => advise("redesign"), advs: () => adviseStrength("fix"), advsb: () => adviseStrength("info"), retro: () => advise("retrofit"),
                   stock: stockOpen, stocksave: () => stockSave(false), stockreset: () => stockSave(true),
                   stockclose: () => { st.stockEdit = false; renderDocs(); },
                   meas: measOpen, measnew: () => { st.meas.edit = measBlank(); st.meas.cal = null; renderDocs(); showView(".meas-form"); },
                   measrow: () => { measRead(); const e = st.meas.edit; e.points.push(mpBlank(e.points.length)); renderDocs(); },
                   meassave: measSave, measclose: () => { if (st.meas && st.meas.edit) st.meas.edit = null; else st.meas = null; renderDocs(); },
                   measapply: measApply, measfy: measFy, abapply: abApply,
                   jobpick: jobImportPick, jobout: () => jobExport(), imppick: importPick, impclose: () => { st.imp = null; renderDocs(); }, impapply: () => importApply(false),
                   impedit: () => importApply(true), cmprun: cmpRun, workprint: workPrint, savecopy: saveCopy,
                   impsolid: () => { const r = pnum(($("#impSolidT", pg) || {}).value); if (r.err || r.empty || !(r.v > 0)) toast("ใส่ความหนาผนังเหล็กกล่องเป็นตัวเลข เช่น 3", 5000); else importAgain({ solid_t: r.v }); },
                   impflip: () => importAgain({ flip: !st.imp.info.flip }),
                   ccx: ccxCheck, apply: applyAdvice, advdlg: dlgOpen, jobcancel: jobCancel, inp: inpDownload, ccxpath: () => ccxPath(($("#ccxPath", pg) || {}).value || "") };
    $$("[data-fea]", pg).forEach(b => b.onclick = () => acts[b.dataset.fea]());
    $$("[data-fea-fix]", pg).forEach(b => b.onclick = () => editAt(b.dataset.feaFix));
    // รุ่น 2.66: แท็บค่าที่ต้องวัดจริง
    $$("[data-adv-k]", pg).forEach(b => b.onclick = () => { (st.deep || (st.deep = {})).k = b.dataset.advK; renderDocs(); });
    $$("[data-adv-open]", pg).forEach(b => b.onclick = () => openDoc("feaadv"));
    if ($("[data-mt-form]", pg) || $("[data-mt-empty]", pg)) mtWire(pg);
    $$("[data-tm-who]", pg).forEach(b => b.onclick = () => { st.tm.who = b.dataset.tmWho; renderDocs(); });
    $$("[data-tm-need]", pg).forEach(b => b.onchange = () => { st.tm.need = b.checked; renderDocs(); });
    $$("[data-tm-print]", pg).forEach(b => b.onclick = () => tmPrint(b.dataset.tmPrint));
    $$("[data-tm-meas]", pg).forEach(b => b.onclick = () => { openDoc("fea"); measOpen(); });
    $$("[data-fit]", pg).forEach(b => b.onclick = () => fitApply(+b.dataset.fit));
    liftWire(pg);
    $$("[data-rdy-stage]", pg).forEach(b => b.onclick = e => { e.preventDefault(); setStage(b.dataset.rdyStage); });
    $$("[data-rdy-more]", pg).forEach(d => d.ontoggle = () => { if (st.rdyOpen !== d.open) { st.rdyOpen = d.open; fitView(); redraw(); } });
    $$("[data-qa-act]", pg).forEach(b => b.onclick = e => { e.stopPropagation(); if (b.dataset.qaAct === "fix") fixGo(); else propOpen(); });
    $$("[data-bal-case]", pg).forEach(b => b.onclick = () => { st.view.bal = { k: b.dataset.balCase, at: st.view.case }; renderDocs(); });
    $$("[data-bal-axle]", pg).forEach(b => b.onclick = () => balAxle(+b.dataset.balAxle));
    $$("[data-bal-go]", pg).forEach(b => b.onclick = () => showView("[data-bal]"));
    $$("[data-bal-pal]", pg).forEach(b => b.onclick = () => { openCmd("feaspec"); const el = $("#cmdBody [data-pal-ed]"); if (el) { const d = el.closest("details"); if (d) d.open = true; el.scrollIntoView({ block: "center" }); const q = $("[data-pal], [data-pal-add]", el); if (q) q.focus(); } });
    $$("[data-measrun]", pg).forEach(b => b.onclick = () => measRun(+b.dataset.measrun));
    $$("[data-measph]", pg).forEach(b => b.onclick = () => { const id = +b.dataset.measph; st.meas.ph = st.meas.ph === id ? null : id; renderDocs(); if (st.meas.ph) showView(".mph-panel"); });
    phWire(pg);
    $$("[data-measedit]", pg).forEach(b => b.onclick = () => {
      const m = st.meas.list.find(x => x.id === +b.dataset.measedit);
      if (m) { st.meas.edit = measFromRow(m); st.meas.cal = null; renderDocs(); showView(".meas-form"); }
    });
    $$("[data-measrm]", pg).forEach(b => b.onclick = async () => {
      const m = st.meas.list.find(x => x.id === +b.dataset.measrm);
      if (!m || !confirm(`ลบผลวัด ${m.no}?`)) return;
      try { await del(`/api/fea/measure?id=${m.id}`); if (st.meas.cmp && st.meas.cmp.id === m.id) st.meas.cmp = null; if (st.meas.ph === m.id) st.meas.ph = null; await measOpen(); }
      catch (e) { toast(e.message, 6000); }
    });
    $$("[data-measdel]", pg).forEach(b => b.onclick = () => { measRead(); const e = st.meas.edit; e.points.splice(+b.dataset.measdel, 1); if (!e.points.length) e.points.push(mpBlank(0)); renderDocs(); });
    $$("[data-meascal]", pg).forEach(b => b.onclick = () => measCal(b.dataset.meascal));
    $$("[data-fea-pend]", pg).forEach(b => b.onclick = () => confirmAssumed(+b.dataset.feaPend));
    $$("[data-fea-impkind]", pg).forEach(b => b.onclick = () => importAgain({ kind: b.dataset.feaImpkind, flip: false }));
    // ลากไฟล์แบบมาวางที่ใดก็ได้ในหน้านี้
    pg.ondragover = e => { if ([...(e.dataTransfer.types || [])].includes("Files")) e.preventDefault(); };
    pg.ondrop = e => { const fl = e.dataTransfer.files[0]; if (fl && isCad(fl.name)) { e.preventDefault(); importFile(fl); } else if (fl && JOB_EXT.test(fl.name)) { e.preventDefault(); jobImport(fl); } };
    $$("[data-fea-open]", pg).forEach(b => b.onclick = () => openModel(+b.dataset.feaOpen));
    $$("[data-fea-del]", pg).forEach(b => b.onclick = () => removeModel(+b.dataset.feaDel));
    $$("[data-fea-revs]", pg).forEach(b => b.onclick = async () => {
      const id = +b.dataset.feaRevs;
      st.revOpen = st.revOpen === id ? 0 : id;
      renderDocs();
      if (st.revOpen && !st.revRows[id]) {
        try { st.evRows[id] = (await get(`/api/fea/events?id=${id}`)).events; st.revRows[id] = (await get(`/api/fea/revs?id=${id}`)).revs; } catch (e) { toast(e.message, 6000); }
        renderDocs();
      }
    });
    $$("[data-fea-openrev]", pg).forEach(b => b.onclick = () => { const [id, rev] = b.dataset.feaOpenrev.split(":").map(Number); openModel(id, rev); });
    $$("[data-fea-copy]", pg).forEach(b => b.onclick = () => copyModel(+b.dataset.feaCopy));
    $$("[data-fea-job]", pg).forEach(b => b.onclick = () => jobExport(+b.dataset.feaJob));
    $$("[data-fea-cmp]", pg).forEach(b => b.onclick = () => { st.cmpSel = b.dataset.feaCmp.split("|"); cmpRun(); });
    $$("[data-fea-cmpsel]", pg).forEach(el => el.onchange = () => { st.cmpSel[+el.dataset.feaCmpsel] = el.value; st.cmp = null; });
    const ib = $("[data-fea-impbase]", pg);
    if (ib) ib.onchange = async () => { await impBase(ib.value); renderDocs(); };
    $$("[data-fea-pick]", pg).forEach(tr => tr.onclick = () => { st.view.case = tr.dataset.feaPick; renderDocs(); showView(); });
    const cs = $("[data-fea-case]", pg);
    if (cs) cs.onchange = () => { st.view.case = cs.value; renderDocs(); };
    $$("[data-fea-mode]", pg).forEach(b => b.onclick = () => { setMode(b.dataset.feaMode); renderDocs(); renderRibbon(); });
    const V = { iso: [-0.65, 0.55], under: [-0.65, -0.5], side: [0, 0], top: [0, 1.5708], back: [-1.5708, 0.12] };
    $$("[data-fea-unpick]", pg).forEach(b => b.onclick = () => { unpick(); renderDocs(); });
    $$("[data-fea-view]", pg).forEach(b => b.onclick = () => { [st.view.yaw, st.view.el] = V[b.dataset.feaView]; st.view.pan = [0, 0]; st.view.zf = 1; redraw(); });
    $$("[data-fea-part]", pg).forEach(b => b.onclick = () => { const k = b.dataset.feaPart; st.view.hide[k] = !st.view.hide[k]; b.classList.toggle("off", !!st.view.hide[k]); redraw(); });
    const hsb = $("[data-hoist-sim]", pg);
    if (hsb) hsb.onclick = hsOpen;
    const an = $("[data-fea-anim]", pg);
    if (an) an.onclick = () => { st.view.anim = !st.view.anim; st.view.t0 = performance.now(); st.view.animK = null; an.classList.toggle("on", st.view.anim); an.textContent = st.view.anim ? "■ หยุด" : "▶ เล่น"; redraw(); };
    const rl = $("[data-fea-real]", pg);
    if (rl) rl.onchange = () => { st.view.real = rl.checked; const a2 = $("[data-fea-amp]", pg); if (a2) a2.disabled = rl.checked; redraw(); };
    $$("[data-fea-cad]", pg).forEach(b => b.onclick = () => { st.view.cad = b.dataset.feaCad === "1"; renderDocs(); });
    const xr = $("[data-fea-xray]", pg);
    if (xr) xr.onchange = () => { st.view.xray = xr.checked; redraw(); };
    const ml = $("[data-fea-meshln]", pg);
    if (ml) ml.onchange = () => { st.view.mesh = ml.checked; redraw(); };
    const am = $("[data-fea-amp]", pg);
    if (am) am.oninput = () => { st.view.amp = +am.value; redraw(); };
    const cf = $("[data-fea-chips]", pg);
    if (cf) cf.onclick = () => { st.view.chipsOpen = !st.view.chipsOpen; renderDocs(); };
    const mx = $("[data-fea-max]", pg);
    if (mx) mx.onclick = () => viewMax(!st.view.max);
    const cv = $("#feaCanvas", pg);
    if (cv) { fitView(); wireCanvas(cv); redraw(); }
  }
  // ขยายภาพเต็มจอ: ซ่อนส่วนอื่นของหน้าไว้ชั่วคราว และขอให้เบราว์เซอร์แสดงเต็มจอ — ถ้าเบราว์เซอร์ไม่ยอม ภาพยังเต็มพื้นที่เอกสาร
  function viewMax(on) {
    const pg = $("#docPage");
    st.view.max = !!on;
    try {
      const q = on ? (pg && pg.requestFullscreen && !document.fullscreenElement ? pg.requestFullscreen() : null)
        : (document.fullscreenElement && document.exitFullscreen ? document.exitFullscreen() : null);
      if (q && q.catch) q.catch(() => { });
    } catch (e) { /* ไม่มีโหมดเต็มจอ: ใช้พื้นที่เอกสาร */ }
    renderDocs();
  }
  document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement && st.view.max) { st.view.max = false; renderDocs(); }   // กด Esc ออกจากเต็มจอ
    else { fitView(); redraw(); }
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && st.view.max && !document.querySelector("dialog[open]")) viewMax(false);
  });
  // ความสูงภาพ 3 มิติ = ที่ว่างใต้หัวหน้าเอกสารพอดี ให้เห็นทั้งภาพโดยไม่ต้องเลื่อน (จอกว้าง: ภาพอยู่ข้างคำตอบ)
  // หน้ากว้างพอ (รุ่น 2.35 ใช้กับทุกความสูงจอ · รุ่น 2.34 เริ่มที่จอเตี้ย): จัดหน้าเป็นสองคอลัมน์ตั้งแต่ขอบบน —
  // ซ้าย = หัวเรื่อง การ์ดสถานะ คำตอบ · ขวา = ภาพ 3 มิติสูงเต็มหน้า เห็นทั้งภาพโดยไม่ต้องเลื่อนและค้างอยู่ขณะเลื่อนอ่าน
  // (เดิมภาพเริ่มใต้หัวเรื่องและการ์ดสถานะ ความสูงที่เหลือจึงเป็นตัวจำกัดขนาดโมเดลบนทุกจอ)
  // คืน 0 = จัดหน้าแบบเรียงลง (หน้าแคบ หรือระหว่างตรวจค่าที่นำเข้าจากไฟล์ ซึ่งตารางตรวจค่าต้องการความกว้างเต็มหน้า)
  //     1 = สองคอลัมน์ · 2 = สองคอลัมน์บนจอเตี้ย (โน้ตบุ๊ก 1366×768 · 1600×900): พับรายการชิ้นส่วนไว้ด้วย
  function sideLay() {
    if (st.view.max) return st.view.side || 0;
    const pg = $("#docPage");
    if (!pg || st.imp || pg.clientWidth - 28 < 860 || pg.clientHeight <= 0) return 0;
    return pg.clientHeight < 700 ? 2 : 1;
  }
  function fitView() {
    const pg = $("#docPage"), ft = pg && $(".fea-top", pg);
    if (pg && !fitView.ro && window.ResizeObserver) {              // ช่องข้อความด้านล่างกาง/ย่อ หรือเข้า-ออกเต็มจอ: พื้นที่เอกสารเปลี่ยนโดยหน้าต่างไม่เปลี่ยนขนาด
      fitView.ro = new ResizeObserver(() => { fitView(); redraw(); });
      fitView.ro.observe(pg);
    }
    if (!ft) return;
    if (+(ft.dataset.lay || 0) !== sideLay()) {                    // ขนาดหน้าข้ามเกณฑ์: วาดหน้าใหม่ด้วยการจัดหน้าอีกแบบ
      if (!fitView.busy) { fitView.busy = true; try { renderDocs(); } finally { fitView.busy = false; } }
      return;
    }
    if (ft.classList.contains("side")) { ft.style.setProperty("--view-h", Math.max(360, Math.min(1200, pg.clientHeight - 24)) + "px"); return; }
    // หน้าแคบ/ระหว่างนำเข้า: ภาพอยู่ใต้หัวเรื่องและการ์ดสถานะ — ที่ว่างใต้การ์ดเหลือไม่ถึง 480 px ให้ภาพสูงเกือบเต็มหน้าต่างแทน
    // (ภาพค้างอยู่บนจอขณะเลื่อน จึงเห็นเต็มเมื่อเลื่อนลงเล็กน้อย)
    const full = pg.clientHeight - 14, under = full - ft.offsetTop;
    ft.style.setProperty("--view-h", Math.max(420, Math.min(1200, under >= 480 ? under : full)) + "px");
  }
  window.addEventListener("resize", () => { fitView(); redraw(); });

  return { ribbon, cmds, doc, docModels, docToMeasure, docAdvanced, docMount, wire, init, run, st, tree, treeAct, status, jobExport, jobImportPick, applySpec, _draw: draw, _proj: () => proj, _dlg: dlgOpen, _applyAdvice: applyAdvice };
})();
