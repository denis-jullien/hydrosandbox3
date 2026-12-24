"""Export a top sheet as an FMI 2.0 co-simulation FMU (linux64).
1. flatten: inline every subsystem (sheets), components renamed <instance>_<name>, sheet parameters substituted
   into the expressions. The Hopsan 2.24.4 FMU generator embeds the model text (external sheets not found) and
   mis-builds component paths when the model has subsystems (wrong names, crash in fmi2Instantiate);
2. run the headless exporter (fmu/export_fmu, HopsanCore + libhopsangenerator) in the Hopsan flatpak with the
   org.kde.Sdk compiler; fmu/cc/g++ adds -O2 (Hopsan compiles FMUs without optimisation: 2-3x slower) and patches the
   generated wrapper so that the inputs set before fmi2EnterInitializationMode are the start values (Hopsan 2.24.4
   initialises with every input at 0), and so that fmi2FreeInstance deletes the model. Set the inputs before initialisation; check with fmu/validate_fmu.py.
Output: ../poc_fmu.fmu (the FMU of the repository) and ../SOURCES.md (SHA-256 of the FMU and of the six sheets).
The build files go to a temporary folder of hscratch.py (in the cache folder of the user, which the flatpak sees).
Usage: python3 export_fmu.py [../models/poc_fmu.hmf] [out.fmu]
Another sheet needs another output file: SOURCES.md is for ../models/poc_fmu.hmf only.
"""
import copy, hashlib, os, re, shutil, subprocess, sys, xml.etree.ElementTree as ET
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); import hscratch
HYDRAULICS = os.path.dirname(HERE)
SHEETS = ("flap_actuator", "rake_actuator", "yaw_actuator", "supply", "poc_fmu", "poc_replay")


_TOK = re.compile(r"(?<![\w.])[A-Za-z_]\w*")


def _subst(expr, env):
    """Replace sheet parameter names in a NumHop expression by their values (in parentheses)."""
    return _TOK.sub(lambda mo: f"({env[mo.group(0)]})" if mo.group(0) in env else mo.group(0), expr)


def _inline(parent, child, base_dir):
    """Replace subsystem element `child` of system element `parent` by its contents: components renamed
    <instance>_<name>, sheet parameters substituted into the component parameters, connections rewired through
    the sheet's container ports. Recursive for nested subsystems."""
    name = child.get("name")
    if child.get("external_path"):
        path = os.path.join(base_dir, child.get("external_path"))
        sheet = copy.deepcopy(ET.parse(path).getroot().find("system")); sdir = os.path.dirname(path)
    else:
        sheet, sdir = child, base_dir
    flatten_full(sheet, sdir)
    ov = {pp.get("name"): pp.get("value") for pp in child.findall("parameters/parameter")} if child is not sheet else {}
    env = {}
    for pp in sheet.findall("parameters/parameter"):
        env[pp.get("name")] = ov.pop(pp.get("name"), None) or _subst(pp.get("value"), env)
    if ov:
        raise ValueError(f"{name}: overrides for unknown parameters {sorted(ov)}")
    pobjs, pcons = parent.find("objects"), parent.find("connections")
    sports = set()
    for el in sheet.find("objects"):
        if el.tag == "systemport":
            sports.add(el.get("name")); continue
        if el.tag != "component":
            continue
        el = copy.deepcopy(el); el.set("name", f"{name}_{el.get('name')}")
        for pp in el.findall("parameters/parameter"):
            if pp.get("type") != "string":
                pp.set("value", _subst(pp.get("value"), env))
        pobjs.append(el)
    portmap, inner = {}, []
    for c in sheet.find("connections"):
        a, pa, b, pb = c.get("startcomponent"), c.get("startport"), c.get("endcomponent"), c.get("endport")
        if a in sports:
            portmap.setdefault(a, []).append((f"{name}_{b}", pb))
        elif b in sports:
            portmap.setdefault(b, []).append((f"{name}_{a}", pa))
        else:
            inner.append((f"{name}_{a}", pa, f"{name}_{b}", pb))
    for c in list(pcons):
        a, pa, b, pb = c.get("startcomponent"), c.get("startport"), c.get("endcomponent"), c.get("endport")
        if name not in (a, b):
            continue
        pcons.remove(c)
        other, x = ((b, pb), pa) if a == name else ((a, pa), pb)
        for tgt in portmap.get(x, []):
            inner.append((other[0], other[1], tgt[0], tgt[1]))
    for a, pa, b, pb in inner:
        ET.SubElement(pcons, "connect", startcomponent=a, startport=pa, endcomponent=b, endport=pb)
    pobjs.remove(child)


def flatten_full(sys_el, base_dir):
    """Inline every subsystem (external or embedded) of a system element: the Hopsan 2.24.4 FMU generator
    mis-builds component paths in models with subsystems (wrong names, crash in fmi2Instantiate)."""
    objs = sys_el.find("objects")
    for child in [c for c in (objs if objs is not None else []) if c.tag == "system"]:
        _inline(sys_el, child, base_dir)


def flatten(hmf, out):
    tree = ET.parse(hmf)
    flatten_full(tree.getroot().find("system"), os.path.dirname(os.path.abspath(hmf)))
    tree.write(out, encoding="UTF-8", xml_declaration=True)
    with open(out, "a") as f:     # the Hopsan generator drops the file's last character: it must be a newline
        f.write("\n")


PATCHES = {"POC_INPUT_START_PATCH": "the FMU would start with all inputs at 0",
           "POC_FREE_MODEL_PATCH": "each start of the FMU would leave its model in the memory"}


def check_patches(source):
    """Raise an error if `source`, the text of fmu2_model.c, does not have each patch of fmu/cc/g++."""
    for marker, effect in PATCHES.items():
        if marker not in source:
            raise RuntimeError(f"fmu/cc/g++ did not patch fmu2_model.c, {marker} is missing (Hopsan wrapper changed?): {effect}")


def export(hmf, out_fmu):
    """Export `hmf` to `out_fmu`. Build files and export.log go to a temporary folder that is deleted at the end."""
    name = os.path.splitext(os.path.basename(hmf))[0]
    build = hscratch.make("poc_fmu_build_")
    try:
        flat = os.path.join(build, name + ".hmf")
        flatten(hmf, flat)
        fdir = os.path.join(HERE, "fmu")
        # The exporter binary is built in the build folder, not in the repository.
        sh = (f"cd {build} && g++ -O1 -std=c++17 {fdir}/export_fmu.cpp -I/app/HopsanCore/include -L/app/bin "
              f"-lhopsancore -lhopsangenerator -Wl,-rpath,/app/bin -o export_fmu && "
              f"PATH={fdir}/cc:$PATH ./export_fmu {flat} {build} 2 {fdir}/cc")
        r = subprocess.run(["flatpak", "run", "--devel", "--command=sh", f"--filesystem={HYDRAULICS}",
                            "com.github.hopsan.Hopsan", "-c", sh], capture_output=True, text=True, cwd=build)
        fmu = os.path.join(build, name + ".fmu")
        if r.returncode or not os.path.exists(fmu):
            raise RuntimeError("export failed:\n" + r.stdout + r.stderr)
        check_patches(open(os.path.join(build, "fmu-build", "fmu2_model.c")).read())
        fix_names(fmu)
        shutil.copyfile(fmu, out_fmu)
    finally:
        shutil.rmtree(build, ignore_errors=True)
    return out_fmu


def hopsan_version():
    """The version of the installed Hopsan, for example 2.24.4 (the tool also gives a build number)."""
    r = subprocess.run([os.path.join(HERE, "hcli"), "--version"], capture_output=True, text=True, cwd=hscratch.make("version_"))
    found = re.search(r"version: (\d+\.\d+\.\d+)", r.stdout)
    if not found:
        raise RuntimeError("hopsancli gave no version:\n" + r.stdout + r.stderr)
    return found.group(1)


def write_sources():
    """Write ../SOURCES.md: one row `| path | sha256 |` for the FMU and for each sheet."""
    def sha(p):
        return hashlib.sha256(open(os.path.join(HYDRAULICS, p), "rb").read()).hexdigest()
    rows = ["poc_fmu.fmu"] + [f"models/{n}.hmf" for n in SHEETS]
    lines = ["# Sources of poc_fmu.fmu", "",
             "Written by `tools/export_fmu.py`. Do not edit by hand.",
             "The test `tests/vessels/test_poc_hydraulics_files.py` compares each hash with the file.",
             "An edited sheet or FMU does not match this table until the FMU is exported again.", "",
             f"Hopsan version: {hopsan_version()} (flatpak `com.github.hopsan.Hopsan`).", "",
             "| path | sha256 |", "| --- | --- |"]
    lines += [f"| {p} | {sha(p)} |" for p in rows]
    open(os.path.join(HYDRAULICS, "SOURCES.md"), "w").write("\n".join(lines) + "\n")


def fix_names(fmu):
    """Hopsan 2.24.4 bug with subsystems: a top-level interface variable is named
    '<every subsystem visited before it>.<component>.<port>.y'. Rename inputs/outputs to the interface component
    name. Only modelDescription.xml changes; the binary uses value references."""
    import re, zipfile
    with zipfile.ZipFile(fmu) as z:
        files = {n: z.read(n) for n in z.namelist()}
    md = files["modelDescription.xml"].decode()
    seen = set()
    def ren(mo):
        full, rest = mo.group(1), mo.group(2)
        if 'causality="input"' not in rest and 'causality="output"' not in rest:
            return mo.group(0)
        parts = full.split(".")
        new = parts[-3] if len(parts) >= 3 and parts[-1] == "y" else full
        if new in seen:
            raise ValueError("name clash after rename: " + new)
        seen.add(new)
        return f'name="{new}"{rest}'
    md = re.sub(r'name="([^"]+)"([^>]*)', ren, md)
    files["modelDescription.xml"] = md.encode()
    tmp = fmu + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in files.items():
            z.writestr(n, d)
    os.replace(tmp, fmu)


if __name__ == "__main__":
    sheet, fmu = os.path.join(HYDRAULICS, "models", "poc_fmu.hmf"), os.path.join(HYDRAULICS, "poc_fmu.fmu")
    hmf = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else sheet
    out = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else fmu
    if out == fmu and hmf != sheet:
        sys.exit(f"{fmu} is the FMU of {sheet} (SOURCES.md); give another output file for {hmf}")
    print(export(hmf, out))
    if out == fmu:
        write_sources()
