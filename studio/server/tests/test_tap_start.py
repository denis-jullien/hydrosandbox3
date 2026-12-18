"""The start of the tap of `hs studio --live` (design 6.4 of the live desk): the four checks and
their lines, the command line, the environment of the child, the start in a new session with
its log, the stop of the process group, and a tap that ends early. A fake `pixi` script plays
the tap: it writes its arguments and its environment, then does what the test asks. No ROS."""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, cast

import pytest
from hydrosandbox_studio import tap_start
from hydrosandbox_studio.live import Live
from hydrosandbox_studio.worker import STOP_S

FAKE = """#!{python}
import json, os, signal, socket, subprocess, sys, time
plan = json.loads(os.environ["FAKE_PIXI_PLAN"])
port = next((int(each.split(":=")[1]) for each in sys.argv if each.startswith("port:=")), 0)
with socket.socket() as probe:
    listening = probe.connect_ex(("127.0.0.1", port)) == 0
run = os.environ.get("HYDROSANDBOX_STUDIO_RUN")
entries = sorted(os.listdir(run)) if run and os.path.isdir(run) else []
if plan.get("ignore_term"):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
grandchild = None
if plan.get("grandchild"):  # an ignored signal stays ignored through exec: no race
    handler = signal.SIG_IGN if plan["grandchild"] == "ignore" else signal.SIG_DFL
    grandchild = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        preexec_fn=lambda: signal.signal(signal.SIGTERM, handler)).pid
with open(plan["record"], "a") as out:
    out.write(json.dumps({{"argv": sys.argv[1:], "env": dict(os.environ), "pid": os.getpid(),
                          "sid": os.getsid(0), "pgid": os.getpgid(0),
                          "grandchild": grandchild, "listening": listening,
                          "entries": entries}}) + "\\n")
if plan.get("tap"):
    from websockets.sync.client import connect
    with connect(f"ws://127.0.0.1:{{port}}/ws") as ws:
        ws.send(json.dumps({{"type": "open", "protocol": plan["tap"], "role": "tap",
                            "source": "plant"}}))
        time.sleep(plan.get("linked_s", 1.0))
for line in plan.get("lines", []):
    print(line, flush=True)
time.sleep(plan.get("sleep_s", 0))
sys.exit(plan.get("exit", 0))
"""


def fake_pixi(folder: Path) -> Path:
    """Write the fake `pixi` script into `folder`; give its path. It reads its plan from the
    variable `FAKE_PIXI_PLAN` (JSON: `record`, the file of its records; `ignore_term`;
    `grandchild`: "ignore" or "obey" SIGTERM; `tap`: link as a tap with this protocol for
    `linked_s`; `lines` to print; `sleep_s`; `exit`). Its record has its arguments, its
    environment, its process, session and group ids, the process id of the grandchild, whether
    the port of `port:=` took a connect, and the files of the run folder."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "pixi"
    path.write_text(FAKE.format(python=sys.executable))
    path.chmod(0o755)
    return path


def project(root: Path, *, manifest=True, ros=True, built=True) -> Path:
    """A project folder `root` with or without the manifest, `.pixi/envs/ros` and
    `.cache/ros/install/hs_studio`; give `root`."""
    root.mkdir(parents=True, exist_ok=True)
    if manifest:
        (root / "pixi.toml").write_text("[workspace]\n")
    if ros:
        (root / ".pixi" / "envs" / "ros").mkdir(parents=True)
    if built:
        (root / ".cache" / "ros" / "install" / "hs_studio").mkdir(parents=True)
    return root


def records(path: Path) -> list[dict]:
    """The records of the fake `pixi`: one for each start."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def wait(condition, what, limit_s=10.0):
    """Poll `condition` until it gives a true value; give it; fail with `what` after
    `limit_s`."""
    end = time.monotonic() + limit_s
    while not (found := condition()):
        assert time.monotonic() < end, f"no end in {limit_s:g} s: {what}"
        time.sleep(0.02)
    return found


def alive(pid: int) -> bool:
    """True when the process `pid` exists and is not a zombie (Linux)."""
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (FileNotFoundError, ProcessLookupError):
        return False
    return state != "Z"


def kill_left(path: Path) -> None:
    """Kill each process of the records of the fake that is still alive (the cleanup of a
    test that failed)."""
    for record in records(path):
        for pid in (record["pid"], record["grandchild"]):
            if pid is not None and alive(pid):
                os.kill(pid, signal.SIGKILL)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """The fake `pixi` as `PIXI_EXE`, a project with the two folders as
    `PIXI_PROJECT_MANIFEST`, and a function that sets the plan. Gives the record path."""
    pixi = fake_pixi(tmp_path / "bin")
    root = project(tmp_path / "project")
    record = tmp_path / "record.jsonl"
    monkeypatch.setenv("PIXI_EXE", str(pixi))
    monkeypatch.setenv("PIXI_PROJECT_MANIFEST", str(root / "pixi.toml"))

    def plan(**items):
        monkeypatch.setenv("FAKE_PIXI_PLAN", json.dumps({"record": str(record), **items}))
        return record

    plan()
    yield plan
    kill_left(record)


# The checks


def environment(tmp_path: Path, root: Path, *, pixi=True) -> dict[str, str]:
    """An environment of the server: `PIXI_EXE` (a fake, or none and no pixi on `PATH`) and
    `PIXI_PROJECT_MANIFEST` of `root`."""
    env = {"PATH": str(tmp_path / "empty"), "PIXI_PROJECT_MANIFEST": str(root / "pixi.toml")}
    if pixi:
        env["PIXI_EXE"] = str(fake_pixi(tmp_path / "bin"))
    return env


def test_each_failed_check_gives_its_line_in_the_order_of_the_design(tmp_path):
    root = project(tmp_path / "all")
    assert tap_start.checks(root, environment(tmp_path, root)) is None
    assert tap_start.checks(root, environment(tmp_path, root, pixi=False)) == (
        "hs studio --live: pixi is not found. Start the tap by hand: pixi run -e ros ros2 run "
        "hs_studio tap --ros-args -p craft:=<craft file>")
    none = project(tmp_path / "none", manifest=False, ros=False, built=False)
    assert tap_start.checks(none, environment(tmp_path, none)) == (
        f"hs studio --live: the pixi manifest is not found at {none / 'pixi.toml'}")
    no_ros = project(tmp_path / "no ros", ros=False, built=False)
    assert tap_start.checks(no_ros, environment(tmp_path, no_ros)) == (
        "hs studio --live: the environment ros is not installed. Run: pixi install -e ros, then "
        "pixi run -e ros build-ros, then start the studio again.")
    not_built = project(tmp_path / "not built", built=False)
    assert tap_start.checks(not_built, environment(tmp_path, not_built)) == (
        "hs studio --live: the ROS packages are not built. Run: pixi run -e ros build-ros, then "
        "start the studio again.")
    # the first failed check is given: no pixi and no manifest give the line of pixi
    assert str(tap_start.checks(none, environment(tmp_path, none, pixi=False))).startswith(
        "hs studio --live: pixi is not found.")


def test_pixi_is_found_on_the_path_when_the_variable_is_not_set(tmp_path):
    root = project(tmp_path / "project")
    pixi = fake_pixi(tmp_path / "bin")
    env = {"PATH": f"{tmp_path / 'empty'}:{pixi.parent}",
           "PIXI_PROJECT_MANIFEST": str(root / "pixi.toml")}
    assert tap_start.checks(root, env) is None
    # a PIXI_EXE that is not a file: the PATH is read
    assert tap_start.checks(root, {**env, "PIXI_EXE": str(tmp_path / "gone")}) is None
    assert tap_start.checks(root, {**env, "PATH": str(tmp_path / "empty"),
                                   "PIXI_EXE": str(tmp_path / "gone")}) is not None


def test_with_no_manifest_variable_the_root_of_the_package_gives_the_manifest(tmp_path):
    root = project(tmp_path / "project")
    env = environment(tmp_path, root)
    del env["PIXI_PROJECT_MANIFEST"]
    assert tap_start.checks(root, env) is None
    assert tap_start.checks(project(tmp_path / "no ros", ros=False), env) is not None
    # the folders are those of the manifest of the variable, not of `root`
    other = project(tmp_path / "other", manifest=False, ros=False, built=False)
    assert tap_start.checks(other, {**env, "PIXI_PROJECT_MANIFEST": str(root / "pixi.toml")}) \
        is None
    assert tap_start.ROOT == Path(tap_start.__file__).resolve().parents[3]
    assert (tap_start.ROOT / "pixi.toml").is_file()


def test_each_check_takes_less_than_1_s(tmp_path):
    root = project(tmp_path / "project")
    start = time.monotonic()
    tap_start.checks(root, environment(tmp_path, root, pixi=False))
    tap_start.checks(root, environment(tmp_path, root))
    assert time.monotonic() - start < 1.0


# The command and the environment of the child


def test_the_command_line_of_the_design(tmp_path):
    craft = tmp_path / "craft.py"
    assert tap_start.command("/bin/pixi", Path("/p/pixi.toml"), craft, 8791) == [
        "/bin/pixi", "run", "--manifest-path", "/p/pixi.toml", "--frozen", "--no-install",
        "-e", "ros", "ros2", "run", "hs_studio", "tap", "--ros-args",
        "-p", f"craft:='{craft}'", "-p", "port:=8791", "-p", "follow:=true"]


def test_the_command_gives_the_absolute_craft_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    line = tap_start.command("pixi", Path("pixi.toml"), Path("a b/craft.py"), 1)
    assert line[line.index("-p") + 1] == f"craft:='{tmp_path / 'a b' / 'craft.py'}'"


def test_the_craft_file_is_a_yaml_text_in_single_quotes():
    """ROS reads the value of `-p name:=value` as YAML: " #" starts a comment and ": " makes a
    map. In single quotes each character is text, and a quote is written two times."""
    craft = Path("/w/a #b: c/it's.py")
    line = tap_start.command("pixi", Path("/w/pixi.toml"), craft, 1)
    assert line[line.index("-p") + 1] == "craft:='/w/a #b: c/it''s.py'"


def test_the_child_environment_has_no_variable_of_the_environment_studio():
    studio = "/w/.pixi/envs/studio"
    env = {"CONDA_PREFIX": studio, "PIXI_ENVIRONMENT_NAME": "studio", "PIXI_PROMPT": "(studio)",
           "PIXI_IN_SHELL": "1", "PYTHONPATH": "/x", "PYTHONHOME": studio, "VIRTUAL_ENV": "/v",
           "PATH": f"{studio}/bin:/usr/bin:{studio}:/w/.pixi/envs/studio-old/bin:/bin",
           "HOME": "/home/a", "XDG_RUNTIME_DIR": "/run/user/1", "PIXI_EXE": "/bin/pixi",
           "PIXI_PROJECT_MANIFEST": "/w/pixi.toml", "PIXI_PROJECT_ROOT": "/w",
           "CONDA_SHLVL": "1", "HS_STORE": "/s"}
    child = tap_start.child_env(env)
    assert child == {"PATH": "/usr/bin:/w/.pixi/envs/studio-old/bin:/bin", "HOME": "/home/a",
                     "XDG_RUNTIME_DIR": "/run/user/1", "PIXI_EXE": "/bin/pixi",
                     "PIXI_PROJECT_MANIFEST": "/w/pixi.toml", "PIXI_PROJECT_ROOT": "/w",
                     "CONDA_SHLVL": "1", "HS_STORE": "/s"}
    assert env["CONDA_PREFIX"] == studio  # the environment of the server does not change


# The start


def test_start_runs_the_command_in_a_new_session_with_its_output_in_the_log(fake, tmp_path,
                                                                            monkeypatch):
    record = fake(lines=["a fake tap"], sleep_s=60)
    monkeypatch.setenv("PIXI_IN_SHELL", "1")
    craft = tmp_path / "craft.py"
    started = tap_start.start(craft, 8791, tmp_path / "run")
    assert isinstance(started, tap_start.Started)
    try:
        assert started.log == tmp_path / "run" / f"tap-{os.getpid()}.log"
        assert started.log.stat().st_mode & 0o077 == 0
        [one] = wait(lambda: records(record), "the fake starts")
        assert one["argv"] == tap_start.command(os.environ["PIXI_EXE"],
                                                Path(os.environ["PIXI_PROJECT_MANIFEST"]),
                                                craft, 8791)[1:]
        assert one["sid"] == one["pid"] == one["pgid"] == started.pid  # a new session
        assert "PIXI_IN_SHELL" not in one["env"]
        assert one["env"]["PIXI_EXE"] == os.environ["PIXI_EXE"]
        wait(lambda: "a fake tap" in started.log.read_text(), "the line in the log")
        assert started.ended() is None
    finally:
        started.stop()
    assert started.ended() == (-signal.SIGTERM, "a fake tap")


def test_a_failed_check_gives_its_line_with_the_craft_file_and_starts_nothing(fake, tmp_path,
                                                                              monkeypatch):
    record = fake()
    monkeypatch.delenv("PIXI_EXE")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    craft = tmp_path / "craft.py"
    line = tap_start.start(craft, 8791, tmp_path / "run")
    assert line == ("hs studio --live: pixi is not found. Start the tap by hand: pixi run -e ros "
                    f"ros2 run hs_studio tap --ros-args -p craft:={craft}")
    time.sleep(0.3)
    assert records(record) == []
    assert not (tmp_path / "run" / f"tap-{os.getpid()}.log").exists()


# The stop


def test_the_stop_ends_the_group_in_5_s_when_the_tap_ignores_sigterm(fake, tmp_path):
    record = fake(ignore_term=True, grandchild="ignore", sleep_s=60)
    started = tap_start.start(tmp_path / "craft.py", 1, tmp_path / "run")
    assert isinstance(started, tap_start.Started)
    [one] = wait(lambda: records(record), "the fake starts")
    begin = time.monotonic()
    started.stop()
    took = time.monotonic() - begin
    assert tap_start.STOP_S <= took < tap_start.STOP_S + 1.5, took
    assert wait(lambda: not alive(one["grandchild"]), "the grandchild ends", 2.0)
    assert not alive(one["pid"])
    assert started.ended() == (-signal.SIGKILL, "")


def test_the_stop_waits_for_the_group_and_not_only_for_pixi(fake, tmp_path):
    record = fake(grandchild="ignore", sleep_s=60)
    started = tap_start.start(tmp_path / "craft.py", 1, tmp_path / "run")
    assert isinstance(started, tap_start.Started)
    [one] = wait(lambda: records(record), "the fake starts")
    begin = time.monotonic()
    started.stop()
    took = time.monotonic() - begin
    assert tap_start.STOP_S <= took < tap_start.STOP_S + 1.5, took
    assert wait(lambda: not alive(one["grandchild"]), "the grandchild ends", 2.0)


def test_the_stop_is_quick_when_the_tap_ends_on_sigterm(fake, tmp_path):
    record = fake(grandchild="obey", sleep_s=60)
    started = tap_start.start(tmp_path / "craft.py", 1, tmp_path / "run")
    assert isinstance(started, tap_start.Started)
    [one] = wait(lambda: records(record), "the fake starts")
    begin = time.monotonic()
    started.stop()
    assert time.monotonic() - begin < 1.5
    assert wait(lambda: not alive(one["grandchild"]), "the grandchild ends", 2.0)
    started.stop()  # a second stop does nothing
    assert started.ended() == (-signal.SIGTERM, "")


def test_the_stop_time_is_the_stop_time_of_the_worker():
    assert tap_start.STOP_S == STOP_S


# A tap that ends early


def test_a_tap_that_ends_early_gives_its_exit_code_and_its_last_log_line(fake, tmp_path):
    record = fake(lines=["first line", "the tap stops at start: no craft", ""], exit=3)
    started = tap_start.start(tmp_path / "craft.py", 1, tmp_path / "run")
    assert isinstance(started, tap_start.Started)
    found = wait(started.ended, "the fake ends")
    assert found == (3, "the tap stops at start: no craft")
    assert tap_start.ended_note(*found) == (
        "the tap ended (exit code 3): the tap stops at start: no craft")
    time.sleep(0.5)
    assert started.ended() == found
    assert len(records(record)) == 1  # no second start
    started.stop()
    assert started.ended() == found


def test_the_note_of_an_end_with_no_log_line_or_by_a_signal():
    assert tap_start.ended_note(0, "") == "the tap ended (exit code 0): no line in its log"
    assert tap_start.ended_note(-9, "x") == "the tap ended (signal SIGKILL): x"
    # a real-time signal between SIGRTMIN and SIGRTMAX has no name in `signal.Signals`
    assert tap_start.ended_note(-40, "x") == "the tap ended (signal 40): x"


async def no_send(message, frames):
    """The send of a tap of the test: nothing is sent (no queue runs)."""


def test_the_note_of_an_ended_tap_shows_in_the_two_orders_of_its_end():
    # the watcher sees the end before the server sees the end of the link, and after it
    for note_first in (True, False):
        live = Live(lambda: 0.0)
        live.note("The tap starts (log: /run/tap-1.log)")
        assert live.open_tap(no_send, limit_s=1.0, failed=lambda error: None)
        if note_first:
            live.note("the tap ended (exit code 4): x")
            live.close_tap()
        else:
            live.close_tap()
            live.note("the tap ended (exit code 4): x")
        [(link, _)] = [each for each in live.held() if each[0]["type"] == "live_link"]
        assert (link["state"], link["note"]) == ("no tap", "the tap ended (exit code 4): x")


# The imports of the server process


def test_the_server_process_does_not_import_the_tap_the_core_or_numpy():
    code = ("import sys, hydrosandbox_studio.__main__, hydrosandbox_studio.tap_start; "
            "print(sorted(name for name in sys.modules if name.split('.')[0] in "
            "('numpy', 'hydrosandbox', 'rclpy') or name.startswith('hydrosandbox_studio.tap.') "
            "or name == 'hydrosandbox_studio.tap'))")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True)
    assert found.stdout.strip() == "[]"


# The final fix wave: a failed print and SIGTERM in the end


class Broken:
    """A standard error that cannot be written (a closed terminal)."""

    def write(self, text):
        raise OSError(5, "Input/output error")

    def flush(self):
        raise OSError(5, "Input/output error")


class Ended:
    """A started tap that ended at once."""

    log = Path("/run/tap-1.log")
    stopped = 0

    def ended(self):
        return (1, "the last line")

    def stop(self):
        Ended.stopped += 1


def test_a_failed_print_of_the_watcher_does_not_end_it(monkeypatch):
    import anyio
    from hydrosandbox_studio import __main__ as main

    monkeypatch.setattr(sys, "stderr", Broken())
    live = Live(lambda: 0.0)
    anyio.run(main.watch_tap, cast(Any, Ended()), live)  # no raise
    [(held, _)] = [each for each in live.held() if each[0]["type"] == "live_link"]
    assert held["note"] == "the tap ended (exit code 1): the last line"


def test_the_started_tap_is_in_the_backstop_before_its_line_is_printed(monkeypatch):
    from hydrosandbox_studio import __main__ as main

    tap = Ended()
    monkeypatch.setattr(main.tap_start, "start", lambda craft, port, folder: tap)
    monkeypatch.setattr(main.registry, "folder", lambda: Path("/run"))
    monkeypatch.setattr(sys, "stderr", Broken())
    taps = []
    assert main.started_tap(Path("/w/craft.py"), 1, taps) is tap  # no raise
    assert taps == [tap]


def test_sigterm_is_ignored_while_the_backstop_waits_for_the_stop_of_the_tap():
    from hydrosandbox_studio import __main__ as main

    class Slow:
        def stop(self):
            os.kill(os.getpid(), signal.SIGTERM)  # a second SIGTERM during the wait
            time.sleep(0.1)

    def terminate(number, frame):
        raise main.Terminated

    before = signal.signal(signal.SIGTERM, terminate)
    try:
        main.stop_taps([cast(Any, Slow())])  # no raise
        assert signal.getsignal(signal.SIGTERM) is terminate  # the handler is back
    finally:
        signal.signal(signal.SIGTERM, before)


def test_the_page_tells_an_ended_tap_by_the_start_of_its_note():
    """The Plant panel shows the manual command after the note of a tap that ended only
    (`studio/web/src/lib/live/words.ts`, `ENDED_START`, design 6.4 bullet 4): the start of that
    note is the start of `ENDED`, and of no other note of `no tap`."""
    words = (Path(__file__).parents[2] / "web" / "src" / "lib" / "live" / "words.ts").read_text()
    start = "the tap ended ("
    assert f'export const ENDED_START = "{start}";' in words
    assert tap_start.ENDED.startswith(start)
    others = (tap_start.STARTS_NOTE, tap_start.NO_PIXI, tap_start.NO_MANIFEST, tap_start.NO_ROS,
              tap_start.NOT_BUILT, tap_start.NOT_STARTED)
    assert not any(other.startswith(start) for other in others)
