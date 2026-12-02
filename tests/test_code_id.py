"""`hs.code_id()` (design 6.6): the identity of the source files of the package."""

import re
import shutil
from pathlib import Path

import hydrosandbox as hs
from hydrosandbox._version import _code_id_of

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
