# tests/test_site_line.py
"""The line of a declaration site in a file (`hs.site_line`)."""

from pathlib import Path

import hydrosandbox as hs
from hydrosandbox.axes import REFLECTED_MARK, TURNED_MARK

ROOT = Path(__file__).resolve().parents[1]
MINIPOC = ROOT / "vessels" / "minipoc" / "minipoc.py"


def test_the_line_of_a_site_with_and_without_the_marks():
    assert hs.site_line("/a/b.py:41", "/a/b.py") == 41
    assert hs.site_line("/a/b.py:41" + TURNED_MARK, "/a/b.py") == 41
    assert hs.site_line("/a/b.py:41" + REFLECTED_MARK, "/a/b.py") == 41
    assert hs.site_line("/a/b.py:41" + REFLECTED_MARK + TURNED_MARK, "/a/b.py") == 41
    assert hs.site_line("/a/b.py:41" + TURNED_MARK + REFLECTED_MARK, Path("/a/b.py")) == 41
    assert hs.site_line("/a:b/c.py:7", "/a:b/c.py") == 7


def test_another_file_and_a_site_with_no_line_give_none():
    assert hs.site_line("/a/b.py:41", "/a/c.py") is None
    assert hs.site_line("<unknown>", "/a/b.py") is None
    assert hs.site_line("hs new-reference", "/a/b.py") is None
    assert hs.site_line("/a/b.py:x", "/a/b.py") is None
    assert hs.site_line("/a/b.py:", "/a/b.py") is None


def test_a_link_to_the_file_gives_the_line(tmp_path):
    file = tmp_path / "craft.py"
    file.write_text("")
    link = tmp_path / "link.py"
    link.symlink_to(file)
    assert hs.site_line(f"{file}:3", link) == 3
    assert hs.site_line(f"{link}:3", file) == 3


def test_each_thing_of_the_minipoc_has_a_line_of_its_file():
    craft = hs.load(MINIPOC, params={}).craft
    things = [*craft.parts, *craft.mechanism, *craft.actuators, *craft.references,
              *(flap for part in craft.parts if isinstance(part, hs.Foil) for flap in part.flaps)]
    lines = MINIPOC.read_text().splitlines()
    for thing in things:
        line = hs.site_line(thing.declared_at, MINIPOC)
        assert line is not None and 1 <= line <= len(lines), thing.declared_at
    line = hs.site_line(craft.part("front_foil").declared_at, MINIPOC)
    assert line is not None and 'file.foil("front_foil"' in lines[line - 1]
