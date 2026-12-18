"""Sphinx configuration for FCS Web GUI."""

import datetime

project = "FCS Web GUI"
copyright = f"{datetime.date.today().year}, Caponnetto Hueber"
author = "Caponnetto Hueber"
release = "1.0"

extensions = [
    "sphinx.ext.intersphinx",
    "sphinxcontrib.tikz",
    "sphinxcontrib.mermaid",
]

templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]

html_theme = "shibuya"
html_static_path = ["_static"]

# -- TikZ configuration -------------------------------------------------------
tikz_proc_suite = "pdf2svg"
tikz_tikzlibraries = "shapes,arrows,positioning,fit,backgrounds,calc,shadows"

# -- Mermaid configuration (sequence diagrams only) ---------------------------
mermaid_d3_zoom = False

# -- Intersphinx: cross-link with other FCS documentation --------------------
import os as _os
_archive = _os.environ.get("FCS_ARCHIVE_DIR")

def _inv(subdir):
    if _archive:
        p = _os.path.join(_archive, subdir, "objects.inv")
        if _os.path.isfile(p):
            return p
    return None

intersphinx_mapping = {
    "master":     ("../../docs/html",                     _inv("docs/html")),
    "controller": ("../../controller-firmware-docs/html",  _inv("controller-firmware-docs/html")),
    "ros":        ("../../ros-packages-docs/html",         _inv("ros-packages-docs/html")),
    "yocto":      ("../../yocto-docs/html",                _inv("yocto-docs/html")),
}

latex_documents = [
    ("index", "fcs-webgui.tex", "FCS Web GUI", "Caponnetto Hueber", "manual"),
]
latex_elements = {"papersize": "a4paper"}

# -- Added by Build System: Navigation Links --------------------------------
html_theme_options = {
    "nav_links": [
        {
            "title": "Master Docs",
            "url": "../../docs/html/index",
        },
        {
            "title": "Related Projects",
            "children": [
                {"title": "Controller Firmware", "url": "../../controller-firmware-docs/html/index"},
                {"title": "Radar Firmware",      "url": "../../radar-docs/html/index"},
                {"title": "ROS Packages",        "url": "../../ros-packages-docs/html/index"},
                {"title": "Web GUI",             "url": "../../webgui-docs/html/index"},
                {"title": "Yocto Image",         "url": "../../yocto-docs/html/index"},
            ]
        }
    ]
}
