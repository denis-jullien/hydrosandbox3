"""Approximate preview of how HopsanGUI draws an .hmf (icons, names, connectors, text boxes) -> SVG/PNG.

Uses Hopsan's own iso icons and port data (hlib). Name labels are drawn above icons; fonts approximate.
Usage: python3 render_preview.py models/flap_a.hmf runs/flap_a_layout.png
"""
import math
import os
import urllib.parse
import subprocess
import sys
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

import hlib


_ICON = {}
def _icon_uri(path):
    """Icon as an embedded data URI: viewers and browsers do not load file:// links from an SVG."""
    if path not in _ICON:
        import base64
        _ICON[path] = "data:image/svg+xml;base64," + base64.b64encode(open(path, "rb").read()).decode()
    return _ICON[path]


def main(hmf, png):
    root = ET.parse(hmf).getroot()
    sysel = root.find("system")
    ix = hlib.index()
    items, xs, ys = [], [], []
    for c in sysel.find("objects").findall("component"):
        typ, name = c.get("typename"), c.get("name")
        pose = c.find("hopsangui/pose")
        x, y = float(pose.get("x")), float(pose.get("y"))
        fl, rot = pose.get("flipped") == "true", float(pose.get("a"))
        info = ix[typ]
        w, h = info["w"], info["h"]
        tr = f"translate({x},{y}) rotate({rot}) scale({-1 if fl else 1},1) translate({-w/2},{-h/2})"
        items.append(f'<image href="{_icon_uri(info["icon"])}" width="{w}" height="{h}" transform="{tr}"/>')
        ext = max(w, h) / 2
        nt = c.find("hopsangui/nametext")
        if nt is not None and nt.get("visible") == "0":
            xs += [x - w, x + w]; ys += [y - h, y + h]
            continue
        below = c.find("hopsangui/nametext") is not None and c.find("hopsangui/nametext").get("position") == "1"
        items.append(f'<text x="{x}" y="{y + ext + 13 if below else y - ext - 4}" font-size="9" text-anchor="middle" '
                     f'font-family="sans-serif" fill="#000">{escape(name)}</text>')
        xs += [x - w, x + w]; ys += [y - h, y + h]
    for sb in sysel.find("objects").findall("system"):          # subsystem instance: box, name, port labels
        pose = sb.find("hopsangui/pose"); x, y = float(pose.get("x")), float(pose.get("y"))
        ext = sb.get("external_path", "")
        ic = sb.find(".//icon[@type='user']")
        icp = os.path.join(os.path.dirname(os.path.abspath(hmf)), ic.get("path")) if ic is not None else ""
        if os.path.exists(icp):
            w, h = hlib._size(icp)
            items.append(f'<image href="{_icon_uri(icp)}" x="{x - w/2}" y="{y - h/2}" width="{w}" height="{h}"/>')
            items.append(f'<text x="{x}" y="{y - h/2 - 5}" font-size="12" font-weight="bold" text-anchor="middle" font-family="sans-serif">{escape(sb.get("name"))}</text>')
            xs += [x - w, x + w]; ys += [y - h, y + h]
            continue
        w, h = 160.0, 120.0
        items.append(f'<rect x="{x - w/2}" y="{y - h/2}" width="{w}" height="{h}" fill="#eef3fb" stroke="#1f3a68" stroke-width="2"/>')
        items.append(f'<text x="{x}" y="{y - 4}" font-size="13" font-weight="bold" text-anchor="middle" font-family="sans-serif">{escape(sb.get("name"))}</text>')
        items.append(f'<text x="{x}" y="{y + 12}" font-size="8" text-anchor="middle" font-family="sans-serif" fill="#555">{escape(ext)}</text>')
        for pt in sb.iter("port"):
            px, py = x - w/2 + float(pt.get("x")) * w, y - h/2 + float(pt.get("y")) * h
            a_ = float(pt.get("a", 0)); dx, dy = {0: (-4, 3), 180: (4, 3), 90: (0, -5), 270: (0, 10)}.get(int(a_) % 360, (0, 0))
            anchor = "end" if a_ == 0 else "start" if a_ == 180 else "middle"
            items.append(f'<circle cx="{px}" cy="{py}" r="2.5" fill="#1f3a68"/>')
            items.append(f'<text x="{px + dx}" y="{py + dy}" font-size="7" text-anchor="{anchor}" font-family="sans-serif">{escape(pt.get("name"))}</text>')
        xs += [x - w, x + w]; ys += [y - h, y + h]
    for sp in sysel.find("objects").findall("systemport"):        # sheet container port
        pose = sp.find("hopsangui/pose"); x, y = float(pose.get("x")), float(pose.get("y"))
        items.append(f'<polygon points="{x-8},{y-6} {x+4},{y-6} {x+10},{y} {x+4},{y+6} {x-8},{y+6}" fill="#ffd27f" stroke="#7a4f00"/>')
        nt = sp.find("hopsangui/nametext"); below = nt is not None and nt.get("position") == "1"
        items.append(f'<text x="{x}" y="{y + 18 if below else y - 9}" font-size="9" text-anchor="middle" font-family="sans-serif" font-weight="bold">{escape(sp.get("name"))}</text>')
        xs += [x - 20, x + 20]; ys += [y - 20, y + 20]
    for tb in sysel.find("objects").findall("textboxwidget"):
        g = tb.find("hopsangui")
        x, y = float(g.find("pose").get("x")), float(g.find("pose").get("y"))
        w, h = float(g.find("size").get("width")), float(g.find("size").get("height"))
        t = g.find("textobject"); ln = g.find("line")
        col = t.get("fontcolor"); size = int(t.get("font").split(",")[1])
        if ln.get("visible") == "1":
            dash = {"dashline": "8,4", "dotline": "2,3"}.get(ln.get("style"), "none")
            items.insert(0, f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="{ln.get("color")}" '
                            f'stroke-width="2" stroke-dasharray="{dash}"/>')
        for i, line in enumerate(t.get("text").split("\n")):
            items.append(f'<text x="{x + 6}" y="{y + 6 + (i + 1) * size * 1.35}" font-size="{size * 1.1}" '
                         f'font-family="sans-serif" fill="{col}">{escape(line)}</text>')
        xs += [x, x + w]; ys += [y, y + h]
    for cn in sysel.find("connections").findall("connect"):
        pts = [(float(c.get("x")), float(c.get("y"))) for c in cn.iter("coordinate")]
        dashed = (cn.findtext("hopsangui/style") == "dashed")
        d = " ".join(f"{x},{y}" for x, y in pts)
        xs += [p[0] for p in pts]; ys += [p[1] for p in pts]
        items.append(f'<polyline points="{d}" fill="none" stroke="{"#0050a0" if dashed else "#000"}" '
                     f'stroke-width="{1.2 if dashed else 1.8}" stroke-dasharray="{"6,3" if dashed else "none"}"/>')
    x0, x1, y0, y1 = min(xs) - 20, max(xs) + 20, min(ys) - 20, max(ys) + 20
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           f'viewBox="{x0} {y0} {x1 - x0} {y1 - y0}" width="{(x1 - x0) * 1.3:.0f}" height="{(y1 - y0) * 1.3:.0f}">'
           f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="white"/>' + "".join(items) + "</svg>")
    out_svg = png.rsplit(".", 1)[0] + ".svg"
    open(out_svg, "w").write(svg)
    subprocess.run(["inkscape", out_svg, "-o", png], check=True, capture_output=True)
    print("wrote", out_svg, png)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
