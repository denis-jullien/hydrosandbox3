"""`Simulator.advance(..., slopes=...)`: the slopes of the loads of a step (`solver.load_slopes`;
design `docs/superpowers/specs/2027-01-01-hydraulic-linear-load-design.md`). The craft is the
propelled boat of `tests/trim_craft.py`; the values of the slopes are tested in
`tests/solver/test_load_slopes.py`."""

import pytest
from trim_craft import Solved, TrimSetup

import hydrosandbox as hs
from hydrosandbox.errors import UnknownKeys

pytestmark = pytest.mark.gpu

NUDGE_RAD = 2e-3
"""The change of the command. The actuator has a lag: the joint moves 0.1 of it in one step."""


@pytest.mark.parametrize(("name", "band"), [("yaw", 0.01), ("rake", 0.08)])
def test_the_slopes_of_a_joint_are_those_of_its_load_with_the_section_drag(
    propelled: TrimSetup, propelled_solved: Solved, name: str, band: float
) -> None:
    """Measured 2027-01-01: yaw 0.4 %, rake 6.6 % (the lattice part 5 %, the small drag part 17 %).
    The law holds the lift corrections and the drag coefficients of the step; a rake changes them
    through the lift."""
    sim, trim = propelled.sim, propelled_solved.trim
    joint = propelled.craft.thing(name, hs.Joint)
    base = sim.command(trim)

    def step(angle_rad: float) -> hs.Outputs:
        command = base.with_(joint.command, base[joint.command] + angle_rad)
        return sim.advance(sim.state(trim), command, slopes=(joint,))

    def load(out: hs.Outputs) -> float:
        found = out.joint_load_of(joint)
        return found.flow_nm + found.inertia_nm

    up, down = step(NUDGE_RAD), step(-NUDGE_RAD)
    slopes = step(0.0).load_slopes[joint.name]
    moved = up[joint.angle] - down[joint.angle]
    dt = sim.mesh.solve.dt_s
    want = (load(up) - load(down)) / moved
    assert slopes.per_rad + slopes.per_rad_s / dt + slopes.per_rad_s2 / dt**2 == pytest.approx(
        want, rel=band)


def test_a_step_gives_the_slopes_that_the_call_asks_for(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    sim, trim, craft = propelled.sim, propelled_solved.trim, propelled.craft
    flap = craft.thing("flap_port", hs.Flap)
    with_slopes = sim.advance(sim.state(trim), sim.command(trim), slopes=(flap,))
    assert list(with_slopes.load_slopes) == ["flap_port"]
    assert all(value < 0.0 for value in with_slopes.load_slopes["flap_port"])
    without = sim.advance(sim.state(trim), sim.command(trim))
    assert not without.load_slopes
    assert without.flap_load_of(flap) == with_slopes.flap_load_of(flap)


def test_a_thing_that_is_not_a_joint_or_a_flap_is_refused(
    propelled: TrimSetup, propelled_solved: Solved
) -> None:
    sim, trim = propelled.sim, propelled_solved.trim
    prop = next(t for t in propelled.craft.things() if isinstance(t, hs.Propeller))
    with pytest.raises(UnknownKeys, match="joints and flaps"):
        sim.advance(sim.state(trim), sim.command(trim), slopes=(prop,))  # type: ignore[arg-type]
