"""The store of the reference results of the default tests (`tests/oracle.py`, design 19.30)."""

import dataclasses
import importlib.util
import sys

import numpy as np
import oracle
import pytest


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A store in an empty directory with the stamp "one" and counts of zero; gives the
    directory."""
    folder = tmp_path / "store"
    folder.mkdir()
    monkeypatch.setattr(oracle, "_directory", folder)
    monkeypatch.setattr(oracle, "_check", False)
    monkeypatch.setattr(oracle, "stamp", lambda: "one")
    monkeypatch.setattr(oracle, "stamp_now", lambda: "one")
    monkeypatch.setattr(oracle, "counts", dict.fromkeys(oracle.counts, 0))
    return folder


def _counted():
    calls: list[tuple] = []

    def value(name: str, steps: int | None = None) -> dict:
        calls.append((name, steps))
        return {"name": name, "steps": steps, "array": np.arange(4.0) / 3.0}

    return value, calls


def test_a_value_is_computed_one_time_and_then_read_from_the_store(store):
    value, calls = _counted()
    first = oracle.stored(value)("boat", 3)
    assert calls == [("boat", 3)]
    # A new session: a new wrapper with no value in memory.
    second = oracle.stored(value)("boat", 3)
    assert calls == [("boat", 3)]
    assert second["name"] == "boat" and second["steps"] == 3
    assert np.array_equal(second["array"], first["array"])  # the bits of fp64
    assert len(list(store.iterdir())) == 1
    assert oracle.counts == {"read": 1, "computed": 1, "checked": 0, "not written": 0}


def test_one_session_gives_the_same_object_each_time(store):
    value, calls = _counted()
    wrapped = oracle.stored(value)
    assert wrapped("boat") is wrapped("boat")
    assert calls == [("boat", None)]


def test_each_set_of_arguments_and_each_function_has_its_own_value(store):
    value, calls = _counted()
    wrapped = oracle.stored(value)
    assert wrapped("boat")["name"] == "boat"
    assert wrapped("minipoc")["name"] == "minipoc"
    assert wrapped("boat", 3)["steps"] == 3
    assert len(calls) == 3
    assert len(list(store.iterdir())) == 3
    assert oracle.stored(value)("minipoc")["name"] == "minipoc"
    assert len(calls) == 3

    def other(name: str) -> str:
        return f"other {name}"

    assert oracle.stored(other)("boat") == "other boat"
    assert oracle.stored(value)("boat")["name"] == "boat"
    assert len(list(store.iterdir())) == 4


def test_a_new_stamp_computes_the_value_again_and_replaces_the_file(store, monkeypatch):
    value, calls = _counted()
    oracle.stored(value)("boat")
    monkeypatch.setattr(oracle, "stamp", lambda: "two")
    monkeypatch.setattr(oracle, "stamp_now", lambda: "two")
    oracle.stored(value)("boat")
    assert len(calls) == 2
    assert len(list(store.iterdir())) == 1  # one file for each function and arguments
    oracle.stored(value)("boat")
    assert len(calls) == 2


def test_a_key_file_that_changes_in_the_session_gives_no_file(store, monkeypatch):
    # The session has the code of the stamp "one" in memory and the disk now has "two": the
    # value is from code that is no longer on the disk, so it does not go to the store.
    value, calls = _counted()
    monkeypatch.setattr(oracle, "stamp_now", lambda: "two")
    assert oracle.stored(value)("boat")["name"] == "boat"
    assert list(store.iterdir()) == []
    assert oracle.counts["not written"] == 1
    monkeypatch.setattr(oracle, "stamp", lambda: "two")
    oracle.stored(value)("boat")
    assert len(calls) == 2 and len(list(store.iterdir())) == 1


def _module(tmp_path, monkeypatch, body: str):
    path = tmp_path / "stored_module.py"
    path.write_text(body)
    # No bytecode file: Python would take it for a new text of the same size and second.
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    spec = importlib.util.spec_from_file_location("stored_module", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "stored_module", module)
    spec.loader.exec_module(module)
    return path, module


BODY = "import oracle\n\n@oracle.stored\ndef value(name):\n    return (name, {})\n"


def test_the_source_file_of_the_function_is_in_the_key(store, tmp_path, monkeypatch):
    _, module = _module(tmp_path, monkeypatch, BODY.format(1))
    assert module.value("boat") == ("boat", 1)
    _, module = _module(tmp_path, monkeypatch, BODY.format(1))
    assert module.value("boat") == ("boat", 1) and oracle.counts["read"] == 1
    _, module = _module(tmp_path, monkeypatch, BODY.format(2))
    assert module.value("boat") == ("boat", 2)
    assert oracle.counts == {"read": 1, "computed": 2, "checked": 0, "not written": 0}


def test_a_source_file_that_changes_after_its_import_gives_no_file(store, tmp_path, monkeypatch):
    path, module = _module(tmp_path, monkeypatch, BODY.format(1))
    path.write_text(BODY.format(2))  # the session still has the code of the first text
    assert module.value("boat") == ("boat", 1)
    assert list(store.iterdir()) == []
    _, module = _module(tmp_path, monkeypatch, BODY.format(2))
    assert module.value("boat") == ("boat", 2)


def test_live_computes_in_each_session_and_writes_nothing(store):
    value, calls = _counted()
    oracle.stored(value)("boat")
    oracle.use(store, "live")
    assert oracle.directory() is None
    oracle.stored(value)("boat")
    oracle.stored(value)("boat")
    assert len(calls) == 3
    assert len(list(store.iterdir())) == 1
    oracle.use(None)
    oracle.stored(value)("boat")
    assert len(calls) == 4


def test_check_computes_and_accepts_the_same_value(store):
    value, calls = _counted()
    oracle.stored(value)("boat")
    oracle.use(store, "check")
    assert oracle.stored(value)("boat")["name"] == "boat"
    assert len(calls) == 2 and oracle.counts["checked"] == 1
    # With no file there is nothing to compare: the value is written.
    assert oracle.stored(value)("minipoc")["name"] == "minipoc"
    assert oracle.counts["checked"] == 1 and len(list(store.iterdir())) == 2


def test_check_refuses_a_value_that_is_not_that_of_the_file(store):
    scale = [1.0]

    def value(name: str) -> dict:
        return {"name": name, "array": np.arange(4.0) * scale[0]}

    oracle.stored(value)("boat")
    scale[0] = 1.0 + 2.0 ** -52  # one bit: a change that the key did not see
    oracle.use(store, "check")
    with pytest.raises(oracle.Mismatch, match=r"\['array'\].*KEY_PATHS"):
        oracle.stored(value)("boat")


def test_a_file_that_does_not_load_is_computed_again(store):
    value, calls = _counted()
    oracle.stored(value)("boat")
    (path,) = store.iterdir()
    whole = path.read_bytes()
    path.write_bytes(whole[:150])  # the key line and a cut value
    assert oracle.stored(value)("boat")["name"] == "boat"
    assert len(calls) == 2
    assert path.read_bytes() == whole
    # Bytes of the value that changed with no change of the length.
    path.write_bytes(whole[:-8] + bytes(8))
    assert oracle.stored(value)("boat")["name"] == "boat"
    assert len(calls) == 3
    assert oracle.stored(value)("boat")["name"] == "boat"
    assert len(calls) == 3


def test_an_argument_that_is_not_a_plain_value_is_refused(store):
    value, _ = _counted()
    with pytest.raises(TypeError, match="plain"):
        oracle.stored(value)(("boat", 3))  # pyright: ignore[reportArgumentType]


@dataclasses.dataclass(frozen=True)
class _Record:
    name: str
    array: np.ndarray
    parts: dict


def _record(**changes) -> _Record:
    values = {"name": "a", "array": np.array([[1.0, np.nan], [0.0, -0.0]]),
              "parts": {"x": (1, 2.5), "y": [np.arange(3)]}}
    return _Record(**(values | changes))


def test_difference_names_the_first_place_that_is_not_the_same():
    assert oracle.difference(_record(), _record()) is None
    assert oracle.difference(_record(), _record(name="b")) == "value.name: 'a' and 'b'"
    plus = np.array([[1.0, np.nan], [0.0, 0.0]])  # 0.0 in place of -0.0: other bits
    assert oracle.difference(_record(), _record(array=plus)) == "value.array: the values of the arrays"
    single = np.array([[1.0, np.nan], [0.0, -0.0]], dtype=np.float32)
    assert "float64(2, 2) and float32(2, 2)" in str(oracle.difference(_record(), _record(array=single)))
    other = {"x": (1, 2.5), "y": [np.arange(3) + 1]}
    assert oracle.difference(_record(), _record(parts=other)) == "value.parts['y'][0]: the values of the arrays"
    turned = {"y": [np.arange(3)], "x": (1, 2.5)}
    assert oracle.difference(_record(), _record(parts=turned)) == "value.parts: the keys"
    assert oracle.difference((1, 2), [1, 2]) == "value: tuple and list"
    assert oracle.difference(1.0, 1.0 + 2.0 ** -52) is not None
    assert oracle.difference(None, None) is None


def test_the_stamp_follows_the_files_of_the_reference_and_not_those_of_the_device(tmp_path):
    root = tmp_path
    (root / "src/hydrosandbox/solver/reference").mkdir(parents=True)
    (root / "src/hydrosandbox/solver/device").mkdir(parents=True)
    (root / "pixi.lock").write_text("a")
    paths, skipped = ("src/hydrosandbox", "pixi.lock"), ("src/hydrosandbox/solver/device",)
    reference = root / "src/hydrosandbox/solver/reference/step.py"
    device = root / "src/hydrosandbox/solver/device/step.py"
    reference.write_text("a = 1\n")
    device.write_text("a = 1\n")
    first = oracle.stamp_of(root, paths, skipped)
    device.write_text("a = 2\n")
    assert oracle.stamp_of(root, paths, skipped) == first
    reference.write_text("a = 2\n")
    second = oracle.stamp_of(root, paths, skipped)
    assert second != first
    # A file with the same bytes under another name is another stamp.
    reference.rename(reference.with_name("march.py"))
    third = oracle.stamp_of(root, paths, skipped)
    assert third not in (first, second)
    (root / "pixi.lock").write_text("b")
    assert oracle.stamp_of(root, paths, skipped) != third


def test_a_key_path_that_is_not_there_is_an_error(tmp_path):
    (tmp_path / "src").mkdir()
    with pytest.raises(FileNotFoundError, match="tests/helpers.py"):
        oracle.stamp_of(tmp_path, ("src", "tests/helpers.py"), ())


def test_the_stamp_of_the_repository_has_the_reference_and_the_helpers():
    names = [path.relative_to(oracle.ROOT).as_posix() for path in oracle.key_files(oracle.ROOT)]
    for name in ("src/hydrosandbox/solver/reference/step.py", "src/hydrosandbox/solver/layout.py",
                 "src/hydrosandbox/mesh/mesh.py", "tests/helpers.py", "tests/oracle.py",
                 "tests/solver/device/cases.py", "tests/solver/device/runs.py",
                 "tests/data/crafts/minipoc_typed/craft.json",
                 "tests/data/crafts/kitefoil_typed/craft.json", "tests/built_crafts.py",
                 "pixi.lock"):
        assert name in names, name
    assert not [name for name in names if "/solver/device/" in name and name.startswith("src/")]
    assert not [name for name in names if "__pycache__" in name]
    assert oracle.stamp() == oracle.stamp_of(oracle.ROOT)


def test_the_thread_count_of_openblas_is_in_the_key_of_a_value(store):
    value, calls = _counted()
    wrapped = oracle.stored(value)
    before = oracle.blas_threads()
    other = 2 if before != 2 else 3
    wrapped("boat")
    try:
        oracle.set_blas_threads(other)
        wrapped("boat")  # the memory of the session holds the value of the other count only
        assert len(calls) == 2
        oracle.stored(value)("boat")  # a new session at this count reads the file
        assert len(calls) == 2 and oracle.counts["read"] == 1
    finally:
        oracle.set_blas_threads(before)
    oracle.stored(value)("boat")  # the file holds the key of the other count
    assert len(calls) == 3


# The hook of tests/conftest.py: a test with the mark `record_blas_threads` runs at 24 OpenBLAS
# threads, the other tests at 1. The two tests are in one worker group, in this order, so the
# second one shows that the count is 1 again after a marked test.


@pytest.mark.xdist_group("blas-threads-hook")
@pytest.mark.record_blas_threads
def test_a_test_with_the_mark_record_blas_threads_runs_at_24_threads():
    assert oracle.blas_threads() == 24


@pytest.mark.xdist_group("blas-threads-hook")
def test_a_test_with_no_mark_runs_at_1_thread_also_after_a_marked_test():
    assert oracle.blas_threads() == 1


POD = ((0.0, 0.0), (0.1, 0.05), (0.6, 0.05), (1.0, 0.01))


def _kept_pods() -> int:
    from hydrosandbox.solver.bodies import body_of

    kept = body_of.cache_info().currsize
    body_of(POD)
    return kept


@pytest.mark.xdist_group("blas-threads-hook")
def test_a_pod_is_solved_and_kept_at_the_thread_count_of_the_tests():
    _kept_pods()


@pytest.mark.xdist_group("blas-threads-hook")
@pytest.mark.record_blas_threads
def test_a_pod_solved_at_another_thread_count_is_not_kept_for_the_mark():
    """The last bits of the solved pod depend on the thread count: a pod that a test before
    this one kept would change the values of the baseline."""
    assert _kept_pods() == 0


@pytest.mark.xdist_group("blas-threads-hook")
def test_a_pod_solved_with_the_mark_is_not_kept_after_it():
    assert _kept_pods() == 0
