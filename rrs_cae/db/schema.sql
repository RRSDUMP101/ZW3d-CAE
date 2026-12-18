-- RRS CAE — ฐานข้อมูลทะเบียนวัสดุและค่าตั้งต้น CAE
-- SQLite ไฟล์เดียว ไม่ต้องติดตั้งเซิร์ฟเวอร์

PRAGMA foreign_keys = ON;

-- ค่ามาตรฐานรายเกรด (ค่าที่ใบเซอร์ไม่ได้ให้)
CREATE TABLE IF NOT EXISTS grade (
    name        TEXT PRIMARY KEY,
    standard    TEXT NOT NULL,
    thk_note    TEXT,
    ys_min      REAL NOT NULL,
    ts_min      REAL NOT NULL,
    ts_max      REAL,
    el_min      REAL,
    e_mpa       REAL NOT NULL,
    poisson     REAL NOT NULL,
    density     REAL NOT NULL,   -- kg/m^3
    cte         REAL,            -- 1/degC
    k_cond      REAL,            -- W/m.degC
    cp          REAL,            -- J/kg.degC
    source_note TEXT
);

-- ผู้ขาย / ผู้ผลิต
CREATE TABLE IF NOT EXISTS supplier (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL DEFAULT 'seller'   -- seller | mill
);

-- ใบเซอร์ 1 ใบ
CREATE TABLE IF NOT EXISTS cert (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    cert_no      TEXT NOT NULL UNIQUE,
    cert_date    TEXT,
    seller_id    INTEGER REFERENCES supplier(id),
    mill_id      INTEGER REFERENCES supplier(id),
    standard     TEXT,
    grade_name   TEXT REFERENCES grade(name),
    order_no     TEXT,
    do_no        TEXT,
    thk          REAL,
    width        REAL,
    form         TEXT DEFAULT 'แผ่นรีดร้อน',
    spec_ys_min  REAL,            -- ดึงจากแถว Min ในใบเซอร์เอง
    spec_ts_min  REAL,
    spec_ts_max  REAL,
    spec_el_min  REAL,
    recv_date    TEXT,            -- RRS กรอกเอง
    po_rrs       TEXT,            -- RRS กรอกเอง
    pdf_path     TEXT,            -- ไฟล์ PDF ต้นฉบับที่เก็บไว้
    source       TEXT NOT NULL DEFAULT 'manual',   -- manual | pdf
    created_at   TEXT NOT NULL
);

-- 1 Heat No. = 1 แถว
CREATE TABLE IF NOT EXISTS heat (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    cert_id   INTEGER NOT NULL REFERENCES cert(id) ON DELETE CASCADE,
    heat_no   TEXT NOT NULL UNIQUE,
    mass_kg   REAL,
    c  REAL, si REAL, mn REAL, p  REAL, s  REAL,
    cr REAL, mo REAL, ni REAL, al REAL, als REAL,
    b  REAL, cu REAL, n  REAL, nb REAL, ti REAL, v REAL,
    ce_cert   REAL,       -- CE IIW ที่ผู้ผลิตคำนวณมาให้
    pcm_cert  REAL,
    ys        REAL,       -- ค่าจาก specimen ที่ YS ต่ำสุด
    ts        REAL,
    el        REAL,
    sample_no TEXT,
    specimens TEXT,       -- JSON รายการผลทดสอบทุกชิ้น
    products  TEXT,       -- JSON รายการ Product No. และน้ำหนักแต่ละม้วน
    note      TEXT,
    created_at TEXT NOT NULL
);

-- วัสดุที่จะสร้างในไลบรารี ZW3D
CREATE TABLE IF NOT EXISTS material_card (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    grade_name TEXT NOT NULL REFERENCES grade(name),
    src        TEXT NOT NULL,     -- STD | CERT
    heat_id    INTEGER REFERENCES heat(id) ON DELETE SET NULL,
    df_mat     REAL NOT NULL DEFAULT 1.5,
    note       TEXT,
    created_at TEXT NOT NULL
);

-- ขนาดกระบะและน้ำหนักบรรทุก
CREATE TABLE IF NOT EXISTS body_spec (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    len_mm     REAL NOT NULL,
    wid_mm     REAL NOT NULL,
    ht_mm      REAL NOT NULL,
    payload_kg REAL NOT NULL,
    df         REAL NOT NULL DEFAULT 1.5,
    cargo_key  TEXT NOT NULL DEFAULT 'sand',
    design_thk  REAL NOT NULL DEFAULT 2.0,   -- ความหนาแผ่นพื้นที่เลือกอยู่
    design_span REAL NOT NULL DEFAULT 400,   -- ระยะห่างคานรองพื้นที่เลือกอยู่
    is_active  INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- Study ที่ตั้งค่าไว้หรือรันไปแล้ว
CREATE TABLE IF NOT EXISTS study (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    part          TEXT NOT NULL DEFAULT 'พื้นกระบะ',
    so_no         TEXT,
    customer      TEXT,
    material_id   INTEGER REFERENCES material_card(id),
    body_id       INTEGER REFERENCES body_spec(id),
    thk           REAL NOT NULL,
    span          REAL NOT NULL,
    pressure      REAL NOT NULL,
    cargo_name    TEXT,
    allow_mpa     REAL NOT NULL,
    exp_lo        REAL NOT NULL,
    exp_hi        REAL NOT NULL,
    defl_lo       REAL,
    defl_hi       REAL,
    fos_actual    REAL,          -- NULL = ยังไม่ได้กรอกผลกลับ
    stress_actual REAL,
    z3_file       TEXT,
    note          TEXT,
    created_at    TEXT NOT NULL
);

-- Study กับ Heat เป็นความสัมพันธ์หลายต่อหลาย
CREATE TABLE IF NOT EXISTS study_heat (
    study_id INTEGER NOT NULL REFERENCES study(id) ON DELETE CASCADE,
    heat_id  INTEGER NOT NULL REFERENCES heat(id)  ON DELETE CASCADE,
    PRIMARY KEY (study_id, heat_id)
);

CREATE INDEX IF NOT EXISTS ix_heat_cert   ON heat(cert_id);
CREATE INDEX IF NOT EXISTS ix_heat_no     ON heat(heat_no);
CREATE INDEX IF NOT EXISTS ix_study_name  ON study(name);

-- รายงานจาก add-on RRSZW3D ใน ZW3D WuKong 2027 (วัสดุที่สร้าง ความหนา มวล)
CREATE TABLE IF NOT EXISTS zw3d_report (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    study_name TEXT,
    zw3d_file  TEXT,
    ok         INTEGER NOT NULL DEFAULT 0,
    payload    TEXT NOT NULL,   -- ไฟล์รายงานต้นฉบับ
    result     TEXT NOT NULL,   -- JSON ผลตรวจเทียบกับแพ็กเกจ
    created_at TEXT NOT NULL
);

-- ทะเบียนรุ่นรถ: ค่าที่ใช้คำนวณน้ำหนักลงเพลาและพิกัดบรรทุก (ระยะวัดจากเพลาหน้าไปทางท้าย)
CREATE TABLE IF NOT EXISTS vehicle (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    wheelbase  REAL,            -- ฐานล้อ มม.
    kerb_front REAL,            -- น้ำหนักลงเพลาหน้า รถเปล่ายังไม่ติดกระบะ กก.
    kerb_rear  REAL,            -- น้ำหนักลงเพลาหลัง รถเปล่ายังไม่ติดกระบะ กก.
    gvm        REAL,            -- น้ำหนักรวมสูงสุด กก.
    gawr_f     REAL,            -- พิกัดเพลาหน้า กก.
    gawr_r     REAL,            -- พิกัดเพลาหลัง กก.
    gcm        REAL,            -- น้ำหนักรวมรถกับหางลาก กก.
    body_x0    REAL,            -- เพลาหน้าถึงหน้ากระบะ มม.
    crew_kg    REAL,
    kit_kg     REAL,            -- เฟรมล่าง ชุดไฮดรอลิก อุปกรณ์ที่ไม่อยู่ในโมเดลกระบะ กก.
    note       TEXT,
    created_at TEXT NOT NULL
);

-- แบบโครงสร้างที่วิเคราะห์ด้วย RRS FEA (แบบกระบะ × รุ่นย่อย) และผลล่าสุด
CREATE TABLE IF NOT EXISTS fea_model (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    kind       TEXT NOT NULL,           -- dump | flat | trailer
    spec       TEXT NOT NULL,           -- JSON ค่าที่กรอก
    status     TEXT,                    -- pass | marginal | fail | NULL = ยังไม่ได้วิเคราะห์
    summary    TEXT,                    -- JSON ผลล่าสุด (ไม่รวม Mesh)
    rev        INTEGER NOT NULL DEFAULT 0,
    so_no      TEXT,
    note       TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- ทุกฉบับที่เคยบันทึกของแต่ละแบบ (ฉบับล่าสุดอยู่ใน fea_model ด้วย) — เปิดดู พิมพ์รายงาน และเทียบย้อนหลังได้
CREATE TABLE IF NOT EXISTS fea_rev (
    model_id INTEGER NOT NULL REFERENCES fea_model(id) ON DELETE CASCADE,
    rev      INTEGER NOT NULL,
    name     TEXT NOT NULL,
    spec     TEXT NOT NULL,
    status   TEXT,
    summary  TEXT,
    images   TEXT,                      -- JSON [{title, data}] ภาพผลบนจอตอนบันทึก ใช้ในรายงาน
    saved_at TEXT NOT NULL,
    PRIMARY KEY (model_id, rev)
);

-- ผลวัดจากของจริง (2.12): ชั่งน้ำหนัก ไดอัลเกจ ระดับ Strain gauge ความหนา แรงดันกระบอก ความเร่งขณะวิ่ง
-- ผูกกับแบบ (model_id) และฉบับที่ใช้ตอนวัด (rev) · ผลเทียบกับโมเดลล่าสุดเก็บใน result (พิมพ์ในรายงาน)
CREATE TABLE IF NOT EXISTS fea_measure (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id   INTEGER NOT NULL REFERENCES fea_model(id) ON DELETE CASCADE,
    rev        INTEGER,
    date       TEXT NOT NULL,
    serial_no  TEXT,                    -- หมายเลขของที่ผลิต (คันที่วัด)
    type       TEXT NOT NULL,           -- weigh_total | weigh_ball | weigh_axle | defl | level | strain | thickness | cyl_pressure | accel
    instrument TEXT,
    cal_cert   TEXT,                    -- ใบสอบเทียบเครื่องมือ
    operator   TEXT,
    load_desc  TEXT,
    support    TEXT,                    -- rest | stands | lift | tow
    loads      TEXT,                    -- JSON [{kg, x, y, a, b}] ของที่วางตอนทดสอบ
    steps      TEXT,                    -- JSON ขั้นการวางของ (%)
    points     TEXT NOT NULL,           -- JSON [{name, type, x, y, z, ref, member, face, dir, values, unload, desc}]
    photos     TEXT,                    -- JSON รายการรูป (ชื่อไฟล์/คำอธิบาย)
    note       TEXT,
    result     TEXT,                    -- JSON ผลเทียบกับโมเดลครั้งล่าสุด
    result_rev INTEGER,                 -- ฉบับของแบบที่ใช้เทียบ
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_measure_model ON fea_measure(model_id);

-- บันทึกเหตุการณ์ของแบบ (รุ่น 2.61) แบบเพิ่มอย่างเดียว: การรับรองผลิต / ถอนการรับรอง ด้วยชื่อที่พิมพ์ ผูกกับฉบับ
-- ไม่มีคำสั่งแก้หรือลบทีละแถว (ถอน = เพิ่มแถวใหม่) · ไม่เก็บสถานะรับรองในค่าแบบ (spec) เพราะจะทำให้เลขรายงานเปลี่ยน
-- โปรแกรมไม่มีระบบผู้ใช้: by_name คือข้อความที่พิมพ์ หลักฐานจริงคือเอกสารที่ลงลายมือชื่อ
CREATE TABLE IF NOT EXISTS fea_event (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    model_id   INTEGER NOT NULL REFERENCES fea_model(id) ON DELETE CASCADE,
    rev        INTEGER NOT NULL,
    type       TEXT NOT NULL,           -- approve | withdraw
    by_name    TEXT NOT NULL,
    date       TEXT NOT NULL,           -- วันที่ที่ผู้รับรองระบุ (YYYY-MM-DD)
    note       TEXT,
    state      TEXT,                    -- สถานะของการ์ดตอนบันทึก: pass | open
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_event_model ON fea_event(model_id);

-- ใบสั่งงานช่างจากผู้ช่วยแก้แบบ เก็บกับฉบับ (รุ่น 2.63): เขียนครั้งเดียวตอนบันทึกฉบับ ไม่มีคำสั่งแก้ทีหลัง
-- data = ข้อความ "สิ่งที่ต้องทำ" ของผู้ช่วย + รายการตัดเหล็กที่เครื่องแม่ข่ายคิดจากแบบก่อนแก้เทียบกับแบบของฉบับนี้
CREATE TABLE IF NOT EXISTS fea_work (
    model_id   INTEGER NOT NULL REFERENCES fea_model(id) ON DELETE CASCADE,
    rev        INTEGER NOT NULL,
    data       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (model_id, rev)
);

-- ค่าตั้งของโปรแกรม (เช่น ตำแหน่งตัวแก้ CalculiX สำหรับตรวจผลซ้ำ)
CREATE TABLE IF NOT EXISTS setting (
    key   TEXT PRIMARY KEY,
    value TEXT
);
