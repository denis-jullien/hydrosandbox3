"""Index of Hopsan default-library appearance data: typename -> iso icon file, size, ports (read-only)."""
import glob, os, re, xml.etree.ElementTree as ET
LIB = "/var/lib/flatpak/app/com.github.hopsan.Hopsan/x86_64/stable/active/files/componentLibraries/defaultLibrary"
_idx = None


def _size(svg):
    head = open(svg, errors="ignore").read(4000)
    w = re.search(r'\swidth="([\d.]+)', head); h = re.search(r'\sheight="([\d.]+)', head)
    return float(w.group(1)), float(h.group(1))


def index():
    global _idx
    if _idx is not None:
        return _idx
    _idx = {}
    for f in glob.glob(LIB + "/**/*.xml", recursive=True):
        try:
            mo = ET.parse(f).getroot().find("modelobject")
        except ET.ParseError:      # some library files have duplicate attributes (HydraulicAckumulator.xml): drop repeats
            txt = re.sub(r'(<[^>]*?)(\s(\w+)="[^"]*")([^>]*?)\s\3="[^"]*"', r'\1\2\4', open(f, errors="ignore").read())
            try:
                mo = ET.fromstring(txt.encode()).find("modelobject")
            except ET.ParseError:
                continue
        if mo is None or not mo.get("typename"):
            continue
        icons = {i.get("type"): i for i in mo.iter("icon") if i.get("type")}
        ic = icons.get("iso") if icons.get("iso") is not None else icons.get("user")
        if ic is None:
            continue
        path = os.path.join(os.path.dirname(f), ic.get("path"))
        if not os.path.exists(path):
            hits = glob.glob(LIB + "/**/" + os.path.basename(ic.get("path")), recursive=True) + \
                glob.glob(os.path.dirname(LIB) + "/../**/" + os.path.basename(ic.get("path")), recursive=True)
            if not hits:
                print("no icon for", mo.get("typename"), ic.get("path"))
                continue
            path = hits[0]
        sc = float(ic.get("scale", 1))
        w, h = _size(path)
        ports = {p.get("name"): (float(p.get("x")), float(p.get("y")), float(p.get("a", 0)))
                 for p in mo.iter("port")}
        _idx[mo.get("typename")] = dict(icon=path, w=w * sc, h=h * sc, ports=ports, scale=sc)
    return _idx
