"""Semantic diff of two .hmf files: components, parameters, connections, system parameters (ignores poses/geometry)."""
import sys, xml.etree.ElementTree as ET


def sem(path):
    sysm = ET.parse(path).getroot().find("system")
    objs = {}
    for o in list(sysm.find("objects")):
        if not o.get("name"):
            continue
        objs[o.get("name")] = (o.tag, o.get("typename"), o.get("external_path"),
                               tuple(sorted((p.get("name"), p.get("value")) for p in o.findall("parameters/parameter"))))
    cons = {(c.get("startcomponent"), c.get("startport"), c.get("endcomponent"), c.get("endport")) for c in sysm.find("connections")}
    cons = {tuple(sorted([(a, b), (c, d)])) for a, b, c, d in cons}
    pars = tuple(sorted((p.get("name"), p.get("value"), p.get("unit")) for p in sysm.findall("parameters/parameter")))
    return objs, cons, pars


a, b = sem(sys.argv[1]), sem(sys.argv[2])
diff = 0
for k in sorted(set(a[0]) | set(b[0])):
    if a[0].get(k) != b[0].get(k):
        diff += 1; print("object", k, "\n   old", a[0].get(k), "\n   new", b[0].get(k))
for c in sorted(a[1] ^ b[1]):
    diff += 1; print("connection", "old only" if c in a[1] else "new only", c)
if a[2] != b[2]:
    diff += 1; print("system parameters differ"); print(set(a[2]) ^ set(b[2]))
print(f"{sys.argv[2]}: {diff} semantic difference(s)")
