"""Sheet layout helpers: orthogonal connector routing that avoids components, labels and other nets, and a checker
that lists overlaps (component boxes, name labels, connectors through components, connectors on top of each other).
Geometry follows HopsanGUI: pose = icon centre, flip in x, then rotation; name label above the icon."""
import math

STUB = 14.0          # straight connector length out of a port before the first bend
CHAR_W, LABEL_H = 5.4, 11.0


def port_dir(sheet, comp, port):
    """Unit vector a connector leaves a port with (Hopsan port angle: 0 right, 90 down, 180 left, 270 up)."""
    typ, x, y, fl, rot = sheet.pos[comp]
    if typ == "__port":
        return getattr(sheet, "face", {}).get(comp)
    if typ == "__sub":
        a = sheet.subs[comp][0].appearance_ports[port][2]
    else:
        import hlib
        a = hlib.index()[typ]["ports"][port][2]
        if fl:
            a = 180 - a
        a += rot
    a = math.radians(a)
    return (round(math.cos(a)), round(math.sin(a)))


def boxes(sheet):
    """name -> (x0, y0, x1, y1) of each icon, and the name-label boxes."""
    import hlib
    comp, label = {}, {}
    for name, (typ, x, y, fl, rot) in sheet.pos.items():
        if typ == "__port":
            comp[name] = (x - 9, y - 7, x + 11, y + 7)
            w = CHAR_W * len(name)
            below = name in getattr(sheet, "label_below", ())
            label[name] = (x - w / 2, y + 9, x + w / 2, y + 9 + LABEL_H) if below else (x - w / 2, y - 9 - LABEL_H, x + w / 2, y - 9)
            continue
        if typ == "__sub":
            w, h = sheet.subs[name][0].icon
            ext_h = h / 2
        else:
            info = hlib.index()[typ]
            w, h = info["w"], info["h"]
            if int(rot) % 180 == 90:
                w, h = h, w
            ext_h = max(info["w"], info["h"]) / 2       # HopsanGUI puts the name above the largest extent
        comp[name] = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        lw = CHAR_W * len(name) * (1.4 if typ == "__sub" else 1.0)
        if name in getattr(sheet, "side_label", {}):
            lx, ly = sheet.side_label[name]
            label[name] = (lx + 4, ly + 2, lx + 8 + 1.35 * CHAR_W * len(name), ly + 16)     # text box font is larger
        elif name in getattr(sheet, "label_below", ()):
            label[name] = (x - lw / 2, y + ext_h + 4, x + lw / 2, y + ext_h + 4 + LABEL_H)
        else:
            label[name] = (x - lw / 2, y - ext_h - 4 - LABEL_H, x + lw / 2, y - ext_h - 4)
    for k, (x, y, w, h, text, size, border, color, style) in enumerate(sheet.boxes):
        lines = text.split("\n")
        label[f"text box {k}"] = (x + 4, y + 4, x + 8 + max(map(len, lines)) * size * 0.62, y + 8 + len(lines) * size * 1.5)
    return comp, label


def _seg_hits_box(p, q, b, pad=0.5):
    x0, y0, x1, y1 = b[0] + pad, b[1] + pad, b[2] - pad, b[3] - pad
    if abs(p[1] - q[1]) < 1e-6:          # horizontal
        lo, hi = sorted((p[0], q[0]))
        return y0 < p[1] < y1 and lo < x1 and hi > x0
    lo, hi = sorted((p[1], q[1]))
    return x0 < p[0] < x1 and lo < y1 and hi > y0


def _overlap(s, t):
    """Length two axis-aligned segments share when collinear."""
    (a, b), (c, d) = s, t
    if abs(a[1] - b[1]) < 1e-6 and abs(c[1] - d[1]) < 1e-6 and abs(a[1] - c[1]) < 1.0:
        lo, hi = max(min(a[0], b[0]), min(c[0], d[0])), min(max(a[0], b[0]), max(c[0], d[0]))
        return max(0.0, hi - lo)
    if abs(a[0] - b[0]) < 1e-6 and abs(c[0] - d[0]) < 1e-6 and abs(a[0] - c[0]) < 1.0:
        lo, hi = max(min(a[1], b[1]), min(c[1], d[1])), min(max(a[1], b[1]), max(c[1], d[1]))
        return max(0.0, hi - lo)
    return 0.0


def _cross(s, t):
    (a, b), (c, d) = s, t
    h1, h2 = abs(a[1] - b[1]) < 1e-6, abs(c[1] - d[1]) < 1e-6
    if h1 == h2:
        return False
    (h, v) = (s, t) if h1 else (t, s)
    return (min(h[0][0], h[1][0]) < v[0][0] < max(h[0][0], h[1][0]) and
            min(v[0][1], v[1][1]) < h[0][1] < max(v[0][1], v[1][1]))


def _clean(pts):
    out = [pts[0]]
    for q in pts[1:]:
        if abs(q[0] - out[-1][0]) > 1e-6 or abs(q[1] - out[-1][1]) > 1e-6:
            out.append(q)
    k = 1                      # drop collinear middle points
    while k < len(out) - 1:
        a, b, c = out[k - 1], out[k], out[k + 1]
        if (abs(a[0] - b[0]) < 1e-6 and abs(b[0] - c[0]) < 1e-6) or (abs(a[1] - b[1]) < 1e-6 and abs(b[1] - c[1]) < 1e-6):
            out.pop(k)
        else:
            k += 1
    return out


class Router:
    """Routes the sheet's connectors in order; each one avoids icons, labels and the connectors already placed."""

    def __init__(self, sheet):
        self.s = sheet
        self.comp, self.label = boxes(sheet)
        self.placed = []        # (net, [(p, q), ...])
        self.net = {}
        for a, pa, b, pb, via, sig in sheet.conns:          # union-find: connectors sharing a port are one net
            ra, rb = self._find((a, pa)), self._find((b, pb))
            self.net[ra] = rb

    def _find(self, k):
        while self.net.get(k, k) != k:
            k = self.net[k]
        return k

    def cost(self, pts, net, own):
        segs = list(zip(pts, pts[1:]))
        c = 0.0
        for i, (p, q) in enumerate(segs):
            for n, b in self.comp.items():
                if n in own and (i == 0 or i == len(segs) - 1):
                    continue
                if _seg_hits_box(p, q, b):
                    c += 1000
            for n, b in self.label.items():
                if _seg_hits_box(p, q, b, pad=0):
                    c += 150
            for nt, other in self.placed:
                for t in other:
                    if nt != net:
                        c += 40 * _overlap((p, q), t) + (25 if _cross((p, q), t) else 0)
            c += 0.05 * (abs(p[0] - q[0]) + abs(p[1] - q[1]))
        return c + 6 * (len(pts) - 2)

    def route(self, a, pa, b, pb, via):
        s = self.s
        p0, p1 = s.port_xy(a, pa), s.port_xy(b, pb)
        net = self._find((a, pa))
        if via:
            pts = _clean(s.route_via(a, pa, b, pb, via))
        else:
            d0, d1 = port_dir(s, a, pa), port_dir(s, b, pb)
            s0 = (p0[0] + d0[0] * STUB, p0[1] + d0[1] * STUB) if d0 else p0
            s1 = (p1[0] + d1[0] * STUB, p1[1] + d1[1] * STUB) if d1 else p1
            xs = sorted({s0[0], s1[0], (s0[0] + s1[0]) / 2} | {round(v / 10) * 10 for v in
                         range(int(min(s0[0], s1[0])) - 160, int(max(s0[0], s1[0])) + 170, 10)})
            ys = sorted({s0[1], s1[1], (s0[1] + s1[1]) / 2} | {round(v / 10) * 10 for v in
                         range(int(min(s0[1], s1[1])) - 160, int(max(s0[1], s1[1])) + 170, 10)})
            cands = [[(s1[0], s0[1])], [(s0[0], s1[1])]]
            cands += [[(xm, s0[1]), (xm, s1[1])] for xm in xs]
            cands += [[(s0[0], ym), (s1[0], ym)] for ym in ys]
            best = None
            for inner in cands:
                pts = _clean([p0, s0] + inner + [s1, p1])
                if any(abs(p[0] - q[0]) > 1e-6 and abs(p[1] - q[1]) > 1e-6 for p, q in zip(pts, pts[1:])):
                    continue
                c = self.cost(pts, net, {a, b})
                if best is None or c < best[0]:
                    best = (c, pts)
            pts = best[1]
        self.placed.append((net, list(zip(pts, pts[1:]))))
        return pts


def check(sheet, routes):
    """Overlap report: list of strings. routes: list of (a, pa, b, pb, pts)."""
    comp, label = boxes(sheet)
    issues = []
    names = list(comp)
    for i, n in enumerate(names):
        for m in names[i + 1:]:
            for (dn, bn), (dm, bm) in (((n, comp[n]), (m, comp[m])), ((n, label[n]), (m, label[m])),
                                       ((n + " label", label[n]), (m, comp[m])), ((n, comp[n]), (m + " label", label[m]))):
                if bn[0] < bm[2] and bm[0] < bn[2] and bn[1] < bm[3] and bm[1] < bn[3]:
                    issues.append(f"overlap: {dn} / {dm}")
    net = {}
    def find(k):
        while net.get(k, k) != k:
            k = net[k]
        return k
    for a, pa, b, pb, _ in routes:
        net[find((a, pa))] = find((b, pb))
    segs = [(find((a, pa)), f"{a}.{pa}->{b}.{pb}", {a, b}, list(zip(pts, pts[1:]))) for a, pa, b, pb, pts in routes]
    for nt, tag, own, ss in segs:
        for i, (p, q) in enumerate(ss):
            for n, bx in comp.items():
                if n in own and (i == 0 or i == len(ss) - 1):
                    continue
                if _seg_hits_box(p, q, bx, pad=1.0):
                    issues.append(f"connector through icon: {tag} / {n}")
            for n, bx in label.items():
                if _seg_hits_box(p, q, bx, pad=0.5):
                    issues.append(f"connector through label: {tag} / {n}")
    for i, (n1, t1, _, s1) in enumerate(segs):
        for n2, t2, _, s2 in segs[i + 1:]:
            if n1 != n2 and sum(_overlap(u, v) for u in s1 for v in s2) > 2:
                issues.append(f"connectors on top of each other: {t1} / {t2}")
    return sorted(set(issues))
