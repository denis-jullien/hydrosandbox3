"""basedpyright, strict on the example and the typing tests (`[tool.basedpyright]`): no error
but on the wrong lines under test, each marked `# expect-error[rule]` and refused with that
rule.

`pyproject.toml` excludes `tests/typing`, so that `pixi run typecheck` reports no error. This
test runs basedpyright with the same settings, but with `tests/typing` not excluded.
"""

import json
import re
import subprocess
import sys
import tomllib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).parents[1]
CHECKED = ("examples", "tests/typing")
MARK = re.compile(r"#\s*expect-error\[(\w+)\]\s*$")  # ending a line of code


def _marked() -> dict[tuple[str, int], str]:
    """Each wrong line under test, (file, 1-based line), and the rule it is to be refused by."""
    return {(str(path.resolve()), number): found.group(1)
            for checked in CHECKED for path in sorted((ROOT / checked).rglob("*.py"))
            for number, line in enumerate(path.read_text().splitlines(), 1)
            if (found := MARK.search(line))}


def _config(folder: Path) -> Path:
    """A config file in `folder`: the `[tool.basedpyright]` settings of `pyproject.toml` with
    absolute paths, and with the checked folders not excluded."""
    settings = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["basedpyright"]

    def absolute(paths: list[str]) -> list[str]:
        return [str(ROOT / path) for path in paths]

    config = {**settings,
              "include": absolute(list(CHECKED)),
              "exclude": absolute([p for p in settings["exclude"] if p not in CHECKED]),
              "strict": absolute(settings["strict"]),
              "extraPaths": absolute(settings["extraPaths"])}
    path = folder / "pyrightconfig.json"
    path.write_text(json.dumps(config))
    return path


def test_basedpyright_strict_refuses_only_the_marked_lines(tmp_path):
    run = subprocess.run([sys.executable, "-m", "basedpyright", "--outputjson",
                          "--project", str(_config(tmp_path)),
                          "--pythonpath", sys.executable, *CHECKED],
                         cwd=ROOT, capture_output=True, text=True, check=False)
    report = json.loads(run.stdout)
    assert report["summary"]["filesAnalyzed"] >= 2
    errors: dict[tuple[str, int], set[str]] = defaultdict(set)
    texts: dict[tuple[str, int], list[str]] = defaultdict(list)
    for diagnostic in report["generalDiagnostics"]:
        if diagnostic["severity"] != "error":
            continue
        at = (diagnostic["file"], diagnostic["range"]["start"]["line"] + 1)
        errors[at].add(diagnostic.get("rule", ""))
        texts[at].append(diagnostic["message"].splitlines()[0])
    marked = _marked()
    unexpected = {f"{Path(file).relative_to(ROOT)}:{line}: {text}"
                  for (file, line), lines in texts.items() if (file, line) not in marked
                  for text in lines}
    assert not unexpected, "\n".join(sorted(unexpected))
    unrefused = [f"{Path(file).relative_to(ROOT)}:{line} expects {rule}, got "
                 f"{sorted(errors.get((file, line), ())) or 'nothing'}"
                 for (file, line), rule in marked.items() if rule not in errors.get((file, line), ())]
    assert not unrefused, "\n".join(unrefused)
    assert len(marked) >= 6  # the six wrong lines of the type gate


def test_typecheck_task_does_not_report_the_typing_tests():
    """`pixi run typecheck` (basedpyright with the `pyproject.toml` settings) skips
    `tests/typing`, so that it reports no error on the wrong lines."""
    run = subprocess.run([sys.executable, "-m", "basedpyright", "--outputjson",
                          "--pythonpath", sys.executable, "tests/typing"],
                         cwd=ROOT, capture_output=True, text=True, check=False)
    report = json.loads(run.stdout)
    assert report["summary"]["filesAnalyzed"] == 0
    assert report["summary"]["errorCount"] == 0
