"""Minimal FMI 2.0 co-simulation driver (ctypes, no FMPy) for the Hopsan POC system FMU.
Replays the gen_system CSV inputs at a 1 ms exchange step, times every fmi2DoStep, compares with hopsancli.
Usage: python3 drive_fmu.py <unzipped fmu dir> <inputs dir> [t_stop] [hopsan ts] [exchange step]
It writes fmu_run.npz next to the unzipped fmu dir.
"""
import ctypes as C, os, sys, time, re, numpy as np

D, INP = sys.argv[1], sys.argv[2]
T_STOP = float(sys.argv[3]) if len(sys.argv) > 3 else 10.5
TS = float(sys.argv[4]) if len(sys.argv) > 4 else 2e-5
H = float(sys.argv[5]) if len(sys.argv) > 5 else 1e-3      # exchange step
md = open(os.path.join(D, "modelDescription.xml")).read()
guid = re.search(r'guid="([^"]+)"', md).group(1)
vr = {n: int(v) for n, v in re.findall(r'name="([^"]+)" valueReference="(\d+)"', md)}
lib = C.CDLL(os.path.join(D, "binaries/linux64", re.search(r'modelIdentifier="([^"]+)"', md).group(1) + ".so"))

LOG = C.CFUNCTYPE(None, C.c_void_p, C.c_char_p, C.c_int, C.c_char_p, C.c_char_p)
ALLOC = C.CFUNCTYPE(C.c_void_p, C.c_size_t, C.c_size_t)
FREE = C.CFUNCTYPE(None, C.c_void_p)
STEPF = C.CFUNCTYPE(None, C.c_void_p, C.c_int)
class CB(C.Structure):
    _fields_ = [("logger", LOG), ("allocateMemory", ALLOC), ("freeMemory", FREE), ("stepFinished", STEPF), ("env", C.c_void_p)]
libc = C.CDLL("libc.so.6"); libc.calloc.restype = C.c_void_p; libc.calloc.argtypes = [C.c_size_t, C.c_size_t]
libc.free.argtypes = [C.c_void_p]
cb = CB(LOG(lambda e, i, s, cat, msg: print("[fmu]", cat, msg)), ALLOC(lambda n, s: libc.calloc(n, s)),
        FREE(lambda p: libc.free(p)), STEPF(0), None)
lib.fmi2Instantiate.restype = C.c_void_p
lib.fmi2Instantiate.argtypes = [C.c_char_p, C.c_int, C.c_char_p, C.c_char_p, C.POINTER(CB), C.c_int, C.c_int]
for f in ("fmi2SetupExperiment", "fmi2EnterInitializationMode", "fmi2ExitInitializationMode", "fmi2DoStep",
          "fmi2SetReal", "fmi2GetReal", "fmi2Terminate"):
    getattr(lib, f).restype = C.c_int
lib.fmi2SetupExperiment.argtypes = [C.c_void_p, C.c_int, C.c_double, C.c_double, C.c_int, C.c_double]
lib.fmi2DoStep.argtypes = [C.c_void_p, C.c_double, C.c_double, C.c_int]
lib.fmi2SetReal.argtypes = lib.fmi2GetReal.argtypes = [C.c_void_p, C.POINTER(C.c_uint), C.c_size_t, C.POINTER(C.c_double)]
lib.fmi2EnterInitializationMode.argtypes = lib.fmi2ExitInitializationMode.argtypes = lib.fmi2Terminate.argtypes = [C.c_void_p]
lib.fmi2FreeInstance.argtypes = [C.c_void_p]

def ok(s, what):
    if s > 1: raise RuntimeError(f"{what} status {s}")

ACTS = ("flap_P", "flap_S", "rake_P", "rake_S", "yaw_P", "yaw_S")
series = {a: np.loadtxt(os.path.join(INP, f"{a}.csv"), delimiter=",", skiprows=1) for a in ACTS}
in_names = [f"{a}_{k}_in" for a in ACTS for k in ("ref", "force")]
out_names = sorted(n for n in vr if n.startswith("out_"))
vin = (C.c_uint * len(in_names))(*[vr[n] for n in in_names])
vout = (C.c_uint * len(out_names))(*[vr[n] for n in out_names])
uin = (C.c_double * len(in_names))(); yout = (C.c_double * len(out_names))()

def inputs(t):
    v = []
    for a in ACTS:
        s = series[a]; v += [np.interp(t, s[:, 0], s[:, 1]), np.interp(t, s[:, 0], s[:, 2])]
    return v

uri = ("file://" + os.path.abspath(os.path.join(D, "resources"))).encode()
t0 = time.perf_counter()
c = lib.fmi2Instantiate(b"poc", 1, guid.encode(), uri, C.byref(cb), 0, 0)
if not c: raise RuntimeError("instantiate failed")
tsr = (C.c_uint * 1)(vr["timestep"]); tsv = (C.c_double * 1)(TS)
ok(lib.fmi2SetReal(c, tsr, 1, tsv), "set timestep")
ok(lib.fmi2SetupExperiment(c, 0, 0.0, 0.0, 0, 0.0), "setup")
uin[:] = inputs(0.0); ok(lib.fmi2SetReal(c, vin, len(in_names), uin), "set inputs")
ok(lib.fmi2EnterInitializationMode(c), "enter init"); ok(lib.fmi2ExitInitializationMode(c), "exit init")
t_init = time.perf_counter() - t0

n = int(round(T_STOP / H)); Y = np.empty((n, len(out_names))); dt = np.empty(n)
t = 0.0
for k in range(n):
    uin[:] = inputs(t)                                # inputs held over the 1 ms step (zero-order hold)
    a = time.perf_counter()
    ok(lib.fmi2SetReal(c, vin, len(in_names), uin), "set")
    ok(lib.fmi2DoStep(c, t, H, 1), "doStep")
    ok(lib.fmi2GetReal(c, vout, len(out_names), yout), "get")
    dt[k] = time.perf_counter() - a
    Y[k] = yout[:]; t += H
lib.fmi2Terminate(c); lib.fmi2FreeInstance(c)
tt = (np.arange(n) + 1) * H
np.savez(os.path.join(os.path.dirname(os.path.abspath(D)), "fmu_run.npz"), t=tt, Y=Y, names=out_names, dt=dt)
print(f"instantiate+init {t_init*1e3:.1f} ms | {n} steps of {H*1e3:g} ms, Hopsan ts {TS*1e6:.0f} us | "
      f"per step mean {dt.mean()*1e3:.3f} ms, p99 {np.percentile(dt, 99)*1e3:.3f} ms, max {dt.max()*1e3:.3f} ms | "
      f"total {dt.sum():.2f} s = {T_STOP/dt.sum():.1f}x real time")
