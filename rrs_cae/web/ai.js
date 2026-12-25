"use strict";
/* ผู้ช่วย AI (รุ่น 2.76) — แท็บแยกบนแถบคำสั่ง

   ผู้ใช้ถามเป็นภาษาคน ผู้ช่วย (โมเดล Claude ของ Anthropic) อ่านแบบและผลวิเคราะห์ด้วยเครื่องมือของโปรแกรม ลองเปลี่ยนค่าบนสำเนา
   แล้วคำนวณจริง ค้นคู่มือ แล้วตอบ · ฝั่งเซิร์ฟเวอร์อยู่ใน rrs_cae/ai/ — หน้านี้ส่งคำถามแล้วถามความคืบหน้าเป็นช่วง ๆ (/api/ai/poll)

   หลักของหน้านี้
   - ไม่ต่อออกนอกเครื่องจนกว่าผู้ใช้กดส่ง (เปิดแท็บ = ถามสถานะจากโปรแกรมในเครื่องเท่านั้น)
   - ผู้ช่วยเปลี่ยนแบบเองไม่ได้: ข้อเสนอมาเป็นการ์ด ผู้ใช้กดปุ่มและยืนยันเอง แล้วโปรแกรมวิเคราะห์ใหม่ด้วยตัวคำนวณปกติ
   - คำตอบเป็นคำแนะนำจากโมเดล AI ผิดได้ ไม่ใช่ผลตัดสินหรือการรับรอง — บอกผู้ใช้ไว้ใต้ช่องพิมพ์เสมอ
   - หน้านี้อยู่ในกล่อง #aiPage ที่ไม่ถูกสร้างใหม่ตอน renderDocs() (ข้อความที่พิมพ์ค้าง ตำแหน่งเลื่อน และคำตอบที่กำลังไหลเข้ามาจึงไม่หาย)

   โหลดก่อน app.js: ตัวช่วย ($, esc, get, post, store, toast, log, icon, openDoc, openHelp …) และ FEA ถูกเรียกตอนใช้งานเท่านั้น */
const AI = (() => {
  const st = { el: null, info: null, at: 0, conv: "", turn: "", n: 0, items: [], live: null, pump: false, sending: false, total: null, first: true };
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const KIND = { dump: "กระบะดั้มพ์", flat: "กระบะพื้นเรียบ", trailer: "หางลาก" };
  const EFFORT = { auto: "อัตโนมัติ (แนะนำ)", low: "เร็วและประหยัด", xhigh: "คิดละเอียดที่สุด (ช้าและแพงกว่า)" };
  const SRC = { file: "ใช้กุญแจที่บันทึกในโปรแกรม", env: "ใช้กุญแจจากตัวแปรสภาพแวดล้อมของเครื่องนี้", profile: "ใช้การลงชื่อเข้าใช้ของเครื่องนี้ (ant auth login)" };
  const ENDED = { cancel: "หยุดแล้ว", error: "รอบนี้ไม่สำเร็จ", refusal: "รอบนี้ไม่ได้คำตอบ" };
  const TAG = { pass: "pass", marginal: "warn", fail: "fail" };
  const SENT_TXT = "คำถาม และข้อมูลที่ผู้ช่วยอ่าน (ชื่อและตัวเลขของแบบ ผลวิเคราะห์ ข้อความคู่มือ รายการสต็อก) ถูกส่งไปยังบริการ Claude ของ Anthropic เมื่อกดส่ง";
  const NOT_SENT_TXT = "ไม่ส่งไฟล์ CAD ใบเซอร์ รูปถ่าย ช่องชื่อลูกค้า เลขที่ใบสั่งขาย หรือชื่อผู้ออกแบบ (ถ้าพิมพ์ชื่อลูกค้าไว้ในชื่อแบบ ชื่อแบบจะถูกส่งไปด้วย)";
  const ADVICE_TXT = "คำตอบเป็นคำแนะนำจากโมเดล AI ผิดได้ ไม่ใช่ผลตัดสินหรือการรับรอง — วิศวกรต้องตรวจก่อนใช้";
  const EXAMPLES = ["สรุปผลวิเคราะห์ของแบบนี้ให้หน่อย", "ทำไมแบบนี้ไม่ผ่าน ควรแก้ตรงไหนก่อน", "หาทางแก้ที่เพิ่มน้ำหนักเหล็กน้อยที่สุด",
    "โปรแกรมไม่ได้ตรวจอะไรบ้าง", "ค่า Mesh ควรตั้งเท่าไร"];
  const n0 = x => (x === null || x === undefined || !isFinite(x)) ? "—" : Math.round(x).toLocaleString("en-US");
  const usd = x => (x < 0.01 ? "น้อยกว่า 0.01" : "ประมาณ " + x.toFixed(2)) + " ดอลลาร์สหรัฐ";

  /* ---------- Markdown → HTML: แปลงอักขระพิเศษก่อนเสมอ แล้วจึงใส่แท็กที่รู้จัก (ข้อความจากโมเดลไม่มีทางกลายเป็นแท็กเอง) ---------- */
  function inline(s) {
    const keep = [];
    let t = esc(s).replace(/`([^`\n]+)`/g, (_m, c) => { keep.push(`<code>${c}</code>`); return `\u0001${keep.length - 1}\u0001`; });
    t = t.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, (_m, a, u) => `<a href="${u}" target="_blank" rel="noopener noreferrer">${a}</a>`)
      .replace(/\*\*([^*\n]+?)\*\*/g, "<b>$1</b>")
      .replace(/(^|[\s(])\*([^*\s][^*\n]*?)\*(?=[\s).,;:!?]|$)/g, "$1<i>$2</i>");
    return t.replace(/\u0001(\d+)\u0001/g, (_m, i) => keep[+i]);
  }
  const LI = /^(\s*)([-*+]|\d{1,4}[.)])\s+(.*)$/;
  const SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
  const cells = ln => ln.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(c => c.trim());
  function listHtml(rows) {
    // rows = [{ind, ol, num, text}] → รายการซ้อนตามระยะเยื้อง
    let out = "";
    const open = [];
    for (const r of rows) {
      while (open.length && r.ind < open[open.length - 1].ind) out += `</li></${open.pop().tag}>`;
      if (!open.length || r.ind > open[open.length - 1].ind) {
        const tag = r.ol ? "ol" : "ul";
        out += r.ol && r.num !== 1 ? `<ol start="${r.num}">` : `<${tag}>`;
        open.push({ ind: r.ind, tag });
      } else out += "</li>";
      out += `<li>${inline(r.text)}`;
    }
    while (open.length) out += `</li></${open.pop().tag}>`;
    return out;
  }
  function md(src) {
    const L = String(src || "").replace(/\r\n?/g, "\n").split("\n");
    const out = [];
    for (let i = 0; i < L.length;) {
      const ln = L[i];
      if (/^\s*```/.test(ln)) {
        const buf = [];
        for (i++; i < L.length && !/^\s*```/.test(L[i]); i++) buf.push(L[i]);
        i++;
        out.push(`<pre class="code">${esc(buf.join("\n"))}</pre>`);
        continue;
      }
      if (!ln.trim()) { i++; continue; }
      let m = ln.match(/^\s{0,3}(#{1,4})\s+(.*)$/);
      if (m) { out.push(`<h${m[1].length + 2}>${inline(m[2].replace(/\s+#+\s*$/, ""))}</h${m[1].length + 2}>`); i++; continue; }
      if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(ln)) { out.push("<hr>"); i++; continue; }
      if (ln.includes("|") && i + 1 < L.length && SEP.test(L[i + 1]) && L[i + 1].includes("-")) {
        const head = cells(ln), body = [];
        for (i += 2; i < L.length && L[i].trim() && L[i].includes("|"); i++) body.push(cells(L[i]));
        out.push(`<div class="ai-scroll"><table><thead><tr>${head.map(c => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${
          body.map(r => `<tr>${head.map((_h, k) => `<td>${inline(r[k] || "")}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`);
        continue;
      }
      if (/^\s*>\s?/.test(ln)) {
        const buf = [];
        for (; i < L.length && /^\s*>\s?/.test(L[i]); i++) buf.push(L[i].replace(/^\s*>\s?/, ""));
        out.push(`<blockquote>${buf.map(inline).join("<br>")}</blockquote>`);
        continue;
      }
      if (LI.test(ln)) {
        const rows = [];
        for (; i < L.length; i++) {
          const k = L[i].match(LI);
          if (k) { rows.push({ ind: k[1].replace(/\t/g, "    ").length, ol: /\d/.test(k[2]), num: parseInt(k[2], 10) || 1, text: k[3] }); continue; }
          if (!L[i].trim()) { if (i + 1 < L.length && LI.test(L[i + 1])) continue; break; }
          if (/^\s+\S/.test(L[i])) { rows[rows.length - 1].text += " " + L[i].trim(); continue; }
          break;
        }
        out.push(listHtml(rows));
        continue;
      }
      const buf = [];
      for (; i < L.length && L[i].trim() && !/^\s*```/.test(L[i]) && !/^\s{0,3}#{1,4}\s/.test(L[i]) && !LI.test(L[i]) && !/^\s*>\s?/.test(L[i])
        && !(L[i].includes("|") && i + 1 < L.length && SEP.test(L[i + 1]) && L[i + 1].includes("-")); i++) buf.push(L[i]);
      if (!buf.length) { buf.push(L[i]); i++; }
      out.push(`<p>${buf.map(inline).join("<br>")}</p>`);
    }
    return out.join("");
  }

  /* ---------- สิ่งที่แนบไปกับคำถาม: แบบบนหน้าจอ และผลล่าสุด (ไม่มี mesh) ---------- */
  function context() {
    const F = typeof FEA !== "undefined" ? FEA.st : null;
    if (!F || !F.spec) return {};
    const fresh = !!F.res && !F.dirty;
    let res = null;
    if (fresh) { res = { ...F.res }; delete res.mesh; }
    return { spec: F.spec, id: F.id || null, dirty: !fresh, res };
  }
  function ctxText() {
    const s = typeof FEA !== "undefined" ? FEA.status() : null;
    if (!s) return "ยังไม่มีแบบบนหน้าจอ — ถามเรื่องวิธีใช้โปรแกรมได้ หรือเปิดแบบในแท็บ RRS FEA ก่อน";
    return `แบบที่ผู้ช่วยจะอ่าน: ${s.kind} · ${s.name} · ${s.label}${s.cls === "warn" ? " (ผู้ช่วยจะคำนวณเองเมื่อต้องใช้ผล)" : ""}`;
  }

  /* ---------- โครงหน้า (สร้างครั้งเดียว) ---------- */
  function build(el) {
    st.el = el;
    el.innerHTML = `<div class="ai-wrap">
      <div class="ai-head">
        <div class="ai-title">${icon("ai")}<b>ผู้ช่วย AI</b><span class="ai-chip" id="aiChip"></span></div>
        <div class="row"><button class="btn ghost sm" data-ai="new" title="ล้างหน้าจอและเริ่มบทสนทนาใหม่ (ผู้ช่วยจะไม่เห็นข้อความเดิม)">บทสนทนาใหม่</button>
          <button class="btn ghost sm" data-ai="set" title="กุญแจ API · รุ่นโมเดล · ระดับการคิด">ตั้งค่า</button></div>
      </div>
      <div class="ai-log" id="aiLog"><div id="aiIntro"></div><div id="aiMsgs"></div></div>
      <div class="ai-foot">
        <div class="ai-ctx" id="aiCtx"></div>
        <div class="ai-inrow"><textarea id="aiInput" rows="2" maxlength="20000" placeholder="พิมพ์คำถาม… (Enter = ส่ง · Shift+Enter = ขึ้นบรรทัดใหม่)"></textarea>
          <button class="btn" id="aiSend">ส่ง</button></div>
        <div class="ai-fine">${esc(SENT_TXT)} · ${esc(ADVICE_TXT)}</div>
      </div></div>`;
    el.onclick = e => {
      const b = e.target.closest("[data-ai]");
      if (!b || !el.contains(b)) return;
      const a = b.dataset.ai;
      if (a === "new") reset();
      else if (a === "set") settings();
      else if (a === "stop") stop();
      else if (a === "ex") { const t = $("#aiInput"); t.value = b.textContent; t.focus(); }
      else if (a === "apply") apply(+b.dataset.i, +b.dataset.k, b);
      else if (a === "copy") copy(+b.dataset.i);
      else if (a === "help") openHelp("ai");
    };
    $("#aiSend").onclick = () => (st.turn ? stop() : send());
    $("#aiInput").onkeydown = e => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!st.turn) send(); }
    };
    for (const it of st.items) mount(it);
    head(); intro(); foot();
  }
  function head() {
    const c = $("#aiChip"), i = st.info;
    if (!c) return;
    const m = i && (i.models || []).find(x => x.id === i.model);
    c.textContent = !i ? "" : !i.sdk ? "ยังใช้ไม่ได้" : !i.configured ? "ยังไม่ได้ตั้งค่า" : (m ? m.name : i.model);
    c.className = "ai-chip" + (i && i.configured ? " on" : "");
  }
  function intro() {
    const box = $("#aiIntro"), i = st.info;
    if (!box) return;
    if (st.items.length || !i) { box.innerHTML = ""; return; }
    if (!i.sdk) {
      box.innerHTML = `<div class="warnbar">โปรแกรมชุดนี้ยังไม่มีส่วนเชื่อมต่อ Claude (แพ็กเกจ <code>anthropic</code>) — ถ้ารันจากซอร์สให้ติดตั้งด้วย <code>pip install anthropic</code> แล้วเปิดโปรแกรมใหม่ · ส่วนอื่นของโปรแกรมใช้งานได้ตามปกติ</div>`;
      return;
    }
    if (!i.configured) {
      box.innerHTML = `<div class="panel ai-setup"><h3>เริ่มใช้ผู้ช่วย AI</h3>
        <p>ผู้ช่วยนี้ใช้โมเดล Claude ของ Anthropic ผ่านอินเทอร์เน็ต ต้องมีบัญชี Claude Console ของโรงงานเอง (คิดค่าใช้จ่ายตามปริมาณที่ใช้ เรียกเก็บโดย Anthropic) —
          ถ้ายังไม่ตั้งค่า จะไม่มีข้อมูลใดออกจากเครื่องนี้ และส่วนอื่นของโปรแกรมทำงานเหมือนเดิม</p>
        <ol><li>เข้าบัญชีที่ <b>platform.claude.com</b> แล้วสร้างกุญแจ API (API key)</li>
          <li>กด <b>ตั้งค่า</b> แล้ววางกุญแจ — กุญแจเก็บในเครื่องนี้เท่านั้น ไม่อยู่ในฐานข้อมูลและไม่อยู่ในไฟล์สำรอง</li>
          <li>กด <b>ทดสอบการเชื่อมต่อ</b> แล้วเริ่มถามได้</li></ol>
        <p class="note">หรือถ้าเครื่องนี้ลงชื่อเข้าใช้ด้วยคำสั่ง <code>ant auth login</code> ไว้แล้ว โปรแกรมจะใช้ให้เอง ไม่ต้องวางกุญแจ</p>
        <div class="row"><button class="btn" data-ai="set">ตั้งค่ากุญแจ API</button><button class="btn ghost" data-ai="help">อ่านวิธีใช้และสิ่งที่ถูกส่งออก</button></div>
        <p class="note">${esc(SENT_TXT)} — ${esc(NOT_SENT_TXT)}</p></div>`;
      return;
    }
    box.innerHTML = `<div class="ai-hello"><h3>ถามเรื่องแบบที่เปิดอยู่ หรือวิธีใช้โปรแกรมได้เลย</h3>
      <p>ผู้ช่วยอ่านค่าของแบบและผลวิเคราะห์จากโปรแกรม ลองเปลี่ยนขนาดเหล็กแล้วคำนวณจริงก่อนแนะนำ ค้นคู่มือให้ และเสนอการแก้แบบเป็นการ์ดให้กดใช้เอง —
        ผู้ช่วยเปลี่ยนแบบ บันทึก หรือรับรองแทนไม่ได้</p>
      <div class="ai-ex">${EXAMPLES.map(x => `<button class="btn ghost sm" data-ai="ex">${esc(x)}</button>`).join("")}</div>
      <p class="note">${esc(ADVICE_TXT)} · โปรแกรมไม่ได้ตรวจรอยเชื่อม สลัก น็อต ความล้า การโก่งเดาะ และแชสซีของรถ <a href="#" data-ai="help">อ่านเพิ่ม</a></p></div>`;
  }
  function foot() {
    const b = $("#aiSend"), t = $("#aiInput"), c = $("#aiCtx");
    if (!b) return;
    const ready = !!(st.info && st.info.configured);
    b.textContent = st.turn ? "หยุด" : "ส่ง";
    b.classList.toggle("ghost", !!st.turn);
    b.disabled = st.sending || (!st.turn && !ready);
    t.disabled = !ready;
    t.placeholder = ready ? "พิมพ์คำถาม… (Enter = ส่ง · Shift+Enter = ขึ้นบรรทัดใหม่)" : "ตั้งค่ากุญแจ API ก่อนจึงจะถามได้";
    const txt = ctxText() + (st.total && st.total.usd_known !== false && st.total.usd > 0 ? ` · บทสนทนานี้ใช้ไป${usd(st.total.usd)}` : "");
    if (c.textContent !== txt) c.textContent = txt;
  }

  /* ---------- ข้อความในบทสนทนา ---------- */
  const blank = q => ({ q, a: "", think: "", tools: [], notes: [], cards: [], stop: "", usage: null, live: false, phase: "", el: null });
  function mount(it) {
    const box = $("#aiMsgs");
    if (!box) return;
    const i = st.items.indexOf(it), d = document.createElement("div");
    d.className = "ai-turn";
    d.innerHTML = `${it.sep ? `<div class="ai-sep">${esc(it.sep)}</div>` : ""}<div class="ai-msg user"><div class="ai-bubble"></div></div>
      <div class="ai-msg bot" data-i="${i}"><div class="ai-steps"></div>
        <details class="ai-think" hidden><summary>แนวคิดของผู้ช่วย (สรุปโดยบริการ)</summary><div></div></details>
        <div class="ai-md"></div><div class="ai-cards"></div><div class="ai-notes"></div><div class="ai-meta"></div></div>`;
    $(".ai-bubble", d).textContent = it.q;
    box.appendChild(d);
    it.el = d;
    draw(it, "steps think md cards notes meta");
  }
  function draw(it, parts) {
    const el = it.el, i = st.items.indexOf(it);
    if (!el) return;
    const P = new Set(parts.split(" "));
    if (P.has("steps")) $(".ai-steps", el).innerHTML = it.tools.map(t =>
      `<div class="ai-step ${t.ok === true ? "ok" : t.ok === false ? "err" : "run"}">${t.ok === null || t.ok === undefined ? `<span class="spin"></span>` : `<i>${t.ok ? "✓" : "!"}</i>`}
        <span>${esc(t.label || t.name)}</span>${t.note || t.now ? `<em>${esc(t.ok === null || t.ok === undefined ? t.now || "" : t.note || "")}</em>` : ""}</div>`).join("");
    if (P.has("think")) {
      const th = $(".ai-think", el);
      th.hidden = !it.think.trim();
      $("div", th).textContent = it.think.trim();
    }
    if (P.has("md")) $(".ai-md", el).innerHTML = md(it.a);
    if (P.has("cards")) $(".ai-cards", el).innerHTML = it.cards.map((c, k) => cardHtml(c, i, k)).join("");
    if (P.has("notes")) $(".ai-notes", el).innerHTML = it.notes.map(n =>
      `<div class="${n.kind === "error" ? "failbar" : "infobar"}">${esc(n.d)}</div>`).join("");
    if (P.has("meta")) {
      const u = it.usage;
      const cost = u ? `${u.usd_known !== false && u.usd > 0 ? `${usd(u.usd)} · ` : ""}โทเคนเข้า ${n0(u.in + u.cache_read + u.cache_write)} ออก ${n0(u.out)}` : "";
      $(".ai-meta", el).innerHTML = it.live
        ? `<span class="spin"></span><span>${esc(it.phase || "กำลังส่งคำถาม…")}</span><button class="btn ghost sm" data-ai="stop">หยุด</button>`
        : `${it.stop && it.stop !== "end" ? `<span class="ai-ended">${esc(ENDED[it.stop] || it.stop)} — ผู้ช่วยจะไม่เห็นรอบนี้ในคำถามถัดไป</span>` : ""}
           ${cost ? `<span>${esc(cost)}</span>` : ""}${it.a.trim() ? `<button class="btn ghost sm" data-ai="copy" data-i="${i}">คัดลอกคำตอบ</button>` : ""}`;
    }
  }
  function cardHtml(c, i, k) {
    const side = x => x ? `<span class="tag ${TAG[x.status] || "info"}">${esc(x.label || "")}</span> ค่าความปลอดภัยต่ำสุด ${x.sf === null || x.sf === undefined ? "—" : Number(x.sf).toFixed(2)} · เหล็ก ${n0(x.steel_kg)} กก.` : "—";
    return `<div class="ai-card"><div class="ai-card-h"><b>ข้อเสนอแก้แบบ</b> ${esc(c.title || "")}</div>
      <div class="ai-scroll"><table><thead><tr><th>ค่าที่เปลี่ยน</th><th>เดิม</th><th>เสนอ</th></tr></thead><tbody>${
        (c.diff || []).map(d => `<tr><td>${esc(d.label || d.path)}</td><td>${esc(d.from)}</td><td><b>${esc(d.to)}</b></td></tr>`).join("")}</tbody></table></div>
      <div class="ai-card-r"><div><span>ก่อน</span> ${side(c.before)}</div><div><span>หลัง (โปรแกรมลองคำนวณแล้ว)</span> ${side(c.after)}</div></div>
      <div class="ai-card-b"><button class="btn sm" data-ai="apply" data-i="${i}" data-k="${k}">นำไปใช้กับแบบบนหน้าจอ…</button>
        <span class="note">แบบยังไม่ถูกเปลี่ยนจนกว่าจะกดและยืนยัน · ผลมาจากการคำนวณของโปรแกรมเทียบเกณฑ์ภายใน ไม่ใช่การรับรองแบบ</span></div></div>`;
  }
  function scroll(force) {
    const lg = $("#aiLog");
    if (lg && (force || lg.scrollHeight - lg.scrollTop - lg.clientHeight < 140)) lg.scrollTop = lg.scrollHeight;
  }
  function push(it) { st.items.push(it); intro(); mount(it); scroll(true); }

  /* ---------- รอบถาม–ตอบ ---------- */
  function consent() {
    return ask({ title: "ส่งคำถามไปยังบริการ Claude?",
      text: SENT_TXT + " — " + NOT_SENT_TXT + " · " + ADVICE_TXT + " · ค่าใช้จ่ายคิดตามปริมาณที่ใช้ในบัญชี Claude ของโรงงาน",
      buttons: [["", "ยกเลิก"], ["ok", "เข้าใจแล้ว ส่งได้", "primary"]] });
  }
  async function send(text) {
    const box = $("#aiInput");
    text = String(text === undefined ? (box ? box.value : "") : text).trim();
    if (!text || st.turn || st.sending) return false;
    if (!st.info || !st.info.configured) { settings(); return false; }
    if (store.get("ai.ok", "") !== "1") {
      if (await consent() !== "ok") return false;
      store.set("ai.ok", "1");
    }
    st.sending = true; foot();
    try {
      const r = await post("/api/ai/send", { text, conversation: st.conv || null, context: context() });
      const it = blank(text);
      if (r.restarted && st.items.length) it.sep = "บทสนทนาใหม่ — โปรแกรมถูกเปิดใหม่ ผู้ช่วยไม่เห็นข้อความด้านบนแล้ว";
      it.live = true;
      st.conv = r.conversation; store.set("ai.conv", st.conv);
      st.turn = r.turn; st.n = 0; st.live = it;
      if (box) box.value = "";
      push(it);
      pump();
      return true;
    } catch (e) {
      toast(e.message, 7000); log("ผู้ช่วย AI: " + e.message, "e");
      if (!e.net) refresh(true);
      return false;
    } finally { st.sending = false; foot(); renderRibbon(); }
  }
  function take(it, ev) {
    // เหตุการณ์จากเซิร์ฟเวอร์ → ส่วนของข้อความที่ต้องวาดใหม่
    const t = ev.t;
    if (t === "text") { it.a += ev.d; it.phase = "กำลังตอบ…"; return "md meta"; }
    if (t === "think") { it.think += ev.d; if (!it.a) it.phase = "กำลังคิด…"; return "think meta"; }
    if (t === "tool") { it.tools.push({ id: ev.id, name: ev.name, label: ev.label, ok: null, note: "", now: "" }); it.phase = "กำลังใช้เครื่องมือของโปรแกรม…"; return "steps meta"; }
    if (t === "tool_note") { const x = it.tools.find(k => k.id === ev.id); if (x) x.now = ev.d; return "steps"; }
    if (t === "tool_done") { const x = it.tools.find(k => k.id === ev.id); if (x) { x.ok = !!ev.ok; x.note = ev.note || ""; } it.phase = "กำลังคิดต่อ…"; return "steps meta"; }
    if (t === "card") { it.cards.push(ev.card); return "cards"; }
    if (t === "notice") { it.notes.push({ kind: "notice", d: ev.d }); return "notes"; }
    if (t === "error") { it.notes.push({ kind: "error", d: ev.d, code: ev.code }); return "notes"; }
    if (t === "retry") { it.a = it.a.slice(0, ev.keep || 0); return "md"; }
    if (t === "usage") { it.usage = ev.turn; st.total = ev.total; return ""; }
    if (t === "done") { it.stop = ev.stop; return ""; }
    return "";
  }
  async function pump() {
    if (st.pump) return;
    st.pump = true;
    let miss = 0;
    try {
      while (st.turn) {
        const it = st.live;
        let p;
        try { p = await get(`/api/ai/poll?id=${encodeURIComponent(st.turn)}&since=${st.n}`); miss = 0; }
        catch (e) {
          if (e.net && ++miss <= 12) { await sleep(Math.min(250 * miss, 2000)); continue; }
          it.notes.push({ kind: "error", d: e.net ? e.message : "ตามผลของรอบนี้ต่อไม่ได้ — " + e.message });
          it.stop = "error";
          p = { events: [], next: st.n, done: true };
        }
        const dirty = new Set();
        for (const ev of p.events) for (const x of take(it, ev).split(" ")) if (x) dirty.add(x);
        st.n = p.next;
        if (p.done) {
          it.live = false;
          for (const x of it.tools) if (x.ok === null) x.ok = false;      // เครื่องมือที่ค้างตอนหยุด
          st.turn = ""; st.live = null;
          draw(it, "steps think md cards notes meta");
          scroll(); foot(); renderRibbon();
          if (it.notes.some(n => n.code === "auth")) refresh(true);
          break;
        }
        if (dirty.size) { draw(it, [...dirty].join(" ")); scroll(); }
        await sleep(250);
      }
    } finally { st.pump = false; }
  }
  async function stop() {
    if (!st.turn) return;
    if (st.live) { st.live.phase = "กำลังหยุด…"; draw(st.live, "meta"); }
    try { await post("/api/ai/stop", { id: st.turn }); } catch (e) { toast(e.message, 5000); }
  }
  async function reset() {
    if (st.turn) { toast("ผู้ช่วยกำลังตอบอยู่ — กดหยุดก่อนเริ่มบทสนทนาใหม่", 4000); return; }
    const old = st.conv;
    st.conv = ""; store.set("ai.conv", ""); st.items = []; st.total = null;
    const box = $("#aiMsgs");
    if (box) box.innerHTML = "";
    intro(); foot();
    if (old) { try { await post("/api/ai/new", { conversation: old }); } catch (e) { /* ล้างฝั่งหน้าจอแล้ว ฝั่งโปรแกรมทิ้งเองเมื่อเต็ม */ } }
    const t = $("#aiInput");
    if (t && !t.disabled) t.focus();
  }
  async function copy(i) {
    const it = st.items[i];
    if (!it) return;
    try { await navigator.clipboard.writeText(it.a.trim()); toast("คัดลอกคำตอบแล้ว"); }
    catch (e) { toast("คัดลอกไม่ได้ — ลากเลือกข้อความแล้วกด Ctrl+C", 5000); }
  }

  /* ---------- การ์ดข้อเสนอ: ผู้ใช้กดเอง ยืนยันเอง แล้วโปรแกรมวิเคราะห์ใหม่ด้วยตัวคำนวณปกติ ---------- */
  function dialog(cls, html) {
    const d = document.createElement("dialog");
    d.className = "ask appr " + cls;
    d.innerHTML = html;
    document.body.appendChild(d);
    const done = () => { d.close(); d.remove(); };
    d.addEventListener("cancel", e => { e.preventDefault(); done(); });
    d.showModal();
    return { d, done };
  }
  async function apply(i, k, btn) {
    const it = st.items[i], c = it && it.cards[k];
    if (!c) return;
    const F = typeof FEA !== "undefined" ? FEA.st : null;
    if (!F || !F.spec) { toast("ไม่มีแบบบนหน้าจอให้ใส่ค่า", 5000); return; }
    if (F.busy || F.work) { toast("กำลังคำนวณอยู่ — รอให้เสร็จก่อน", 4000); return; }
    btn.disabled = true;
    let r;
    try { r = await post("/api/ai/apply", { spec: F.spec, changes: c.changes }); }
    catch (e) { toast(e.message, 8000); log("ผู้ช่วย AI: " + e.message, "e"); return; }
    finally { btn.disabled = false; }
    const { d, done } = dialog("ai-apply", `<h3>ใช้ค่าที่ผู้ช่วย AI เสนอ?</h3>
      <div class="ai-scroll"><table><thead><tr><th>ค่าที่เปลี่ยน</th><th>ตอนนี้</th><th>จะเป็น</th></tr></thead><tbody>${
        r.changes.map(x => `<tr><td>${esc(x.label)}</td><td>${esc(x.from)}</td><td><b>${esc(x.to)}</b></td></tr>`).join("")}</tbody></table></div>
      <p class="note">โปรแกรมจะใส่ค่าลงในแบบบนหน้าจอแล้ววิเคราะห์ใหม่ทันที (ยังไม่บันทึกลงทะเบียน) — ผลตัดสินมาจากการวิเคราะห์ครั้งใหม่นั้น ไม่ใช่จากคำตอบของผู้ช่วย
        และยังต้องให้วิศวกรตรวจก่อนสั่งผลิต</p>
      <div class="ask-btns"><button class="btn ghost" data-v="">ยกเลิก</button><button class="btn" data-v="ok">ใช้ค่านี้และวิเคราะห์ใหม่</button></div>`);
    $$("button", d).forEach(b => b.onclick = () => {
      done();
      if (b.dataset.v !== "ok") return;
      if (!FEA.applySpec(r.spec, "ใช้ค่าที่ผู้ช่วย AI เสนอแล้ว (" + r.changes.map(x => x.label).join(" · ") + ") กำลังวิเคราะห์ใหม่")) return;
      it.notes.push({ kind: "notice", d: "กดใช้ข้อเสนอ “" + (c.title || "") + "” แล้ว — ดูผลวิเคราะห์ใหม่ที่แท็บโครงสร้าง FEA" });
      draw(it, "notes");
    });
  }

  /* ---------- ตั้งค่า: กุญแจ API · รุ่นโมเดล · ระดับการคิด ---------- */
  async function settings() {
    if ($("dialog.ai-set")) return;
    try { st.info = await get("/api/ai/status"); st.at = Date.now(); } catch (e) { toast(e.message, 6000); return; }
    const i = st.info;
    const { d, done } = dialog("ai-set", `<h3>ตั้งค่าผู้ช่วย AI</h3>
      <p class="ai-src" data-s="src"></p>
      <label class="appr-f">กุญแจ API ของ Claude (API key)
        <input type="password" data-k="key" autocomplete="off" spellcheck="false" placeholder="วางกุญแจที่นี่ (เว้นว่าง = ใช้ของเดิม)"></label>
      <label class="appr-f">รุ่นโมเดล
        <select data-k="model">${(i.models || []).map(m => `<option value="${esc(m.id)}" ${m.id === i.model ? "selected" : ""}>${esc(m.name)} — ${esc(m.note)} (${m.price[0]} / ${m.price[1]} ดอลลาร์ต่อล้านโทเคน เข้า/ออก)</option>`).join("")}</select></label>
      <label class="appr-f">ระดับการคิด
        <select data-k="effort">${(i.efforts || []).map(x => `<option value="${esc(x)}" ${x === i.effort ? "selected" : ""}>${esc(EFFORT[x] || x)}</option>`).join("")}</select></label>
      <p class="appr-err" data-s="err" hidden></p>
      <p class="infobar ok" data-s="ok" hidden></p>
      <p class="note">กุญแจเก็บในโฟลเดอร์ข้อมูลของเครื่องนี้เท่านั้น (บน Windows เข้ารหัสด้วยบัญชีผู้ใช้ของเครื่อง) ไม่อยู่ในฐานข้อมูล ไม่อยู่ในไฟล์สำรอง และโปรแกรมไม่แสดงกุญแจกลับมาอีก ·
        เปลี่ยนกุญแจหรือรุ่นโมเดล = เริ่มบทสนทนาใหม่ · รุ่น Fable 5.2 และ Opus 5.6 ใช้ไม่ได้กับบัญชีที่ตั้งไม่เก็บข้อมูลเลย (zero data retention) ·
        ถ้ารุ่นที่เลือกไม่ตอบคำขอ บริการจะสลับไปรุ่นสำรองให้และโปรแกรมจะแจ้งไว้ใต้คำตอบ</p>
      <div class="ask-btns"><button class="btn ghost" data-v="clear">ลบกุญแจ</button><button class="btn ghost" data-v="test">ทดสอบการเชื่อมต่อ</button>
        <button class="btn ghost" data-v="">ปิด</button><button class="btn" data-v="save">บันทึก</button></div>`);
    const q = s => $(`[data-s="${s}"]`, d), v = k => $(`[data-k="${k}"]`, d).value;
    const paint = () => {
      const x = st.info;
      q("src").textContent = !x.sdk ? "โปรแกรมชุดนี้ยังไม่มีส่วนเชื่อมต่อ Claude (แพ็กเกจ anthropic)"
        : x.source === "file" ? `${SRC.file} (ลงท้าย …${x.key_tail})`
        : x.source ? SRC[x.source] : x.key_stored && !x.key_readable ? "มีกุญแจที่บันทึกไว้แต่อ่านไม่ได้บนเครื่อง/บัญชีผู้ใช้นี้ — วางกุญแจใหม่" : "ยังไม่มีกุญแจ";
      $('[data-v="clear"]', d).disabled = !x.key_stored;
      $('[data-v="test"]', d).disabled = !x.sdk || !(x.configured || v("key").trim());     // วางกุญแจแล้วกดทดสอบได้เลย (บันทึกให้ก่อน)
    };
    const say = (ok, msg) => { q("err").hidden = ok || !msg; q("ok").hidden = !ok || !msg; (ok ? q("ok") : q("err")).textContent = msg || ""; };
    const lock = on => $$("button", d).forEach(b => { b.disabled = on; });
    const after = r => {
      st.info = r; st.at = Date.now();
      if (r.restarted && (st.items.length || st.conv)) { st.conv = ""; store.set("ai.conv", ""); st.items = []; st.total = null; const m = $("#aiMsgs"); if (m) m.innerHTML = ""; }
      head(); intro(); foot(); renderRibbon();
    };
    const save = async () => {
      const body = { model: v("model"), effort: v("effort") }, key = v("key").trim();
      if (key) body.key = key;
      const r = await post("/api/ai/settings", body);
      $('[data-k="key"]', d).value = "";
      after(r);
    };
    paint();
    $('[data-k="key"]', d).oninput = paint;
    $$("button", d).forEach(b => b.onclick = async () => {
      const a = b.dataset.v;
      if (!a) { done(); return; }
      if (st.turn) { say(false, "ผู้ช่วยกำลังตอบอยู่ — รอให้จบหรือกดหยุดก่อน"); return; }
      say(true, ""); lock(true);
      try {
        if (a === "clear") { after(await post("/api/ai/settings", { clear_key: true })); say(true, "ลบกุญแจออกจากเครื่องนี้แล้ว"); }
        else if (a === "save") { await save(); if (st.info.configured) { done(); toast("บันทึกการตั้งค่าผู้ช่วย AI แล้ว"); return; } say(false, "บันทึกแล้ว แต่ยังไม่มีกุญแจ — วางกุญแจ API แล้วกดบันทึกอีกครั้ง"); }
        else if (a === "test") {
          if (v("key").trim() || v("model") !== st.info.model) await save();
          const r = await post("/api/ai/test", {});
          say(true, `เชื่อมต่อได้ — บัญชีนี้ใช้รุ่น ${r.name || r.model} ได้`);
        }
      } catch (e) { say(false, e.message); }
      finally { lock(false); paint(); }
    });
  }

  /* ---------- เปิดแท็บ / สถานะ ---------- */
  async function refresh(force) {
    if (!force && Date.now() - st.at < 20000) return;
    st.at = Date.now();
    try { st.info = await get("/api/ai/status"); } catch (e) { return; }
    head(); intro(); foot();
    if (st.first) {
      st.first = false;
      const id = store.get("ai.conv", "");
      if (id && !st.items.length && !st.turn) await restore(id);
      const t = $("#aiInput");
      if (t && !t.disabled && typeof activeDoc !== "undefined" && activeDoc === "ai") t.focus();
    }
  }
  async function restore(id) {
    let c;
    try { c = await get(`/api/ai/conversation?id=${encodeURIComponent(id)}`); } catch (e) { return; }
    if (!c || !c.found) { store.set("ai.conv", ""); return; }
    st.conv = c.id; st.total = c.usage || null;
    for (const e of c.log || []) {
      const it = blank(e.q);
      Object.assign(it, { a: e.a || "", think: e.think || "", tools: e.tools || [], notes: e.notes || [], cards: e.cards || [], stop: e.stop || "", usage: e.usage || null });
      st.items.push(it);
    }
    if (c.turn) {
      const it = blank(c.pending_q || "");
      it.live = true;
      st.items.push(it);
      st.turn = c.turn; st.n = 0; st.live = it;
    }
    const box = $("#aiMsgs");
    if (box) { box.innerHTML = ""; for (const it of st.items) mount(it); }
    intro(); foot(); scroll(true);
    if (st.turn) pump();
  }
  function show(el) {
    if (st.el !== el || !el.firstChild) build(el);
    foot();
    refresh(false);
  }
  const open = () => openDoc("ai");

  const ribbon = {
    label: "ผู้ช่วย AI", groups: [
      { name: "สนทนา", btns: [
        { label: "บทสนทนาใหม่", icon: "add", ic: "green", tip: "ล้างหน้าจอและเริ่มบทสนทนาใหม่ — ผู้ช่วยจะไม่เห็นข้อความเดิม", run: () => { open(); return reset(); } },
        { label: "หยุดคำตอบ", icon: "power", ic: "red", tip: "หยุดคำตอบที่กำลังมา (รอบที่หยุดไม่ถูกใช้ต่อในบทสนทนา)", run: () => stop() },
      ] },
      { name: "ตั้งค่า", btns: [
        { label: "กุญแจและรุ่นโมเดล", icon: "plug", ic: "blue", tip: "กุญแจ API ของ Claude · รุ่นโมเดล · ระดับการคิด · ทดสอบการเชื่อมต่อ", run: () => { open(); return settings(); } },
      ] },
      { name: "ช่วยเหลือ", btns: [
        { label: "วิธีใช้ผู้ช่วย AI", icon: "help", ic: "steel", tip: "ผู้ช่วยทำอะไรได้ ทำอะไรไม่ได้ และข้อมูลอะไรถูกส่งออกจากเครื่อง", run: () => openHelp("ai") },
        { label: "กลับไปหน้าแบบ", icon: "stress", tip: "กลับไปแท็บโครงสร้าง FEA", run: () => openDoc("fea") },
      ] },
    ],
  };
  return { ribbon, show, open, send, stop, reset, settings, st, _md: md };
})();
