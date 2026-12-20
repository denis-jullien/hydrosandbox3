"""The rule that sorts the health lines of a trim or a linearization of a run file into notes and
stops (`hydrosandbox.plant.run.findings_of`). The tests use stub records: no GPU, no store."""

import dataclasses
from typing import Any

import numpy as np

import hydrosandbox as hs
from hydrosandbox.health import HealthLine
from hydrosandbox.plant import findings_of
from hydrosandbox.sim.linearize import JACOBIAN_SPREAD_KIND, Jacobian
from hydrosandbox.sim.trim import (
    ROW_ORDER,
    TRIM_NOT_SYMMETRIC_KIND,
    TRIM_OUTSIDE_LIMITS_KIND,
)
from hydrosandbox.solver.device.step import WAKE_BUFFER_FULL_KIND
from hydrosandbox.solver.drag_tables import DRAG_TABLE_OPEN_SWEEP_KIND
from hydrosandbox.solver.surface import WAKE_ON_PLANE_KIND


class _StubTrim:
    """The fields of a `Trim` that `findings_of` reads: lines, rows left, tolerances."""

    def __init__(self, lines, left=None):
        self.health_lines = tuple(lines)
        self._left = left or {}

    def row_left(self, row):
        return self._left.get(row, 0.0)

    def tolerance_of(self, row):
        return 0.005


def _trim(lines, left=None) -> Any:
    """A stub trim, typed as a trim for `findings_of`."""
    return _StubTrim(lines, left)


def _build_note() -> HealthLine:
    note = DRAG_TABLE_OPEN_SWEEP_KIND.line("viscous: open sweep", subject=("front_foil",))
    return dataclasses.replace(note, origin="build")


def _jacobian(lines) -> Jacobian:
    return Jacobian(rows=ROW_ORDER, columns=(hs.flight.surge,), matrix=np.zeros((6, 1)),
                    spread=np.zeros((6, 1)), health_lines=tuple(lines), steps=0, made_by={})


def test_a_trim_accepts_the_build_notes_the_lateral_rows_and_the_two_wake_lines():
    roll = TRIM_NOT_SYMMETRIC_KIND.line("moment_x is 0.2", subject=("moment_x",), number=0.2)
    full = WAKE_BUFFER_FULL_KIND.line("wake buffer full (130 rows), the oldest row is dropped")
    plane = WAKE_ON_PLANE_KIND.line("2 free wake nodes were above the plane", number=2.0)
    found = findings_of(_trim([_build_note(), roll, full, plane]))
    assert found.stops == ()
    assert [line.kind for line in found.notes] == [
        DRAG_TABLE_OPEN_SWEEP_KIND, TRIM_NOT_SYMMETRIC_KIND, WAKE_BUFFER_FULL_KIND,
        WAKE_ON_PLANE_KIND]


def test_a_trim_stops_at_another_kind_and_at_a_longitudinal_row():
    pitch = TRIM_NOT_SYMMETRIC_KIND.line("moment_y is 0.2", subject=("moment_y",), number=0.2)
    run_note = DRAG_TABLE_OPEN_SWEEP_KIND.line("viscous: open sweep", subject=("front_foil",))
    limit = TRIM_OUTSIDE_LIMITS_KIND.line("flap_port at its limit", subject=("flap_port",))
    spread = JACOBIAN_SPREAD_KIND.line("the spread of force_z over heave is 7.4")
    found = findings_of(_trim([pitch, run_note, limit, spread]))
    assert found.notes == ()
    assert found.stops == ("moment_y is 0.2", "viscous: open sweep", "flap_port at its limit",
                           "the spread of force_z over heave is 7.4")
    assert findings_of(_trim([], {hs.rows.force_z: -0.01})).stops == (
        "force_z is -0.01, above its tolerance 0.005",)


def test_a_linearization_accepts_the_spread_lines_too_and_has_no_row_check():
    spread = JACOBIAN_SPREAD_KIND.line("the spread of force_z over heave is 7.4",
                                       subject=("force_z", "heave"), number=5.66)
    plane = WAKE_ON_PLANE_KIND.line("6 free wake nodes were above the plane", number=6.0)
    found = findings_of(_jacobian([spread, plane, _build_note()]))
    assert found.stops == ()
    assert len(found.notes) == 3
    limit = TRIM_OUTSIDE_LIMITS_KIND.line("flap_port at its limit", subject=("flap_port",))
    assert findings_of(_jacobian([limit, spread])).stops == ("flap_port at its limit",)
