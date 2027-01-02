"""The store of kept results: a key from the inputs, memory, and files for some kinds."""

import json
import os
from pathlib import Path

import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.errors import HsError, InvalidDefinition
from hydrosandbox.store import MEMORY_KEYS, NEW_KINDS, ON_DISK, Entry, Store, file_hash, key_of


def _arrays():
    return {"v": np.arange(6.0).reshape(2, 3), "i": np.array([1, 2, 3], dtype=np.int32)}


_ENTRY = {"craft": "kite", "label": "trim at 6 m/s", "made_by": {"code": "c0de", "mesh": "m1"}}
"""An entry of a kind of NEW_KINDS (stage 4, Task 1)."""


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
    # the drag tables of design 6.5 (Task 6), the cavitation tables (design 2026-12-28, 17); the read, the cuts and the blends of a solid part
    # (Task 8); stage 4, Task 1: a distance (I.32), a trim, a linear model, a case result
    assert ON_DISK == ("reference", "reference_distance", "drag_table", "section_ends", "cavitation_table",
                       "solid_read", "solid_cut", "solid_blend", "trim", "linear_model", "case_result",
                       "hull_tables", "hull_wave_tables", "hull_radiation_tables")
    s = Store(tmp_path)
    for kind in ON_DISK:
        s.put(kind, "k", _arrays(), {}, **(_ENTRY if kind in NEW_KINDS else {}))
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


# Stage 4, Task 1: the store for the kinds of the solver (rulings Y1, Y9 and Y16).


def _clock(monkeypatch, *times):
    """Replace the clock of the store: each call gives the next time of `times`."""
    from hydrosandbox import store

    given = iter(times)
    monkeypatch.setattr(store, "_now", lambda: next(given))


def test_a_new_kind_keeps_its_entry_and_the_time_is_in_no_key(tmp_path, monkeypatch):
    import re

    s = Store(tmp_path)
    out = s.put("trim", "k", _arrays(), {"n": 3}, **_ENTRY)
    kept = s.get("trim", "k")
    assert kept is not None and out.entry == kept.entry and kept.entry is not None
    entry = kept.entry
    assert (entry.kind, entry.key, entry.craft, entry.label) == ("trim", "k", "kite",
                                                                 "trim at 6 m/s")
    assert dict(entry.made_by) == {"code": "c0de", "mesh": "m1"}
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", entry.made_at), entry.made_at
    assert dict(kept.record) == {"n": 3}                       # the entry is not in the record
    on_disk = json.loads((tmp_path / "trim" / "k.json").read_text())
    assert on_disk == {"n": 3, "entry": entry.document()}
    # Two puts of one key one second apart: one key, the second entry.
    _clock(monkeypatch, "2026-12-04T10:00:00Z", "2026-12-04T10:00:01Z")
    s.put("trim", "j", _arrays(), {}, **_ENTRY)
    s.put("trim", "j", _arrays(), {}, **_ENTRY)
    got = s.get("trim", "j")
    assert got is not None and got.entry is not None
    assert got.entry.made_at == "2026-12-04T10:00:01Z"
    assert sorted(p.name for p in (tmp_path / "trim").iterdir()) == [
        "j.json", "j.npz", "k.json", "k.npz"]
    again = Store(tmp_path).get("trim", "j")
    assert again is not None and again.entry == got.entry
    assert [e.key for e in Store(tmp_path).records("trim")].count("j") == 1
    # A kind of before has no entry.
    old = s.put("reference", "k", _arrays(), {})
    assert old.entry is None
    read = s.get("reference", "k")
    assert read is not None and read.entry is None


def test_a_new_kind_needs_its_whole_entry_and_an_old_kind_takes_none(tmp_path):
    s = Store(tmp_path)
    with pytest.raises(HsError, match="'trim' keeps an entry, and got no entry") as info:
        s.put("trim", "k", _arrays(), {})
    assert info.value.data["missing"] == ["craft", "label", "made_by"]
    with pytest.raises(HsError, match="an entry with no label and no made_by") as info:
        s.put("trim", "k", _arrays(), {}, craft="kite")
    assert info.value.data["missing"] == ["label", "made_by"]
    with pytest.raises(HsError, match="no craft"):
        s.put("case_result", "k", _arrays(), {}, label="a", made_by={"code": "c"})
    bad = [{"craft": ""}, {"label": 3}, {"made_by": {"mesh": "m1"}},        # no code
           {"made_by": {"code": 1}}, {"made_by": "c0de"}]
    for change in bad:
        with pytest.raises(HsError, match="must be"):
            s.put("linear_model", "k", _arrays(), {}, **{**_ENTRY, **change})
    with pytest.raises(HsError, match="must not hold the name 'entry'"):
        s.put("trim", "k", _arrays(), {"entry": 1}, **_ENTRY)
    for not_a_map in ([1, 2], "text", 3):                     # review of Task 1, M5
        with pytest.raises(HsError, match="must be a map of text to JSON data") as info:
            s.put("trim", "k", _arrays(), not_a_map, **_ENTRY)  # pyright: ignore[reportArgumentType]
        assert info.value.data == {"kind": "trim", "key": "k"}
    with pytest.raises(HsError, match="'solid_cut' keeps no entry"):
        s.put("solid_cut", "k", _arrays(), {}, craft="kite")
    assert list(tmp_path.rglob("*")) == []                     # nothing written
    assert s.get("trim", "k") is None
    kept = s.put("solid_cut", "k", _arrays(), {"a": 1})        # as before
    assert kept.entry is None and dict(kept.record) == {"a": 1}


def test_the_disk_form_of_a_kind_of_before_does_not_change(tmp_path, monkeypatch):
    # The bytes of the store of before (2b4132d): `np.savez` of the arrays and
    # `json.dumps(record, sort_keys=True)`. A field named "entry" is plain data in such a kind.
    record = {"b": 1, "a": [1.5], "entry": "x"}
    folder = tmp_path / "solid_cut"
    folder.mkdir()
    with open(folder / "k.npz", "wb") as out:
        np.savez(out, v=np.arange(3.0))
    (folder / "k.json").write_bytes(json.dumps(record, sort_keys=True).encode("utf-8"))
    kept = Store(tmp_path).get("solid_cut", "k")
    assert kept is not None and kept.entry is None and dict(kept.record) == record
    np.testing.assert_array_equal(kept.arrays["v"], np.arange(3.0))
    # The time of a zip member comes from time.time(): one fixed time gives equal bytes.
    import io
    import time

    monkeypatch.setattr(time, "time", lambda: 1.8e9)
    Store(tmp_path).put("drag_table", "k", {"v": np.arange(3.0)}, record)
    written = tmp_path / "drag_table" / "k.json"
    assert written.read_bytes() == json.dumps(record, sort_keys=True).encode("utf-8")
    before = io.BytesIO()
    np.savez(before, v=np.arange(3.0))
    assert (tmp_path / "drag_table" / "k.npz").read_bytes() == before.getvalue()


def test_a_new_kind_is_written_compressed_and_read_back_with_the_same_bits(tmp_path):
    import zipfile

    arrays = {"zeros": np.zeros(100_000), "v": np.array([0.1, -0.0, np.nan, 1e-300]),
              "i": np.array([1, 2, 3], dtype=np.int32)}
    Store(tmp_path).put("trim", "k", arrays, {"n": 1}, **_ENTRY)
    Store(tmp_path).put("solid_cut", "k", arrays, {"n": 1})
    new, old = tmp_path / "trim" / "k.npz", tmp_path / "solid_cut" / "k.npz"
    with zipfile.ZipFile(new) as packed, zipfile.ZipFile(old) as plain:
        assert {i.compress_type for i in packed.infolist()} == {zipfile.ZIP_DEFLATED}
        assert {i.compress_type for i in plain.infolist()} == {zipfile.ZIP_STORED}
    assert new.stat().st_size < old.stat().st_size / 10
    for kind in ("trim", "solid_cut"):
        kept = Store(tmp_path).get(kind, "k")                  # a new store: read from disk
        assert kept is not None and dict(kept.record) == {"n": 1}
        for name, array in arrays.items():
            assert kept.arrays[name].dtype == array.dtype
            assert kept.arrays[name].tobytes() == array.tobytes()


def test_damaged_compressed_data_counts_as_not_kept(tmp_path):
    # 64 bytes of 0xff at 0.4 of the deflate data of the member: zlib stops on a bad block
    # (zlib.error), before the zip check of the CRC.
    import zipfile

    Store(tmp_path).put("trim", "k", {"v": np.arange(100_000) * 0.1}, {"n": 1}, **_ENTRY)
    path = tmp_path / "trim" / "k.npz"
    with zipfile.ZipFile(path) as packed:
        member = packed.infolist()[0]
    start = member.header_offset + 30 + len(member.filename.encode()) + len(member.extra)
    middle = start + int(0.4 * member.compress_size)
    data = bytearray(path.read_bytes())
    data[middle:middle + 64] = b"\xff" * 64
    path.write_bytes(bytes(data))
    assert Store(tmp_path).get("trim", "k") is None


def test_a_npz_with_no_json_is_a_miss_and_the_next_put_writes_both(tmp_path):
    # A write of the .json can fail after a good write of the .npz: the .npz stays alone.
    Store(tmp_path).put("trim", "k", _arrays(), {"n": 1}, **_ENTRY)
    (tmp_path / "trim" / "k.json").unlink()
    assert (tmp_path / "trim" / "k.npz").is_file()
    alone = Store(tmp_path)                                     # a new store: no memory
    assert alone.get("trim", "k") is None
    assert alone.records("trim") == ()
    Store(tmp_path).put("trim", "k", _arrays(), {"n": 1}, **_ENTRY)
    assert sorted(p.name for p in (tmp_path / "trim").iterdir()) == ["k.json", "k.npz"]
    kept = Store(tmp_path).get("trim", "k")
    assert kept is not None and dict(kept.record) == {"n": 1}
    for name, array in _arrays().items():
        np.testing.assert_array_equal(kept.arrays[name], array)


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0,
                    reason="root writes to a folder with no write right")
def test_a_folder_that_the_store_cannot_write_gives_an_hs_error_that_says_so(tmp_path):
    folder = tmp_path / "kept"
    (folder / "trim").mkdir(parents=True)
    (folder / "trim").chmod(0o500)
    try:
        with pytest.raises(HsError, match="NOT kept") as refused:
            Store(folder).put("trim", "k", _arrays(), {"n": 1}, **_ENTRY)
    finally:
        (folder / "trim").chmod(0o700)
    assert str(folder / "trim") in refused.value.message
    assert isinstance(refused.value.__cause__, OSError)
    assert refused.value.data["folder"] == str(folder / "trim")
    assert list((folder / "trim").iterdir()) == []  # no part of a file stays


def test_records_lists_memory_and_disk_newest_first_and_skips_what_is_not_a_result(
        tmp_path, monkeypatch):
    _clock(monkeypatch, "2026-12-04T10:00:00Z", "2026-12-04T10:00:05Z", "2026-12-04T10:00:05Z",
           "2026-12-04T10:00:09Z")
    first = Store(tmp_path)
    first.put("trim", "kb", _arrays(), {}, **_ENTRY)
    first.put("trim", "kc", _arrays(), {}, **_ENTRY)
    first.put("trim", "ka", _arrays(), {}, **{**_ENTRY, "label": "trim at 8 m/s"})
    # Newest first; one made_at: the order of the keys.
    assert [(e.key, e.made_at) for e in first.records("trim")] == [
        ("ka", "2026-12-04T10:00:05Z"), ("kc", "2026-12-04T10:00:05Z"),
        ("kb", "2026-12-04T10:00:00Z")]
    second = Store(tmp_path)
    assert second.records("trim") == first.records("trim")
    assert second.records("trim")[0].label == "trim at 8 m/s"
    # What is not a kept result is skipped.
    folder = tmp_path / "trim"
    entry = {**_ENTRY, "made_at": "2026-12-04T11:00:00Z"}
    (folder / "orphan.json").write_text(json.dumps({"entry": entry}))       # no .npz
    (folder / "kb.json.x1y2.tmp").write_text("{")                          # a write that stopped
    (folder / "kb.npz.x1y2.tmp").write_bytes(b"")
    for name, text in (("none", json.dumps({"n": 1})), ("broken", "{"),
                       ("bad_time", json.dumps({"entry": {**entry, "made_at": "today"}}))):
        (folder / f"{name}.json").write_text(text)
        (folder / f"{name}.npz").write_bytes((folder / "kb.npz").read_bytes())
    assert second.records("trim") == first.records("trim")
    assert second.get("trim", "none") is None and second.get("trim", "bad_time") is None
    # A key in memory and on disk is there one time; a new key of the second store is first.
    assert second.get("trim", "kb") is not None
    second.put("trim", "kd", _arrays(), {}, **_ENTRY)
    keys = [e.key for e in second.records("trim")]
    assert keys == ["kd", "ka", "kc", "kb"]
    assert [e.key for e in Store(tmp_path).records("trim")] == keys
    assert Store(tmp_path).records("linear_model") == ()       # no folder of the kind
    assert Store().records("case_result") == ()


def test_the_memory_of_a_new_kind_holds_16_keys_the_least_recent_out(tmp_path, monkeypatch):
    assert MEMORY_KEYS == 16 and NEW_KINDS == ("mesh", "trim", "linear_model", "case_result")
    s = Store(tmp_path)
    for n in range(17):
        s.put("trim", f"k{n}", _arrays(), {"n": n}, **_ENTRY)
    calls = []
    real = np.load
    monkeypatch.setattr(np, "load", lambda *a, **k: calls.append(a[0]) or real(*a, **k))
    assert s.get("trim", "k16") is not None and calls == []
    kept = s.get("trim", "k0")                                 # out of memory: read from disk
    assert kept is not None and kept.record["n"] == 0 and len(calls) == 1
    assert kept.entry is not None and kept.entry.craft == "kite"
    assert s.get("trim", "k0") is not None and len(calls) == 1
    # A get makes a key the most recent: with no folder, the next put drops k1, not k0.
    memory = Store()
    for n in range(16):
        memory.put("trim", f"k{n}", _arrays(), {}, **_ENTRY)
    assert memory.get("trim", "k0") is not None
    memory.put("trim", "k16", _arrays(), {}, **_ENTRY)
    assert memory.get("trim", "k1") is None
    assert memory.get("trim", "k0") is not None and memory.get("trim", "k2") is not None
    assert len(memory.records("trim")) == 16
    # With no folder the 17th put drops the first.
    plain = Store()
    for n in range(17):
        plain.put("case_result", f"k{n}", _arrays(), {}, **_ENTRY)
    assert plain.get("case_result", "k0") is None
    assert plain.get("case_result", "k16") is not None
    # A kind of before keeps all its keys.
    for n in range(17):
        plain.put("solid_cut", f"k{n}", _arrays(), {})
    assert all(plain.get("solid_cut", f"k{n}") is not None for n in range(17))


def test_hold_keeps_an_object_in_memory_only(tmp_path):
    s = Store(tmp_path)
    meshes = [object() for _ in range(17)]
    for n, mesh in enumerate(meshes):
        s.hold("mesh", f"k{n}", mesh, **_ENTRY)
    assert s.held("mesh", "k16") is meshes[16]
    assert s.held("mesh", "k0") is None                        # 17 holds keep 16
    assert s.get("mesh", "k16") is None                        # held: no arrays
    entries = s.records("mesh")
    assert len(entries) == 16 and {e.key for e in entries} == {f"k{n}" for n in range(1, 17)}
    assert all(e.kind == "mesh" and e.craft == "kite" for e in entries)
    # A kind on disk is refused (review of Task 1, M1): a get of it reads the file and replaces
    # the held object. With the default on_disk, "mesh" is the only kind to hold.
    with pytest.raises(HsError, match=r"'trim' is a kind of its on_disk .* can hold: \('mesh',\)") as info:
        s.hold("trim", "h", meshes[0], **_ENTRY)
    assert info.value.data["may_hold"] == ["mesh"]
    assert s.held("trim", "h") is None
    assert list(tmp_path.rglob("*")) == []
    memory_trim = Store(on_disk=())                             # no kind on disk: trim can be held
    memory_trim.hold("trim", "h", meshes[0], **_ENTRY)
    assert memory_trim.held("trim", "h") is meshes[0]
    with pytest.raises(HsError, match=r"Store.hold takes a kind of NEW_KINDS"):
        s.hold("solid_cut", "k", meshes[0], **_ENTRY)
    with pytest.raises(HsError, match=r"Store.held takes a kind of NEW_KINDS"):
        s.held("reference", "k")
    with pytest.raises(HsError, match=r"Store.records takes a kind of NEW_KINDS"):
        s.records("trims")
    with pytest.raises(HsError, match="keeps an entry"):
        s.hold("mesh", "k", meshes[0], craft="kite", label="x", made_by=None)  # pyright: ignore[reportArgumentType]


def test_a_result_of_code_with_no_source_is_never_kept_and_never_read(tmp_path, monkeypatch):
    # Ruling Y16: the code id "no-source" names no code.
    import hydrosandbox._version as version

    Store(tmp_path).put("trim", "good", _arrays(), {}, **_ENTRY)
    folder = tmp_path / "trim"
    entry = {"craft": "kite", "label": "x", "made_by": {"code": "no-source"},
             "made_at": "2026-12-04T10:00:00Z"}
    (folder / "hand.json").write_text(json.dumps({"entry": entry}))       # written by hand
    (folder / "hand.npz").write_bytes((folder / "good.npz").read_bytes())
    s = Store(tmp_path)
    assert s.get("trim", "hand") is None
    assert [e.key for e in s.records("trim")] == ["good"]
    no_source = {**_ENTRY, "made_by": {"code": "no-source"}}
    s.put("trim", "made", _arrays(), {}, **no_source)
    assert s.get("trim", "made") is None and not (folder / "made.json").exists()

    monkeypatch.setattr(version, "_CODE_ID", "no-source")
    assert hs.code_id() == "no-source"
    s = Store(tmp_path)
    out = s.put("trim", "k", _arrays(), {"n": 1}, **no_source)
    assert dict(out.record) == {"n": 1}                        # the call gives the result
    s.hold("mesh", "k", object(), **no_source)
    assert s.get("trim", "k") is None and s.held("mesh", "k") is None
    assert s.records("trim") == () and s.records("mesh") == ()
    assert sorted(p.name for p in folder.iterdir()) == [
        "good.json", "good.npz", "hand.json", "hand.npz"]
    assert s.get("trim", "good") is None                       # read as current: never


_TWO_PROCESSES = """
import sys, time
from pathlib import Path
import numpy as np
from hydrosandbox.store import Store
folder, key, name = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
store = Store(folder)
arrays = {"a": np.arange(1_000_000, dtype=np.float64)}    # 8 MB
(folder.parent / f"ready-{name}").touch()
end = time.monotonic() + 60.0
while not (folder.parent / "go").exists():
    if time.monotonic() > end:
        sys.exit("no go file in 60 s")
    time.sleep(0.001)
for _ in range(3):
    store.put("trim", key, arrays, {"n": 1}, craft="kite", label="two",
              made_by={"code": "c0de"})
"""


def _two_processes(tmp_path, keys):
    """Start two processes that wait for one file, then each puts its key three times; read the
    keys while they write. Give the folder and the count of whole reads."""
    import subprocess
    import sys
    import time
    from concurrent.futures import ThreadPoolExecutor

    folder = tmp_path / "store"

    def run(key, name):
        return subprocess.run([sys.executable, "-c", _TWO_PROCESSES, str(folder), key, name],
                              check=True, timeout=180, capture_output=True, text=True)

    with ThreadPoolExecutor(2) as pool:
        jobs = [pool.submit(run, key, name) for key, name in zip(keys, "ab", strict=True)]
        end = time.monotonic() + 120.0
        while not all((tmp_path / f"ready-{name}").exists() for name in "ab"):
            assert time.monotonic() < end and not any(job.done() for job in jobs), \
                [job.result() for job in jobs if job.done()]
            time.sleep(0.01)
        (tmp_path / "go").touch()                               # both start at one time
        # A reader during the writes (review of Task 1, M7): each read gives nothing or the whole
        # result, never a part of one. A new store at each read, so that each read opens files.
        whole = np.arange(1_000_000, dtype=np.float64)
        reads = 0
        while not all(job.done() for job in jobs):
            for key in set(keys):
                kept = Store(folder).get("trim", key)
                if kept is not None:
                    reads += 1
                    assert kept.arrays["a"].tobytes() == whole.tobytes()
                    assert dict(kept.record) == {"n": 1}
        for job in jobs:
            job.result()
    return folder, reads


@pytest.mark.parametrize("keys", [("same", "same"), ("one", "two")])
def test_two_processes_that_put_at_one_time_leave_whole_results(tmp_path, keys):
    folder, reads = _two_processes(tmp_path, keys)
    print(f"whole reads during the writes: {reads}")
    # Each child writes its key three times after its first put: the reader finds a file
    # before the children end, so it checks at least one read (review of Task 12, m-4).
    assert reads > 0
    s = Store(folder)
    for key in set(keys):
        kept = s.get("trim", key)
        assert kept is not None and kept.entry is not None
        np.testing.assert_array_equal(kept.arrays["a"], np.arange(1_000_000, dtype=np.float64))
        assert dict(kept.record) == {"n": 1}
    assert sorted(e.key for e in s.records("trim")) == sorted(set(keys))
    assert list(folder.rglob("*.tmp")) == []


def test_a_distance_is_kept_on_disk(tmp_path):
    # I.32: the row of design 6.7 says "disk, memory" for a distance.
    from hydrosandbox.reference import measure

    assert measure.KIND in ON_DISK
    arrays = {"distance_m": np.array([1e-4, 2e-4]), "group": np.array([0, 1])}
    Store(tmp_path).put(measure.KIND, "k", arrays, {"groups": ["a", "b"], "deflection_m": 1e-5})
    kept = Store(tmp_path).get(measure.KIND, "k")
    assert kept is not None and kept.entry is None
    np.testing.assert_array_equal(kept.arrays["distance_m"], arrays["distance_m"])
    assert dict(kept.record) == {"groups": ["a", "b"], "deflection_m": 1e-5}


def test_store_and_sampling_are_names_of_hs():
    from hydrosandbox.definition import shape

    assert hs.Store is hs.store.Store and hs.Sampling is shape.Sampling
    assert {"Store", "Sampling"} <= set(hs.__all__)


def test_an_entry_can_be_hashed():
    # Review of Task 1, M2: the hash uses all fields but made_by; equal entries have one hash.
    a = Entry("trim", "k", "kite", "a trim", {"code": "c", "mesh": "m"},
              "2026-12-04T10:00:00Z")
    b = Entry("trim", "k", "kite", "a trim", {"code": "c", "mesh": "m"},
              "2026-12-04T10:00:00Z")
    c = Entry("trim", "k", "kite", "a trim", {"code": "c", "mesh": "other"},
              "2026-12-04T10:00:00Z")
    assert a == b and hash(a) == hash(b)
    assert a != c                                              # equality still reads made_by
    assert {a, b, c} == {a, c} and len({a, b, c}) == 2
    assert {a: 1}[b] == 1
