"""The guide page `docs/make-a-sea.md`: each Python block runs, in order, in one scope."""

import re
from pathlib import Path

import hydrosandbox as hs

PAGE = Path(__file__).resolve().parents[2] / "docs" / "make-a-sea.md"
FENCE = "`" * 3


def test_each_python_block_of_the_page_runs(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    blocks = re.findall(FENCE + r"python\n(.*?)" + FENCE, PAGE.read_text(), flags=re.DOTALL)
    assert len(blocks) >= 5
    scope = {"hs": hs}
    for block in blocks:
        exec(block, scope)  # noqa: S102 - the blocks share one scope, in order
    printed = capsys.readouterr().out
    # the block of the refusal prints the refusal: a record with a swell with no period
    assert re.search(r"refused:.*swell 1.*period", printed)


def test_the_page_names_its_limits_and_sources():
    text = PAGE.read_text()
    for word in (
        "deep water",
        "linear",
        "dnv2010",
        "goda1978",
        "seed",
        "Puertos del Estado",
        "outside the repository",
    ):
        assert word in text
