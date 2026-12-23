"use strict";
/* RRS CAE — โปรแกรมและข้อมูล: รุ่นที่ใช้อยู่ ตรวจรุ่นใหม่ สำรอง กู้คืน และย้ายข้อมูลจากรุ่นเก่า
 *
 * ใช้ตัวช่วยจาก app.js ($, esc, get, post, toast, log) ซึ่งโหลดทีหลัง — ทุกฟังก์ชันในนี้ถูกเรียกหลังหน้าโหลดครบแล้ว
 */
const Sys = (() => {
  let A = null;            // คำตอบล่าสุดของ /api/app
  let staged = null;       // ชุดข้อมูลที่เลือกไว้ รอยืนยันกู้คืน
  let seenVer = null;      // รุ่นของเซิร์ฟเวอร์ตอนหน้าเว็บนี้โหลด

  const dt = s => {
    if (!s) return "—";
    const d = new Date(s);
    return isNaN(d) ? String(s) : d.toLocaleString("th-TH", { dateStyle: "medium", timeStyle: "short" });
  };
  const counts = s => s ? `ใบเซอร์ ${s.heats} Heat · Study ${s.studies} · แบบ FEA ${s.models} · รุ่นรถ ${s.vehicles}` : "—";
  const mb = n => n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB";
  const KIND = { auto: "ประจำวัน", update: "ก่อนอัปเดต", before_restore: "ก่อนกู้คืน", manual: "สั่งเอง" };

  /* ---------------- หน้าเว็บเก่าค้างอยู่หลังโปรแกรมถูกเปลี่ยนรุ่น ---------------- */
  function sawVersion(v) {
    if (!v) return;
    if (seenVer === null) { seenVer = v; return; }
    if (v !== seenVer && !$("#sysStale")) {
      const el = document.createElement("div");
      el.id = "sysStale"; el.className = "sys-stale";
      el.innerHTML = `<div><h2>โปรแกรมถูกเปลี่ยนเป็นรุ่น ${esc(v.split("+")[0])} แล้ว</h2>
        <p>หน้านี้ยังเป็นของรุ่นเดิม ต้องโหลดหน้าใหม่ก่อนใช้งานต่อ ค่าที่กรอกค้างไว้และยังไม่ได้บันทึกจะต้องกรอกใหม่</p>
        <button class="btn" id="sysReload">โหลดหน้าใหม่</button></div>`;
      document.body.appendChild(el);
      $("#sysReload").onclick = () => location.reload();
    }
  }

  /* ---------------- แถบแจ้งมุมขวาบน ---------------- */
  function bar(id, cls, html, onClose) {
    let box = $("#sysBars");
    if (!box) { box = document.createElement("div"); box.id = "sysBars"; box.className = "sys-bars"; document.body.appendChild(box); }
    if ($("#" + id)) $("#" + id).remove();
    const el = document.createElement("div");
    el.id = id; el.className = "sys-bar " + cls; el.setAttribute("role", "status");
    el.innerHTML = `<div class="b">${html}</div><button class="x" title="ปิด" aria-label="ปิด">✕</button>`;
    el.querySelector(".x").onclick = () => { el.remove(); if (onClose) onClose(); };
    box.appendChild(el);
    return el;
  }

  // รุ่น a เก่ากว่า b หรือไม่ (เทียบทีละตัวเลข "2.9" < "2.12")
  function verLt(a, b) {
    if (!a) return false;
    const pa = String(a).split(".").map(Number), pb = String(b).split(".").map(Number);
    for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
      const x = pa[i] || 0, y = pb[i] || 0;
      if (x !== y) return x < y;
    }
    return false;
  }
  function notices() {
    const n = A.notice;
    if (n) {
      const closed = n.replaced ? `<br>RRS CAE รุ่น ${esc(n.replaced)} ที่เปิดค้างอยู่ถูกปิดให้แล้ว` : "";
      let html = "";
      if (n.kind === "migrated") html = `<b>ย้ายข้อมูลจากรุ่นเก่ามาแล้ว</b><br>ข้อมูลเดิมที่ <code>${esc(n.from)}</code> ถูกคัดลอกมาเก็บที่
        <code>${esc(A.data_dir)}</code> — ${counts(A.summary)}<br>ตั้งแต่รุ่น 2.8 ข้อมูลไม่อยู่กับไฟล์โปรแกรมแล้ว
        จะวางไฟล์โปรแกรมรุ่นใหม่ไว้ที่ไหนก็เห็นข้อมูลชุดเดียวกัน โฟลเดอร์เก่าเก็บไว้เป็นสำรองหรือลบได้`;
      else if (n.kind === "fresh") html = `<b>เครื่องนี้เพิ่งเริ่มใช้ RRS CAE</b><br>ตอนนี้เป็นข้อมูลตั้งต้น
        ถ้าเคยใช้บนเครื่องอื่นหรือมีโฟลเดอร์รุ่นเก่า ย้ายข้อมูลมาได้ที่ <a href="#" data-sys="restore">ไฟล์ › กู้คืนหรือย้ายข้อมูล</a>`;
      else if (n.kind === "updated") html = `<b>ตอนนี้เป็นรุ่น ${esc(n.to)}</b>${n.from ? ` (เดิมรุ่น ${esc(n.from)})` : ""}
        ${n.backup ? "<br>สำรองข้อมูลก่อนอัปเดตไว้ให้แล้ว กู้คืนได้ที่ <a href=\"#\" data-sys=\"backup\">ไฟล์ › สำรองข้อมูล</a>" : ""}
        ${verLt(n.from, "2.12") && !verLt(n.to, "2.12") ? `<br><b>ผลวิเคราะห์โครงสร้าง (FEA) ที่บันทึกไว้ก่อนอัปเดต คำนวณด้วยวิธีเดิม</b> — ในทะเบียนแบบมีป้าย "คำนวณด้วยรุ่นก่อน 2.12"
          ให้เปิดแบบนั้น กดวิเคราะห์ใหม่ และบันทึก ก่อนใช้อ้างอิงการผลิต` : ""}`;
      if (html) bar("sysNotice", "info", html + closed, () => post("/api/app/ack", { id: n.id }).catch(() => {}));
    }
    (A.found || []).slice(0, 2).forEach((f, i) => {
      const el = bar("sysFound" + i, "warn", `<b>พบข้อมูลของรุ่นเก่าที่ยังไม่ได้นำเข้า</b><br><code>${esc(f.path)}</code><br>
        ${counts(f.summary)} · แก้ล่าสุด ${dt(f.modified)}<br>ข้อมูลที่เปิดอยู่ตอนนี้: ${counts(A.summary)}<br>
        <button class="btn sm" data-a="use">ดูและนำเข้า</button> <button class="btn ghost sm" data-a="no">ไม่ต้อง ไม่ต้องถามอีก</button>`);
      el.querySelector('[data-a="use"]').onclick = () => { el.remove(); open("restore").then(() => stagePath(f.path)); };
      el.querySelector('[data-a="no"]').onclick = () => { el.remove(); post("/api/app/dismiss", { path: f.path }).catch(() => {}); };
    });
    const older = new URLSearchParams(location.search).get("older");
    if (older) {
      bar("sysOlder", "warn", `<b>ไฟล์โปรแกรมที่เพิ่งเปิดเป็นรุ่นเก่า (${esc(older)})</b><br>
        เครื่องนี้มีรุ่น ${esc(A.version)} เปิดอยู่แล้ว จึงใช้รุ่น ${esc(A.version)} ต่อ — ลบไฟล์หรือทางลัดของรุ่น ${esc(older)} ทิ้งได้ จะได้ไม่เปิดผิดอีก`);
      history.replaceState(null, "", location.pathname);
    }
    document.querySelectorAll("#sysBars a[data-sys]").forEach(a => a.onclick = e => { e.preventDefault(); open(a.dataset.sys); });
  }

  function updateBar(u) {
    if (u && u.ok && u.newer && store.get("upd.skip", "") !== u.latest) {
      const el = bar("sysUpd", "info", `<b>มี RRS CAE รุ่นใหม่ ${esc(u.latest)}</b> (เครื่องนี้ใช้รุ่น ${esc(A.version)})<br>
        <button class="btn sm" data-a="how">วิธีอัปเดต</button> <button class="btn ghost sm" data-a="skip">ข้ามรุ่นนี้</button>`);
      el.querySelector('[data-a="how"]').onclick = () => open("version");
      el.querySelector('[data-a="skip"]').onclick = () => { store.set("upd.skip", u.latest); el.remove(); };
    }
  }

  async function boot() {
    try { A = await get("/api/app"); } catch (e) { return; }
    notices();
    const tick = async n => {              // การตรวจรุ่นใหม่ออกเน็ตอยู่เบื้องหลัง รอผลได้สักครู่
      let u = A.update;
      if (u && u.pending) { try { u = await get("/api/update"); } catch (e) { u = null; } }
      if (u && !u.pending) { A.update = u; updateBar(u); }
      else if (n > 0) setTimeout(() => tick(n - 1), 4000);
    };
    tick(2);
  }

  /* ---------------- หน้าต่างโปรแกรมและข้อมูล ---------------- */
  function updateText(u) {
    const built = A.build ? `สร้างเมื่อ ${dt(A.build)}` : "รันจากซอร์สโค้ด";
    const me = `<b>รุ่น ${esc(A.version)}</b> · ${built}${A.sha ? ` · ${esc(A.sha)}` : ""}`;
    let st;
    if (!u || u.pending) st = `<span class="mut">กำลังตรวจรุ่นล่าสุด…</span>`;
    else if (u.ok && u.newer) st = `<span class="tag warn">มีรุ่นใหม่ ${esc(u.latest)}</span>${u.latest_build ? ` สร้างเมื่อ ${dt(u.latest_build)}` : ""}`;
    else if (u.ok) st = `<span class="tag ok">เป็นรุ่นล่าสุดแล้ว</span> (ตรวจเมื่อ ${dt(u.checked_at)})`;
    else if (u.reason === "private") st = `<span class="tag">ตรวจอัตโนมัติไม่ได้</span> หน้าดาวน์โหลดต้องเข้าสู่ระบบ GitHub โปรแกรมจึงอ่านเองไม่ได้ —
      กด “เปิดหน้าดาวน์โหลด” แล้วเทียบเลขรุ่นและวันที่ที่หัวหน้านั้นกับบรรทัดด้านบน`;
    else st = `<span class="tag">ตรวจไม่ได้</span> เครื่องนี้ออกอินเทอร์เน็ตไม่ได้หรือถูกกันไว้ — เปิดหน้าดาวน์โหลดจากเครื่องที่ออกเน็ตได้แล้วเทียบเลขรุ่น`;
    const days = A.build ? Math.floor((Date.now() - new Date(A.build)) / 864e5) : 0;
    const old = days > 45 && !(u && u.ok) ? `<div class="warnbar">ไฟล์โปรแกรมนี้สร้างมา ${days} วันแล้ว ควรเปิดหน้าดาวน์โหลดดูว่ามีรุ่นใหม่หรือไม่</div>` : "";
    const how = A.platform === "darwin"
      ? `<li>ดาวน์โหลดไฟล์ .dmg ให้ตรงกับชิปของเครื่อง เปิดแล้วลาก RRS CAE ไปทับของเดิมใน Applications</li>
         <li>คลิกไอคอน RRS CAE — รุ่นเก่าที่เปิดค้างอยู่จะถูกปิดและเปิดรุ่นใหม่แทนเอง</li>`
      : `<li>ดาวน์โหลด <b>RRS_CAE_Setup.exe</b> แล้วติดตั้งทับได้เลย (หรือดาวน์โหลด zip ไปแตกไว้ที่ไหนก็ได้ ไม่ต้องแตกทับโฟลเดอร์เดิม)</li>
         <li>เปิด RRS CAE — รุ่นเก่าที่เปิดค้างอยู่จะถูกปิดและเปิดรุ่นใหม่แทนเอง ไม่ต้องไล่ปิดหน้าต่างสีดำก่อน</li>`;
    return `<p>${me}</p><p>${st}</p>${old}
      <p><a class="btn sm" href="${esc((u && u.url) || A.releases)}" target="_blank" rel="noopener">เปิดหน้าดาวน์โหลด</a>
         <button class="btn ghost sm" id="sysRecheck">ตรวจอีกครั้ง</button></p>
      <ol class="sys-how">${how}<li>ข้อมูลไม่ได้อยู่กับไฟล์โปรแกรม อัปเดตแล้วทะเบียนและแบบที่บันทึกไว้อยู่ครบ
        และโปรแกรมสำรองข้อมูลให้เองก่อนรุ่นใหม่เริ่มใช้</li></ol>`;
  }

  function backupRows() {
    const bs = A.backups || [];
    if (!bs.length) return `<p class="mut">ยังไม่มีสำรองอัตโนมัติ</p>`;
    return `<div class="sys-scroll"><table class="sys-t"><thead><tr><th>เมื่อ</th><th>ชนิด</th><th>ข้อมูลในชุด</th><th></th></tr></thead><tbody>
      ${bs.map(b => `<tr><td>${dt(b.created_at)}</td><td>${esc(KIND[b.kind] || b.kind || "")}${b.version ? ` · รุ่น ${esc(b.version)}` : ""}</td>
        <td>${counts(b.summary)}${b.note ? `<br><span class="mut">${esc(b.note)}</span>` : ""}</td>
        <td><button class="btn ghost sm" data-bk="${esc(b.file)}">กู้คืนชุดนี้</button></td></tr>`).join("")}
      </tbody></table></div>`;
  }

  function render(section) {
    const d = $("#sysDlg");
    d.innerHTML = `<form method="dialog" class="sys-head"><h2>โปรแกรมและข้อมูล</h2><button class="x" aria-label="ปิด">✕</button></form>
      <div class="sys-body">
      <section id="sys-version"><h3>รุ่นโปรแกรม</h3><div id="sysUpdBox">${updateText(A.update)}</div></section>

      <section id="sys-data"><h3>ข้อมูลในเครื่องนี้</h3>
        <p>${counts(A.summary)}</p>
        <p>เก็บที่ <code>${esc(A.data_dir)}</code> <button class="btn ghost sm" id="sysOpenDir">เปิดโฟลเดอร์</button></p>
        <p class="mut">ที่เดียวต่อผู้ใช้หนึ่งคนบนเครื่องนี้ — ไฟล์โปรแกรมจะอยู่โฟลเดอร์ไหน ติดตั้งหรือแบบพกพา ก็ใช้ข้อมูลชุดนี้</p>
        ${A.restored ? `<p class="mut">กู้คืนล่าสุดเมื่อ ${dt(A.restored.at)} จาก ${esc(A.restored.from)}</p>` : ""}</section>

      <section id="sys-backup"><h3>สำรองข้อมูล</h3>
        <p><a class="btn" href="/api/backup" download>ดาวน์โหลดไฟล์สำรอง (.zip)</a></p>
        <p class="mut">ได้ไฟล์เดียวที่มีทะเบียนใบเซอร์ Study แบบ FEA รุ่นรถ ไฟล์ใบเซอร์ ภาพ 3 มิติ และรูปถ่ายประกอบผลวัด — เก็บไว้<b>นอกเครื่องนี้</b>
          (แฟลชไดรฟ์ ไดรฟ์กลางของบริษัท หรือ Google Drive) ควรทำสัปดาห์ละครั้ง และใช้ไฟล์นี้ย้ายข้อมูลไปเครื่องอื่น</p>
        <h4>สำรองอัตโนมัติในเครื่อง</h4>
        <p class="mut">โปรแกรมสำรองฐานข้อมูลให้เองวันละครั้ง ก่อนอัปเดต และก่อนกู้คืน เก็บในโฟลเดอร์ข้อมูล (backups)
          ใช้ย้อนเมื่อแก้หรือลบผิด แต่<b>ไม่กันเครื่องพังหรือดิสก์เสีย</b> เพราะอยู่ในเครื่องเดียวกัน</p>
        ${backupRows()}</section>

      <section id="sys-restore"><h3>กู้คืน หรือย้ายข้อมูลจากเครื่องอื่น / รุ่นเก่า</h3>
        <p><label class="btn ghost">เลือกไฟล์สำรอง .zip<input type="file" id="sysFile" accept=".zip,application/zip" hidden></label>
          <span class="mut">ไฟล์จาก “ดาวน์โหลดไฟล์สำรอง” หรือ zip ของโฟลเดอร์ <code>data</code> รุ่น 2.7 ลงไป</span></p>
        <p>หรือวางที่อยู่ของโฟลเดอร์โปรแกรมรุ่นเก่า (โฟลเดอร์ที่มี RRS_CAE.exe กับ data)</p>
        <p class="sys-row"><input type="text" id="sysPath" placeholder="เช่น C:\\Users\\ชื่อ\\Downloads\\RRS_CAE" spellcheck="false">
          <button class="btn ghost" id="sysPathGo">ตรวจโฟลเดอร์นี้</button></p>
        <p class="mut">เปิดโฟลเดอร์นั้นใน File Explorer คลิกแถบที่อยู่ด้านบน กด Ctrl+C แล้วมาวางที่ช่องนี้</p>
        ${(A.found || []).length ? `<h4>พบในเครื่องนี้</h4>${A.found.map((f, i) => `<p><code>${esc(f.path)}</code><br>
          <span class="mut">${counts(f.summary)} · แก้ล่าสุด ${dt(f.modified)}</span>
          <button class="btn ghost sm" data-found="${i}">ดูชุดนี้</button></p>`).join("")}` : ""}
        <div id="sysStage"></div></section>
      </div>`;
    d.querySelector("#sysRecheck").onclick = recheck;
    d.querySelector("#sysOpenDir").onclick = () => post("/api/app/open-data").catch(e => toast(e.message, 6000));
    d.querySelector("#sysFile").onchange = e => { if (e.target.files[0]) stageFile(e.target.files[0]); e.target.value = ""; };
    d.querySelector("#sysPathGo").onclick = () => stagePath(d.querySelector("#sysPath").value);
    d.querySelector("#sysPath").onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); stagePath(e.target.value); } };
    d.querySelectorAll("[data-bk]").forEach(b => b.onclick = () => stageWith(() => post("/api/backup/stage", { file: b.dataset.bk })));
    d.querySelectorAll("[data-found]").forEach(b => b.onclick = () => stagePath(A.found[+b.dataset.found].path));
  }

  async function recheck() {
    $("#sysUpdBox").innerHTML = updateText({ pending: true });
    try { A.update = await get("/api/update?force=1"); } catch (e) { A.update = { ok: false, reason: "offline" }; }
    $("#sysUpdBox").innerHTML = updateText(A.update);
    $("#sysRecheck").onclick = recheck;
  }

  /* ---------------- กู้คืน: เลือกชุด → เห็นสรุปเทียบกับปัจจุบัน → ยืนยัน ---------------- */
  function stageMsg(html) { const b = $("#sysStage"); if (b) { b.innerHTML = html; b.scrollIntoView({ block: "nearest" }); } }

  async function stageWith(fn) {
    staged = null;
    stageMsg(`<div class="infobar">กำลังตรวจชุดข้อมูล…</div>`);
    try { staged = await fn(); } catch (e) { stageMsg(`<div class="failbar"><b>ใช้ชุดนี้ไม่ได้</b> — ${esc(e.message)}</div>`); return; }
    const s = staged, when = s.created_at ? `สำรองเมื่อ ${dt(s.created_at)}` : (s.modified ? `แก้ล่าสุด ${dt(s.modified)}` : "");
    stageMsg(`<div class="sys-cmp">
      <div><h4>ชุดที่เลือก</h4><p><code>${esc(s.label)}</code></p><p>${counts(s.summary)}</p>
        <p class="mut">${when}${s.version ? ` · จากรุ่น ${esc(s.version)}` : ""}${s.files ? ` · ไฟล์แนบ ${s.files} ไฟล์` : " · ไม่มีไฟล์ใบเซอร์/ภาพ 3 มิติ/รูปถ่ายผลวัดในชุด (ของในเครื่องยังอยู่)"}</p></div>
      <div><h4>ข้อมูลปัจจุบัน (จะถูกแทนที่)</h4><p>${counts(A.summary)}</p>
        <p class="mut">แก้ล่าสุด ${dt(A.summary.latest)}</p></div></div>
      <div class="warnbar">กู้คืนแล้วทะเบียนทั้งหมดจะเป็นของชุดที่เลือก สิ่งที่บันทึกหลังจากชุดนั้นจะไม่อยู่
        — โปรแกรมเก็บสำรองของข้อมูลปัจจุบันไว้ให้ก่อน ย้อนกลับได้จากรายการ “สำรองอัตโนมัติในเครื่อง”</div>
      <p><button class="btn" id="sysDo">แทนข้อมูลปัจจุบันด้วยชุดนี้</button> <button class="btn ghost" id="sysCancel">ยกเลิก</button></p>`);
    $("#sysCancel").onclick = () => { staged = null; stageMsg(""); };
    $("#sysDo").onclick = doRestore;
  }

  function stagePath(path) {
    const inp = $("#sysPath"); if (inp) inp.value = path;
    return stageWith(() => post("/api/backup/stage", { path }));
  }

  function stageFile(file) {
    return stageWith(async () => {
      const r = await fetch(`/api/backup/upload?name=${encodeURIComponent(file.name)}`,
        { method: "POST", headers: { "Content-Type": "application/zip" }, body: file });
      let j = null;
      try { j = await r.json(); } catch (e) { /* ไม่ใช่ JSON */ }
      if (!r.ok) throw new Error((j && j.error) || `HTTP ${r.status}`);
      return j;
    });
  }

  async function doRestore() {
    if (!staged) return;
    $("#sysDo").disabled = true;
    let r;
    try { r = await post("/api/backup/restore", { token: staged.token }); }
    catch (e) { stageMsg(`<div class="failbar"><b>กู้คืนไม่สำเร็จ</b> ข้อมูลปัจจุบันไม่ถูกแตะ — ${esc(e.message)}</div>`); return; }
    staged = null;
    stageMsg(`<div class="infobar ok"><b>กู้คืนแล้ว</b> — ${counts(r.summary)}<br>
      สำรองของข้อมูลก่อนหน้าเก็บไว้ที่ <code>${esc(r.undo)}</code> (รายการ “ก่อนกู้คืน”)${r.photos_back ? `<br>
      รูปถ่ายผลวัดที่ชุดสำรองอ้างถึงแต่ไม่ได้อยู่ในไฟล์ ${r.photos_back} ไฟล์ โปรแกรมนำกลับมาจากที่เก็บ “ก่อนกู้คืน” ครั้งก่อนให้แล้ว` : ""}${r.photos_moved ? `<br>
      รูปถ่ายผลวัดของข้อมูลก่อนหน้าที่ชุดนี้ไม่มี ${r.photos_moved.n} ไฟล์ ย้ายไปเก็บที่ <code>${esc(r.photos_moved.dir)}</code> (ไม่ได้ลบ)` : ""}</div>
      <p><button class="btn" id="sysReload2">โหลดหน้าใหม่เพื่อใช้ข้อมูลชุดนี้</button></p>`);
    // ข้อมูลทั้งชุดถูกแทนแล้ว: แบบที่ค้างในเบราว์เซอร์ผูกกับเลขแบบของข้อมูลชุดก่อน — ล้างก่อนโหลดหน้าใหม่ (2.70)
    try {                                                  // รุ่น 2.71: แบบร่างของทุกแท็บ (rrs.fea.cur และ rrs.fea.cur.<รหัสแท็บ>)
      for (const k of Object.keys(localStorage)) if (k === "rrs.fea.cur" || k.startsWith("rrs.fea.cur.")) localStorage.removeItem(k);
    } catch (e) { /* ไม่มีที่เก็บ */ }
    $("#sysReload2").onclick = () => location.reload();
    $("#sysDlg").addEventListener("close", () => location.reload(), { once: true });
  }

  async function open(section) {
    let d = $("#sysDlg");
    if (!d) { d = document.createElement("dialog"); d.id = "sysDlg"; d.className = "sys-dlg"; document.body.appendChild(d); }
    try { const upd = A && A.update; A = await get("/api/app"); if (A.update.pending && upd && !upd.pending) A.update = upd; }
    catch (e) { toast(e.message, 6000); return; }
    staged = null;
    render(section);
    if (!d.open) d.showModal();
    const sec = section && d.querySelector("#sys-" + section);       // เลื่อนได้หลังหน้าต่างเปิดแล้วเท่านั้น
    if (sec) d.querySelector(".sys-body").scrollTop = sec.offsetTop - d.querySelector(".sys-body").offsetTop;
    if (A.update && A.update.pending) get("/api/update").then(u => { A.update = u; if ($("#sysUpdBox")) { $("#sysUpdBox").innerHTML = updateText(u); $("#sysRecheck").onclick = recheck; } }).catch(() => {});
  }

  return { boot, open, sawVersion };
})();
