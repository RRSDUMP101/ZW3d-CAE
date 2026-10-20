// RRSZW3D.cpp - RRS CAE add-on for ZW3D WuKong 2027.
//
// What the ZW3D 2027 API can do, and so what this add-on does:
//   - material library: ZwMaterialLibraryMaterialCreate, ZwMaterialGeneralPropertyListSet/Get
//   - assign material to the active part: ZwEntityMaterialSet
//   - read the model: ZwSheetMetalAttributeGet (thickness), ZwPhysicalAttributeGet (mass)
//   - tag the .Z3 with the RRS study: ZwFileCustomDataSet
// What it cannot do: the API Reference 2027 has no Simulation module, so Study, Shell,
// Constraint, Pressure, Gravity, Mesh, Run and results stay manual (RRSShowSetup lists them).
//
// All material values in rrs_zw3d.ini are SI and are written with ZW_UNIT_SYSTEM_SI.
// Messages are plain ASCII so they show correctly whatever code page ZW3D uses.
#include "RRSZW3D.h"

#include "rrs_ini.hpp"

#include <string>
#include <vector>

namespace {

const char *kVersion = "1.0.0";
const char *kPackageSchema = "rrs-zw3d/1";
const char *kReportSchema = "rrs-zw3d-report/1";
const char *kReportName = "rrs_zw3d_report.ini";
const char *kFileTag = "RRS_STUDY";

struct PropKey {
    const char *key;  // key in rrs_zw3d.ini (SI units)
    ezwMaterialProperty prop;
};

const PropKey kProps[] = {
    {"density_kg_m3", ZW_MATERIAL_PROPERTY_DENSITY},
    {"elastic_modulus_pa", ZW_MATERIAL_PROPERTY_ELASTIC_MODULUS},
    {"poisson_ratio", ZW_MATERIAL_PROPERTY_POISSON_RATIO},
    {"yield_strength_pa", ZW_MATERIAL_PROPERTY_YIELD_STRENGTH},
    {"tensile_strength_pa", ZW_MATERIAL_PROPERTY_TENSILE_STRENGTH},
    {"thermal_expansion_1_k", ZW_MATERIAL_PROPERTY_THERMAL_EXPANSION_COEFFICIEN},
    {"thermal_conductivity_w_mk", ZW_MATERIAL_PROPERTY_THERMAL_CONDUCTICITY},
    {"specific_heat_j_kgk", ZW_MATERIAL_PROPERTY_SPECIFIC_HEAT_CAPACITY},
};

const PropKey *findProp(const std::string &key) {
    for (const PropKey &p : kProps)
        if (key == p.key) return &p;
    return nullptr;
}

void say(const std::string &text) { cvxMsgDisp(text.c_str()); }

void tell(const std::string &text, ezwMessageLevel level) {
    say(text);
    ZwMessageDisplay(text.c_str(), level, ZW_MESSAGE_DIALOG);
}

std::string errText(const char *what, ezwErrors e) {
    return std::string("error:") + what + ":" + std::to_string((int)e);
}

template <size_t N>
void put(char (&dst)[N], const std::string &src) {
    std::snprintf(dst, N, "%s", src.c_str());
}

std::string joinLines(const std::vector<std::string> &lines) {
    std::string out;
    for (const std::string &l : lines) out += l + "\n";
    return out;
}

// Asks for rrs_zw3d.ini (written by RRS CAE next to the .Z3 file).
bool pickPackage(std::string &path) {
    int count = 0;
    zwPath *list = nullptr;
    ezwErrors e = ZwFileDialogShow(ZW_DIALOG_TYPE_OPEN, 0, "RRS CAE package (rrs_zw3d.ini)",
                                   nullptr, "RRS ZW3D package (*.ini)|*.ini|", &count, &list);
    bool ok = e == ZW_API_NO_ERROR && count > 0 && list != nullptr;
    if (ok) path = list[0];
    if (list) ZwMemoryFree((void **)&list);
    return ok;
}

bool loadPackage(rrs::Ini &ini, std::string &path) {
    if (!pickPackage(path)) {
        say("RRS: no package selected");
        return false;
    }
    std::string text;
    if (!rrs::readFile(path, text)) {
        tell("RRS: cannot read " + path, ZW_MESSAGE_ALERT);
        return false;
    }
    ini = rrs::parseIni(text);
    if (ini.str("package", "schema") != kPackageSchema) {
        tell("RRS: this file is not an RRS CAE package (rrs_zw3d.ini, schema " +
                 std::string(kPackageSchema) + "). Export it again from RRS CAE.",
             ZW_MESSAGE_ALERT);
        return false;
    }
    return true;
}

void reportHeader(rrs::Writer &w, const rrs::Ini &ini, const char *command) {
    char active[512] = {0};
    cvxFileInqActive(active, (int)sizeof active);
    w.comment("RRSZW3D add-on report. Import it in RRS CAE: Ribbon ZW3D 2027 > Import report.");
    w.section("report");
    w.kv("schema", kReportSchema);
    w.kv("addon_version", kVersion);
    w.kv("command", command);
    w.kv("study", ini.str("package", "study"));
    w.kv("package_generated", ini.str("package", "generated"));
    w.kv("zw3d_file", active);
    w.kv("created_at", rrs::nowIso());
}

double massToKg(double mass, ezwMassUnitType unit) {
    switch (unit) {
        case ZW_UNIT_MASS_GM: return mass / 1000.0;
        case ZW_UNIT_MASS_OZ: return mass * 0.028349523125;
        case ZW_UNIT_MASS_LB: return mass * 0.45359237;
        default: return mass;  // ZW_UNIT_MASS_KG
    }
}

// Thickness, mass and material of the active part. Adds report keys and summary lines.
void modelCheck(const rrs::Ini &ini, rrs::Writer &w, std::vector<std::string> &summary) {
    double want = 0, tol = 0.05;
    bool haveWant = ini.num("package", "thickness_mm", want);
    ini.num("package", "thickness_tol_mm", tol);

    szwSheetMetalAttribute sm{};
    ezwErrors e = ZwSheetMetalAttributeGet(&sm);
    if (e == ZW_API_NO_ERROR && sm.thickness > 0) {
        // ZW3D works in mm internally; RRS CAE flags a mismatch so units get checked.
        w.kv("sheet_metal_status", "ok");
        w.kv("sheet_metal_thickness_mm", sm.thickness);
        std::string line = "Sheet metal thickness " + rrs::fmt(sm.thickness) + " mm";
        if (haveWant) {
            bool same = std::fabs(sm.thickness - want) <= tol;
            line += same ? " = design " : " DIFFERENT from design ";
            line += rrs::fmt(want) + " mm";
        }
        summary.push_back(line);
    } else {
        w.kv("sheet_metal_status", errText("sheetmetal", e));
        summary.push_back("Sheet metal thickness: not found (" + std::to_string((int)e) +
                          ") - is the floor a Sheet Metal part?");
    }

    e = ZwPhysicalAttributeCalculate();
    szwPhysicalAttribute pa{};
    if (e == ZW_API_NO_ERROR) e = ZwPhysicalAttributeGet(&pa);
    if (e == ZW_API_NO_ERROR) {
        szwPhysicalAttributeSettings ps{};
        ps.massUnitType = ZW_UNIT_MASS_KG;
        ZwPhysicalAttributeSettingsGet(&ps);
        double kg = massToKg(pa.mass, ps.massUnitType);
        w.kv("mass_status", "ok");
        w.kv("mass_kg", kg);
        w.kv("part_material", pa.material);
        summary.push_back("Mass " + rrs::fmt(kg) + " kg, material " + std::string(pa.material));
    } else {
        w.kv("mass_status", errText("physical", e));
        summary.push_back("Mass: not available (" + std::to_string((int)e) + ")");
    }
}

bool writeReport(const std::string &packagePath, const std::string &text,
                 std::vector<std::string> &summary) {
    std::string path = rrs::dirOf(packagePath) + kReportName;
    bool ok = rrs::writeFile(path, text);
    summary.push_back(ok ? "Report: " + path : "Report NOT written: " + path);
    return ok;
}

}  // namespace

extern "C" {

int RRSZW3DInit(int format, void *data) {
    (void)format;
    (void)data;
    cvxCmdFunc("RRSMaterialSync", (void *)RRSMaterialSync, VX_CODE_GENERAL);
    cvxCmdFunc("RRSModelCheck", (void *)RRSModelCheck, VX_CODE_GENERAL);
    cvxCmdFunc("RRSShowSetup", (void *)RRSShowSetup, VX_CODE_GENERAL);
    say(std::string("RRS CAE add-on ") + kVersion +
        " loaded: RRSMaterialSync, RRSModelCheck, RRSShowSetup");
    return 0;
}

int RRSZW3DExit(void) {
    cvxCmdFuncUnload("RRSMaterialSync");
    cvxCmdFuncUnload("RRSModelCheck");
    cvxCmdFuncUnload("RRSShowSetup");
    return 0;
}

int RRSMaterialSync(void) {
    rrs::Ini ini;
    std::string path;
    if (!loadPackage(ini, path)) return 1;

    const std::string library = ini.str("package", "library", "RRS CAE");
    const std::string assign = ini.str("package", "assign");
    const std::vector<rrs::Material> mats = rrs::materials(ini);
    if (mats.empty()) {
        tell("RRS: the package has no [material.N] sections", ZW_MESSAGE_ALERT);
        return 1;
    }

    rrs::Writer head, body;
    reportHeader(head, ini, "RRSMaterialSync");
    std::vector<std::string> summary;
    summary.push_back("RRS study " + ini.str("package", "study"));
    int failed = 0;
    szwMaterialNameGroup assignGroup{};
    bool assignFound = false;

    for (size_t i = 0; i < mats.size(); ++i) {
        const rrs::Material &m = mats[i];
        szwMaterialNameGroup group{};
        put(group.libraryName, library);
        put(group.categoryName, m.category);
        put(group.materialName, m.name);

        double density = 0;
        std::vector<szwMaterialGeneralProperty> props;
        for (const auto &kv : m.values) {
            const PropKey *pk = findProp(kv.first);
            if (!pk) continue;
            if (pk->prop == ZW_MATERIAL_PROPERTY_DENSITY) density = kv.second;
            szwMaterialGeneralProperty p{};
            p.property = pk->prop;
            p.value = kv.second;
            props.push_back(p);
        }

        // Creates the library and category too when they do not exist yet.
        std::string status;
        ezwErrors e = ZwMaterialLibraryMaterialCreate(group, density, ZW_UNIT_DENSITY_DEN_KG_M3);
        if (e == ZW_API_NO_ERROR)
            status = "created";
        else if (e == ZW_API_NAME_ALREADY_IN_USE)
            status = "updated";
        else
            status = errText("create", e);

        if (status == "created" || status == "updated") {
            e = ZwMaterialGeneralPropertyListSet(group, ZW_UNIT_SYSTEM_SI, (int)props.size(),
                                                 props.data());
            if (e != ZW_API_NO_ERROR) status = errText("properties", e);
        }
        if (status.compare(0, 5, "error") == 0) ++failed;

        body.section("material." + std::to_string(i + 1));
        body.kv("name", m.name);
        body.kv("status", status);
        // Read back what ZW3D actually stored, with the unit it reports.
        for (const PropKey &pk : kProps) {
            double value = 0;
            zwString64 unit = {0};
            char description[256] = {0};
            if (ZwMaterialGeneralPropertyGet(group, pk.prop, &value, unit, (int)sizeof description,
                                             description) == ZW_API_NO_ERROR) {
                body.kv(pk.key, value);
                body.kv(std::string(pk.key) + "_unit", unit);
            }
        }
        summary.push_back("Material " + m.name + ": " + status);

        if (m.name == assign) {
            assignGroup = group;
            assignFound = true;
        }
    }

    // Material of the active part = the design material (all shapes of the part).
    if (assignFound) {
        szwMaterialSetData setData{};
        setData.materialNameGroup = assignGroup;
        setData.applyAllShape = 1;
        setData.applyAppearance = 0;
        ezwErrors e = ZwEntityMaterialSet(nullptr, setData);
        head.kv("assigned", assign);
        head.kv("assign_status", e == ZW_API_NO_ERROR ? std::string("ok") : errText("assign", e));
        summary.push_back("Part material: " + assign +
                          (e == ZW_API_NO_ERROR ? "" : " FAILED (" + std::to_string((int)e) + ")"));
        if (e != ZW_API_NO_ERROR) ++failed;
    } else {
        head.kv("assigned", "");
        head.kv("assign_status", "error:not-in-package");
        summary.push_back("Part material: " + assign + " is not in the package");
        ++failed;
    }

    // Remember in the .Z3 which RRS study and package this model was set up with.
    std::string tag = "study=" + ini.str("package", "study") +
                      ";package=" + ini.str("package", "generated") + ";synced=" + rrs::nowIso();
    ZwFileCustomDataSet(kFileTag, tag.c_str());

    modelCheck(ini, head, summary);
    writeReport(path, head.text() + "\r\n" + body.text(), summary);
    summary.push_back("Next: RRSShowSetup for the Simulation values to enter by hand.");
    tell(joinLines(summary), failed ? ZW_MESSAGE_WARNING : ZW_MESSAGE_INFORMATION);
    return failed ? 1 : 0;
}

int RRSModelCheck(void) {
    rrs::Ini ini;
    std::string path;
    if (!loadPackage(ini, path)) return 1;
    rrs::Writer head;
    reportHeader(head, ini, "RRSModelCheck");
    std::vector<std::string> summary;
    summary.push_back("RRS study " + ini.str("package", "study"));
    modelCheck(ini, head, summary);
    writeReport(path, head.text(), summary);
    tell(joinLines(summary), ZW_MESSAGE_INFORMATION);
    return 0;
}

int RRSShowSetup(void) {
    rrs::Ini ini;
    std::string path;
    if (!loadPackage(ini, path)) return 1;
    const std::string s = "simulation";
    std::vector<std::string> lines = {
        "Enter these in ZW3D Simulation (the 2027 API cannot set them):",
        "Study:       " + ini.str("package", "study") + " (" + ini.str(s, "analysis") + ")",
        "Element:     " + ini.str(s, "element") + ", thickness " +
            ini.str(s, "shell_thickness_mm") + " mm",
        "Material:    " + ini.str("package", "assign") + " (set by RRSMaterialSync)",
        "Constraint:  Fixed on " + ini.str(s, "cross_members") + " weld lines to cross members @ " +
            ini.str(s, "cross_member_spacing_mm") + " mm",
        "Pressure:    " + ini.str(s, "pressure_mpa") + " MPa on the floor top face, -Z",
        "Gravity:     -Z " + ini.str(s, "gravity_mm_s2") + " mm/s^2",
        "Mesh:        " + ini.str(s, "mesh_general_mm") + " mm, " + ini.str(s, "mesh_refined_mm") +
            " mm at welds and bends",
        "Expect:      " + ini.str(s, "expected_stress_mpa") + " MPa, allowable " +
            ini.str(s, "allow_mpa") + " MPa",
        "After the run, enter max stress and FoS in RRS CAE (Study page).",
    };
    tell(joinLines(lines), ZW_MESSAGE_INFORMATION);
    return 0;
}

}  // extern "C"
