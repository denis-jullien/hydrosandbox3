"""The watch of the files: a poll of the stat and the SHA-256 of each file, with a clock that the
test moves (no real wait)."""

import hashlib
import os

import pytest
from hydrosandbox_studio.watch import GONE_WAIT_S, Watch


class Clock:
    """A clock that moves only when the test moves it."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def later(path):
    """Give `path` a new modification time with the same bytes."""
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10**9))


def test_a_change_of_the_bytes_is_reported_and_a_new_mtime_alone_is_not(tmp_path, clock):
    file = tmp_path / "a.py"
    file.write_bytes(b"one")
    watch = Watch([file], clock=clock)
    assert watch.poll() == {}
    later(file)
    assert watch.poll() == {}
    file.write_bytes(b"two")
    found = watch.poll()
    assert found == {file: digest(b"two")} and len(found[file] or "") == 64
    assert watch.poll() == {}


def test_a_path_with_no_file_that_gets_a_file_is_reported(tmp_path, clock):
    file = tmp_path / "small.params.json"
    watch = Watch([file], clock=clock)
    assert watch.poll() == {}
    file.write_bytes(b"{}")
    assert watch.poll() == {file: digest(b"{}")}


def test_an_empty_file_waits_for_new_bytes(tmp_path, clock):
    file = tmp_path / "hull.stl"
    file.write_bytes(b"one")
    watch = Watch([file], clock=clock)
    file.write_bytes(b"")
    assert watch.poll() == {}
    clock.now += GONE_WAIT_S - 0.01
    assert watch.poll() == {}
    file.write_bytes(b"two")
    assert watch.poll() == {file: digest(b"two")}
    clock.now += 1.0
    assert watch.poll() == {}


def test_a_file_that_stays_empty_is_reported(tmp_path, clock):
    file = tmp_path / "hull.stl"
    file.write_bytes(b"one")
    watch = Watch([file], clock=clock)
    file.write_bytes(b"")
    assert watch.poll() == {}
    clock.now += GONE_WAIT_S
    assert watch.poll() == {file: digest(b"")}
    assert watch.poll() == {}


def test_a_file_removed_and_written_again_soon_gives_one_entry_or_none(tmp_path, clock):
    file = tmp_path / "hull.stl"
    file.write_bytes(b"one")
    watch = Watch([file], clock=clock)
    file.unlink()
    assert watch.poll() == {}
    clock.now += 0.2
    file.write_bytes(b"one")  # the same bytes again
    assert watch.poll() == {}
    file.unlink()
    assert watch.poll() == {}
    clock.now += 0.2
    file.write_bytes(b"two")
    assert watch.poll() == {file: digest(b"two")}


def test_a_file_that_stays_removed_gives_none(tmp_path, clock):
    file = tmp_path / "hull.stl"
    file.write_bytes(b"one")
    watch = Watch([file], clock=clock)
    file.unlink()
    assert watch.poll() == {}
    clock.now += GONE_WAIT_S / 2
    assert watch.poll() == {}
    clock.now += GONE_WAIT_S / 2
    assert watch.poll() == {file: None}
    assert watch.poll() == {}


def test_a_new_list_keeps_the_digest_of_a_path_that_stays(tmp_path, clock):
    one, two = tmp_path / "one.py", tmp_path / "two.stl"
    one.write_bytes(b"a")
    two.write_bytes(b"b")
    watch = Watch([one], clock=clock)
    one.write_bytes(b"changed")
    watch.watch([one, two])  # `two` is new: its bytes of now are known
    assert watch.poll() == {one: digest(b"changed")}
    watch.watch([two])
    one.write_bytes(b"again")
    assert watch.poll() == {}


def test_known_makes_the_next_poll_silent_for_that_digest_only(tmp_path, clock):
    file = tmp_path / "small.params.json"
    watch = Watch([file], clock=clock)
    file.write_bytes(b"13")
    watch.known(file, digest(b"13"))  # a file that the worker wrote
    assert watch.poll() == {}
    watch.known(file, digest(b"12"))  # the digest that a load read: not the file of now
    assert watch.poll() == {file: digest(b"13")}
    watch.known(file, None)
    assert watch.poll() == {file: digest(b"13")}
