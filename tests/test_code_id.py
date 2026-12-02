"""`hs.code_id()` (design 6.6): the identity of the source files of the package."""

import re
import shutil
from pathlib import Path

import hydrosandbox as hs
from hydrosandbox._version import NO_SOURCE, _code_id_of

PACKAGE = Path(hs.__file__).resolve().parent


def test_two_calls_give_one_value_of_16_hex_digits():
    first = hs.code_id()
    assert re.fullmatch(r"[0-9a-f]{16}", first)
    assert hs.code_id() == first
    assert first == _code_id_of(PACKAGE)


def test_a_changed_byte_in_a_copy_gives_another_value(tmp_path):
    # A copy of two files of the package, not the package.
    for name in ("_version.py", "wrench.py"):
        shutil.copy(PACKAGE / name, tmp_path / name)
    before = _code_id_of(tmp_path)
    assert before == _code_id_of(tmp_path)
    text = (tmp_path / "wrench.py").read_bytes()
    (tmp_path / "wrench.py").write_bytes(text.replace(b"np.cross", b"np.crosS", 1))
    changed = _code_id_of(tmp_path)
    assert changed != before
    (tmp_path / "wrench.py").write_bytes(text)
    assert _code_id_of(tmp_path) == before
    # A file that is not a `.py` file, or that is in `__pycache__`, is not read.
    (tmp_path / "notes.txt").write_text("text")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "old.py").write_text("x = 1\n")
    assert _code_id_of(tmp_path) == before
    # A renamed file gives another value.
    (tmp_path / "wrench.py").rename(tmp_path / "wrench2.py")
    assert _code_id_of(tmp_path) != before


def test_no_source_file_gives_the_fixed_text(tmp_path):
    # Leftover N1 of the re-review of Tasks 2 and 3: a package with no `.py` file (a zip, a
    # frozen application) gives `NO_SOURCE`, not the hash of nothing.
    (tmp_path / "notes.txt").write_text("text")
    assert _code_id_of(tmp_path) == NO_SOURCE == "no-source"
    assert _code_id_of(tmp_path / "not_there") == NO_SOURCE


def test_a_file_that_cannot_be_read_gives_the_fixed_text_and_no_error(tmp_path):
    # A copy of two files of the package, not the package. A folder named `x.py` cannot be read
    # as a file (also not by root, as a file with no read permission can be).
    for name in ("_version.py", "wrench.py"):
        shutil.copy(PACKAGE / name, tmp_path / name)
    assert re.fullmatch(r"[0-9a-f]{16}", _code_id_of(tmp_path))
    (tmp_path / "x.py").mkdir()
    assert _code_id_of(tmp_path) == NO_SOURCE
