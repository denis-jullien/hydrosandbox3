"""The wave table of the tests (plan ruling P3): the coarse table of `tests/data`.

`use_coarse_table()` sets the module default `hydrosandbox.solver.wave_table.DEFAULT_FILE` to the
coarse table. `pytest_configure` of `tests/conftest.py` calls it, before any fixture of any scope
(there this module is `wave_fixture`), and so do the baseline tools (`tests/baseline/record.py`, as
`tests.wave_fixture`). Both names set the same attribute of the one `wave_table` module, so the
recorded keys and the keys that the tests compute again use one table. No test needs the full
table."""

from pathlib import Path

COARSE_TABLE = Path(__file__).resolve().parent / "data" / "wave_table_coarse.npz"
"""The coarse wave table (`scripts/make_wave_table.py --grid coarse`)."""


def use_coarse_table() -> Path:
    """Set `wave_table.DEFAULT_FILE` to `COARSE_TABLE`; return it."""
    from hydrosandbox.solver import wave_table

    wave_table.DEFAULT_FILE = COARSE_TABLE
    return COARSE_TABLE
