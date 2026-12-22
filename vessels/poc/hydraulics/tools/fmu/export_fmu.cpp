// Headless Hopsan FMU export: load an .hmf with HopsanCore, call libhopsangenerator's callFmuExportGenerator.
// Usage: export_fmu <model.hmf> <output dir> [fmi version 1|2|3]
#include "HopsanEssentials.h"
#include "ComponentSystem.h"
#include <cstdio>
#include <cstdlib>
extern "C" {
typedef void (*messagehandler_t)(const char*, const char, void*);
bool callFmuExportGenerator(const char* outputPath, void* pHopsanSystem, const char* const externalLibraries[], const int numLibraries,
                            const char* hopsanInstallPath, const char* compilerPath, int version, int architecture,
                            messagehandler_t messageHandler, void* pMessageObject);
}
static void msg(const char* m, const char t, void*) { std::printf("[gen %c] %s\n", t, m); std::fflush(stdout); }
int main(int argc, char** argv) {
    if (argc < 3) { std::fprintf(stderr, "usage: %s model.hmf outdir [version]\n", argv[0]); return 2; }
    hopsan::HopsanEssentials he;
    if (!he.loadExternalComponentLib("/app/componentLibraries/defaultLibrary/libdefaultcomponentlibrary.so")) {
        std::fprintf(stderr, "cannot load default library\n"); return 3; }
    double t0 = 0, t1 = 0;
    hopsan::ComponentSystem* sys = he.loadHMFModelFile(argv[1], t0, t1);
    for (size_t i = 0; i < he.checkMessage(); ++i) {
        hopsan::HString m, t, tag; he.getMessage(m, t, tag); std::printf("[core %s] %s\n", t.c_str(), m.c_str()); }
    if (!sys) { std::fprintf(stderr, "model load failed\n"); return 4; }
    int ver = argc > 3 ? std::atoi(argv[3]) : 2;
    const char* cc = argc > 4 ? argv[4] : "/usr/bin";
    bool ok = callFmuExportGenerator(argv[2], sys, nullptr, 0, "/app", cc, ver, 64, msg, nullptr);
    std::printf("export %s\n", ok ? "OK" : "FAILED");
    return ok ? 0 : 1;
}
