// ทดสอบหน้าจอจริงในเบราว์เซอร์ กับโปรแกรมที่เปิดอยู่ (ใช้ใน CI บน Windows กับ RRS_CAE.exe ที่ติดตั้งแล้ว และ Microsoft Edge)
// ใช้: node ui_smoke.js <url> <โฟลเดอร์เก็บภาพ> [ช่องเบราว์เซอร์ เช่น msedge]
// ต้องมี playwright หรือ playwright-core ใน NODE_PATH · ไม่แก้ข้อมูลที่บันทึกไว้ (ไม่กดบันทึกแบบ · รายการทดสอบที่บันทึกเข้าคลังชุดยก/กระบอกถูกลบออกตอนจบ)
let pw;
try { pw = require('playwright'); } catch (e) { pw = require('playwright-core'); }
const fs = require('fs');
const [url, out, channel] = process.argv.slice(2);
(async () => {
  fs.mkdirSync(out, { recursive: true });
  const b = await pw.chromium.launch(channel ? { channel } : {});
  let n = 0, bad = 0; const errs = [];
  const ok = (t, c, d = '') => { n++; if (!c) bad++; console.log(`  ${c ? 'ok  ' : 'FAIL'} ${t} ${d === '' ? '' : JSON.stringify(d)}`); };
  const ctx = await b.newContext({ viewport: { width: 1440, height: 1000 } });
  const p = await ctx.newPage();
  p.on('pageerror', e => errs.push('PAGE ' + e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push('CON ' + m.text()); });
  console.log(`เบราว์เซอร์: ${b.version()} · ${await p.evaluate(() => navigator.userAgent)}`);
  await p.goto(url); await p.waitForTimeout(2000);
  const idle = async () => { await p.waitForTimeout(500); await p.waitForFunction(() => !FEA.st.busy && !FEA.st.work, null, { timeout: 600000 }); await p.waitForTimeout(1200); };
  const state = await p.evaluate(() => fetch('/api/state').then(r => r.json()));
  ok('เปิดหน้าโปรแกรมได้ และหน้าจอแสดงรุ่นเดียวกับตัวโปรแกรม', !!state.version && (await p.locator('body').innerText()).includes(state.version), state.version);
  await p.screenshot({ path: `${out}/1_home.png` });
  // รุ่น 2.72: แท็บ "พื้นกระบะ" (ภาพแผ่นพื้นของส่วน Simulation) ไม่เปิดค้างไว้ · ปิดแท็บหมด = หน้าว่าง · กลับแท็บโครงสร้าง FEA แล้วปิดเอง
  {
    await p.waitForSelector('#docTabs .dtab[data-doc="fea"]', { timeout: 30000 });
    const dS = () => p.evaluate(() => {
      const vis = el => !!el && !el.hidden && getComputedStyle(el).display !== 'none' && el.getBoundingClientRect().width > 0;
      const cv = document.querySelector('#vpCanvas'); let ink = 0;
      try { const px = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data; for (let i = 3; i < px.length; i += 4 * 97) if (px[i]) ink++; } catch (e) { ink = -1; }
      return { tabs: [...document.querySelectorAll('#docTabs .dtab')].map(x => x.dataset.doc).join(),
        act: (document.querySelector('#docTabs .dtab[aria-selected="true"]') || { dataset: {} }).dataset.doc || '',
        blank: document.querySelector('#viewport').classList.contains('blank'), ink,
        over: ['#hud', '#legend', '#resultBox', '#vpNote'].filter(q => vis(document.querySelector(q))).join(),
        x3d: !!document.querySelector('#docTabs .dtab[data-doc="3d"] [data-close]'),
        mgr: (document.querySelector('#manager .mgr-tabs [data-mt="study"]') || {}).textContent || '' };
    });
    const rt = async k => { await p.click(`#ribbonTabs [data-rt="${k}"]`); await p.waitForTimeout(500); };
    const t0 = await dS();
    ok('รุ่น 2.72: เปิดโปรแกรมมาไม่มีแท็บ "พื้นกระบะ" (มีแต่แท็บโครงสร้าง FEA)', t0.tabs === 'fea' && t0.act === 'fea', t0);
    await p.click('#docTabs .dtab[data-doc="fea"] [data-close]'); await p.waitForTimeout(400);
    const t1 = await dS();
    ok('รุ่น 2.72: ปิดแท็บหมดเป็นหน้าว่าง — ไม่มีภาพพื้นกระบะ แถบสี หรือกล่องผล และแผงซ้ายยังเป็นของงาน FEA',
      t1.tabs === '' && t1.blank && t1.ink === 0 && t1.over === '' && t1.mgr === 'แบบที่วิเคราะห์', t1);
    await rt('sim');
    const t2 = await dS();
    ok('รุ่น 2.72: แท็บ Simulation เปิดภาพพื้นกระบะเป็นแท็บที่ปิดได้', t2.tabs === '3d' && t2.act === '3d' && !t2.blank && t2.ink > 0 && t2.x3d && t2.over.includes('#legend'), t2);
    await rt('fea');
    const t3 = await dS();
    ok('รุ่น 2.72: กลับแท็บโครงสร้าง FEA แล้วแท็บ "พื้นกระบะ" ปิดเอง เปิดหน้างาน FEA กลับมา', t3.tabs === 'fea' && t3.act === 'fea' && t3.mgr === 'แบบที่วิเคราะห์', t3);
  }
  const d = p.locator('#advDlg');
  // หางลาก: วิเคราะห์ แล้วใช้ผู้ช่วยความแข็งแรงทั้งสองแบบ
  await p.click('.rbtn:has-text("หางลาก")'); await p.waitForTimeout(900);
  await p.fill('#cmdBody [data-p="mesh"]', '120'); await p.click('#cmdOk'); await idle();
  const r0 = await p.evaluate(() => ({ status: FEA.st.res.status, cases: FEA.st.res.cases.length, ball: FEA.st.res.rules.filter(q => String(q.key).startsWith('ball_')).map(q => q.label) }));
  ok('วิเคราะห์หางลากได้ผลในหน้าจอ · แถวแรงกดลูกบอลใช้ป้าย "ข้อกำหนดการลาก"', r0.cases > 0 && r0.ball.length === 3 && r0.ball.every(x => x === 'ข้อกำหนดการลาก'), r0);
  ok('ภาพโมเดล 3 มิติวาดขึ้น (ผืนภาพไม่ว่าง)', await p.evaluate(() => { const c = [...document.querySelectorAll('canvas')].find(x => x.width > 300 && x.offsetParent); if (!c) return false; const g = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; const s = new Set(); for (let i = 0; i < g.length; i += 4 * 97) s.add(`${g[i]},${g[i + 1]},${g[i + 2]}`); return s.size > 8; }));
  // รุ่น 2.33: ปุ่มขยายภาพเต็มจอ (ซ่อนส่วนอื่นของหน้า) และแถบสีแคบที่มุมล่างซ้าย
  const vw = () => p.evaluate(() => { const q = s => { const e = document.querySelector(s); return e ? Math.round(e.getBoundingClientRect().width) : 0; };
    return { max: !!document.querySelector('.fea-view.max'), view: q('.fea-view'), page: q('#docPage'), legend: q('#feaLegend'), ans: q('.fea-ans') }; });
  const v0 = await vw();
  await p.click('[data-fea-max]'); await p.waitForTimeout(1500);
  const v1 = await vw();
  await p.click('[data-fea-max]'); await p.waitForFunction(() => !document.fullscreenElement, null, { timeout: 15000 }).catch(() => { }); await p.waitForTimeout(1500);
  const v2 = await vw();
  ok('ปุ่ม "ขยายเต็มจอ" ขยายภาพ 3 มิติเต็มพื้นที่แล้วย่อกลับได้ · แถบสีกว้างไม่เกิน 300 px', !v0.max && v1.max && v1.view > v0.view + 100 && v1.view >= v1.page - 2 && v1.ans === 0
    && !v2.max && Math.abs(v2.view - v0.view) <= 2 && v2.ans > 0 && v0.legend > 0 && v0.legend <= 300, JSON.stringify([v0, v1, v2]));
  // รุ่น 2.34–2.35: ภาพ 3 มิติอยู่ชิดขอบบนของหน้า เคียงข้างคำตอบ เห็นทั้งภาพโดยไม่ต้องเลื่อน — จอเตี้ย (1366×768) พับรายการชิ้นส่วนไว้ · จอสูง (1920×1080) กางไว้
  const lay = () => p.evaluate(() => { const pg = document.querySelector('#docPage').getBoundingClientRect(), vw = document.querySelector('.fea-view').getBoundingClientRect(), cv = document.querySelector('#feaCanvas').getBoundingClientRect();
    return { side: !!document.querySelector('.fea-top.side'), inPage: vw.top >= pg.top - 1 && vw.bottom <= pg.bottom + 1, canvasH: Math.round(cv.height), chips: !!document.querySelector('.fea-bar.chips'), tog: !!document.querySelector('[data-fea-chips]') }; });
  await p.setViewportSize({ width: 1366, height: 768 }); await p.waitForTimeout(1500);
  const l1 = await lay();
  if (l1.tog) { await p.click('[data-fea-chips]'); await p.waitForTimeout(800); }
  const l2 = await lay();
  if (l2.tog) { await p.click('[data-fea-chips]'); await p.waitForTimeout(800); }
  await p.setViewportSize({ width: 1920, height: 1080 }); await p.waitForTimeout(1500);
  const l3 = await lay();
  await p.setViewportSize({ width: 1440, height: 1000 }); await p.waitForTimeout(1500);
  ok('จอ 1366×768: ภาพ 3 มิติอยู่ในจอทั้งภาพ สูงอย่างน้อย 220 px รายการชิ้นส่วนพับไว้และกางได้ · จอ 1920×1080: จัดหน้าแบบเดียวกัน ภาพสูงกว่า รายการชิ้นส่วนกางไว้',
    l1.side && l1.inPage && l1.canvasH >= 220 && !l1.chips && l1.tog && l2.chips && l3.side && l3.inPage && l3.canvasH > l1.canvasH + 100 && l3.chips && !l3.tog, JSON.stringify([l1, l2, l3]));
  await p.screenshot({ path: `${out}/2_trailer.png` });
  const b1 = await p.locator('.assist [data-fea="advs"]').innerText(), b2 = await p.locator('.assist [data-fea="advsb"]').innerText();
  ok('หางลาก: ผู้ช่วยความแข็งแรงมีสองปุ่ม "ย้ายชุดเพลาได้" และ "คงชุดเพลา"', b1.includes('ย้ายชุดเพลาได้') && b2.includes('คงชุดเพลา'), [b1, b2]);
  await p.click('.assist [data-fea="advsb"]'); await idle();
  const a = await p.evaluate(() => ({ ball: FEA.st.adv.ball, focus: FEA.st.adv.focus, parts: FEA.st.adv.changes.map(c => c.part), items: FEA.st.adv.items.map(x => x.what) }));
  const wi = d.locator('[data-adv-winfo]');
  ok('แบบคงชุดเพลา: ไม่ย้ายชุดเพลา รายการตรวจไม่มีแรงกดลูกบอล', a.focus === 'strength' && a.ball === 'info' && !a.parts.some(x => x.includes('เพลา')) && !a.items.some(x => x.includes('ลูกบอล')), a.parts);
  ok('แบบคงชุดเพลา: ตารางข้อมูลมีน้ำหนัก 4 แถวและแรงกดลูกบอล 3 แถว ไม่มีป้ายผ่าน/ไม่ผ่าน และบอกว่าคงตำแหน่งชุดเพลา',
    await wi.locator('tbody tr').count() === 7 && await wi.locator('.tag').count() === 0 && (await wi.locator('[data-winfo-axle]').innerText()).includes('คงตำแหน่งชุดเพลา'));
  await wi.scrollIntoViewIfNeeded(); await p.waitForTimeout(300); await p.screenshot({ path: `${out}/3_keep_axle.png` });
  await p.evaluate(() => { const x = document.querySelector('#advDlg:not([hidden]) [data-dlg="close"]'); if (x) x.click(); });
  await p.waitForTimeout(400);
  await p.click('.assist [data-fea="advs"]'); await idle();
  const a1 = await p.evaluate(() => ({ ball: FEA.st.adv.ball, parts: FEA.st.adv.changes.map(c => c.part), st: FEA.st.adv.after.status, n: FEA.st.adv.changes.length }));
  ok('แบบย้ายชุดเพลาได้: ย้ายชุดเพลา และความแข็งแรงไม่มีข้อไม่ผ่าน', a1.ball === 'fix' && a1.parts.some(x => x.includes('เพลา')) && a1.st !== 'fail', a1);
  ok('หน้าต่างผู้ช่วยแสดงทางแก้ครบทุกข้อ และตารางน้ำหนักแบบข้อมูล 4 แถว', await d.locator('.fx-h').count() >= a1.n && await d.locator('[data-adv-winfo] tbody tr').count() === 4,
    await d.locator('.fx-h').count());
  await p.screenshot({ path: `${out}/4_move_axle.png` });
  // รุ่น 2.74: กด "หมุนดูในภาพ 3 มิติ" แล้วหน้าต่างผู้ช่วยไม่ปิด — ย่อไปอยู่ข้างภาพ เนื้อหาอยู่ครบ ภาพ 3 มิติกดได้ · ปิดเมื่อกดปิดเอง
  {
    const dS = () => p.evaluate(() => {
      const w = document.querySelector('#advDlg'), box = w.querySelector('.dlg'), cv = document.querySelector('#feaCanvas');
      const r = box.getBoundingClientRect(), c = cv ? cv.getBoundingClientRect() : null, at = c ? document.elementFromPoint(c.left + c.width / 2, c.top + c.height / 2) : null;
      const btn = box.querySelector('[data-dlg="side"]');
      return { open: !w.hidden && getComputedStyle(w).display !== 'none' && r.width > 0, side: w.classList.contains('side'), away: w.classList.contains('away'), w: Math.round(r.width),
        over: c ? Math.round(Math.max(0, Math.min(r.right, c.right) - Math.max(r.left, c.left))) : -1, free: !!at && !at.closest('#advDlg'), boxes: box.querySelectorAll('[data-fx-box]:not([hidden])').length,
        btn: btn ? btn.textContent : '', modal: box.getAttribute('aria-modal'), pick: !!FEA.st.view.pick, dlg: !!FEA.st.dlg };
    });
    const g0 = await dS();
    await d.locator('[data-fx-loc]').first().click(); await p.waitForTimeout(1200);
    await d.locator('[data-fx-goto]').first().click(); await p.waitForTimeout(1200);
    const g1 = await dS();
    await d.locator('[data-dlg="side"]').click(); await p.waitForTimeout(400);
    const g2 = await dS();
    await d.locator('[data-dlg-pick]').first().click(); await p.waitForTimeout(1200);
    const g3 = await dS();
    ok('รุ่น 2.74: กด "หมุนดูในภาพ 3 มิติ" / "ดูบนภาพ" แล้วหน้าต่างผู้ช่วยไม่ปิด — ย่อไปอยู่ข้างภาพ ไม่บังภาพ 3 มิติ ภาพตำแหน่งที่กางไว้ยังอยู่ · ปุ่ม "ขยายเต็ม" กลับเป็นหน้าต่างเต็ม',
      g0.open && !g0.side && g0.btn === 'ย่อไว้ข้างภาพ' && g0.modal === 'true'
      && g1.open && g1.side && g1.dlg && g1.over === 0 && g1.free && g1.boxes === 1 && g1.pick && g1.btn === 'ขยายเต็ม' && g1.modal === 'false' && g1.w < g0.w
      && g2.open && !g2.side && g2.boxes === 1 && g2.w === g0.w && g3.open && g3.side && g3.free, JSON.stringify([g0, g1, g2, g3]));
    await p.evaluate(() => openDoc('help')); await p.waitForTimeout(500);
    const g4 = await p.evaluate(() => { const w = document.querySelector('#advDlg'); return { shown: getComputedStyle(w).display !== 'none', away: w.classList.contains('away'), dlg: !!FEA.st.dlg }; });
    await p.evaluate(() => openDoc('fea')); await p.waitForTimeout(700);
    const g5 = await dS();
    await d.locator('[data-dlg="side"]').click(); await p.waitForTimeout(400);
    const g6 = await dS();
    ok('รุ่น 2.74: หน้าต่างผู้ช่วยที่ย่อไว้ ซ่อนชั่วคราวเมื่อเปิดหน้าอื่น กลับหน้าโครงสร้าง FEA แล้วแสดงต่อ (ไม่ได้ปิด) และขยายกลับได้',
      !g4.shown && g4.away && g4.dlg && g5.open && g5.side && !g5.away && g5.dlg && g6.open && !g6.side, JSON.stringify([g4, g5, g6]));
  }
  await d.locator('[data-dlg="apply"]').click(); await idle();
  const r = await p.evaluate(() => ({ struct: FEA.st.res.cases.flatMap(c => c.advisory ? [] : c.checks).filter(k => k.status === 'fail').length, ball: FEA.st.res.rules.filter(q => String(q.key).startsWith('ball_')).map(q => q.status) }));
  ok('กด "ใช้แบบที่แก้แล้ว": วิเคราะห์ใหม่แล้วความแข็งแรงไม่มีข้อไม่ผ่าน แรงกดลูกบอลผ่านทุกกรณี', r.struct === 0 && r.ball.length === 3 && r.ball.every(x => x !== 'fail'), r);
  await p.screenshot({ path: `${out}/5_applied.png` });
  // รุ่น 2.36: ฟอร์มกระบะดั้มพ์ — คานขวางเฉพาะตัว กระดูกพื้นตามยาว ชุดยกแบบกรรไกร
  await p.click('.rbtn:has-text("กระบะดั้มพ์")'); await p.waitForTimeout(700);
  const drop = p.locator('dialog.ask [data-v="drop"]');
  if (await drop.count()) { await drop.click(); await p.waitForTimeout(900); }
  await p.waitForSelector('#cmdBody [data-ribs]', { state: 'attached', timeout: 15000 });
  await p.evaluate(() => document.querySelectorAll('#cmdBody [data-ribs], #cmdBody [data-p="lift.type"]').forEach(e => { const q = e.closest('details'); if (q) q.open = true; }));
  await p.fill('#cmdBody [data-p="mesh"]', '150');
  await p.fill('#cmdBody [data-ribs]', 'box 50x25x2.3  0  0  2400');
  await p.fill('#cmdBody [data-more]', '700  box 50x25x2.3  ทแยง');
  await p.click('#cmdOk'); await p.waitForTimeout(900);
  ok('ฟอร์มดั้มพ์: ช่วงของคานขวางเฉพาะตัวที่พิมพ์ผิดถูกแจ้งที่ช่อง ไม่ส่งไปคำนวณ',
    (await p.locator('#cmdBody .fld-err').allInnerTexts()).join(' ').includes('ไม่รู้จักช่วง'));
  await p.fill('#cmdBody [data-more]', '700  box 50x25x2.3  ยื่น');
  await p.selectOption('#cmdBody [data-p="lift.type"]', 'scissor');
  await p.click('#cmdOk'); await idle();
  const dm = await p.evaluate(() => ({ kind: FEA.st.res.kind, groups: FEA.st.res.mass.groups.map(g => g.group), ribs: (FEA.st.spec.ribs || []).length,
    more: ((FEA.st.spec.cross || {}).more || []).map(q => q.span), rule: FEA.st.res.rules.filter(q => String(q.key).startsWith('cyl_')).map(q => q.what) }));
  ok('ฟอร์มดั้มพ์: กระดูกพื้นตามยาวและคานยื่นเข้าโมเดล · ชุดยกแบบกรรไกรเทียบแรงยกที่จุดยก',
    dm.kind === 'dump' && dm.groups.includes('rib') && dm.ribs === 1 && dm.more.join() === 'out' && dm.rule.length === 2 && dm.rule.every(w => w.includes('จุดยก')), dm);
  await p.screenshot({ path: `${out}/6_dump.png` });
  // รุ่น 2.37/2.42: ของหนักวางตามตำแหน่งของกระบะดั้มพ์ — กรอกทีละชิ้นเป็นช่องมีป้ายชื่อ + ภาพมองจากด้านบนที่ลากย้ายได้
  await p.click('[data-fea="edit"]'); await p.waitForTimeout(1200);
  await p.waitForSelector('#cmdBody [data-pal-ed]', { state: 'attached', timeout: 15000 });
  await p.evaluate(() => { const q = document.querySelector('#cmdBody [data-pal-ed]').closest('details'); if (q) q.open = true; });
  const palIn = (i, k) => p.locator('#cmdBody [data-pal-row]').nth(i).locator(`[data-pal="${k}"]`);
  const palSet = async (i, vals) => { for (const [k, v] of Object.entries(vals)) await palIn(i, k).fill(String(v)); };
  await p.click('#cmdBody [data-pal-add]');
  const pa = await p.evaluate(() => { const ed = document.querySelector('#cmdBody [data-pal-ed]'), r = ed.querySelector('[data-pal-row]'), g = k => r.querySelector(`[data-pal="${k}"]`).value;
    return { rows: ed.querySelectorAll('[data-pal-row]').length, kg: g('kg'), x: +g('x'), a: +g('a'), b: +g('b'), y: g('y'), L: FEA.st.spec.L,
      drawn: ed.querySelectorAll('[data-pal-svg] [data-i]').length, focus: document.activeElement === r.querySelector('[data-pal="kg"]') }; });
  ok('ฟอร์มดั้มพ์: กด "+ เพิ่ม" ได้ชิ้นใหม่วางกลางพื้นพร้อมขนาดตั้งต้น เหลือกรอกน้ำหนัก และขึ้นในภาพมองจากด้านบนทันที',
    pa.rows === 1 && pa.kg === '' && Math.abs(pa.x - pa.L / 2) <= 1 && pa.a > 0 && pa.b > 0 && pa.y === '0' && pa.drawn === 1 && pa.focus, pa);
  await p.click('#cmdBody [data-pal-add]');
  await palSet(0, { kg: 600, x: 900, a: 1200, b: '' });
  await palSet(1, { kg: 300, x: 2000, a: 500, b: 500, y: 400 });
  await p.click('#cmdOk'); await p.waitForTimeout(900);
  const pe1 = (await p.locator('#cmdBody .fld-err').allInnerTexts()).join(' ');
  ok('ฟอร์มดั้มพ์: รายการของหนักที่ใส่ค่าไม่ครบถูกแจ้งที่ช่องของชิ้นนั้น ไม่ส่งไปคำนวณ', pe1.includes('ชิ้นที่ 1') && pe1.includes('ความกว้าง'), pe1);
  await palSet(0, { b: 800 });
  // ลากกรอบของชิ้นที่ 2 ในภาพไปทางหน้า → ช่อง "ศูนย์ห่างจากขอบหน้า" เปลี่ยนตาม (ปัดทีละ 10 มม.)
  await p.locator('#cmdBody [data-pal-svg]').scrollIntoViewIfNeeded(); await p.waitForTimeout(200);
  const bx = await p.locator('#cmdBody [data-pal-svg] [data-i="1"] rect').boundingBox();
  await p.mouse.move(bx.x + bx.width / 2, bx.y + bx.height / 2); await p.mouse.down();
  await p.mouse.move(bx.x + bx.width / 2 - 25, bx.y + bx.height / 2, { steps: 4 }); await p.mouse.up();
  const dragX = +(await palIn(1, 'x').inputValue()), dragY = +(await palIn(1, 'y').inputValue());
  ok('ฟอร์มดั้มพ์: ลากกรอบในภาพมองจากด้านบน = ย้ายตำแหน่งของชิ้นนั้น ค่าในช่องเปลี่ยนตาม', dragX < 2000 && dragX > 500 && dragX % 10 === 0 && Math.abs(dragY - 400) <= 20, { dragX, dragY });
  await palSet(1, { x: 2000, y: 2000 });
  const outN = await p.locator('#cmdBody [data-pal-svg] .pal-it.out').count();
  await p.click('#cmdOk'); await p.waitForTimeout(900);
  const pe2 = (await p.locator('#cmdBody .fld-err').allInnerTexts()).join(' ');
  ok('ฟอร์มดั้มพ์: ของหนักที่วางเกินพื้นเป็นกรอบแดงในภาพ และถูกแจ้งที่ช่อง ไม่ส่งไปคำนวณ', outN === 1 && pe2.includes('ชิ้นที่ 2') && pe2.includes('วางเกินพื้น'), { outN, pe2 });
  await palSet(1, { y: 400 });
  await p.screenshot({ path: `${out}/7_dump_heavy_form.png` });
  await p.click('#cmdOk'); await idle();
  const hv = await p.evaluate(() => ({ keys: FEA.st.res.cases.map(c => c.key), pal: FEA.st.spec.pallets,
    title: (FEA.st.res.cases.find(c => c.key === 'pallet_road') || {}).title || '', rule: FEA.st.res.rules.some(q => q.key === 'cyl_pallet_lift'),
    patch: FEA.st.res.mesh.patches.filter(q => q.name.startsWith('pallet')).length, view: FEA.st.view.case }));
  ok('ฟอร์มดั้มพ์: ของหนักตามตำแหน่ง 2 ชิ้น → มีกรณีวิ่งบนถนนและเริ่มยกของหนัก · ค่าเยื้องตามขวางเก็บในแบบ',
    hv.keys.includes('pallet_road') && hv.keys.includes('pallet_lift') && hv.title.includes('2 ชิ้น') && hv.rule && hv.patch === 2
    && hv.pal.length === 2 && hv.pal[1].y === 400 && hv.pal[0].y === undefined, hv);
  ok('ฟอร์มดั้มพ์: แก้รายการของหนักแล้ววิเคราะห์ → ภาพ 3 มิติเปิดกรณีของหนักตามตำแหน่งให้เอง (เห็นว่าของวางตรงไหน)', String(hv.view).startsWith('pallet'), hv.view);
  if (await p.locator('[data-fea-case]').count()) { await p.selectOption('[data-fea-case]', 'pallet_road'); await p.waitForTimeout(1500); }
  await p.screenshot({ path: `${out}/7_dump_heavy.png` });
  // รุ่น 2.38: กลไกชุดยกแบบกรรไกร — กรอกตำแหน่งสลักและขนาดกระบอก → แถวแรงกระบอกที่ต้องใช้ตอนเริ่มยก
  await p.click('[data-fea="edit"]'); await p.waitForTimeout(1200);
  await p.waitForSelector('#cmdBody [data-p="lift.mech.base_x"]', { state: 'attached', timeout: 15000 });
  await p.evaluate(() => { const q = document.querySelector('#cmdBody [data-p="lift.mech.base_x"]').closest('details'); if (q) q.open = true; });
  const pk = await p.evaluate(() => { const r = [...document.querySelectorAll('#cmdBody [data-pal-row]')], g = (i, k) => r[i] && r[i].querySelector(`[data-pal="${k}"]`).value;
    return { n: r.length, kg0: g(0, 'kg'), b0: g(0, 'b'), y0: g(0, 'y'), x1: g(1, 'x'), y1: g(1, 'y'), drawn: document.querySelectorAll('#cmdBody [data-pal-svg] [data-i]').length }; });
  ok('ฟอร์มดั้มพ์: เปิดฟอร์มอีกครั้ง รายการของหนักที่กรอกยังอยู่ครบทุกช่อง และภาพมองจากด้านบนวาดครบ',
    pk.n === 2 && pk.kg0 === '600' && pk.b0 === '800' && pk.y0 === '0' && pk.x1 === '2000' && pk.y1 === '400' && pk.drawn === 2, pk);
  const mech = { 'lift.mech.top_d': 40, 'lift.mech.hinge_d': 150, 'lift.mech.base_x': 1080, 'lift.mech.base_d': 160, 'lift.mech.knee_x': 300,
    'lift.mech.knee_d': 150, 'lift.mech.rod_x': 480, 'lift.mech.rod_d': 42, 'lift.bore': 100, 'lift.pressure': 160,
    'lift.cyl_min': 500, 'lift.cyl_max': 2000 };     // รุ่น 2.41: กระบอกยืดได้ยาวกว่าที่ชุดแขนไปถึง → ต้องได้คำเตือน
  await p.evaluate(() => { const q = document.querySelector('#cmdBody [data-p="lift.bore"]').closest('details'); if (q) q.open = true; });   // รุ่น 2.48: ข้อมูลกระบอกย้ายไปหัวข้อของตัวเอง
  for (const [k, v] of Object.entries(mech)) await p.fill(`#cmdBody [data-p="${k}"]`, String(v));
  // รุ่น 2.48: ข้อมูลกระบอกของคันนี้ — กรอกหดสุด + ยืดสุด แล้วช่องระยะชักถูกคิดให้ · มุมยกที่ต้องการและ Ø ก้าน
  await p.fill('#cmdBody [data-p="lift.cyl_rod"]', '60');
  await p.fill('#cmdBody [data-p="lift.tilt_want"]', '30');
  const auto48 = await p.evaluate(() => { const q = k => document.querySelector(`#cmdBody [data-p="lift.cyl_${k}"]`);
    q('max').dispatchEvent(new Event('change', { bubbles: true })); return q('stroke').value; });
  // รุ่น 2.46: ขนาดชิ้นส่วนของชุดยก — กรอกช่องเดียว ช่องที่เหลือใช้ค่าตั้งต้นและต้องถูกบอกว่ายังเป็นค่าตั้งต้น
  await p.evaluate(() => { const q = document.querySelector('#cmdBody [data-p="lift.parts.plate_t"]').closest('details'); if (q) q.open = true; });
  await p.fill('#cmdBody [data-p="lift.parts.plate_t"]', '12');
  // รุ่น 2.40: พิกัดน้ำหนักบรรทุกของชุดยก เทียบกับน้ำหนักบรรทุกตรง ๆ
  await p.evaluate(() => { const q = document.querySelector('#cmdBody [data-p="lift.rated_kg"]').closest('details'); if (q) q.open = true; });
  await p.fill('#cmdBody [data-p="lift.rated_kg"]', '3000');
  await p.click('#cmdOk'); await idle();
  const hm = await p.evaluate(() => { const r = FEA.st.res.rules, g = k => r.find(q => q.key === k) || {};
    return { mech: (FEA.st.spec.lift || {}).mech, th: g('cyl_thrust_lift'), arm: g('hoist_arm').status, base: g('hoist_base').status,
      kit: g('cyl_lift').value, rated: g('cyl_rated_lift'), pay: FEA.st.spec.payload_kg, shown: document.body.innerText.includes('แรงกระบอกที่ต้องใช้ตอนเริ่มยก') }; });
  ok('ฟอร์มดั้มพ์: กรอกกลไกชุดยกและขนาดกระบอก → มีแถวแรงกระบอกที่ต้องใช้ตอนเริ่มยก เทียบกับแรงที่กระบอกดันได้ และแถวข้อมูลแรงในแขน',
    !!hm.mech && hm.mech.base_x === 1080 && ['pass', 'marginal', 'fail'].includes(hm.th.status) && hm.th.limit > 10000 && hm.th.value > hm.kit * 2
    && hm.arm === 'info' && hm.base === 'info' && hm.shown, hm);
  ok('ฟอร์มดั้มพ์: กรอกพิกัดน้ำหนักบรรทุกของชุดยก → มีแถวเทียบน้ำหนักบรรทุกกับพิกัดของชุดยก',
    hm.rated.limit === 3000 && Math.abs(hm.rated.value - hm.pay) < 0.5 && ['pass', 'fail'].includes(hm.rated.status), hm.rated);
  // รุ่น 2.41: ความยาวกระบอกหดสุด/ยืดสุด → แถวข้อมูลมุมยกสุด และแถบเตือนเมื่อชุดแขนถึงขีดก่อนกระบอกสุดระยะชัก
  const ht = await p.evaluate(() => { const r = FEA.st.res.rules, g = k => r.find(q => q.key === k) || {};
    return { tilt: g('hoist_tilt'), fit: g('hoist_fit'), warn: (FEA.st.res.hoist_warn || []).map(w => w.k), st: FEA.st.res.status,
      bars: document.querySelectorAll('[data-hoist-warn]').length, lf: FEA.st.spec.lift }; });
  ok('ฟอร์มดั้มพ์: กรอกความยาวกระบอกหดสุด/ยืดสุด → มีแถวข้อมูลมุมยกสุดและระยะสลักตอนวางราบ (ไม่เป็นข้อตัดสิน)',
    ht.tilt.status === 'info' && ht.tilt.unit === '°' && ht.tilt.value > 20 && ht.tilt.value < 85 && ht.fit.status === 'info'
    && ht.fit.value > 500 && ht.lf.cyl_min === 500 && ht.lf.cyl_max === 2000, { tilt: ht.tilt.value, fit: ht.fit.value });
  ok('ฟอร์มดั้มพ์: ชุดแขนถึงขีดก่อนกระบอกสุดระยะชัก → มีแถบเตือนของชุดยกบนหน้าผล',
    ht.warn.includes('linkage') && ht.bars >= 1, { warn: ht.warn, bars: ht.bars });
  const hk48 = await p.evaluate(() => { const k = FEA.st.res.hoist_stroke || {}, el = document.querySelector('[data-hoist-stroke]');
    return { used: k.used, left: k.left, stroke: k.stroke, end: k.end, want: k.want, rod: (k.rod_chk || {}).sf, rows: el ? el.querySelectorAll('tbody tr').length : 0,
      tab: (k.tab || []).length, verdict: el && el.querySelector('[data-hk-verdict]') ? el.querySelector('[data-hk-verdict]').dataset.hkVerdict : null, txt: el ? el.innerText.includes('ระยะชักที่ใช้') : false, lf: FEA.st.spec.lift }; });
  { const el = await p.$('[data-hoist-stroke]');
    if (el) { await el.evaluate(q => { q.open = true; q.scrollIntoView(); }); await el.screenshot({ path: `${out}/8_dump_stroke.png` }); } }
  // รุ่น 2.54: ปุ่มในหัวข้อวิเคราะห์ระยะชัก เปิดฟอร์มที่ช่องข้อมูลกระบอกโดยตรง (หัวข้อถูกกางให้)
  await p.click('[data-hoist-stroke] [data-hk-edit]'); await p.waitForTimeout(1200);
  const ed54 = await p.evaluate(() => { const el = document.querySelector('#cmdBody [data-p="lift.cyl_min"]'), d = el && el.closest('details');
    return { has: !!el, open: !d || d.open, vis: !!el && el.getBoundingClientRect().height > 0 }; });
  ok('หัวข้อวิเคราะห์ระยะชัก: ปุ่ม "กรอก/แก้ข้อมูลกระบอกของคันนี้" เปิดฟอร์มที่ช่องข้อมูลกระบอกและกางหัวข้อให้', ed54.has && ed54.open && ed54.vis, ed54);
  await p.click('#cmdOk'); await idle();
  ok('ฟอร์มดั้มพ์: ข้อมูลกระบอกของคันนี้ → ช่องระยะชักถูกคิดให้จากหดสุด/ยืดสุด และหน้าผลมีหัวข้อวิเคราะห์ระยะชักพร้อมตารางมุมยก',
    Number(auto48) === 1500 && hk48.stroke === 1500 && hk48.used > 100 && hk48.left > 0 && Math.abs(hk48.used + hk48.left - 1500) < 0.01
    && hk48.rows === hk48.tab && hk48.rows >= 4 && hk48.txt && hk48.want && hk48.want.deg === 30 && hk48.want.ok === true && hk48.rod > 3
    && hk48.lf.cyl_rod === 60 && hk48.lf.cyl_stroke === 1500 && hk48.verdict === 'linkage', { auto48, used: hk48.used, left: hk48.left, rows: hk48.rows, want: hk48.want });
  const hp46 = await p.evaluate(() => { const r = FEA.st.res, s = r.rules.filter(q => String(q.key).startsWith('hoist_s_'));
    return { keys: s.map(q => q.key).sort().join(), info: s.every(q => q.status === 'info' && q.unit === 'MPa' && q.value > 0 && q.u > 0),
      todo: (r.hoist_todo || []).map(q => q.k), bar: document.querySelectorAll('[data-hoist-todo]').length, parts: (FEA.st.spec.lift || {}).parts,
      clash: !!(r.hoist && r.hoist.clash && Array.isArray(r.hoist.clash.hits) && r.hoist.clash.min) }; });
  ok('ฟอร์มดั้มพ์: ขนาดชิ้นส่วนของชุดยก → มีแถวข้อมูลกำลังของสลัก แผ่นแขน แขนล่าง หูยก ผลตรวจการชน และแถบบอกช่องที่ยังเป็นค่าตั้งต้น',
    hp46.keys === 'hoist_s_arm,hoist_s_lug,hoist_s_pin,hoist_s_plate,hoist_s_plate_brg' && hp46.info && hp46.todo.includes('pin_d') && !hp46.todo.includes('plate_t')
    && hp46.bar === 1 && !!hp46.parts && hp46.parts.plate_t === 12 && Object.keys(hp46.parts).length === 1 && hp46.clash, hp46);
  await p.screenshot({ path: `${out}/8_dump_hoist.png` });
  // รุ่น 2.66: แท็บ "ค่าที่ต้องวัดจริง" · สีม่วง = ถึงจุดคราก ในโหมดเทียบเกณฑ์ %
  {
    await p.click('.rbtn:has-text("ค่าที่ต้องวัดจริง")'); await p.waitForTimeout(500);
    const tmS = () => p.evaluate(() => ({ tab: (document.querySelector('#docTabs .dtab[aria-selected="true"]') || {}).dataset && document.querySelector('#docTabs .dtab[aria-selected="true"]').dataset.doc,
      rows: document.querySelectorAll('[data-tm-row]').length, groups: [...document.querySelectorAll('[data-tm-group]')].map(x => x.dataset.tmGroup).join(),
      need: +(document.querySelector('[data-tm-sum]') || { dataset: {} }).dataset.tmSum, needRows: document.querySelectorAll('[data-tm-src="missing"],[data-tm-src="default"],[data-tm-src="assumed"]').length,
      total: ((FEA.st.res || {}).tomeasure || {}).total, resNeed: ((FEA.st.res || {}).tomeasure || {}).need, prints: document.querySelectorAll('[data-tm-print]').length,
      fix: document.querySelectorAll('[data-tm-row] [data-fea-fix]').length, meas: document.querySelectorAll('[data-tm-row] [data-tm-meas]').length,
      txt: document.querySelector('#docPage').textContent, ov: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      spill: [...document.querySelectorAll('.tm-tbl td:not(.tm-act):not(.num)')].filter(td => td.scrollWidth > td.clientWidth + 2 || getComputedStyle(td).whiteSpace === 'nowrap').length }));
    const tmA = await tmS();
    await p.click('[data-tm-who="qc"]'); await p.waitForTimeout(250); const tmQ = await tmS();
    await p.click('[data-tm-who=""]'); await p.check('[data-tm-need]'); await p.waitForTimeout(250); const tmN = await tmS();
    await p.uncheck('[data-tm-need]'); await p.waitForTimeout(150);
    ok('แท็บค่าที่ต้องวัดจริง: เปิดจากแถบเครื่องมือเป็นแท็บแยก มีรายการครบตามผลวิเคราะห์ แยกกลุ่มผู้วัด มีปุ่มพิมพ์ใบวัดและปุ่มพาไปช่องกรอก/หน้าผลวัด บอกว่าไม่ใช่ผลตัดสิน',
      tmA.tab === 'featm' && tmA.rows === tmA.total && tmA.rows > 10 && tmA.groups.includes('shop') && tmA.groups.includes('qc') && tmA.need === tmA.resNeed
      && tmA.prints >= 3 && tmA.fix > 0 && tmA.meas > 0 && tmA.txt.includes('ไม่ใช่ผลตัดสิน') && tmA.txt.includes('ไม่ใช่ใบตรวจรับ') && tmA.ov <= 0, { ...tmA, txt: undefined });
    ok('แท็บค่าที่ต้องวัดจริง (2.69): ข้อความยาวตัดบรรทัดอยู่ในช่องของตัวเอง ไม่ล้นไปทับช่องข้าง ๆ', tmA.spill === 0, String(tmA.spill));
    ok('แท็บค่าที่ต้องวัดจริง: กรองตามผู้วัด และเฉพาะที่ยังต้องการค่าจริงได้',
      tmQ.groups === 'qc' && tmQ.rows > 0 && tmQ.rows < tmA.rows && tmN.rows === tmN.needRows && tmN.rows === tmA.needRows && tmN.rows <= tmA.rows, { q: tmQ.rows, n: tmN.rows, a: tmA.rows, an: tmA.needRows });
    await p.click('#docTabs .dtab[data-doc="featm"] [data-close]'); await p.waitForTimeout(200);
    await p.click('#docTabs .dtab[data-doc="fea"]'); await p.waitForTimeout(600);
    const yl = await p.evaluate(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), m0 = FEA.st.view.mode;
      document.querySelector('[data-fea-mode="util"]').click(); await wait(600);
      const lg = document.querySelector('[data-util-legend]'), at = document.querySelector('[data-yield-at]'), res = FEA.st.res;
      const r = { leg: lg && lg.dataset.utilLegend, txt: lg ? lg.textContent : '', at: at ? at.textContent : '', sf: res.mesh.sf, drawY: FEA._draw.yield,
        warn: !!document.querySelector('[data-yield-warn]'), resY: !!res.yield, tabs: [...document.querySelectorAll('#docTabs .dtab')].map(x => x.dataset.doc).join() };
      document.querySelector(`[data-fea-mode="${m0}"]`).click(); await wait(400);
      return r; });
    ok('เทียบเกณฑ์ %: แผงสีมีสีม่วง = ถึงหรือเกินจุดคราก ที่ค่าความปลอดภัย × 100 % ของเกณฑ์ · บอกว่ายังไม่ถึงจุดครากเฉพาะเมื่อภาพไม่มีจุดที่ถึง · แถบเตือนมีเฉพาะเมื่อผลมีชิ้นที่ถึงจุดคราก',
      yl.txt.includes('ม่วง = ถึงหรือเกินจุดคราก') && yl.at.includes(String(Math.round(yl.sf * 100))) && yl.leg === (yl.drawY ? 'yield' : 'ok')
      && yl.txt.includes('(ยังไม่ถึงจุดคราก)') === !yl.drawY && yl.warn === yl.resY && !yl.tabs.includes('featm'), yl);
  }
  // รุ่น 2.68: แท็บ "แนะนำตำแหน่งชุดยก" (ข้อมูลช่วยตัดสินใจ)
  {
    await p.click('.rbtn:has-text("แนะนำตำแหน่งชุดยก")'); await p.waitForTimeout(500);
    const mtS = () => p.evaluate(() => { const s = FEA.st.spec || {}, lf = s.lift || {}, mc = lf.mech || {};
      return { tab: (document.querySelector('#docTabs .dtab[aria-selected="true"]') || { dataset: {} }).dataset.doc, dump: s.kind === 'dump',
        form: document.querySelectorAll('[data-mt]').length, empty: !!document.querySelector('[data-mt-empty]'), run: !!document.querySelector('[data-mt-run]'),
        ready: s.kind === 'dump' && lf.cyl_min > 0 && lf.cyl_max > 0 && mc.top_d != null && mc.hinge_d != null && (lf.type !== 'scissor' || (!!lf.kit || ['base_x', 'base_d', 'knee_x', 'knee_d', 'rod_x', 'rod_d'].every(k => mc[k] != null))),
        cands: document.querySelectorAll('[data-mt-cand]').length, none: !!document.querySelector('[data-mt-none]'), err: !!document.querySelector('[data-mt-err]'),
        svg: document.querySelectorAll('.mt-sk').length, txt: document.querySelector('#docPage').textContent,
        ov: document.documentElement.scrollWidth - document.documentElement.clientWidth }; });
    const m0 = await mtS();
    ok('แท็บแนะนำตำแหน่งชุดยก: เปิดจากแถบเครื่องมือ มีฟอร์มตัวเลือก (หรือบอกว่าใช้กับกระบะดั้มพ์) และบอกว่าไม่ใช่ผลตัดสิน',
      m0.tab === 'feamount' && (m0.dump ? m0.form >= 5 && m0.run : m0.empty) && m0.txt.includes('ไม่ใช่ผลตัดสิน') && m0.ov <= 0, { ...m0, txt: undefined });
    if (m0.ready) {                                          // แบบบนจอมีข้อมูลครบ: ลองหาตำแหน่งจริง (ไม่ทำให้เกิดคำขอที่ผิด)
      await p.fill('[data-mt="want"]', '40'); await p.locator('[data-mt="want"]').dispatchEvent('change');
      await p.click('[data-mt-run]'); await p.waitForFunction(() => !FEA.st.mount.busy, null, { timeout: 90000 }); await p.waitForTimeout(300);
      const m1 = await mtS();
      ok('แท็บแนะนำตำแหน่งชุดยก: กดหาตำแหน่งแล้วได้ตำแหน่งแนะนำพร้อมภาพด้านข้าง หรือบอกเหตุที่ไม่พบ',
        !m1.err && (m1.cands > 0 || m1.none) && m1.svg >= 1 && m1.txt.includes('ยังไม่ได้ตรวจการชน') && m1.ov <= 0, { ...m1, txt: undefined });
    }
    await p.click('#docTabs .dtab[data-doc="feamount"] [data-close]'); await p.waitForTimeout(200);
    await p.click('#docTabs .dtab[data-doc="fea"]'); await p.waitForTimeout(400);
  }
  // รุ่น 2.67: แท็บ "วิเคราะห์เชิงลึก" 6 หัวข้อ (ข้อมูลและคำเตือน)
  {
    await p.click('.rbtn:has-text("วิเคราะห์เชิงลึก")'); await p.waitForTimeout(500);
    const adS = () => p.evaluate(() => ({ tab: (document.querySelector('#docTabs .dtab[aria-selected="true"]') || { dataset: {} }).dataset.doc,
      secs: [...document.querySelectorAll('[data-adv-sec]')].map(x => x.dataset.advSec).join(), rows: document.querySelectorAll('[data-adv-row]').length,
      resRows: ((FEA.st.res || {}).adv || { sections: [] }).sections.reduce((n, s) => n + s.rows.length, 0), err: ((FEA.st.res || {}).adv || { sections: [] }).sections.filter(s => s.error).length,
      sum: +(document.querySelector('[data-adv-sum]') || { dataset: {} }).dataset.advSum, warn: document.querySelectorAll('[data-adv-w]').length,
      fix: document.querySelectorAll('[data-adv-need] [data-fea-fix]').length, txt: document.querySelector('#docPage').textContent,
      flowTbl: !!document.querySelector('[data-adv-table="flow"]'), kind: FEA.st.spec.kind,
      ov: document.documentElement.scrollWidth - document.documentElement.clientWidth }));
    const adA = await adS();
    await p.click('[data-adv-k="dynamic"]'); await p.waitForTimeout(250); const adD = await adS();
    await p.click('[data-adv-k=""]'); await p.waitForTimeout(150);
    ok('แท็บวิเคราะห์เชิงลึก: เปิดจากแถบเครื่องมือ มีครบทุกหัวข้อตามผลวิเคราะห์ ไม่มีหัวข้อที่คำนวณล้ม มีปุ่มพาไปช่องกรอก และบอกว่าไม่รวมในผลตัดสิน',
      adA.tab === 'feaadv' && /^fatigue,weld,buckling,subframe,dynamic,payload(,flow)?$/.test(adA.secs) && adA.secs.endsWith(',flow') === (adA.kind === 'dump') && adA.flowTbl === (adA.kind === 'dump') && adA.rows === adA.resRows && adA.rows >= 8 && adA.err === 0
      && adA.sum === adA.warn && adA.fix > 0 && adA.txt.includes('ไม่รวมในผลตัดสิน') && adA.txt.includes('ไม่ได้รับรองตามมาตรฐาน') && adA.ov <= 0, { ...adA, txt: undefined });
    ok('แท็บวิเคราะห์เชิงลึก: เลือกดูทีละหัวข้อได้', adD.secs === 'dynamic' && adD.rows > 0 && adD.rows < adA.rows && adD.txt.includes('เบรก'), { ...adD, txt: undefined });
    await p.click('#docTabs .dtab[data-doc="feaadv"] [data-close]'); await p.waitForTimeout(200);
    await p.click('#docTabs .dtab[data-doc="fea"]'); await p.waitForTimeout(500);
    const adB = await p.evaluate(() => ({ tabs: [...document.querySelectorAll('#docTabs .dtab')].map(x => x.dataset.doc).join(),
      bar: document.querySelectorAll('[data-adv-warn]').length, warn: FEA.st.res.adv.warn.length, advice: typeof FEA.st.adv }));
    ok('วิเคราะห์เชิงลึก: หน้าผลมีแถบสรุปคำเตือนเฉพาะเมื่อมีคำเตือน และปิดแท็บแล้วไม่ค้าง', !adB.tabs.includes('feaadv') && adB.bar === (adB.warn ? 1 : 0), adB);
  }
  // รุ่น 2.65: ปุ่มเล่นของโมเดลคำนวณ = รอบการลงน้ำหนัก (ค่าสีและรูปทรงตามน้ำหนักที่ลงแล้ว) · บอกภาพขยายกี่เท่า · ขนาดจริง ×1
  {
    const pv = await p.evaluate(async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), v = FEA.st.view, sel = document.querySelector('[data-fea-case]'), c0 = sel.value, m0 = v.mode;
      const envOff = sel.selectedIndex !== 0 || document.querySelector('[data-fea-anim]').disabled;
      sel.value = sel.options[1].value; sel.dispatchEvent(new Event('change', { bubbles: true })); await wait(700);
      document.querySelector('[data-fea-mode="stress"]').click(); await wait(500);
      const ampx0 = document.querySelector('[data-fea-ampx]').textContent;
      document.querySelector('[data-fea-anim]').click(); await wait(300);
      const at = async k => { v.animK = k; await wait(250); return FEA._draw.play ? { ...FEA._draw.play } : null; };
      const a = await at(0.25), b = await at(0.5), c = await at(1);
      v.animK = null; v.t0 = performance.now(); await wait(500);
      const t1 = FEA._draw.play ? FEA._draw.play.k : -1; await wait(900);
      const t2 = FEA._draw.play ? FEA._draw.play.k : -1;
      const rl = document.querySelector('[data-fea-real]'); rl.checked = true; rl.dispatchEvent(new Event('change', { bubbles: true })); v.animK = 1; await wait(300);
      const real = FEA._draw.play ? FEA._draw.play.mag : -1, ampx1 = document.querySelector('[data-fea-ampx]').textContent, slOff = document.querySelector('[data-fea-amp]').disabled;
      rl.checked = false; rl.dispatchEvent(new Event('change', { bubbles: true })); v.animK = null;
      const btn = document.querySelector('[data-fea-anim]'), txtOn = btn.textContent; btn.click(); await wait(300);
      const off = FEA._draw.play, txtOff = document.querySelector('[data-fea-anim]').textContent;
      document.querySelector(`[data-fea-mode="${m0}"]`).click(); await wait(300);
      const s2 = document.querySelector('[data-fea-case]'); s2.value = c0; s2.dispatchEvent(new Event('change', { bubbles: true })); await wait(700);
      return { envOff, ampx0, a, b, c, t1, t2, real, ampx1, slOff, txtOn, txtOff, off, anim: v.anim };
    });
    const near = (x, y) => Math.abs(x - y) <= 1e-6 * Math.max(1, Math.abs(y));
    ok('เล่นภาพโมเดลคำนวณ: เป็นรอบการลงน้ำหนัก — ค่าสูงสุดบนภาพที่น้ำหนัก 25 % และ 50 % = สัดส่วนของค่าที่น้ำหนักเต็ม และเดินตามเวลาเอง (ภาพรวมทุกกรณีเล่นไม่ได้)',
      pv.envOff && !!pv.a && !!pv.b && !!pv.c && pv.c.max > 0 && near(pv.a.max, 0.25 * pv.c.max) && near(pv.b.max, 0.5 * pv.c.max) && pv.c.ph === 'hold'
      && pv.t1 >= 0 && pv.t2 > pv.t1 && pv.txtOn.includes('หยุด') && pv.txtOff.includes('เล่น') && pv.off === null && pv.anim === false,
      { ...pv });
    ok('เล่นภาพโมเดลคำนวณ: บอกว่าภาพขยายการเสียรูปกี่เท่า · เลือกขนาดจริงแล้วเป็น ×1 และแถบขยายถูกปิด',
      /^×[\d.,]+$/.test(pv.ampx0) && pv.c.mag > 1 && pv.real === 1 && pv.ampx1 === '×1' && pv.slOff, { ampx0: pv.ampx0, mag: pv.c.mag, real: pv.real, ampx1: pv.ampx1 });
  }
  // รุ่น 2.43: ภาพจำลองการยกดั้มพ์ — เปิดจากแถบเครื่องมือของภาพ 3 มิติ เลื่อนแถบมุมยกแล้วค่าที่อ่านได้เปลี่ยนตาม
  await p.click('[data-hoist-sim]');
  await p.waitForSelector('#hsDlg:not([hidden]) [data-hs-cv]', { timeout: 15000 });
  await p.waitForTimeout(700);
  const hsAt = v => p.evaluate(v => { const d = document.querySelector('#hsDlg'), sl = d.querySelector('[data-hs-deg]');
    sl.value = v === 'max' ? sl.max : v; sl.dispatchEvent(new Event('input', { bubbles: true }));
    const n = d._sim.ink();
    const num = k => parseFloat(d.querySelector(`[data-hs-o="${k}"]`).textContent.replace(/,/g, ''));
    return { deg: num('deg'), len: num('len'), max: +sl.max, ink: n, mode: d._sim.mode, end: !d.querySelector('[data-hs-end]').hidden, play: d.querySelector('[data-hs-play]').textContent }; }, v);
  const hs0 = await hsAt(0), hs1 = await hsAt('max');
  // รุ่น 2.49: ตารางวิเคราะห์ระยะชักอยู่ในกล่องภาพจำลองการยก — แถวของมุมปัจจุบันถูกเน้น และคลิกแถวแล้วภาพไปที่มุมนั้น
  const hk49 = await p.evaluate(() => { const d = document.querySelector('#hsDlg'), el = d.querySelector('[data-hs-stroke]');
    if (!el) return null;
    const rows = [...el.querySelectorAll('tr[data-hk-deg]')], now = () => rows.filter(q => q.classList.contains('now')).map(q => +q.dataset.hkDeg);
    const atEnd = now(); rows[2].click(); const num = k => parseFloat(d.querySelector(`[data-hs-o="${k}"]`).textContent.replace(/,/g, ''));
    const r = { rows: rows.length, open: el.open, atEnd, want: +rows[2].dataset.hkDeg, deg: num('deg'), now: now(), left: num('left'), endRow: +rows[rows.length - 1].dataset.hkDeg };
    d._sim.set(+d.querySelector('[data-hs-deg]').max); return r; });
  // รุ่น 2.65: ปุ่มเล่นของภาพจำลองการยกเดินตามระยะยืดของกระบอก (อัตราคงที่) — ช่วงเวลาเท่ากัน กระบอกยืดเท่ากัน
  const sp65 = await p.evaluate(async () => { const d = document.querySelector('#hsDlg'), sim = d._sim, vs = sim.state, wait = ms => new Promise(r => setTimeout(r, ms));
    const num = () => parseFloat(d.querySelector('[data-hs-o="len"]').textContent.replace(/,/g, ''));
    sim.set(0); const l0 = num(); sim.set(+d.querySelector('[data-hs-deg]').max); const l1 = num(); sim.set(0);
    sim.play(true); await wait(900); const d1 = vs.deg, on = vs.play; sim.play(false); sim.set(+d.querySelector('[data-hs-deg]').max);
    return { speed: vs.speed, l0, l1, d1, on, note: d.querySelector('.hs-note').textContent.includes('อัตราคงที่') }; });
  ok('ภาพจำลองการยก: ปุ่มเล่นเดินตามระยะยืดของกระบอกด้วยอัตราคงที่ และบอกไว้ในหมายเหตุ (เร่งเวลาจากของจริง)',
    sp65.speed === 'stroke' && sp65.l1 > sp65.l0 && sp65.on && sp65.d1 > 0 && sp65.note, sp65);
  ok('ภาพจำลองการยกดั้มพ์: มีตารางวิเคราะห์ระยะชักในกล่อง แถวของมุมที่ภาพแสดงถูกเน้น คลิกแถวแล้วภาพไปที่มุมนั้น และบอกระยะชักที่เหลือ',
    !!hk49 && hk49.open && hk49.rows >= 4 && hk49.atEnd.length === 1 && Math.abs(hk49.atEnd[0] - hk49.endRow) < 0.01 && Math.abs(hk49.deg - hk49.want) < 0.11
    && hk49.now.length === 1 && hk49.now[0] === hk49.want && hk49.left > 0, hk49);
  // รุ่น 2.49: ค่าตัวเลขบนภาพ (กล่องข้างกระบอก) เปลี่ยนตามมุมยก และปิดได้
  const hv49 = await p.evaluate(() => { const d = document.querySelector('#hsDlg'), c = d.querySelector('[data-hs-val]');
    if (!c) return null;
    const mx = +d.querySelector('[data-hs-deg]').max, txt = () => (d._sim.vals() || { rows: [] }).rows.map(r => r.join(' ')).join(' | ');
    d._sim.set(10); const a = txt(), n = d._sim.vals().rows.length; d._sim.set(mx); const b = txt();
    c.checked = false; c.dispatchEvent(new Event('change', { bubbles: true })); const off = d._sim.vals();
    c.checked = true; c.dispatchEvent(new Event('change', { bubbles: true })); const mk = (d.querySelector('[data-hs-max]') || { dataset: {} }).dataset.hsMax;
    return { a, b, n, off, on: !!d._sim.vals(), mk, demo: !!d._sim.vals().demo }; });
  ok('ภาพจำลองการยกดั้มพ์: มีค่าตัวเลขบนภาพ (ความยาวกระบอก ระยะชักที่ใช้/ที่เหลือ น้ำมัน) เปลี่ยนตามมุมยก และปิดการแสดงได้',
    !!hv49 && hv49.n >= 3 && hv49.a !== hv49.b && hv49.a.includes('กระบอกยาว') && hv49.a.includes('ระยะชักที่เหลือ') && hv49.off === null && hv49.on
    && hv49.mk === (hv49.demo ? 'demo' : 'real'), hv49);
  await p.screenshot({ path: `${out}/8_dump_sim.png` });
  // รุ่น 2.44: ตัวเลือก "คอกสูง" (คอกตะแกรงเหนือฝา แผงหน้าสูง บังแค็บ) — เอาออกแล้วภาพยังวาดได้ และส่วนที่วาดลดลง
  const hsRack = await p.evaluate(() => { const d = document.querySelector('#hsDlg'), c = d.querySelector('[data-hs-rack]');
    if (!c) return null;
    d._sim.set(0); const on = d._sim.ink(); c.checked = false; c.dispatchEvent(new Event('change', { bubbles: true })); const off = d._sim.ink();
    c.checked = true; c.dispatchEvent(new Event('change', { bubbles: true }));
    const h = FEA.st.res.hoist;
    return { on, off, was: true, cross: Array.isArray(h.cross) ? h.cross.length : -1, edge: !!h.edge }; });
  ok('ภาพจำลองการยกดั้มพ์: มีตัวเลือก "คอกสูง" — เอาออกแล้วภาพยังวาดขึ้น และผลวิเคราะห์ส่งโครงใต้พื้นรายตัวให้ภาพ',
    !!hsRack && hsRack.on > 500 && hsRack.off > 500 && hsRack.cross > 0 && hsRack.edge, hsRack);
  const hsH = await p.evaluate(() => { const h = FEA.st.res.hoist; return { end: h.end_deg, by: h.by, n: h.poses.length, flat: h.flat, last: h.poses[h.poses.length - 1] }; });
  ok('ภาพจำลองการยกดั้มพ์: เปิดได้ มีภาพบนผืนวาด และตารางท่าของชุดยกมาจากผลวิเคราะห์',
    hs0.ink > 500 && hs1.ink > 500 && hsH.n > 10 && hsH.by === 'linkage' && Math.abs(hsH.last[0] - hsH.end) < 0.01 && Math.abs(hs0.max - hsH.end) < 0.01, { hs0, hsH: { end: hsH.end, by: hsH.by, n: hsH.n } });
  ok('ภาพจำลองการยกดั้มพ์: เลื่อนแถบมุมยก → มุมและความยาวกระบอกที่อ่านได้เปลี่ยนตาม และบอกว่าถึงมุมยกสุด',
    hs0.deg === 0 && Math.abs(hs0.len - hsH.flat) < 1.5 && !hs0.end && Math.abs(hs1.deg - hsH.end) < 0.11 && hs1.len > hs0.len + 100 && Math.abs(hs1.len - hsH.last[5]) < 1.5 && hs1.end
    && hs1.play.includes('เล่น'), { hs0, hs1 });
  const hsC = await p.evaluate(() => { const d = document.querySelector('#hsDlg'), b = d.querySelector('[data-hs-clash]');
    return b ? { n: +b.dataset.hsClash, hits: FEA.st.res.hoist.clash.hits.length, now: b.querySelector('[data-hs-o="clash"]').textContent, txt: b.textContent.includes('ตรวจการชนระหว่างยก') } : null; });
  ok('ภาพจำลองการยกดั้มพ์: มีสรุปผลตรวจการชนระหว่างยก และบอกสถานะที่มุมที่กำลังดู',
    !!hsC && hsC.n === hsC.hits && hsC.txt && hsC.now.length > 1 && hsC.now !== '—', hsC);
  await p.click('#hsDlg [data-hs-close]');
  ok('ภาพจำลองการยกดั้มพ์: กดปิดแล้วกล่องหายไป', await p.evaluate(() => document.querySelector('#hsDlg').hidden === true));
  await p.click('[data-fea="edit"]'); await p.waitForTimeout(1200);
  await p.waitForSelector('#cmdBody [data-p="lift.mech.base_x"]', { state: 'attached', timeout: 15000 });
  await p.evaluate(() => { const q = document.querySelector('#cmdBody [data-p="lift.mech.base_x"]').closest('details'); if (q) q.open = true; });
  const kept = await p.inputValue('#cmdBody [data-p="lift.mech.rod_d"]');
  await p.evaluate(() => { const q = document.querySelector('#cmdBody [data-p="lift.bore"]').closest('details'); if (q) q.open = true; });
  for (const k of Object.keys(mech)) await p.fill(`#cmdBody [data-p="${k}"]`, '');
  await p.evaluate(() => { const q = document.querySelector('#cmdBody [data-p="lift.rated_kg"]').closest('details'); if (q) q.open = true; });
  const keptRated = await p.inputValue('#cmdBody [data-p="lift.rated_kg"]');
  await p.fill('#cmdBody [data-p="lift.rated_kg"]', '');
  await p.click('#cmdOk'); await idle();
  const hz = await p.evaluate(() => ({ mech: (FEA.st.spec.lift || {}).mech, bore: (FEA.st.spec.lift || {}).bore, rated: (FEA.st.spec.lift || {}).rated_kg,
    ratedRows: FEA.st.res.rules.filter(q => String(q.key).startsWith('cyl_rated_')).length,
    cmax: (FEA.st.spec.lift || {}).cyl_max, warn: (FEA.st.res.hoist_warn || []).length, bars: document.querySelectorAll('[data-hoist-warn]').length,
    rows: FEA.st.res.rules.filter(q => /^(cyl_thrust_|hoist_)/.test(String(q.key))).length,
    sim: FEA.st.res.hoist == null, simBtn: (document.querySelector('[data-hoist-sim]') || {}).disabled }));
  ok('ฟอร์มดั้มพ์: เปิดฟอร์มอีกครั้งค่ากลไกยังอยู่ · ลบทุกช่องของกลไก = ไม่คิดกลไก (ไม่ถือว่ากรอกผิด)',
    kept === '42' && hz.mech === undefined && hz.bore === undefined && hz.rows === 0 && hz.cmax == null && hz.warn === 0 && hz.bars === 0
    && hz.sim && hz.simBtn === true, { kept, ...hz });
  ok('ฟอร์มดั้มพ์: พิกัดน้ำหนักบรรทุกของชุดยกยังอยู่เมื่อเปิดฟอร์มอีกครั้ง · ลบช่อง = ไม่เทียบข้อนี้',
    keptRated === '3000' && hz.rated == null && hz.ratedRows === 0, { keptRated, rated: hz.rated, rows: hz.ratedRows });
  // รุ่น 2.57: คลังชุดยก/คลังกระบอก และส่งออก-นำเข้างานเป็นไฟล์เดียว (รายการทดสอบที่บันทึกเข้าคลังถูกลบออกตอนจบ)
  {
    const KN = 'ชุดยกทดสอบหน้าจอ 2.57', CN = 'กระบอกทดสอบหน้าจอ 2.57';
    const opn = sel => p.evaluate(s => { const q = document.querySelector(s).closest('details'); if (q) q.open = true; }, sel);
    const yes = async v => { await p.waitForSelector('dialog.ask', { timeout: 15000 }); await p.click(`dialog.ask [data-v="${v}"]`); await p.waitForTimeout(400); };
    await p.click('[data-fea="edit"]'); await p.waitForTimeout(1200);
    await p.waitForSelector('#cmdBody [data-lib-pick="kit"]', { state: 'attached', timeout: 15000 });
    for (const k of ['lift.mech.base_x', 'lift.bore', 'lift.rated_kg', 'lift.hinge_x']) await opn(`#cmdBody [data-p="${k}"]`);
    // ช่องที่โปรแกรมคิดให้ (ยืดสุด = หดสุด + ระยะชักเดิม): คลิกเข้าช่องแล้วพิมพ์ = พิมพ์ทับ ไม่ต่อท้ายค่าที่คิดให้ และช่องที่เหลือถูกคิดใหม่
    const cq = k => `#cmdBody [data-p="lift.cyl_${k}"]`;
    await p.fill(cq('stroke'), '1500'); await p.fill(cq('min'), ''); await p.fill(cq('max'), '');
    await p.click(cq('min')); await p.keyboard.type('600'); await p.click(cq('max')); await p.waitForTimeout(400);
    const au1 = await p.evaluate(() => { const e = document.querySelector('#cmdBody [data-p="lift.cyl_max"]'); return { v: e.value, auto: e.dataset.auto === '1' }; });
    await p.keyboard.type('1013'); await p.click('#cmdBody [data-p="lift.cyl_rod"]'); await p.waitForTimeout(400);
    const au2 = await p.evaluate(() => ['min', 'stroke', 'max'].map(k => document.querySelector(`#cmdBody [data-p="lift.cyl_${k}"]`).value));
    ok('ฟอร์มกระบอก: ช่องที่โปรแกรมคิดให้ คลิกเข้าไปพิมพ์ = พิมพ์ทับ (ไม่ต่อท้ายค่าที่คิดให้) และช่องที่เหลือถูกคิดใหม่',
      au1.v === '2100' && au1.auto && au2.join() === '600,413,1013', { au1, au2 });
    await p.fill('#cmdBody [data-p="lift.cyl_stroke"]', '');         // ระยะชักเดิมค้างในฟอร์ม: ล้างก่อน ไม่ให้โปรแกรมคิดยืดสุดจากค่าเก่าระหว่างกรอก
    for (const [k, v] of Object.entries(mech)) await p.fill(`#cmdBody [data-p="${k}"]`, String(v));
    await p.evaluate(() => document.querySelector('#cmdBody [data-p="lift.cyl_max"]').dispatchEvent(new Event('change', { bubbles: true })));
    const cx0 = +(await p.inputValue('#cmdBody [data-p="lift.cyl_x"]')), hx0 = +(await p.inputValue('#cmdBody [data-p="lift.hinge_x"]'));
    const n0 = await p.evaluate(() => ({ k: FEA.st.lib.kits.length, c: FEA.st.lib.cyls.length }));
    await p.fill('#cmdBody [data-lib-name="kit"]', KN); await p.click('#cmdBody [data-lib-save="kit"]');
    await p.waitForFunction(n => FEA.st.lib.kits.length === n + 1, n0.k, { timeout: 20000 });
    await p.fill('#cmdBody [data-p="lift.cyl_name"]', CN); await p.click('#cmdBody [data-lib-save="cyl"]');
    await p.waitForFunction(n => FEA.st.lib.cyls.length === n + 1, n0.c, { timeout: 20000 });
    const lb = await p.evaluate(([a, b]) => ({ kit: FEA.st.lib.kits.find(x => x.name === a), cyl: FEA.st.lib.cyls.find(x => x.name === b),
      opt: [...document.querySelectorAll('#cmdBody [data-lib-pick="kit"] option')].some(o => o.value === a), copt: [...document.querySelectorAll('#cmdBody [data-lib-pick="cyl"] option')].some(o => o.value === b) }), [KN, CN]);
    ok('คลังชุดยก/กระบอก: บันทึกชุดยกและกระบอกของคันบนจอเข้าคลังได้ และขึ้นในรายการให้เลือกทันที',
      !!lb.kit && lb.kit.kit.low > 100 && lb.kit.ref.base_dx === mech['lift.mech.base_x'] - cx0 && !!lb.cyl && lb.cyl.bore === 100 && lb.cyl.max === 2000 && lb.opt && lb.copt, lb);
    // เลือกชุดยกจากคลัง แล้วติดตั้งถอยหลัง 100 มม. — สลักหัวเข่า/ปลายก้านต้องถูกคิดให้และย้ายตาม
    await p.selectOption('#cmdBody [data-lib-pick="kit"]', KN);
    const pk57 = await p.evaluate(() => { const q = k => document.querySelector(`#cmdBody [data-p="${k}"]`);
      return { kit: q('lift.kit').value.length > 10, knee: q('lift.mech.knee_x').value, ro: q('lift.mech.knee_x').readOnly, note: document.querySelector('#cmdBody [data-lib-note="kit"]').textContent }; });
    await p.fill('#cmdBody [data-p="lift.cyl_x"]', String(cx0 + 100)); await p.fill('#cmdBody [data-p="lift.hinge_x"]', String(hx0 + 100));
    await p.fill('#cmdBody [data-p="lift.mech.base_x"]', String(mech['lift.mech.base_x'] + 100));
    for (const k of ['lift.bore', 'lift.cyl_min', 'lift.cyl_stroke', 'lift.cyl_max']) await p.fill(`#cmdBody [data-p="${k}"]`, '');
    await p.selectOption('#cmdBody [data-lib-pick="cyl"]', CN);
    const cy57 = await p.evaluate(() => Object.fromEntries(['bore', 'cyl_min', 'cyl_stroke', 'cyl_max', 'cyl_name'].map(k => [k, document.querySelector(`#cmdBody [data-p="lift.${k}"]`).value])));
    ok('คลังชุดยก: เลือกชุดยกจากคลังแล้ว ช่องสลักหัวเข่า/ปลายก้านถูกล็อกให้โปรแกรมคิด และบอกว่าต้องกรอกเฉพาะตำแหน่งติดตั้ง',
      pk57.kit && pk57.knee === '' && pk57.ro === true && pk57.note.includes('ตำแหน่งติดตั้ง'), pk57);
    ok('คลังกระบอก: เลือกกระบอกจากคลังแล้วช่องของกระบอกถูกเติมให้ครบ', cy57.bore === '100' && cy57.cyl_min === '500' && cy57.cyl_stroke === '1500' && cy57.cyl_max === '2000' && cy57.cyl_name === CN, cy57);
    await p.screenshot({ path: `${out}/9_lib_form.png` });
    await p.click('#cmdOk'); await idle();
    const rn57 = await p.evaluate(() => ({ m: FEA.st.spec.lift.mech, kit: (FEA.st.spec.lift.kit || {}).name, hk: FEA.st.res.hoist_stroke || {}, shown: [!!document.querySelector('[data-hk-cyl]'), !!document.querySelector('[data-hk-kit]')] }));
    ok('คลังชุดยก: วิเคราะห์แล้วสลักหัวเข่าและสลักปลายก้านย้ายตามตำแหน่งติดตั้ง (ถอยหลัง 100 มม.) และหน้าผลบอกชื่อชุดยก/กระบอกที่ใช้คิด',
      rn57.kit === KN && Math.abs(rn57.m.knee_x - (mech['lift.mech.knee_x'] + 100)) < 0.05 && Math.abs(rn57.m.knee_d - mech['lift.mech.knee_d']) < 0.05
      && Math.abs(rn57.m.rod_x - (mech['lift.mech.rod_x'] + 100)) < 0.05 && Math.abs(rn57.m.rod_d - mech['lift.mech.rod_d']) < 0.05
      && rn57.hk.kit_name === KN && rn57.hk.cyl_name === CN && rn57.shown[0] && rn57.shown[1], { m: rn57.m, kit: rn57.kit, shown: rn57.shown });
    // ส่งออกงานเป็นไฟล์เดียว → เริ่มแบบอื่น → นำเข้ากลับ
    const [dl57] = await Promise.all([p.waitForEvent('download', { timeout: 60000 }), p.evaluate(() => FEA.jobExport())]);
    const fp57 = `${out}/smoke_job.rrsjob.json`; await dl57.saveAs(fp57);
    const job57 = JSON.parse(fs.readFileSync(fp57, 'utf8'));
    ok('ส่งออกงาน: ได้ไฟล์งานไฟล์เดียว มีรุ่นโปรแกรม ชนิดแบบ และค่าของแบบ (รวมชุดยกจากคลัง)',
      job57.format === 'rrs-cae-job' && job57.app === state.version && job57.kind === 'dump' && job57.spec.lift.kit.name === KN && job57.spec.id === undefined, { app: job57.app, name: job57.name });
    await p.click('.rbtn:has-text("พื้นเรียบ")'); await yes('drop'); await p.waitForFunction(() => FEA.st.spec.kind === 'flat', null, { timeout: 20000 }); await p.waitForTimeout(800);
    const [fc57] = await Promise.all([p.waitForEvent('filechooser', { timeout: 20000 }), p.evaluate(() => FEA.jobImportPick())]);
    await fc57.setFiles(fp57);
    await p.waitForFunction(() => !!document.querySelector('dialog.ask') || (FEA.st.spec.kind === 'dump' && !!FEA.st.spec.lift.kit), null, { timeout: 20000 });
    if (await p.locator('dialog.ask').count()) await yes('drop');
    await p.waitForFunction(() => FEA.st.spec.kind === 'dump' && !!FEA.st.spec.lift.kit, null, { timeout: 20000 });
    await p.waitForSelector('#cmdBody [data-lib-pick="kit"]', { state: 'attached', timeout: 15000 });
    const im57 = await p.evaluate(() => { const q = k => document.querySelector(`#cmdBody [data-p="${k}"]`);
      return { id: FEA.st.id, res: FEA.st.res == null, kit: FEA.st.spec.lift.kit.name, sel: document.querySelector('#cmdBody [data-lib-pick="kit"]').value, knee: +q('lift.mech.knee_x').value, ro: q('lift.mech.knee_x').readOnly, cyl: q('lift.cyl_name').value }; });
    ok('นำเข้างาน: เปิดไฟล์งานกลับมาในฟอร์มได้ค่าเดิม เป็นแบบใหม่ที่ยังไม่บันทึกลงทะเบียน',
      im57.id === null && im57.res && im57.kit === KN && im57.sel === KN && Math.abs(im57.knee - (mech['lift.mech.knee_x'] + 100)) < 0.05 && im57.ro && im57.cyl === CN, im57);
    // ลบรายการทดสอบออกจากคลัง — แบบบนจอยังเก็บขนาดของชุดยกไว้ในตัวแบบ
    for (const k of ['lift.bore', 'lift.hinge_x']) await opn(`#cmdBody [data-p="${k}"]`);
    await p.click('#cmdBody [data-lib-del="kit"]'); await yes('ok'); await p.waitForFunction(n => FEA.st.lib.kits.length === n, n0.k, { timeout: 20000 });
    await p.selectOption('#cmdBody [data-lib-pick="cyl"]', CN);
    await p.click('#cmdBody [data-lib-del="cyl"]'); await yes('ok'); await p.waitForFunction(n => FEA.st.lib.cyls.length === n, n0.c, { timeout: 20000 });
    const dl2 = await p.evaluate(() => ({ sel: document.querySelector('#cmdBody [data-lib-pick="kit"]').value, kit: document.querySelector('#cmdBody [data-p="lift.kit"]').value.length > 10 }));
    ok('คลังชุดยก/กระบอก: ลบรายการออกจากคลังได้ โดยแบบบนจอยังเก็บขนาดของชุดยกไว้ในตัวแบบ', dl2.sel === '__own__' && dl2.kit, dl2);
    await p.selectOption('#cmdBody [data-lib-pick="kit"]', '');
    await p.fill('#cmdBody [data-p="mesh"]', '120'); await p.click('#cmdOk'); await idle();
    const un57 = await p.evaluate(() => ({ kit: FEA.st.spec.lift.kit, knee: FEA.st.spec.lift.mech.knee_x, st: FEA.st.res.status }));
    ok('คลังชุดยก: ปลดชุดยกจากคลังแล้วค่าสลักที่คิดไว้ยังอยู่ให้แก้เองต่อได้', un57.kit === undefined && Math.abs(un57.knee - (mech['lift.mech.knee_x'] + 100)) < 0.05 && !!un57.st, un57);
  }
  // รุ่น 2.58: ตัวช่วยมุมยกที่ต้องการ (ทางเลือก + ปุ่มเติมลงฟอร์ม) และภาพช่วยกรอกของชุดยก/กระบอก
  {
    const opn = sel => p.evaluate(s => { const q = document.querySelector(s).closest('details'); if (q) q.open = true; }, sel);
    const ft0 = await p.evaluate(() => { const f = document.querySelector('[data-hk-fit]'), k = FEA.st.res.hoist_stroke || {};
      return { ks: f ? f.dataset.hkFit.split(',') : [], btn: f ? [...f.querySelectorAll('[data-fit]')].map(b => +b.dataset.fit) : [], want: (k.fit || {}).want,
        lines: ((k.fit || {}).lines || []).map(l => l.k), note: f ? f.textContent.includes('ยังไม่ได้ตรวจการชน') : false }; });
    const si = ft0.lines.indexOf('stop');
    ok('ตัวช่วยมุมยก: หัวข้อวิเคราะห์ระยะชักมีทางเลือกให้ได้มุมยกที่ต้องการ (กระบอกที่ต้องใช้ · ตัวหยุดมุมยก) มีปุ่มเติมลงฟอร์ม และบอกว่ายังไม่ได้ตรวจการชน/ที่ยึด',
      ft0.want === 30 && ft0.ks.join() === ft0.lines.join() && ft0.lines.includes('cyl') && si >= 0 && ft0.btn.includes(si) && ft0.note, ft0);
    await p.click(`[data-hk-fit] [data-fit="${si}"]`); await p.waitForTimeout(900);
    const ap = await p.evaluate(() => { const e = document.querySelector('#cmdBody [data-p="lift.tilt_stop"]');
      return e ? { v: e.value, mark: e.closest('.fld').classList.contains('assume'), open: e.closest('details').open } : null; });
    await p.click('#cmdOk'); await idle();
    const ft1 = await p.evaluate(() => { const k = FEA.st.res.hoist_stroke || {}; return { limit: k.limit, end: k.end, ks: ((k.fit || {}).lines || []).map(l => l.k), stop: FEA.st.spec.lift.tilt_stop }; });
    ok('ตัวช่วยมุมยก: กดปุ่มเติมลงฟอร์ม → ค่าถูกใส่ในช่อง (พื้นเหลือง รอกด ✓) วิเคราะห์ใหม่แล้วได้มุมยกตามที่ต้องการ และตัวช่วยบอกว่าตรงแล้ว',
      !!ap && ap.v === '30' && ap.mark && ap.open && ft1.limit === 'stop' && Math.abs(ft1.end - 30) < 0.1 && ft1.ks[0] === 'ok' && ft1.stop === 30, { ap, ft1 });
    await p.click('[data-fea="edit"]'); await p.waitForTimeout(1200);
    await p.waitForSelector('#cmdBody [data-hsk]', { state: 'attached', timeout: 15000 });
    for (const k of ['lift.mech.base_x', 'lift.bore', 'lift.hinge_x']) await opn(`#cmdBody [data-p="${k}"]`);
    const sk0 = await p.evaluate(() => { const h = document.querySelector('#cmdBody [data-hsk]'), c = document.querySelector('#cmdBody [data-csk]');
      return { mode: h.dataset.hsk, pts: h.querySelectorAll('svg .sk-pt').length, leg: h.querySelectorAll('.sk-leg [data-pt]').length, cyl: c ? c.textContent : '' }; });
    ok('ภาพช่วยกรอก: หัวข้อกลไกชุดยกมีภาพด้านข้างที่วาดตามค่าที่กรอก (สลัก 5 จุด) และหัวข้อกระบอกมีภาพวัดความยาวที่แสดงค่าที่กรอก',
      sk0.mode === 'real' && sk0.pts === 5 && sk0.leg === 5 && sk0.cyl.includes('หดสุด') && sk0.cyl.includes('ยืดสุด') && sk0.cyl.includes('2,000'), sk0);
    await p.click('#cmdBody [data-hsk] .sk-leg [data-pt="A"]'); await p.waitForTimeout(300);
    const sk1 = await p.evaluate(() => ({ f: document.activeElement && document.activeElement.dataset.p, on: !!document.querySelector('#cmdBody [data-hsk] svg .sk-pt.on[data-pt="A"]'),
      dim: !!document.querySelector('#cmdBody [data-hsk] svg .sk-dim') }));
    await p.fill('#cmdBody [data-p="lift.mech.rod_d"]', '47'); await p.waitForTimeout(300);
    const sk2 = await p.evaluate(() => ({ f: document.activeElement && document.activeElement.dataset.p, on: (document.querySelector('#cmdBody [data-hsk] svg .sk-pt.on') || { dataset: {} }).dataset.pt,
      cur: document.querySelector('#cmdBody [data-hsk] .sk-cur').textContent }));
    await p.fill('#cmdBody [data-p="lift.mech.rod_d"]', String(mech['lift.mech.rod_d']));
    await p.click('#cmdBody [data-csk] [data-cf="lift.cyl_max"] text'); await p.waitForTimeout(300);
    const sk3 = await p.evaluate(() => document.activeElement && document.activeElement.dataset.p);
    ok('ภาพช่วยกรอก: คลิกจุดในภาพ = ไปช่องกรอกของจุดนั้น · อยู่ในช่องไหน จุดนั้นถูกเน้นและภาพวาดใหม่ตามค่าที่พิมพ์ · คลิกตัวเลขในภาพกระบอก = ไปช่องนั้น',
      sk1.f === 'lift.mech.knee_x' && sk1.on && sk1.dim && sk2.f === 'lift.mech.rod_d' && sk2.on === 'B' && sk2.cur.includes('47') && sk3 === 'lift.cyl_max', { sk1, sk2, sk3 });
    await p.screenshot({ path: `${out}/10_sketch.png` });
  }
  // รุ่น 2.59: แรงตลอดช่วงยก · น้ำหนักลงเพลาและเสถียรภาพตอนเท (หัวข้อในหน้าผล + กราฟ + ค่าแรงในกล่องภาพจำลอง)
  {
    const opn = sel => p.evaluate(s => { const q = document.querySelector(s).closest('details'); if (q) q.open = true; }, sel);
    const num = t => parseFloat(String(t).replace(/,/g, ''));
    for (const k of ['vehicle.wheelbase', 'vehicle.track', 'lift.load_cg_h']) await opn(`#cmdBody [data-p="${k}"]`);
    const veh = { 'vehicle.wheelbase': 3000, 'vehicle.body_x0': 1300, 'vehicle.kerb_front': 1000, 'vehicle.kerb_rear': 700, 'vehicle.track': 1500, 'vehicle.floor_h': 950 };
    for (const [k, v] of Object.entries(veh)) await p.fill(`#cmdBody [data-p="${k}"]`, String(v));
    await p.click('#cmdOk'); await idle();
    const lt0 = await p.evaluate(() => { const k = FEA.st.res.lift_through || {}, d = document.querySelector('[data-lift-through]'), fo = k.force || { tab: [], curve: [] }, ax = k.axle || { tab: [] };
      return { has: !!d, warn: d ? d.dataset.liftThrough : null, wk: (k.warn || []).map(w => w.k).join(), end: k.end, by: k.end_by, start: fo.start ? fo.start.thrust : null,
        rows: d ? d.querySelectorAll('[data-lift-force] tbody tr').length : -1, tab: fo.tab.length, line: d ? (d.querySelector('[data-lift-chart] polyline.lc-line') || { getAttribute: () => '' }).getAttribute('points').split(' ').length : 0,
        curve: fo.curve.length, arows: d ? d.querySelectorAll('[data-lift-axle] tbody tr').length : -1, atab: ax.tab.length, acols: d ? d.querySelectorAll('[data-lift-axle] thead th').length : 0,
        side: !!k.side, need: (k.need || []).filter(q => q.k !== 'sub').length, txt: d ? d.textContent : '', st: FEA.st.res.status, rules: FEA.st.res.rules.some(r => String(r.key).includes('lift_through')) }; });
    ok('แรงตลอดช่วงยก: หน้าผลมีหัวข้อแรงตลอดช่วงยก — กราฟแรงกระบอกตามมุมยก ตารางแรงทุก 5° จนยกสุด และบอกว่าเป็นข้อมูล ไม่รวมในผลตัดสิน',
      lt0.has && lt0.by === 'stop' && Math.abs(lt0.end - 30) < 0.1 && lt0.tab >= 7 && lt0.rows === lt0.tab && lt0.curve > 10 && lt0.line === lt0.curve && lt0.start > 0
      && lt0.warn === lt0.wk && lt0.txt.includes('ไม่รวมในผลตัดสิน') && lt0.txt.includes('ไม่ไหลออก') && !lt0.rules, { ...lt0, txt: undefined });
    ok('น้ำหนักลงเพลา/เสถียรภาพตอนเท: กรอกข้อมูลรถ ระยะล้อ และความสูงท้องพื้นแล้ว มีตารางน้ำหนักลงเพลาตามมุมยกพร้อมความสูงจุดศูนย์ถ่วงและมุมเอียงข้าง (บอกว่าคิดแบบรถแข็ง ค่าสมมติของโปรแกรม)',
      lt0.arows === lt0.atab && lt0.atab === lt0.tab && lt0.acols === 6 && lt0.side && lt0.need === 0 && lt0.txt.includes('รถแข็ง') && lt0.txt.includes('ค่าสมมติของโปรแกรม'), { arows: lt0.arows, acols: lt0.acols });
    await p.evaluate(() => { const d = document.querySelector('[data-lift-through]'); d.open = true; d.querySelector('[data-lift-chart]').scrollIntoView({ block: 'center' }); });
    await p.waitForTimeout(300);
    await p.hover('[data-lift-through] [data-lc-hit]', { force: true }); await p.waitForTimeout(250);
    const tip59 = await p.evaluate(() => { const t = document.querySelector('[data-lift-through] [data-lc-tip]'); return { on: !t.hidden, txt: t.textContent }; });
    await p.screenshot({ path: `${out}/11_lift_through.png` });
    await p.click('[data-hoist-sim]');
    await p.waitForSelector('#hsDlg:not([hidden]) [data-hs-cv]', { timeout: 15000 }); await p.waitForTimeout(500);
    const th59 = await p.evaluate(() => { const d = document.querySelector('#hsDlg'), sl = d.querySelector('[data-hs-deg]'), o = d.querySelector('[data-hs-o="thrust"]');
      const at = v => { sl.value = v; sl.dispatchEvent(new Event('input', { bubbles: true })); return o ? o.textContent : null; };
      return { a: at(0), b: at(sl.max), sec: !!d.querySelector('[data-lift-through]') }; });
    await p.click('#hsDlg [data-hs-close]'); await p.waitForTimeout(300);
    ok('แรงตลอดช่วงยก: ชี้บนกราฟแล้วบอกมุมยกและแรงกระบอก · กล่องภาพจำลองการยกแสดงแรงกระบอก ณ มุมที่ภาพแสดง (0° = ค่าตอนเริ่มยก และเปลี่ยนตามมุม)',
      tip59.on && tip59.txt.includes('มุมยก') && tip59.txt.includes('กก.') && th59.sec && Math.abs(num(th59.a) - lt0.start) <= 1 && num(th59.b) !== num(th59.a), { tip59, th59 });
    // ลบระยะล้อออก = ไม่เดาค่า: ไม่มีเสถียรภาพด้านข้าง และมีปุ่มพาไปช่องที่ต้องกรอก
    await p.click('[data-fea="edit"]'); await p.waitForTimeout(1200);
    await p.waitForSelector('#cmdBody [data-p="vehicle.track"]', { state: 'attached', timeout: 15000 });
    await opn('#cmdBody [data-p="vehicle.track"]');
    await p.fill('#cmdBody [data-p="vehicle.track"]', ''); await p.click('#cmdOk'); await idle();
    const nd59 = await p.evaluate(() => ({ side: FEA.st.res.lift_through.side, need: (FEA.st.res.lift_through.need || []).map(q => q.k).filter(k => k !== 'sub').join(), btn: !!document.querySelector('[data-lift-need="side"] [data-fea-fix="vehicle.track"]'),
      acols: document.querySelectorAll('[data-lift-through] [data-lift-axle] thead th').length }));
    await p.evaluate(() => document.querySelector('[data-lift-need="side"] [data-fea-fix]').click()); await p.waitForTimeout(1200);
    const fc59 = await p.evaluate(() => document.activeElement && document.activeElement.dataset.p);
    ok('เสถียรภาพตอนเท: ไม่ได้กรอกระยะล้อ = ไม่เดาค่า ไม่มีมุมเอียงข้าง และมีปุ่มพาไปช่องที่ต้องกรอก',
      nd59.side === null && nd59.need === 'side' && nd59.btn && nd59.acols === 4 && fc59 === 'vehicle.track', { nd59, fc59 });
  }
  // รุ่น 2.60: บานพับท้าย · จุดหมุนบนเฟรมล่าง · ข้อมูลรอยเชื่อม (ฟอร์มยังเปิดอยู่จากข้อก่อน)
  {
    await p.waitForSelector('#cmdBody [data-p="lift.parts.hinge_pin_d"]', { state: 'attached', timeout: 15000 });
    await p.evaluate(() => { const q = document.querySelector('#cmdBody [data-p="lift.parts.hinge_pin_d"]').closest('details'); if (q) q.open = true; });
    const ph60 = await p.evaluate(() => document.querySelector('#cmdBody [data-p="lift.parts.weld_allow"]').placeholder);
    for (const [k, v] of Object.entries({ 'lift.parts.hinge_pin_d': 32, 'lift.parts.lug_weld': 600 })) await p.fill(`#cmdBody [data-p="${k}"]`, String(v));
    await p.click('#cmdOk'); await idle();
    const h60 = await p.evaluate(() => { const r = FEA.st.res, g = k => r.rules.find(q => q.key === k), w = g('weld_lug'), hp = g('hinge_s_pin');
      return { keys: r.rules.map(q => String(q.key)).filter(k => /^(hinge_s_|base_s_|weld_)/.test(k)).sort().join(), old: r.rules.filter(q => String(q.key).startsWith('hoist_s_')).length,
        info: r.rules.filter(q => /^(hinge_s_|base_s_|weld_)/.test(String(q.key))).every(q => q.status === 'info' && !q.limit),
        hp: hp ? { v: hp.value, u: hp.u, dfl: (hp.defaults || []).join(), where: hp.where } : null, w: w ? { unit: w.unit, v: w.value, throat: w.weld.throat, where: w.where } : null,
        todo: (r.hoist_todo || []).map(q => q.k), btn: !!document.querySelector('[data-hoist-todo] [data-fea-fix^="lift.parts."]'),
        tbl: [...document.querySelectorAll('.fea-tbl tr')].filter(t => t.textContent.includes('สลักบานพับท้าย') || t.textContent.includes('รอยเชื่อมหูยก')).length }; });
    ok('บานพับท้าย/จุดหมุนบนเฟรมล่าง: ตารางข้อกำหนดมีแถวข้อมูลกำลังของสลักและหูบานพับ กับหูจุดหมุน จากแรงสูงสุดตลอดช่วงยก (ไม่มีเกณฑ์ ไม่ตัดสิน) และแถวเดิมยังครบ',
      h60.keys === 'base_s_lug,hinge_s_lug,hinge_s_pin,weld_lug' && h60.old === 5 && h60.info && h60.hp && h60.hp.v > 0 && h60.hp.u > 0 && !h60.hp.dfl.includes('hinge_pin_d')
      && h60.hp.where.includes('แรงสูงสุดตลอดช่วงยก') && h60.hp.where.includes('ไม่รวมในผลตัดสิน') && !h60.todo.includes('hinge_pin_d') && h60.todo.includes('hinge_t') && h60.tbl >= 2,
      { ...h60, hp: h60.hp && { ...h60.hp, where: undefined }, w: undefined });
    ok('รอยเชื่อม: กรอกความยาวรอยเชื่อมแล้วได้แรงต่อความยาว (นิวตัน/มม.) เป็นข้อมูล · ยังไม่กรอกค่าที่ยอมให้ = ไม่บอกขนาดรอยเชื่อม และช่องค่าที่ยอมให้ไม่มีค่าตั้งต้น',
      h60.w && h60.w.unit === 'นิวตัน/มม.' && h60.w.v > 0 && h60.w.throat === null && h60.w.where.includes('ให้วิศวกรกำหนด') && h60.w.where.includes('ไม่ใช่ผลตรวจรอยเชื่อม')
      && ph60.includes('ไม่มีค่าตั้งต้น'), { w: h60.w && { ...h60.w, where: undefined }, ph60 });
    await p.evaluate(() => document.querySelector('[data-hoist-todo] [data-fea-fix]').click()); await p.waitForTimeout(1200);
    const fc60 = await p.evaluate(() => document.activeElement && document.activeElement.dataset.p);
    ok('ชุดยก — ต้องกรอกเพิ่ม: มีปุ่มพาไปช่องกรอกขนาดชิ้นส่วนของชุดยก', h60.btn && String(fc60 || '').startsWith('lift.parts.'), { fc60 });
  }
  // รุ่น 2.61: บันทึกผู้รับรองผูกกับฉบับ · ป้ายในทะเบียน · เอกสารส่งฝ่ายผลิต (สร้างแบบทดสอบผ่าน API แล้วลบคืนเมื่อจบ)
  {
    if (await p.$('#cmdX')) { await p.click('#cmdX'); await p.waitForTimeout(500); }
    const jf = (u, o) => p.evaluate(async ([u, o]) => { const r = await fetch(u, o ? { method: o.m || 'POST', headers: { 'Content-Type': 'application/json' }, body: o.b ? JSON.stringify(o.b) : undefined } : undefined);
      const t = await r.text(); let j = null; try { j = JSON.parse(t); } catch (e) { /* หน้า HTML */ } return { s: r.status, j, t: j ? '' : t }; }, [u, o]);
    const n0 = (await jf('/api/fea/models')).j.models.length;
    const d61 = (await jf('/api/fea/defaults?kind=flat')).j.spec;
    d61.assumed = (d61.assumed || []).filter(a => a.k !== 'example');
    Object.assign(d61, { name: 'ทดสอบหน้าจอ 2.61', mesh: 150, stage: 'new', payload_kg: 250 });
    const s61 = (await jf('/api/fea/run', { b: { spec: d61, save: true, detail: false } })).j;
    await p.evaluate(() => { FEA.st.touched = false; FEA.st.dirty = false; });
    await p.click('.rbtn:has-text("ทะเบียนแบบ")'); await p.waitForSelector(`[data-fea-open="${s61.id}"]`, { timeout: 15000 });
    const pk0 = await p.locator(`[data-fea-pack="${s61.id}"]`).count();
    await p.click(`[data-fea-open="${s61.id}"]`); await idle();
    const c0 = await p.evaluate(() => { const c = document.querySelector('[data-rdy]'); return { st: c && c.dataset.rdy, appr: !!document.querySelector('[data-rdy-act] [data-fea="appr"]'), cls: c ? c.className : '' }; });
    ok('การ์ดสถานะงานของฉบับที่บันทึกแล้วและผ่านการคำนวณ: มีปุ่ม "บันทึกการรับรองฉบับนี้" และยังไม่ขึ้นว่ารับรองแล้ว · ทะเบียนมีปุ่มเอกสารผลิต',
      s61.ready && s61.ready.state === 'open' && c0.st === 'open' && c0.appr && !c0.cls.includes('approved') && pk0 === 1, { ...c0, pk0, state: s61.ready && s61.ready.state });
    // รุ่น 2.62: หน้าผลวัดจริงมีปุ่มพิมพ์ใบบันทึกทดสอบคันแรก และชนิดการวัดของดั้มพ์ / กระบะบนรถ (ไม่บันทึกอะไร)
    await p.locator('button[data-fea="meas"]').first().click(); await p.waitForSelector('.panel.meas', { timeout: 15000 });
    const ts62 = await p.evaluate(() => { const a = document.querySelector('.panel.meas [data-testsheet]'); return a ? a.getAttribute('href') : ''; });
    await p.locator('.panel.meas [data-fea="measnew"]').first().click(); await p.waitForSelector('[data-meas-form] select[data-m="type"]', { timeout: 15000 });
    const ty62 = await p.evaluate(() => [...document.querySelectorAll('[data-meas-form] select[data-m="type"] option')].map(o => o.value + '=' + o.textContent).join('|'));
    const sh62 = (await jf(`/api/fea/testsheet?id=${s61.id}`)).t;
    ok('ผลวัดจริง (2.62): ปุ่ม "พิมพ์ใบบันทึกทดสอบคันแรก" ชี้ไปใบของแบบนี้ · ชนิดการวัดมีมุมยกสุดและชั่งเพลาของรถ · ใบไม่มีช่องตัดสิน',
      ts62 === `/api/fea/testsheet?id=${s61.id}` && ty62.includes('tilt_max=มุมยกสุด') && ty62.includes('weigh_front=') && ty62.includes('weigh_vehicle=')
      && sh62.includes('ใบบันทึกทดสอบคันแรก') && sh62.includes('ไม่มีช่องตัดสิน') && !sh62.includes('ผ่าน'), { ts62, ty: ty62.slice(0, 160), len: sh62.length });
    await p.evaluate(() => { FEA.st.touched = false; FEA.st.dirty = false; });
    await p.click('.rbtn:has-text("ทะเบียนแบบ")'); await p.waitForSelector(`[data-fea-open="${s61.id}"]`, { timeout: 15000 });
    await p.click(`[data-fea-open="${s61.id}"]`); await idle();
    await p.click('[data-rdy-act] [data-fea="appr"]'); await p.waitForSelector('dialog.appr');
    await p.click('dialog.appr [data-appr-ok]'); await p.waitForTimeout(300);
    const e1 = await p.locator('dialog.appr [data-appr-err]').innerText();
    await p.fill('dialog.appr [data-appr-by]', 'วิศวกร ทดสอบ');
    await p.click('dialog.appr [data-appr-ok]'); await p.waitForTimeout(300);
    const e2 = await p.locator('dialog.appr [data-appr-err]').innerText();
    const dlg = await p.locator('dialog.appr').innerText();
    ok('หน้าต่างบันทึกการรับรอง: ไม่กรอกชื่อ หรือมีเรื่องค้างแต่ไม่ให้เหตุผล = เตือนในหน้าต่าง ไม่ส่งคำสั่ง · บอกว่าชื่อที่พิมพ์ไม่ใช่ลายมือชื่อ',
      e1.includes('ชื่อผู้รับรอง') && e2.includes('เรื่องค้าง') && dlg.includes('ไม่ใช่ลายมือชื่อ') && dlg.includes('แก้หรือลบไม่ได้'), { e1, e2 });
    await p.fill('dialog.appr [data-appr-note]', 'ตรวจเรื่องค้างกับของจริงแล้ว');
    await p.click('dialog.appr [data-appr-ok]'); await p.waitForSelector('dialog.appr', { state: 'detached', timeout: 15000 }); await p.waitForTimeout(900);
    const c1 = await p.evaluate(() => { const c = document.querySelector('[data-rdy]'); return { st: c.dataset.rdy, cls: c.className, head: c.querySelector('[data-rdy-head]').innerText,
      acts: [...c.querySelectorAll('[data-rdy-act] [data-fea]')].map(x => x.dataset.fea).join(), line: (c.querySelector('[data-rdy-appr]') || {}).innerText || '' }; });
    ok('รับรองแล้ว: การ์ดขึ้น "รับรองแล้ว · ฉบับ R1 · โดย … · วันที่ …" จากบันทึก — ปุ่มหลักเป็นเอกสารส่งฝ่ายผลิต มีปุ่มถอนการรับรอง และยังบอกผลคำนวณกับเรื่องค้าง',
      c1.st === 'open' && c1.cls.includes('approved') && c1.head.includes('รับรองแล้ว · ฉบับ R1 · โดย วิศวกร ทดสอบ') && c1.acts.startsWith('pack') && c1.acts.includes('unappr')
      && c1.line.includes('เรื่องค้าง') && c1.line.includes('ไม่ใช่ลายมือชื่อ'), c1);
    const pg = (await jf(`/api/fea/pack?id=${s61.id}`)).t;
    ok('เอกสารส่งฝ่ายผลิต: ใบสรุปผลขึ้นแถบรับรองแล้วพร้อมชื่อ · มีรายการเหล็กโครงหลัก · ไม่เรียกว่าใบเบิกเหล็ก และไม่มีคำว่าพร้อมผลิต',
      pg.includes('รับรองแล้ว · ฉบับ R1') && pg.includes('วิศวกร ทดสอบ') && pg.includes('รายการเหล็กโครงหลัก') && pg.includes('สิ่งที่โปรแกรมไม่ได้ตรวจ') && !pg.includes('ใบเบิกเหล็ก') && !pg.includes('พร้อมผลิต'), pg.length);
    await p.click('.rbtn:has-text("ทะเบียนแบบ")'); await p.waitForSelector('[data-appr-tag="current"]', { timeout: 15000 });
    const tg = await p.locator('[data-appr-tag="current"]').first().innerText();
    await p.click(`[data-fea-revs="${s61.id}"]`); await p.waitForSelector('[data-appr-log]:not([data-appr-log="0"])', { timeout: 15000 });
    const lg = await p.locator('[data-appr-log]').innerText();
    await p.click(`[data-fea-del="${s61.id}"]`); await p.waitForTimeout(600);
    const still = (await jf('/api/fea/models')).j.models.some(m => m.id === s61.id);
    ok('ทะเบียนแบบ: ป้าย "รับรองแล้ว R1" · ประวัติมีบันทึกการรับรอง · กดลบแบบที่รับรองแล้วไม่ถูกลบ',
      tg.includes('รับรองแล้ว R1') && lg.includes('วิศวกร ทดสอบ') && lg.includes('รับรองทั้งที่ยังมีเรื่องค้าง') && still, { tg, still });
    await p.click(`[data-fea-open="${s61.id}"]`); await idle();
    await p.click('[data-rdy-act] [data-fea="unappr"]'); await p.waitForSelector('dialog.appr');
    await p.fill('dialog.appr [data-appr-by]', 'วิศวกร ทดสอบ'); await p.fill('dialog.appr [data-appr-note]', 'จบการทดสอบหน้าจอ');
    await p.click('dialog.appr [data-appr-ok]'); await p.waitForSelector('dialog.appr', { state: 'detached', timeout: 15000 }); await p.waitForTimeout(900);
    const c2 = await p.evaluate(() => { const c = document.querySelector('[data-rdy]'); return { cls: c.className, appr: !!document.querySelector('[data-rdy-act] [data-fea="appr"]') }; });
    // รุ่น 2.63: ใบสั่งงานช่างของผู้ช่วยเก็บกับฉบับตอนบันทึกผล — จำลองการกด "ใช้แบบที่แก้แล้ว" ด้วยคำแนะนำสมมุติ (ไม่รันผู้ช่วยจริง)
    const xn63 = await p.evaluate(() => { const s = FEA.st.spec, xn = Math.round((s.cross.x[0] + s.cross.x[1]) / 2), fx = JSON.parse(JSON.stringify(s));
      fx.cross.x = s.cross.x.concat([xn]).sort((a, b) => a - b);
      FEA.st.adv = { mode: 'redesign', focus: 'all', ball: 'fix', spec: fx, notes: [], rule_notes: [],
        changes: [{ part: 'คานขวาง', from: s.cross.x.length + ' เส้น', to: fx.cross.x.length + ' เส้น', how: 'เพิ่มคานขวาง', detail: { what: 'เพิ่มคานขวาง 1 เส้น', where: ['ที่ระยะ ' + xn + ' มม.'], check: 'วัดจากขอบหน้าพื้น' } }] };
      FEA.st.advSig = JSON.stringify(s);      // รุ่น 2.70: คำแนะนำผูกกับค่าแบบตอนที่คิด — คำแนะนำสมมุตินี้คิดจากค่าบนจอตอนนี้
      return xn; });
    await p.evaluate(() => { FEA._applyAdvice(); }); await idle();
    const wo1 = await p.evaluate(() => (FEA.st.wo ? { n: FEA.st.wo.changes.length, base: !!FEA.st.wo.base } : null));
    await p.evaluate(() => { FEA.run(true); }); await idle(); await p.waitForTimeout(1200);
    const wo2 = await p.evaluate(() => ({ pending: !!FEA.st.wo, rev: FEA.st.res && FEA.st.res.rev, has: !!(FEA.st.res && FEA.st.res.workorder), err: (FEA.st.res && FEA.st.res.workorder_err) || '' }));
    const wop = await jf(`/api/fea/workorder?id=${s61.id}`);
    await p.evaluate(() => { FEA.st.touched = false; FEA.st.dirty = false; });
    await p.click('.rbtn:has-text("ทะเบียนแบบ")'); await p.waitForSelector(`[data-fea-revs="${s61.id}"]`, { timeout: 15000 });
    try { await p.waitForSelector('[data-fea-work]', { timeout: 4000 }); } catch (e) { await p.click(`[data-fea-revs="${s61.id}"]`); }
    await p.waitForSelector('[data-fea-work]', { timeout: 15000 });
    const wl = await p.evaluate(() => [...document.querySelectorAll('[data-fea-work]')].map(a => a.dataset.feaWork + ':' + a.getAttribute('href')).join('|'));
    ok('ใบสั่งงานช่าง (2.63): กดใช้แบบที่ผู้ช่วยแก้แล้วบันทึกผล = เก็บใบกับฉบับใหม่ · ประวัติมีปุ่ม "ใบสั่งงานช่าง" เฉพาะฉบับนั้น · เปิดใบได้',
      wo1 && wo1.n === 1 && wo1.base && !wo2.pending && wo2.has && !wo2.err && wop.s === 200 && wop.t.includes('1. สิ่งที่ต้องทำ') && wop.t.includes(xn63.toLocaleString('en-US'))
      && wl === `${wo2.rev}:/api/fea/workorder?id=${s61.id}&rev=${wo2.rev}`, { wo1, wo2, wl, s: wop.s });
    const del = await jf(`/api/fea/model?id=${s61.id}`, { m: 'DELETE' });
    const n1 = (await jf('/api/fea/models')).j.models.length;
    await p.evaluate(() => { FEA.st.id = null; FEA.st.touched = false; });
    ok('ถอนการรับรอง (ชื่อ + เหตุผล): การ์ดกลับเป็นยังไม่ได้รับรอง · ลบแบบทดสอบได้ ทะเบียนกลับเท่าเดิม', !c2.cls.includes('approved') && c2.appr && del.s === 200 && n1 === n0, { ...c2, del: del.s, n0, n1 });
  }
  // รุ่น 2.70: ปิดฟอร์มด้วย Esc/✕ — ฟอร์มที่ยังไม่ได้พิมพ์อะไรปิดเลย · มีค่าที่พิมพ์ค้างต้องถามก่อนทิ้ง (ไม่วิเคราะห์ ไม่บันทึก)
  {
    await p.evaluate(() => { FEA.st.touched = false; FEA.st.dirty = false; });
    const askT = () => p.evaluate(() => { const d = document.querySelector('dialog.ask[open]'); return d ? d.querySelector('h3').textContent : null; });
    const mesh0 = await p.evaluate(() => FEA.st.spec.mesh);
    await p.click('.rbtn:has-text("ขนาดและโครง")'); await p.waitForSelector('#cmdBody [data-p="mesh"]', { timeout: 15000 }); await p.waitForTimeout(500);
    await p.keyboard.press('Escape'); await p.waitForTimeout(500);
    const e1 = { form: await p.evaluate(() => !!document.querySelector('#cmdBody [data-p="mesh"]')), ask: await askT() };
    if (e1.ask) { await p.click('dialog.ask[open] button[data-v="drop"]'); await p.waitForTimeout(300); }
    await p.click('.rbtn:has-text("ขนาดและโครง")'); await p.waitForSelector('#cmdBody [data-p="mesh"]', { timeout: 15000 }); await p.waitForTimeout(500);
    await p.fill('#cmdBody [data-p="mesh"]', String(mesh0 === 111 ? 112 : 111));
    await p.keyboard.press('Escape'); await p.waitForTimeout(600);
    const e2 = { form: await p.evaluate(() => !!document.querySelector('#cmdBody [data-p="mesh"]')), ask: await askT() };
    if (e2.ask) { await p.click('dialog.ask[open] button[data-v=""]'); await p.waitForTimeout(300); }
    const e3 = { form: await p.evaluate(() => !!document.querySelector('#cmdBody [data-p="mesh"]')), ask: await askT() };
    await p.click('#cmdX'); await p.waitForTimeout(600);
    const e4 = { ask: await askT() };
    if (e4.ask) { await p.click('dialog.ask[open] button[data-v="drop"]'); await p.waitForTimeout(400); }
    const e5 = await p.evaluate(() => ({ form: !!document.querySelector('#cmdBody [data-p="mesh"]'), mesh: FEA.st.spec.mesh, dlg: !!document.querySelector('dialog[open]') }));
    ok('ปิดฟอร์ม (2.70): ยังไม่ได้พิมพ์ = Esc ปิดเลย · พิมพ์ค่าแล้ว = Esc และ ✕ ถามก่อน · กลับไปที่ฟอร์มได้ · ทิ้งค่าแล้วแบบไม่เปลี่ยน',
      !e1.form && !e1.ask && e2.form && !!e2.ask && e3.form && !e3.ask && !!e4.ask && !e5.form && !e5.dlg && e5.mesh === mesh0, { e1, e2, e3, e4, e5 });
  }
  // รุ่น 2.71: ช่องช่วงคานยาวและช่องใหม่ของวิเคราะห์เชิงลึกในฟอร์ม · แบบร่างแยกต่อแท็บของเบราว์เซอร์
  {
    await p.click('.rbtn:has-text("ขนาดและโครง")'); await p.waitForSelector('#cmdBody [data-p="mesh"]', { timeout: 15000 }); await p.waitForTimeout(400);
    const f71 = await p.evaluate(() => { const q = k => document.querySelector(`#cmdBody [data-p="${k}"]`);
      return { x0: !!q('rails.x0'), x1: !!q('rails.x1'), note: !!document.querySelector('#cmdBody [data-railspan]'), kind: FEA.st.spec.kind, lift: !!q('adv.lift_s'), fw: !!q('adv.fat_weld') }; });
    await p.keyboard.press('Escape'); await p.waitForTimeout(500);
    if (await p.locator('dialog.ask[open]').count()) { await p.click('dialog.ask[open] button[data-v="drop"]'); await p.waitForTimeout(300); }
    ok('ฟอร์ม (2.71): มีช่องจุดเริ่ม/สิ้นสุดคานยาว และช่องชั้นรายละเอียดความล้าของรอยเชื่อม · ดั้มพ์มีช่องเวลายกกระบะ',
      f71.x0 && f71.x1 && f71.note && f71.fw && f71.lift === (f71.kind === 'dump'), f71);
    const tabS = q => q.evaluate(() => ({ id: sessionStorage.getItem('rrs.tab'), keys: Object.keys(localStorage).filter(k => k.startsWith('rrs.fea.cur')).sort(),
      locks: !!(navigator.locks && navigator.locks.request && navigator.locks.query), L: FEA.st.spec.L, kind: FEA.st.spec.kind }));
    const t1 = await tabS(p);
    const p2 = await ctx.newPage();
    p2.on('pageerror', e => errs.push('PAGE2 ' + e.message));
    await p2.goto(url); await p2.waitForFunction(() => typeof FEA !== 'undefined' && FEA.st && FEA.st.spec && FEA.st.models, null, { timeout: 60000 }); await p2.waitForTimeout(800);
    const t2 = await tabS(p2);
    await p2.close(); await p.waitForTimeout(300);
    const t3 = await tabS(p);
    ok('แบบร่างแยกต่อแท็บ (2.71): แต่ละแท็บมีรหัสและที่เก็บแบบร่างของตัวเอง · แท็บใหม่ไม่ทับและไม่รับช่วงแบบร่างของแท็บที่ยังเปิดอยู่',
      !!t1.id && !!t2.id && t1.id !== t2.id && t1.keys.includes('rrs.fea.cur.' + t1.id) && !t1.keys.includes('rrs.fea.cur')
      && (!t1.locks || (t2.keys.includes('rrs.fea.cur.' + t1.id) && t2.keys.includes('rrs.fea.cur.' + t2.id))) && t3.id === t1.id && t3.L === t1.L && t3.kind === t1.kind,
      { t1, t2, t3 });
  }
  // รุ่น 2.73: ช่อง "กลับด้าน" ในแผงเลือกหน้าตัด · ปุ่มยกเลิกงานคำนวณ
  {
    await p.click('.rbtn:has-text("ขนาดและโครง")'); await p.waitForSelector('#cmdBody [data-p="mesh"]', { timeout: 15000 }); await p.waitForTimeout(400);
    const q73 = '#cmdBody [data-t="sec"]';
    const v73 = await p.inputValue(q73);
    const setSec = async (t, kind) => {
      await p.evaluate(([q, v]) => { const el = document.querySelector(q), d = el.closest('details'); if (d) d.open = true; el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); el.dispatchEvent(new Event('change', { bubbles: true })); }, [q73, t]);
      if (kind) await p.waitForFunction(([q, k]) => { const el = document.querySelector(q); return !!(el._sec && el._sec.pieces && el._sec.pieces[0] && el._sec.pieces[0].kind === k); }, [q73, kind], { timeout: 20000 }).catch(() => { });
      await p.waitForTimeout(300);
    };
    // เปิดแผงเลือกหน้าตัดใหม่ทุกครั้ง (แผงที่เปิดค้างยังเป็นของหน้าตัดก่อนหน้า) แล้วอ่านช่อง "กลับด้าน"
    const panel73 = () => p.evaluate(q => { const f = document.querySelector(q).closest('.secf'), bx = f.querySelector('.sec-pick'), bt = f.querySelector('[data-secpick]');
      if (!bx.hidden) bt.click(); bt.click(); const c = bx.querySelector('[data-sk-mir]'); return { has: !!c, on: !!(c && c.checked) }; }, q73);
    const tick73 = async () => { await p.evaluate(q => document.querySelector(q).closest('.secf').querySelector('[data-sk-mir]').click(), q73); await p.waitForTimeout(400); return p.inputValue(q73); };
    await setSec('channel 100x50x3', 'channel');
    const a1 = await panel73();
    const t1 = a1.has ? await tick73() : '';
    const a2 = await panel73();
    const t2 = a2.has ? await tick73() : '';
    await setSec('box 100x50x3', 'box');
    const a3 = await panel73();
    await p.evaluate(q => { const f = document.querySelector(q).closest('.secf'); if (!f.querySelector('.sec-pick').hidden) f.querySelector('[data-secpick]').click(); }, q73);
    await setSec(v73);
    await p.keyboard.press('Escape'); await p.waitForTimeout(500);
    if (await p.locator('dialog.ask[open]').count()) { await p.click('dialog.ask[open] button[data-v="drop"]'); await p.waitForTimeout(300); }
    ok('แผงเลือกหน้าตัด (2.73): รางมีช่อง "กลับด้าน" · ติ๊กแล้วรหัสได้ @m ต่อท้าย เอาออกแล้วหาย · เหล็กกล่อง (สมมาตร) ไม่มีช่องนี้',
      a1.has && !a1.on && /@m$/.test(t1) && a2.on && !/@m/.test(t2) && !a3.has, { a1, t1, a2, t2, a3 });
    // ยกเลิกงานคำนวณ: ปุ่มขึ้นระหว่างงาน กดแล้วหน้าจอกลับมาว่างงาน — งานที่จบไปก่อนคำสั่งถึงเครื่องจะจบตามปกติพร้อมผล (ยอมทั้งสองแบบ)
    const r0 = await p.evaluate(() => ({ st: FEA.st.res ? FEA.st.res.status : null, n: FEA.st.models.length }));
    await p.evaluate(() => { if (typeof openDoc === 'function') openDoc('fea'); }); await p.waitForTimeout(600);      // กลับหน้างานหลัก (ข้อก่อนหน้าอาจค้างที่แท็บเอกสารอื่น)
    if (await p.locator('[data-fea="run"]:not([disabled])').count()) await p.click('[data-fea="run"]'); else await p.evaluate(() => { FEA.run(false); });
    const seen = await p.waitForSelector('#swCancel:not([hidden])', { timeout: 30000 }).then(() => true).catch(() => false);
    const strip = await p.evaluate(() => !!document.querySelector('[data-fea="jobcancel"]'));
    if (seen) await p.evaluate(() => { const c = document.querySelector('#swCancel'); if (c && !c.hidden) c.click(); });
    await idle();
    const r1 = await p.evaluate(() => ({ busy: !!FEA.st.busy, job: FEA.st.jobId || null, strip: !!document.querySelector('[data-fea="jobcancel"]'), st: FEA.st.res ? FEA.st.res.status : null,
      n: FEA.st.models.length, toast: document.querySelector('#toast').hidden ? '' : document.querySelector('#toast').textContent }));
    await p.evaluate(() => { const x = document.querySelector('#swDlg [data-sw="hide"]'); if (x) x.click(); }); await p.waitForTimeout(300);
    ok('ยกเลิกงาน (2.73): ระหว่างวิเคราะห์มีปุ่มยกเลิกในหน้าต่างสถานะและบนหน้าเอกสาร · กดแล้วหน้าจอกลับมาว่างงาน ผลเดิมไม่เปลี่ยน ไม่มีแบบถูกบันทึก',
      seen && strip && !r1.busy && !r1.job && !r1.strip && r1.n === r0.n && (/ยกเลิกงานคำนวณแล้ว/.test(r1.toast) ? r1.st === r0.st : !!r1.st), { r0, r1, seen, strip });
  }
  // รุ่น 2.76: แท็บผู้ช่วย AI — ยังไม่ตั้งกุญแจ = หน้าเริ่มใช้ ไม่มีอะไรถูกส่งออก
  // ถ้าโปรแกรมถูกชี้ไปที่เซิร์ฟเวอร์ Claude จำลองในเครื่อง (ตัวแปร RRS_CAE_AI_URL — CI ตั้งให้) จะทดสอบถาม–ตอบจริงทั้งเส้น แล้วลบกุญแจทดสอบคืน
  {
    await p.evaluate(() => { if (typeof openDoc === 'function') openDoc('fea'); }); await p.waitForTimeout(400);
    const ai0 = await p.evaluate(() => fetch('/api/ai/status').then(r => r.json()));
    const aS = () => p.evaluate(() => ({ tabs: [...document.querySelectorAll('#docTabs .dtab')].map(x => x.dataset.doc).join(), act: activeDoc, rt: ribbonTab,
      page: !document.querySelector('#aiPage').hidden, doc: !document.querySelector('#docPage').hidden,
      setup: !!document.querySelector('#aiPage .ai-setup'), off: !!(document.querySelector('#aiInput') || {}).disabled }));
    await p.click('#ribbonTabs [data-rt="ai"]');
    await p.waitForSelector('#aiPage .ai-wrap', { timeout: 15000 });
    await p.waitForFunction(() => !!AI.st.info, null, { timeout: 15000 });
    const a1 = await aS();
    ok('ผู้ช่วย AI (2.76): เป็นแท็บแยก เปิดเป็นหน้าเอกสารของตัวเอง แถบคำสั่งเปลี่ยนเป็นของผู้ช่วย',
      a1.tabs.split(',').includes('ai') && a1.act === 'ai' && a1.rt === 'ai' && a1.page && !a1.doc && /กุญแจและรุ่นโมเดล/.test(await p.textContent('#ribbon')), a1);
    if (!ai0.configured) {
      await p.waitForSelector('#aiPage .ai-setup', { timeout: 15000 });
      const a2 = await aS();
      const same = await p.evaluate(() => { document.querySelector('#aiPage .ai-wrap')._keep = 1; for (let i = 0; i < 4; i++) renderDocs(); return document.querySelector('#aiPage .ai-wrap')._keep === 1; });
      ok('ผู้ช่วย AI (2.76): ยังไม่ตั้งกุญแจ = หน้าเริ่มใช้ บอกว่าข้อมูลจะถูกส่งไปที่ไหน ช่องถามปิดไว้ · หน้าไม่ถูกสร้างใหม่เมื่อหน้าจออื่นวาดซ้ำ',
        a2.setup && a2.off && same && /Anthropic/.test(await p.textContent('#aiPage .ai-setup')), a2);
    }
    await p.screenshot({ path: `${out}/12_ai.png` });
    if (ai0.custom_url && ai0.sdk && !ai0.configured && !ai0.key_stored) {
      try {
        await p.click('#aiPage .ai-setup [data-ai="set"]');
        await p.waitForSelector('dialog.ai-set[open]', { timeout: 15000 });
        await p.fill('dialog.ai-set [data-k="key"]', 'test-key-ui-0001');
        await p.click('dialog.ai-set [data-v="test"]');
        await p.waitForFunction(() => ['ok', 'err'].some(k => { const e = document.querySelector(`dialog.ai-set [data-s="${k}"]`); return e && !e.hidden && e.textContent; }), null, { timeout: 60000 });
        const s1 = await p.evaluate(() => ({ ok: !document.querySelector('dialog.ai-set [data-s="ok"]').hidden, src: document.querySelector('dialog.ai-set [data-s="src"]').textContent,
          val: document.querySelector('dialog.ai-set [data-k="key"]').value, err: document.querySelector('dialog.ai-set [data-s="err"]').textContent }));
        await p.click('dialog.ai-set [data-v="save"]');
        await p.waitForSelector('dialog.ai-set', { state: 'detached', timeout: 15000 });
        await p.waitForFunction(() => !document.querySelector('#aiInput').disabled, null, { timeout: 15000 });
        ok('ผู้ช่วย AI (2.76): วางกุญแจแล้วทดสอบการเชื่อมต่อได้ · หน้าจอแสดงแค่ 4 ตัวท้ายของกุญแจ · ช่องถามเปิดให้ใช้', s1.ok && /0001/.test(s1.src) && s1.val === '', s1);
        // คำถามแรก: ต้องยืนยันก่อนว่าข้อมูลจะถูกส่งออก · ข้อความที่พิมพ์ค้างไม่หายเมื่อหน้าจอวาดซ้ำ
        await p.fill('#aiInput', 'สวัสดี ทดสอบ');
        await p.evaluate(() => { for (let i = 0; i < 4; i++) renderDocs(); });
        const kept = await p.inputValue('#aiInput');
        await p.press('#aiInput', 'Enter');
        await p.waitForSelector('dialog.ask[open]', { timeout: 15000 });
        const warn = await p.textContent('dialog.ask[open]');
        await p.click('dialog.ask[open] [data-v="ok"]');
        await p.waitForFunction(() => AI.st.items.length === 1 && !AI.st.turn && !AI.st.sending, null, { timeout: 120000 });
        const h1 = await p.evaluate(() => ({ html: document.querySelector('.ai-msg.bot .ai-md').innerHTML, user: document.querySelector('.ai-bubble').textContent,
          meta: document.querySelector('.ai-msg.bot .ai-meta').textContent.replace(/\s+/g, ' ') }));
        ok('ผู้ช่วย AI (2.76): คำถามแรกต้องยืนยันก่อนส่ง · คำตอบทยอยขึ้นและแสดงตัวหนา/ตารางได้ · ใต้คำตอบบอกยอดโทเคน',
          kept === 'สวัสดี ทดสอบ' && /Anthropic/.test(warn) && h1.user === 'สวัสดี ทดสอบ' && h1.html.includes('<b>') && h1.html.includes('<table>') && /โทเคน/.test(h1.meta),
          { kept, html: h1.html.slice(0, 160), meta: h1.meta });
        await p.screenshot({ path: `${out}/12_ai_chat.png` });
        // การ์ดข้อเสนอ: ผู้ช่วยลองคำนวณบนสำเนา · แบบบนหน้าจอเปลี่ยนเมื่อผู้ใช้กดใช้และยืนยันเท่านั้น
        const pay0 = await p.evaluate(() => FEA.st.spec.payload_kg);
        if (pay0 !== 1500) {
          await p.fill('#aiInput', '[card] ลองลดน้ำหนักบรรทุก');
          await p.click('#aiSend');
          await p.waitForFunction(() => AI.st.items.length === 2 && !AI.st.turn && !AI.st.sending, null, { timeout: 600000 });
          const c1 = await p.evaluate(() => ({ card: ((document.querySelector('.ai-turn:last-child .ai-card') || {}).textContent || '').replace(/\s+/g, ' ').slice(0, 300),
            steps: [...document.querySelectorAll('.ai-turn:last-child .ai-step')].map(x => x.className + ' ' + x.textContent.replace(/\s+/g, ' ').trim()),
            notes: ((document.querySelector('.ai-turn:last-child .ai-notes') || {}).textContent || '').slice(0, 200) }));
          let before = null, after = null;
          if (c1.card) {
            await p.click('.ai-turn:last-child .ai-card [data-ai="apply"]');
            await p.waitForSelector('dialog.ai-apply[open]', { timeout: 60000 });
            before = await p.evaluate(() => FEA.st.spec.payload_kg);
            await p.screenshot({ path: `${out}/12_ai_card.png` });
            await p.click('dialog.ai-apply [data-v="ok"]');
            await idle();
            after = await p.evaluate(() => ({ pay: FEA.st.spec.payload_kg, act: activeDoc, rt: ribbonTab, res: FEA.st.res ? FEA.st.res.spec.payload_kg : null }));
          }
          ok('ผู้ช่วย AI (2.76): ผู้ช่วยลองเปลี่ยนค่าแล้วเสนอเป็นการ์ด · แบบยังไม่เปลี่ยนจนกดใช้และยืนยัน แล้วโปรแกรมวิเคราะห์ใหม่ด้วยตัวคำนวณปกติ',
            !!c1.card && c1.steps.length === 2 && c1.steps.every(s => /\bok\b/.test(s)) && before === pay0 && !!after && after.pay === 1500 && after.res === 1500 && after.act === 'fea' && after.rt === 'fea',
            { c1, pay0, before, after });
        }
      } finally {
        // ลบกุญแจทดสอบเสมอ (หยุดคำตอบที่ค้างก่อน — ระหว่างตอบโปรแกรมไม่ให้เปลี่ยนกุญแจ)
        await p.evaluate(async () => {
          const J = { method: 'POST', headers: { 'Content-Type': 'application/json' } };
          for (let i = 0; i < 100; i++) {
            const s = await fetch('/api/ai/status').then(r => r.json());
            if (!s.busy) break;
            if (i === 0) await fetch('/api/ai/stop', { ...J, body: JSON.stringify({ id: s.turn }) });
            await new Promise(r => setTimeout(r, 200));
          }
          await fetch('/api/ai/settings', { ...J, body: JSON.stringify({ clear_key: true }) });
        }).catch(() => {});
      }
      const ai9 = await p.evaluate(() => fetch('/api/ai/status').then(r => r.json()));
      ok('ผู้ช่วย AI (2.76): ลบกุญแจทดสอบแล้ว โปรแกรมกลับเป็นยังไม่ตั้งค่า', !ai9.configured && !ai9.key_stored && !ai9.busy, { configured: ai9.configured, stored: ai9.key_stored });
    }
    await p.click('#ribbonTabs [data-rt="fea"]'); await p.waitForTimeout(500);
    const a9 = await aS();
    ok('ผู้ช่วย AI (2.76): กลับแท็บโครงสร้าง FEA ได้ หน้าผู้ช่วยถูกซ่อนไว้ (ไม่หาย)', a9.act === 'fea' && a9.rt === 'fea' && !a9.page && a9.tabs.split(',').includes('ai'), a9);
  }
  ok('ไม่มี error ในหน้า', errs.length === 0, errs.slice(0, 3));
  console.log(`ผ่าน ${n - bad}/${n}`); await b.close(); process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
