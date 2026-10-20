// fake_zw3d.cpp - stand-in for the ZW3D 2027 API so RRSZW3D.cpp can run outside ZW3D.
//
// Build (needs the real 2027 headers, see tools/zw3d_headers.py):
//   g++ -std=c++17 -I.. -I<headers> ../RRSZW3D.cpp fake_zw3d.cpp -o fake_zw3d
// Run:
//   ./fake_zw3d <path/to/rrs_zw3d.ini> [runs]
// It answers the file dialog with the given package, keeps an in-memory material
// library, pretends the active part is 2 mm sheet metal of 21.5 kg, and runs
// RRSMaterialSync (twice by default: create, then update) and RRSModelCheck.
#include "RRSZW3D.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>

namespace {
std::string g_package;
struct FakeMaterial {
    std::map<int, double> props;  // ezwMaterialProperty -> SI value
};
std::map<std::string, FakeMaterial> g_lib;  // "library|category|name"
std::string g_assigned;

std::string key(const szwMaterialNameGroup &g) {
    return std::string(g.libraryName) + "|" + g.categoryName + "|" + g.materialName;
}
const char *unitOf(ezwMaterialProperty p) {
    switch (p) {
        case ZW_MATERIAL_PROPERTY_DENSITY: return "kg/m^3";
        case ZW_MATERIAL_PROPERTY_ELASTIC_MODULUS:
        case ZW_MATERIAL_PROPERTY_SHEAR_MODULUS:
        case ZW_MATERIAL_PROPERTY_TENSILE_STRENGTH:
        case ZW_MATERIAL_PROPERTY_COMPRESSIVE_STRENGTH:
        case ZW_MATERIAL_PROPERTY_YIELD_STRENGTH: return "Pa";
        case ZW_MATERIAL_PROPERTY_THERMAL_EXPANSION_COEFFICIEN: return "1/K";
        case ZW_MATERIAL_PROPERTY_THERMAL_CONDUCTICITY: return "W/(m*K)";
        case ZW_MATERIAL_PROPERTY_SPECIFIC_HEAT_CAPACITY: return "J/(kg*K)";
        default: return "";
    }
}
}  // namespace

extern "C" {

void cvxMsgDisp(const char *Text) { std::printf("[msg] %s\n", Text); }
void ZwMessageDisplay(const char *text, ezwMessageLevel level, ezwMessageMode mode) {
    std::printf("[dialog level=%d mode=%d]\n%s", (int)level, (int)mode, text);
}
evxErrors cvxCmdFunc(const vxName Name, void *Function, double Code) {
    (void)Function;
    (void)Code;
    std::printf("[cmd] %s\n", Name);
    return (evxErrors)0;
}
evxErrors cvxCmdFuncUnload(const vxName Name) {
    (void)Name;
    return (evxErrors)0;
}
void cvxFileInqActive(char *Name, int nBytes) { std::snprintf(Name, (size_t)nBytes, "champ_floor"); }

ezwErrors ZwFileDialogShow(ezwFileDialogType, int, const char *, const char *, const char *,
                           int *count, zwPath **list) {
    *list = (zwPath *)std::calloc(1, sizeof(zwPath));
    std::snprintf((*list)[0], sizeof(zwPath), "%s", g_package.c_str());
    *count = 1;
    return ZW_API_NO_ERROR;
}
ezwErrors ZwMemoryFree(void **memoryPointer) {
    std::free(*memoryPointer);
    *memoryPointer = nullptr;
    return ZW_API_NO_ERROR;
}

ezwErrors ZwMaterialLibraryMaterialCreate(szwMaterialNameGroup g, double density,
                                          ezwDensityUnitType unit) {
    if (unit != ZW_UNIT_DENSITY_DEN_KG_M3) return ZW_API_INVALID_INPUT;
    if (g_lib.count(key(g))) return ZW_API_NAME_ALREADY_IN_USE;
    g_lib[key(g)].props[ZW_MATERIAL_PROPERTY_DENSITY] = density;
    return ZW_API_NO_ERROR;
}
ezwErrors ZwMaterialGeneralPropertyListSet(szwMaterialNameGroup g, ezwUnitSystem us, int count,
                                           const szwMaterialGeneralProperty *p) {
    if (us != ZW_UNIT_SYSTEM_SI || !g_lib.count(key(g))) return ZW_API_INVALID_INPUT;
    for (int i = 0; i < count; ++i) g_lib[key(g)].props[p[i].property] = p[i].value;
    return ZW_API_NO_ERROR;
}
ezwErrors ZwMaterialGeneralPropertyGet(szwMaterialNameGroup g, ezwMaterialProperty prop,
                                       double *value, zwString64 unit, int bytes,
                                       char *description) {
    auto it = g_lib.find(key(g));
    if (it == g_lib.end() || !it->second.props.count(prop)) return ZW_API_INVALID_INPUT;
    *value = it->second.props[prop];
    std::snprintf(unit, sizeof(zwString64), "%s", unitOf(prop));
    if (description && bytes > 0) description[0] = 0;
    return ZW_API_NO_ERROR;
}
ezwErrors ZwEntityMaterialSet(const szwEntityHandle *entity, szwMaterialSetData data) {
    if (entity != nullptr || !data.applyAllShape) return ZW_API_INVALID_INPUT;
    if (!g_lib.count(key(data.materialNameGroup))) return ZW_API_INVALID_INPUT;
    g_assigned = data.materialNameGroup.materialName;
    return ZW_API_NO_ERROR;
}
ezwErrors ZwFileCustomDataSet(const zwString32 tagName, const char *data) {
    std::printf("[tag] %s = %s\n", tagName, data);
    return ZW_API_NO_ERROR;
}
ezwErrors ZwSheetMetalAttributeGet(szwSheetMetalAttribute *a) {
    a->thickness = 2.0;
    return ZW_API_NO_ERROR;
}
ezwErrors ZwPhysicalAttributeCalculate() { return ZW_API_NO_ERROR; }
ezwErrors ZwPhysicalAttributeGet(szwPhysicalAttribute *a) {
    a->mass = 21500.0;  // grams, see settings below
    std::snprintf(a->material, sizeof a->material, "%s", g_assigned.c_str());
    return ZW_API_NO_ERROR;
}
ezwErrors ZwPhysicalAttributeSettingsGet(szwPhysicalAttributeSettings *s) {
    s->massUnitType = ZW_UNIT_MASS_GM;
    return ZW_API_NO_ERROR;
}

}  // extern "C"

int main(int argc, char **argv) {
    if (argc < 2) {
        std::fprintf(stderr, "usage: fake_zw3d <rrs_zw3d.ini> [runs]\n");
        return 2;
    }
    g_package = argv[1];
    int runs = argc > 2 ? std::atoi(argv[2]) : 2;
    RRSZW3DInit(0, nullptr);
    int rc = 0;
    for (int i = 0; i < runs; ++i) rc |= RRSMaterialSync();
    rc |= RRSShowSetup();
    RRSZW3DExit();
    std::printf("[result] rc=%d assigned=%s materials=%zu\n", rc, g_assigned.c_str(), g_lib.size());
    return rc;
}
