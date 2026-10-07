// RRSZW3D - RRS CAE add-on for ZW3D WuKong 2027 (C++ API, see ZW3D API Introduction 2027)
//
// Commands (type them in ZW3D, or put them on the Ribbon with Custom... > .zcui):
//   RRSMaterialSync  create/update the RRS materials in the material library,
//                    assign the design material to the active part, check the model,
//                    and write rrs_zw3d_report.ini next to rrs_zw3d.ini
//   RRSModelCheck    only check the active part (sheet metal thickness, mass, material)
//   RRSShowSetup     show the Simulation values that must still be entered by hand
//                    (the ZW3D 2027 API has no Simulation functions)
#ifndef RRSZW3D_H
#define RRSZW3D_H

#include "VXApi.h"

#ifdef __cplusplus
extern "C" {
#endif

int RRSZW3DInit(int format, void *data);
int RRSZW3DExit(void);

int RRSMaterialSync(void);
int RRSModelCheck(void);
int RRSShowSetup(void);

#ifdef __cplusplus
}
#endif

#endif  // RRSZW3D_H
