"""The store of kept results: a key from the inputs, memory, and files for some kinds."""

import numpy as np
import pytest

from hydrosandbox import store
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
    assert ON_DISK == ("reference", "gomboc_distance", "step_cut")
    s = Store(tmp_path)
    for kind in ON_DISK:
        s.put(kind, "k", _arrays(), {})
        assert (tmp_path / kind / "k.npz").is_file()
    s.put("scene", "k", _arrays(), {})
    assert not (tmp_path / "scene").exists()
    assert Store(tmp_path, on_disk=()).get("reference", "k") is None


def test_a_store_with_no_folder_keeps_memory_only(tmp_path):
    s = Store()
    s.put("reference", "k", _arrays(), {})
    assert s.get("reference", "k") is not None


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


def test_the_module_has_no_writable_container():
    assert isinstance(store.ON_DISK, tuple)
