"""The store of kept results: a key from the inputs, memory, and files for some kinds."""

from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import HsError, InvalidDefinition
from hydrosandbox.store import ON_DISK, Store, file_hash, key_of


def _arrays():
    return {"v": np.arange(6.0).reshape(2, 3), "i": np.array([1, 2, 3], dtype=np.int32)}


def test_put_then_get_gives_equal_arrays_and_record():
    s = Store()
    s.put("reference", "k1", _arrays(), {"n": 3, "name": "a"})
    kept = s.get("reference", "k1")
    assert kept is not None
    assert set(kept.arrays) == {"v", "i"}
    np.testing.assert_array_equal(kept.arrays["v"], _arrays()["v"])
    assert kept.arrays["i"].dtype == np.int32
    assert dict(kept.record) == {"n": 3, "name": "a"}
    assert s.get("reference", "other") is None


def test_returned_arrays_are_read_only_and_put_keeps_a_copy():
    s = Store()
    a = _arrays()
    out = s.put("reference", "k", a, {})
    assert not out.arrays["v"].flags.writeable
    a["v"][0, 0] = 99.0
    got = s.get("reference", "k")
    assert got is not None and got.arrays["v"][0, 0] == 0.0
    assert not got.arrays["v"].flags.writeable


def test_a_second_store_gets_an_on_disk_kind_and_not_another_kind(tmp_path):
    first = Store(tmp_path, on_disk=("reference",))
    first.put("reference", "k", _arrays(), {"x": 1.5})
    first.put("other", "k", _arrays(), {})
    assert (tmp_path / "reference" / "k.npz").is_file()
    assert (tmp_path / "reference" / "k.json").is_file()
    assert not (tmp_path / "other").exists()
    second = Store(tmp_path, on_disk=("reference",))
    kept = second.get("reference", "k")
    assert kept is not None
    np.testing.assert_array_equal(kept.arrays["v"], _arrays()["v"])
    assert not kept.arrays["v"].flags.writeable
    assert dict(kept.record) == {"x": 1.5}
    assert second.get("other", "k") is None
    assert list(tmp_path.rglob("*.tmp*")) == []


def test_default_on_disk_is_the_module_constant(tmp_path):
    # the drag tables of design 6.5 (Task 6); the read, the cuts and the blends of a solid part
    # (Task 8)
    assert ON_DISK == ("reference", "drag_table", "solid_read", "solid_cut", "solid_blend")
    s = Store(tmp_path)
    for kind in ON_DISK:
        s.put(kind, "k", _arrays(), {})
        assert (tmp_path / kind / "k.npz").is_file()
    s.put("scene", "k", _arrays(), {})
    assert not (tmp_path / "scene").exists()
    assert Store(tmp_path, on_disk=()).get("reference", "k") is None
    empty = tmp_path / "empty"
    empty.mkdir()
    Store(empty, on_disk=()).put("reference", "k", _arrays(), {})
    assert list(empty.iterdir()) == []


def test_a_store_with_no_folder_keeps_memory_only(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Store()
    s.put("reference", "k", _arrays(), {})
    assert s.get("reference", "k") is not None
    assert list(tmp_path.rglob("*")) == []


@pytest.mark.parametrize("victim", ["k.npz", "k.json"])
def test_a_broken_file_gives_none_and_the_next_put_writes_it_again(tmp_path, victim):
    Store(tmp_path).put("reference", "k", _arrays(), {"a": 1})
    path = tmp_path / "reference" / victim
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])
    assert Store(tmp_path).get("reference", "k") is None
    path.unlink()
    assert Store(tmp_path).get("reference", "k") is None
    again = Store(tmp_path)
    again.put("reference", "k", _arrays(), {"a": 1})
    kept = Store(tmp_path).get("reference", "k")
    assert kept is not None and dict(kept.record) == {"a": 1}


def test_key_of_ignores_the_order_of_keys_and_is_16_hex_digits():
    a = key_of({"a": 1, "b": [1.5, "x"]}, "s")
    b = key_of({"b": [1.5, "x"], "a": 1}, "s")
    assert a == b and len(a) == 16 and int(a, 16) >= 0
    assert key_of({"a": 1}) != key_of({"a": 2})
    assert key_of("a", "b") != key_of("ab")
    assert key_of(1) != key_of(1.0)


def test_key_of_changes_when_one_array_value_changes():
    x = np.arange(6.0)
    y = x.copy()
    y[3] = 3.0000000001
    assert key_of(x) == key_of(x.copy())
    assert key_of(x) != key_of(y)
    assert key_of(x) != key_of(x.astype(np.float32))
    assert key_of(x) != key_of(x.reshape(2, 3))
    assert key_of(b"ab") != key_of(b"ac")
    assert key_of(b"ab") == key_of(b"ab")


def test_key_of_is_stable_across_runs():
    assert key_of({"a": [1, 2.5]}, b"x", np.arange(3)) == key_of({"a": [1, 2.5]}, b"x", np.arange(3))
    import subprocess
    import sys
    out = subprocess.run(
        [sys.executable, "-c",
         "from hydrosandbox.store import key_of; print(key_of({'a': [1, 2.5]}, b'x'))"],
        check=True, capture_output=True, text=True).stdout.strip()
    assert out == key_of({"a": [1, 2.5]}, b"x")


def test_file_hash_is_the_sha256_of_the_bytes(tmp_path):
    import hashlib
    p = tmp_path / "f.bin"
    p.write_bytes(b"hello")
    assert file_hash(p) == hashlib.sha256(b"hello").hexdigest()


@pytest.mark.parametrize("key", ["a/b", "../../esc", "..", "", "a.b", "a b"])
def test_a_bad_key_raises_and_writes_nothing_outside(tmp_path, key):
    folder = tmp_path / "store"
    s = Store(folder)
    with pytest.raises(HsError):
        s.put("reference", key, _arrays(), {})
    with pytest.raises(HsError):
        s.get("reference", key)
    assert list(tmp_path.rglob("*.npz")) == [] and list(tmp_path.rglob("*.json")) == []
    assert Store().get("x", "k") is None
    with pytest.raises(HsError):
        Store().put("x", key, _arrays(), {})


@pytest.mark.parametrize("kind", ["Reference", "a/b", "", "..", "a1"])
def test_a_bad_kind_raises(tmp_path, kind):
    s = Store(tmp_path, on_disk=(kind,))
    with pytest.raises(HsError):
        s.put(kind, "k", _arrays(), {})
    with pytest.raises(HsError):
        s.get(kind, "k")
    assert list(tmp_path.rglob("*")) == []


def test_a_record_is_plain_json_data_and_copies_are_separate(tmp_path):
    s = Store()
    rec = {"n": (1, 2), "m": {"a": [1.5]}, "l": [[1]]}
    s.put("reference", "k", _arrays(), rec)
    rec["l"][0].append(2)
    first = s.get("reference", "k")
    assert first is not None and first.record["l"] == [[1]]
    first.record["m"]["a"].append(9.0)
    second = s.get("reference", "k")
    assert second is not None and second.record["m"] == {"a": [1.5]}


def test_memory_and_disk_give_equal_records(tmp_path):
    rec = {"n": (1, 2), "m": {"a": [1.5]}, 3: "x"}
    memory = Store(tmp_path).put("reference", "k", _arrays(), rec)
    assert dict(memory.record) == {"n": [1, 2], "m": {"a": [1.5]}, "3": "x"}
    disk = Store(tmp_path).get("reference", "k")
    assert disk is not None and dict(disk.record) == dict(memory.record)
    cached = Store().put("reference", "k", _arrays(), rec)
    assert dict(cached.record) == dict(memory.record)


def test_a_record_that_is_not_json_raises_and_leaves_no_file(tmp_path):
    with pytest.raises(HsError) as info:
        Store(tmp_path).put("reference", "k", _arrays(), {"s": {1, 2}})
    assert info.value.data["key"] == "k"
    assert list(tmp_path.rglob("*")) == []


def test_an_array_of_dtype_object_is_refused(tmp_path):
    bad = np.array([{"a": 1}, None], dtype=object)
    with pytest.raises(HsError):
        key_of(bad)
    with pytest.raises(HsError):
        Store(tmp_path).put("reference", "k", {"o": bad}, {})
    assert list(tmp_path.rglob("*")) == []


def test_key_of_refuses_a_key_of_a_map_that_is_not_text_and_equates_tuple_and_list():
    with pytest.raises(HsError):
        key_of({1: "x"})
    assert key_of({"a": (1, 2)}) == key_of({"a": [1, 2]})


def test_a_result_read_from_disk_stays_in_memory(tmp_path, monkeypatch):
    Store(tmp_path).put("reference", "k", _arrays(), {})
    s = Store(tmp_path)
    calls = []
    real = np.load
    monkeypatch.setattr(np, "load", lambda *a, **k: calls.append(1) or real(*a, **k))
    assert s.get("reference", "k") is not None
    assert s.get("reference", "k") is not None
    assert len(calls) == 1


def test_the_lists_that_are_typed_in_two_places_are_one():
    # One list typed in two places: a rename in one place only would fail here, not later.
    from hydrosandbox import placement, rhino
    from hydrosandbox.reference import reader

    assert reader.KIND in ON_DISK
    assert set(placement.UNITS) == set(rhino.UNIT_NAMES.values())
    assert len(placement.UNITS) == len(rhino.UNIT_NAMES) == 3


def test_a_relative_folder_is_made_absolute_when_the_store_is_made(tmp_path, monkeypatch):
    # M3 of the review of Task 6: the store keeps the folder of the working folder of the time
    # when it was made.
    root = tmp_path.resolve()
    monkeypatch.chdir(root)
    s = Store(Path("kept"))
    assert s.folder == root / "kept"
    (root / "other").mkdir()
    monkeypatch.chdir(root / "other")
    s.put("reference", "k", _arrays(), {})
    assert (root / "kept" / "reference" / "k.npz").is_file()
    assert not (root / "other" / "kept").exists()
    assert Store().folder is None


def test_a_source_file_checks_its_path_and_its_sha256():
    # The only test of these refusals went with the import report (stage 3, Task 9).
    assert hs.SourceFile("wing.step", "0" * 64).sha256 == "0" * 64
    with pytest.raises(InvalidDefinition, match="sha256"):
        hs.SourceFile("wing.step", "abc")
    with pytest.raises(InvalidDefinition, match="sha256"):
        hs.SourceFile("wing.step", "A" * 64)  # upper case
    with pytest.raises(InvalidDefinition, match="path"):
        hs.SourceFile("", "0" * 64)
