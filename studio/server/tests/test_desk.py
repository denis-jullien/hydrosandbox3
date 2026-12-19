"""`python -m hydrosandbox_studio.desk` (`hs desk`, live desk design 6.6): the bridge port check,
the four checks and their lines, the command line, the environment of the child, the build of
the page when it is old, the start in a new session with its log, the page server, the stop of
the process group, and a ROS side that ends early. A fake `pixi` script plays `ros2 launch` and
the build: it writes its arguments and its environment, then does what the test asks. No ROS."""

import errno
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from hydrosandbox_studio import desk
from hydrosandbox_studio.worker import STOP_S

FAKE = """#!{python}
import json, os, signal, subprocess, sys, time
plan = json.loads(os.environ["FAKE_PIXI_PLAN"])
building = "build-desk" in sys.argv
if plan.get("ignore_term") and not building:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
grandchild = None
if plan.get("grandchild") and (not building or plan.get("build_grandchild")):
    # an ignored signal stays ignored through exec
    handler = signal.SIG_IGN if plan["grandchild"] == "ignore" else signal.SIG_DFL
    grandchild = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        preexec_fn=lambda: signal.signal(signal.SIGTERM, handler)).pid
with open(plan["record"], "a") as out:
    out.write(json.dumps({{"argv": sys.argv[1:], "env": dict(os.environ), "pid": os.getpid(),
                          "sid": os.getsid(0), "pgid": os.getpgid(0),
                          "grandchild": grandchild}}) + "\\n")
if building:
    for line in plan.get("build_lines", []):
        print(line, flush=True)
    time.sleep(plan.get("build_sleep_s", 0))
    if plan.get("build_exit", 0) == 0:
        index = os.path.join(plan["web"], "build", "index.html")
        os.makedirs(os.path.dirname(index), exist_ok=True)
        with open(index, "w") as page:
            page.write("<html>built</html>")
    sys.exit(plan.get("build_exit", 0))
for line in plan.get("lines", []):
    print(line, flush=True)
time.sleep(plan.get("sleep_s", 0))
sys.exit(plan.get("exit", 0))
"""

INDEX = "<html>the desk</html>"


def fake_pixi(folder: Path) -> Path:
    """Write the fake `pixi` script into `folder`; give its path. It reads its plan from the
    variable `FAKE_PIXI_PLAN` (JSON: `record`, the file of its records; `web`, the page folder;
    `ignore_term`; `grandchild`: "ignore" or "obey" SIGTERM; `lines` to print; `sleep_s`;
    `exit`; for a build (`build-desk` in its arguments): `build_lines`, `build_sleep_s`,
    `build_grandchild` (the grandchild also in a build), `build_exit`, and a
    new `build/index.html` when the exit code is 0). Its record has its arguments, its
    environment, its process, session and group ids and the process id of the grandchild."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "pixi"
    path.write_text(FAKE.format(python=sys.executable))
    path.chmod(0o755)
    return path


def project(root: Path, *, manifest=True, ros=True, built=True, page=True) -> Path:
    """A project folder `root` with or without the manifest, `.pixi/envs/ros`,
    `.cache/ros/install/hs_scene` and a page `desk/web` (a source file, and a build that is
    newer); give `root`."""
    root.mkdir(parents=True, exist_ok=True)
    if manifest:
        (root / "pixi.toml").write_text("[workspace]\n")
    if ros:
        (root / ".pixi" / "envs" / "ros").mkdir(parents=True)
    if built:
        (root / ".cache" / "ros" / "install" / "hs_scene").mkdir(parents=True)
    if page:
        web = root / "desk" / "web"
        (web / "src").mkdir(parents=True)
        (web / "src" / "app.ts").write_text("// source\n")
        (web / "build" / "_app").mkdir(parents=True)
        (web / "build" / "index.html").write_text(INDEX)
        (web / "build" / "_app" / "start.js").write_text("export {};\n")
        old = time.time() - 60
        os.utime(web / "src" / "app.ts", (old, old))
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


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """The fake `pixi` as `PIXI_EXE`, a project with the two folders and the page as
    `PIXI_PROJECT_MANIFEST`, the run folder in `tmp_path`, and a function that sets the plan.
    Gives the record path."""
    pixi = fake_pixi(tmp_path / "bin")
    root = project(tmp_path / "project")
    record = tmp_path / "record.jsonl"
    monkeypatch.setenv("PIXI_EXE", str(pixi))
    monkeypatch.setenv("PIXI_PROJECT_MANIFEST", str(root / "pixi.toml"))
    monkeypatch.setenv("HYDROSANDBOX_STUDIO_RUN", str(tmp_path / "run"))

    def plan(**items):
        monkeypatch.setenv("FAKE_PIXI_PLAN", json.dumps(
            {"record": str(record), "web": str(root / "desk" / "web"), **items}))
        return record

    plan()
    yield plan
    kill_left(record)


# The checks


def environment(tmp_path: Path, root: Path, *, pixi=True) -> dict[str, str]:
    """An environment of the desk: `PIXI_EXE` (a fake, or none and no pixi on `PATH`) and
    `PIXI_PROJECT_MANIFEST` of `root`."""
    env = {"PATH": str(tmp_path / "empty"), "PIXI_PROJECT_MANIFEST": str(root / "pixi.toml")}
    if pixi:
        env["PIXI_EXE"] = str(fake_pixi(tmp_path / "bin"))
    return env


def test_each_failed_check_gives_its_line_in_the_order_of_the_design(tmp_path):
    root = project(tmp_path / "all")
    assert desk.checks(root, environment(tmp_path, root)) is None
    assert desk.checks(root, environment(tmp_path, root, pixi=False)) == (
        "hs desk: pixi is not found. Start the ROS side by hand: pixi run -e ros ros2 launch "
        "hs_scene desk.launch.py craft:=<craft file>")
    none = project(tmp_path / "none", manifest=False, ros=False, built=False)
    assert desk.checks(none, environment(tmp_path, none)) == (
        f"hs desk: the pixi manifest is not found at {none / 'pixi.toml'}")
    no_ros = project(tmp_path / "no ros", ros=False, built=False)
    assert desk.checks(no_ros, environment(tmp_path, no_ros)) == (
        "hs desk: the environment ros is not installed. Run: pixi install -e ros, then "
        "pixi run -e ros build-ros, then start hs desk again.")
    not_built = project(tmp_path / "not built", built=False)
    assert desk.checks(not_built, environment(tmp_path, not_built)) == (
        "hs desk: the ROS packages are not built. Run: pixi run -e ros build-ros, then "
        "start hs desk again.")
    # the first failed check is given: no pixi and no manifest give the line of pixi
    assert str(desk.checks(none, environment(tmp_path, none, pixi=False))).startswith(
        "hs desk: pixi is not found.")


def test_the_built_package_of_the_check_is_hs_scene(tmp_path):
    root = project(tmp_path / "old", built=False)
    (root / ".cache" / "ros" / "install" / "hs_studio").mkdir(parents=True)
    assert desk.checks(root, environment(tmp_path, root)) == desk.NOT_BUILT


def test_pixi_is_found_on_the_path_when_the_variable_is_not_set(tmp_path):
    root = project(tmp_path / "project")
    pixi = fake_pixi(tmp_path / "bin")
    env = {"PATH": f"{tmp_path / 'empty'}:{pixi.parent}",
           "PIXI_PROJECT_MANIFEST": str(root / "pixi.toml")}
    assert desk.checks(root, env) is None
    # a PIXI_EXE that is not a file: the PATH is read
    assert desk.checks(root, {**env, "PIXI_EXE": str(tmp_path / "gone")}) is None
    assert desk.checks(root, {**env, "PATH": str(tmp_path / "empty"),
                              "PIXI_EXE": str(tmp_path / "gone")}) is not None


def test_with_no_manifest_variable_the_root_of_the_package_gives_the_manifest(tmp_path):
    root = project(tmp_path / "project")
    env = environment(tmp_path, root)
    del env["PIXI_PROJECT_MANIFEST"]
    assert desk.checks(root, env) is None
    assert desk.checks(project(tmp_path / "no ros", ros=False), env) is not None
    # the folders are those of the manifest of the variable, not of `root`
    other = project(tmp_path / "other", manifest=False, ros=False, built=False)
    assert desk.checks(other, {**env, "PIXI_PROJECT_MANIFEST": str(root / "pixi.toml")}) is None
    assert desk.ROOT == Path(desk.__file__).resolve().parents[3]
    assert (desk.ROOT / "pixi.toml").is_file()
    assert (desk.ROOT / "desk" / "web" / "src").is_dir()


def test_each_check_takes_less_than_1_s(tmp_path):
    root = project(tmp_path / "project")
    start = time.monotonic()
    desk.checks(root, environment(tmp_path, root, pixi=False))
    desk.checks(root, environment(tmp_path, root))
    assert time.monotonic() - start < 1.0


# The bridge port


def test_the_port_check_refuses_a_listener_and_takes_a_closed_link():
    with socket.socket() as listener:
        # as the bridge: the end of a link in TIME_WAIT keeps the SO_REUSEADDR of its listener
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        assert desk.bind_fault(port, socket.AF_INET, "127.0.0.1") is not None
        with socket.create_connection(("127.0.0.1", port)) as client:
            accepted, _ = listener.accept()
            accepted.close()  # this side closes first: its end of the link is in TIME_WAIT
            client.recv(1)
    assert desk.bind_fault(port, socket.AF_INET, "127.0.0.1") is None
    assert desk.BRIDGE_PORT == 8865


def test_bridge_port_in_use_gives_one_line_and_no_child(fake, tmp_path, capsys):
    record = fake(sleep_s=60)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        code = desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(port), "--no-open"])
    assert code == 1
    out = capsys.readouterr()
    assert out.out == ""
    [line] = out.err.splitlines()
    assert str(port) in line and "--bridge-port" in line
    time.sleep(0.3)
    assert records(record) == []  # no process in a new group, no build
    assert not (tmp_path / "run" / f"desk-{os.getpid()}.log").exists()


def test_resolve_reads_literals_short_forms_and_names():
    assert desk.resolve("127.0.0.1") == (socket.AF_INET, "127.0.0.1")
    assert desk.resolve("0.0.0.0") == (socket.AF_INET, "0.0.0.0")
    assert desk.resolve("127.1") == (socket.AF_INET, "127.0.0.1")
    assert desk.resolve("::1") == (socket.AF_INET6, "::1")
    assert desk.resolve("localhost") == (socket.AF_INET, "127.0.0.1")
    for bad in ("", "not an address", "a\0b", "no-such-host.invalid"):
        with pytest.raises(OSError):
            desk.resolve(bad)


def test_port_check_uses_the_bridge_address():
    """A listener on 127.0.0.1:P also blocks the bind of 0.0.0.0:P (Review Focus 5)."""
    assert desk.bind_fault(free_port(), socket.AF_INET, "0.0.0.0") is None
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        for ip in ("127.0.0.1", "0.0.0.0"):
            fault = desk.bind_fault(port, socket.AF_INET, ip)
            assert fault is not None and fault.errno == errno.EADDRINUSE
    # an address that is not of this host is a fault of the address, not of the port
    fault = desk.bind_fault(free_port(), socket.AF_INET, "192.0.2.1")
    assert fault is not None and fault.errno == errno.EADDRNOTAVAIL


@pytest.mark.parametrize("address", ["no-such-host.invalid", "not an address", ""])
def test_a_bad_bridge_address_gives_one_line_naming_the_address_and_no_child(
        address, fake, tmp_path, capsys):
    record = fake(sleep_s=60)
    code = desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(free_port()),
                      "--bridge-address", address, "--no-open"])
    assert code == 1
    [line] = capsys.readouterr().err.splitlines()
    assert "--bridge-address" in line and "in use" not in line and "Origin" not in line
    time.sleep(0.3)
    assert records(record) == []


def test_port_check_uses_the_bridge_address_in_main(fake, tmp_path, capsys):
    record = fake(sleep_s=60)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        code = desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(port),
                          "--bridge-address", "0.0.0.0", "--no-open"])
    assert code == 1
    [line] = capsys.readouterr().err.splitlines()
    assert str(port) in line and "--bridge-port" in line
    time.sleep(0.3)
    assert records(record) == []


def test_bridge_address_reaches_the_launch(fake, tmp_path, capsys):
    record = fake(sleep_s=0)
    desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(free_port()),
               "--bridge-address", "0.0.0.0", "--no-open"])
    [launch] = [r for r in records(record) if "launch" in r["argv"]]
    assert "bridge_address:=0.0.0.0" in launch["argv"]
    desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(free_port()), "--no-open"])
    launches = [r for r in records(record) if "launch" in r["argv"]]
    assert "bridge_address:=127.0.0.1" in launches[-1]["argv"]


def test_not_loopback_address_gives_one_warning(fake, tmp_path, capsys):
    fake(sleep_s=0)
    desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(free_port()),
               "--bridge-address", "0.0.0.0", "--no-open"])
    lines = [line for line in capsys.readouterr().err.splitlines() if "Origin" in line]
    assert len(lines) == 1 and "0.0.0.0" in lines[0] and "publish" in lines[0]


@pytest.mark.parametrize("address", ["127.0.0.1", "localhost", "127.1"])
def test_loopback_address_gives_no_warning(address, fake, tmp_path, capsys):
    fake(sleep_s=0)
    desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(free_port()),
               "--bridge-address", address, "--no-open"])
    assert "Origin" not in capsys.readouterr().err


@pytest.mark.parametrize("address", ["127.0.0.2", "::1", "192.168.1.5"])
def test_another_bridge_address_is_refused_with_one_line_and_no_child(
        address, fake, tmp_path, capsys):
    record = fake(sleep_s=60)
    code = desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(free_port()),
                      "--bridge-address", address, "--no-open"])
    assert code == 1
    [line] = capsys.readouterr().err.splitlines()
    assert "127.0.0.1 or 0.0.0.0" in line and address in line
    time.sleep(0.3)
    assert records(record) == []


def test_localhost_gives_127_0_0_1_to_the_launch(fake, tmp_path):
    record = fake(sleep_s=0)
    desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(free_port()),
               "--bridge-address", "localhost", "--no-open"])
    [launch] = [r for r in records(record) if "launch" in r["argv"]]
    assert "bridge_address:=127.0.0.1" in launch["argv"]


# The command and the environment of the child


def test_the_command_line_of_the_design(tmp_path):
    craft = tmp_path / "craft.py"
    assert desk.command("/bin/pixi", Path("/p/pixi.toml"), craft, 8865, "127.0.0.1") == [
        "/bin/pixi", "run", "--manifest-path", "/p/pixi.toml", "--frozen", "--no-install",
        "-e", "ros", "ros2", "launch", "hs_scene", "desk.launch.py", f"craft:={craft}",
        "bridge_port:=8865", "bridge_address:=127.0.0.1"]


def test_the_command_gives_the_absolute_craft_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    line = desk.command("pixi", Path("pixi.toml"), Path("a b/craft.py"), 1, "127.0.0.1")
    assert f"craft:={tmp_path / 'a b' / 'craft.py'}" in line


def test_desk_command_line_gives_the_craft_path_with_no_quote():
    """`ros2 launch` gives the text after `craft:=` to the launch file as it is: it reads no
    YAML (a probe of 2026-12-18 with `ros2 launch` read "/w/a #b: c/it's.py" back as it was,
    and a path in YAML single quotes with its quotes). The launch file gives the text to the
    scene node as a text parameter. So the path is one argument with no quote: " #", ": " and
    "'" stay as they are."""
    line = desk.command("pixi", Path("/w/pixi.toml"), Path("/w/a #b: c/it's.py"), 1,
                        "127.0.0.1")
    assert line[-3] == "craft:=/w/a #b: c/it's.py"


def test_the_build_command_is_the_task_of_the_environment_desk():
    assert desk.build_command("/bin/pixi", Path("/p/pixi.toml")) == [
        "/bin/pixi", "run", "--manifest-path", "/p/pixi.toml", "--frozen", "--no-install",
        "-e", "desk", "build-desk"]


def test_the_child_environment_has_no_variable_of_the_environment_studio():
    studio = "/w/.pixi/envs/studio"
    env = {"CONDA_PREFIX": studio, "PIXI_ENVIRONMENT_NAME": "studio", "PIXI_PROMPT": "(studio)",
           "PIXI_IN_SHELL": "1", "PYTHONPATH": "/x", "PYTHONHOME": studio, "VIRTUAL_ENV": "/v",
           "PATH": f"{studio}/bin:/usr/bin:{studio}:/w/.pixi/envs/studio-old/bin:/bin",
           "HOME": "/home/a", "XDG_RUNTIME_DIR": "/run/user/1", "PIXI_EXE": "/bin/pixi",
           "PIXI_PROJECT_MANIFEST": "/w/pixi.toml", "PIXI_PROJECT_ROOT": "/w",
           "CONDA_SHLVL": "1", "HS_STORE": "/s"}
    child = desk.child_env(env)
    assert child == {"PATH": "/usr/bin:/w/.pixi/envs/studio-old/bin:/bin", "HOME": "/home/a",
                     "XDG_RUNTIME_DIR": "/run/user/1", "PIXI_EXE": "/bin/pixi",
                     "PIXI_PROJECT_MANIFEST": "/w/pixi.toml", "PIXI_PROJECT_ROOT": "/w",
                     "CONDA_SHLVL": "1", "HS_STORE": "/s"}
    assert env["CONDA_PREFIX"] == studio  # the environment of the desk does not change


# The build of the page


def test_the_page_is_old_when_its_build_is_missing_or_older_than_a_source(tmp_path):
    web = project(tmp_path / "project") / "desk" / "web"
    assert not desk.stale(web)
    (web / "src" / "lib").mkdir()
    (web / "src" / "lib" / "new.ts").write_text("// newer than the build\n")
    assert desk.stale(web)
    os.utime(web / "build" / "index.html")
    assert not desk.stale(web)
    (web / "build" / "index.html").unlink()
    assert desk.stale(web)


@pytest.mark.parametrize("name", ["package.json", "tsconfig.json"])
def test_a_newer_package_or_tsconfig_file_makes_the_page_old(tmp_path, name):
    web = project(tmp_path / "project") / "desk" / "web"
    (web / name).write_text("{}\n")
    assert desk.stale(web)


def test_an_old_page_is_built_before_the_ros_side(fake, tmp_path):
    record = fake(sleep_s=60)
    web = tmp_path / "project" / "desk" / "web"
    os.utime(web / "src" / "app.ts")  # newer than the build
    process = run_desk(tmp_path, "--bridge-port", str(free_port()))
    try:
        wait(lambda: len(records(record)) == 2, "the build and the start")
        build, launch = records(record)
        assert build["argv"][-3:] == ["-e", "desk", "build-desk"]
        assert "launch" in launch["argv"]
        assert (web / "build" / "index.html").read_text() == "<html>built</html>"
    finally:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=STOP_S + 5)


def test_a_failed_build_gives_one_line_and_no_ros_side(fake, tmp_path, capsys):
    record = fake(build_lines=["vite: an error"], build_exit=1, sleep_s=60)
    os.utime(tmp_path / "project" / "desk" / "web" / "src" / "app.ts")
    code = desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(free_port()),
                      "--no-open"])
    assert code == 1
    err = capsys.readouterr().err.splitlines()
    assert err == [("hs desk: the build of the page failed (exit code 1): vite: an error. Run: "
                    "pixi run -e desk install-desk, then pixi run -e desk build-desk.")]
    time.sleep(0.3)
    assert [one["argv"][-1] for one in records(record)] == ["build-desk"]


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_a_stop_during_the_build_ends_the_group_of_the_build(fake, tmp_path, number):
    """Ruling R-T12b: the build runs in its own process group, and a stop of the desk during the
    build stops that group (npm and vite under pixi), with the rule of `Started.stop`."""
    record = fake(build_sleep_s=60, grandchild="obey", build_grandchild=True)
    os.utime(tmp_path / "project" / "desk" / "web" / "src" / "app.ts")
    process = run_desk(tmp_path, "--bridge-port", str(free_port()))
    try:
        [one] = wait(lambda: records(record), "the build starts")
        assert one["argv"][-1] == "build-desk"
        assert one["sid"] == one["pid"] == one["pgid"] != os.getpgid(process.pid)  # own group
        process.send_signal(number)
        code = process.wait(timeout=STOP_S + 5)
        assert code == (128 + number if number == signal.SIGTERM else 0)
        assert wait(lambda: not alive(one["pid"]), "the build ends", 2.0)
        assert wait(lambda: not alive(one["grandchild"]), "the grandchild ends", 2.0)
        assert len(records(record)) == 1  # no ROS side
    finally:
        if process.poll() is None:
            process.kill()


def _signal_after_popen(monkeypatch, number, when=lambda argv: True):
    """`Popen` of the desk starts the child, then sends `number` to this process before it
    gives the child back (when `when(argv)`): a signal in the time between the start of a child
    and the `try` that ends it. Give the list of the children that it started (the child can
    end before it writes its record)."""
    real = subprocess.Popen
    children: list[subprocess.Popen] = []

    def popen(argv, *args, **items):
        process = real(argv, *args, **items)
        children.append(process)
        if when(argv):
            os.kill(os.getpid(), number)
        return process

    monkeypatch.setattr(desk.subprocess, "Popen", popen)
    return children


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_a_stop_just_after_the_build_starts_ends_the_build(fake, tmp_path, monkeypatch, number):
    """A signal that comes before the `try` that ends the build is held, then raised in it
    (final review Minor 3: the build group was left)."""
    fake(build_sleep_s=60)
    children = _signal_after_popen(monkeypatch, number)
    before = signal.signal(signal.SIGTERM, desk._stop)
    try:
        with pytest.raises(desk.Stopped if number == signal.SIGTERM else KeyboardInterrupt):
            desk.build(os.environ["PIXI_EXE"], Path(os.environ["PIXI_PROJECT_MANIFEST"]),
                       tmp_path / "run" / "build.log")
    finally:
        signal.signal(signal.SIGTERM, before)
    [child] = children
    assert child.poll() is not None  # ended and reaped by the stop of the group
    assert signal.getsignal(signal.SIGINT) is signal.default_int_handler


def test_a_stop_just_after_the_ros_side_starts_ends_the_ros_side(fake, tmp_path, monkeypatch):
    """The same for the start of the ROS side in `hs desk` (the page is new: no build)."""
    fake(sleep_s=60)
    children = _signal_after_popen(monkeypatch, signal.SIGTERM, lambda argv: "launch" in argv)
    code = desk.main([str(tmp_path / "craft.py"), "--bridge-port", str(free_port()),
                      "--no-open"])
    assert code == 128 + signal.SIGTERM
    [child] = children
    assert child.poll() is not None


# The start


def test_start_runs_the_command_in_a_new_session_with_its_output_in_the_log(fake, tmp_path,
                                                                            monkeypatch):
    record = fake(lines=["a fake launch"], sleep_s=60)
    monkeypatch.setenv("PIXI_IN_SHELL", "1")
    craft = tmp_path / "craft.py"
    started = desk.start(craft, 8865, "127.0.0.1", tmp_path / "run")
    assert isinstance(started, desk.Started)
    try:
        assert started.log == tmp_path / "run" / f"desk-{os.getpid()}.log"
        assert started.log.stat().st_mode & 0o077 == 0
        [one] = wait(lambda: records(record), "the fake starts")
        assert one["argv"] == desk.command(os.environ["PIXI_EXE"],
                                           Path(os.environ["PIXI_PROJECT_MANIFEST"]),
                                           craft, 8865, "127.0.0.1")[1:]
        assert one["sid"] == one["pid"] == one["pgid"] == started.pid  # a new session
        assert "PIXI_IN_SHELL" not in one["env"]
        assert one["env"]["PIXI_EXE"] == os.environ["PIXI_EXE"]
        wait(lambda: "a fake launch" in started.log.read_text(), "the line in the log")
        assert started.ended() is None
    finally:
        started.stop()
    assert started.ended() == (-signal.SIGTERM, "a fake launch")


def test_a_failed_check_gives_its_line_with_the_craft_file_and_starts_nothing(fake, tmp_path,
                                                                              monkeypatch):
    record = fake()
    monkeypatch.delenv("PIXI_EXE")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    craft = tmp_path / "craft.py"
    line = desk.start(craft, 8865, "127.0.0.1", tmp_path / "run")
    assert line == ("hs desk: pixi is not found. Start the ROS side by hand: pixi run -e ros "
                    f"ros2 launch hs_scene desk.launch.py craft:={craft}")
    time.sleep(0.3)
    assert records(record) == []
    assert not (tmp_path / "run" / f"desk-{os.getpid()}.log").exists()


# The page server and the whole desk in a process


def run_desk(tmp_path: Path, *options: str) -> subprocess.Popen[str]:
    """`python -m hydrosandbox_studio.desk` on a craft path of `tmp_path` with `--no-open` and
    `options`, with its output in pipes."""
    return subprocess.Popen(
        [sys.executable, "-m", "hydrosandbox_studio.desk", str(tmp_path / "craft.py"),
         "--no-open", *options], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def address(process: subprocess.Popen[str]) -> str:
    """The address that the desk prints, after the line of the start."""
    assert process.stdout is not None
    lines = [process.stdout.readline().strip() for _ in range(2)]
    assert lines[0].startswith("hs desk: hs_scene and foxglove_bridge start"), lines
    assert lines[1].startswith("hs desk: http://"), lines
    return lines[1].removeprefix("hs desk: ")


def get(url: str) -> tuple[int, str, str]:
    try:
        with urllib.request.urlopen(url, timeout=5) as answer:
            return answer.status, answer.headers["Content-Type"], answer.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, "", ""


def test_desk_serves_index_with_the_bridge_port_in_the_url(fake, tmp_path):
    fake(sleep_s=60)
    bridge = free_port()
    process = run_desk(tmp_path, "--bridge-port", str(bridge))
    try:
        url = address(process)
        assert url.startswith("http://127.0.0.1:") and url.endswith(f"/?port={bridge}")
        root = url.removesuffix(f"?port={bridge}")
        assert get(url)[0::2] == (200, INDEX)
        assert get(root + "settings/view")[0::2] == (200, INDEX)  # a route of the page
        status, kind, text = get(root + "_app/start.js")
        assert (status, kind, text) == (200, "text/javascript", "export {};\n")
        assert get(root + "_app/gone.js")[0] == 404
        assert get(root + "_app/")[0] == 404  # no folder list
    finally:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=STOP_S + 5)


def test_the_page_port_is_the_given_port(fake, tmp_path):
    fake(sleep_s=60)
    port = free_port()
    process = run_desk(tmp_path, "--port", str(port), "--bridge-port", str(free_port()))
    try:
        assert address(process).startswith(f"http://127.0.0.1:{port}/?port=")
    finally:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=STOP_S + 5)


def test_a_page_port_in_use_gives_one_line_and_no_child(fake, tmp_path, capsys):
    record = fake(sleep_s=60)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        code = desk.main([str(tmp_path / "craft.py"), "--port", str(port), "--bridge-port",
                          str(free_port()), "--no-open"])
    assert code == 1
    [line] = capsys.readouterr().err.splitlines()
    assert str(port) in line and "--port" in line
    time.sleep(0.3)
    assert records(record) == []


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_desk_stops_the_group_at_its_end(fake, tmp_path, number):
    record = fake(grandchild="ignore", sleep_s=60)
    process = run_desk(tmp_path, "--bridge-port", str(free_port()))
    try:
        address(process)
        [one] = wait(lambda: records(record), "the fake starts")
        assert one["sid"] == one["pid"] == one["pgid"] != process.pid
        process.send_signal(number)
        code = process.wait(timeout=STOP_S + 5)
        assert code == (128 + number if number == signal.SIGTERM else 0)
        assert not alive(one["pid"])
        assert wait(lambda: not alive(one["grandchild"]), "the grandchild ends", 2.0)
    finally:
        if process.poll() is None:
            process.kill()


def test_a_ros_side_that_ends_early_ends_the_desk_with_its_last_line(fake, tmp_path):
    record = fake(lines=["first line", "hs_scene: there is no craft file", ""], exit=3)
    process = run_desk(tmp_path, "--bridge-port", str(free_port()))
    code = process.wait(timeout=10)
    assert process.stderr is not None
    assert code == 1
    assert process.stderr.read().splitlines() == [
        "hs desk: the ROS side ended (exit code 3): hs_scene: there is no craft file"]
    assert len(records(record)) == 1  # no second start


def test_the_end_line_names_the_node_that_ended_first(fake, tmp_path):
    """`desk.launch.py` ends the launch when a node ends (R-T12a); then the other node ends and
    `ros2 launch` writes the same words for it. The line of the desk names the first."""
    first = "[INFO] [launch]: process[scene-1] was required: shutting down launched system"
    record = fake(lines=["[INFO] [scene-1]: process has finished cleanly [pid 1]", first,
                         "[INFO] [foxglove_bridge-2]: Shutdown complete",
                         ("[INFO] [launch]: process[foxglove_bridge-2] was required: shutting "
                          "down launched system")], exit=0)
    process = run_desk(tmp_path, "--bridge-port", str(free_port()))
    code = process.wait(timeout=10)
    assert process.stderr is not None
    assert code == 1
    assert process.stderr.read().splitlines() == [
        f"hs desk: the ROS side ended (exit code 0): {first}"]
    assert len(records(record)) == 1


# The stop


def test_the_stop_ends_the_group_in_5_s_when_the_child_ignores_sigterm(fake, tmp_path):
    record = fake(ignore_term=True, grandchild="ignore", sleep_s=60)
    started = desk.start(tmp_path / "craft.py", 1, "127.0.0.1", tmp_path / "run")
    assert isinstance(started, desk.Started)
    [one] = wait(lambda: records(record), "the fake starts")
    begin = time.monotonic()
    started.stop()
    took = time.monotonic() - begin
    assert desk.STOP_S <= took < desk.STOP_S + 1.5, took
    assert wait(lambda: not alive(one["grandchild"]), "the grandchild ends", 2.0)
    assert not alive(one["pid"])
    assert started.ended() == (-signal.SIGKILL, "")


def test_the_stop_waits_for_the_group_and_not_only_for_pixi(fake, tmp_path):
    record = fake(grandchild="ignore", sleep_s=60)
    started = desk.start(tmp_path / "craft.py", 1, "127.0.0.1", tmp_path / "run")
    assert isinstance(started, desk.Started)
    [one] = wait(lambda: records(record), "the fake starts")
    begin = time.monotonic()
    started.stop()
    took = time.monotonic() - begin
    assert desk.STOP_S <= took < desk.STOP_S + 1.5, took
    assert wait(lambda: not alive(one["grandchild"]), "the grandchild ends", 2.0)


def test_the_stop_is_quick_when_the_child_ends_on_sigterm(fake, tmp_path):
    record = fake(grandchild="obey", sleep_s=60)
    started = desk.start(tmp_path / "craft.py", 1, "127.0.0.1", tmp_path / "run")
    assert isinstance(started, desk.Started)
    [one] = wait(lambda: records(record), "the fake starts")
    begin = time.monotonic()
    started.stop()
    assert time.monotonic() - begin < 1.5
    assert wait(lambda: not alive(one["grandchild"]), "the grandchild ends", 2.0)
    started.stop()  # a second stop does nothing
    assert started.ended() == (-signal.SIGTERM, "")


def test_the_stop_time_is_the_stop_time_of_the_worker():
    assert desk.STOP_S == STOP_S


def test_the_note_of_an_end_with_no_log_line_or_by_a_signal():
    assert desk.ended_note(0, "") == "hs desk: the ROS side ended (exit code 0): no line in its log"
    assert desk.ended_note(-9, "x") == "hs desk: the ROS side ended (signal SIGKILL): x"
    # a real-time signal between SIGRTMIN and SIGRTMAX has no name in `signal.Signals`
    assert desk.ended_note(-40, "x") == "hs desk: the ROS side ended (signal 40): x"


# The imports


def test_the_desk_imports_no_core_no_numpy_and_no_ros():
    code = ("import sys, hydrosandbox_studio.desk; "
            "print(sorted(n for n in ('hydrosandbox', 'numpy', 'warp', 'rclpy', 'hs_scene') "
            "if n in sys.modules))")
    found = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           check=True)
    assert found.stdout.strip() == "[]"
