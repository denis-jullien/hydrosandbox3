"""The loads of an element at each step of `Simulator.advance` (design 6.4; ruling W7 of the stage 3
plan), on the GPU engine with section tables: the reference boat with a front foil and an
elevator of two elements each ("port", "stbd"; a break at the middle station, a test shape of the
same sections). The elevator is the third part: its strips are not the first strips of the
lattice.

The sums of the element loads of each foil are the loads of the foil within
`RUN_BAND` (`solver.device.compare.RUN_BAND`, the band of a load of the two engines in
`tests/sim/test_engine.py`) of the size of the part load: the device sums the strips of a part in
fp32, the element sums the same fp32 strip values in fp64."""

import numpy as np
import pytest
from trim_craft import TrimSetup, boat_craft, boat_solve
from trim_craft import solve as _solve

import hydrosandbox as hs
from hydrosandbox.definition.typed_shape import TypedShape
from hydrosandbox.solver.device.compare import RUN_BAND

pytestmark = pytest.mark.gpu
STEPS = 5


class _TwoElements(TypedShape):
    """The typed shape of the sections with the elements "port" and "stbd" and a break at the
    middle station."""

    @property
    def elements(self):
        middle = float(super().stations[1])
        return (hs.Element("port", 0.0, middle), hs.Element("stbd", middle, 1.0))

    @property
    def breaks(self):
        return (hs.Break(self.elements[0].eta_to, "port", "stbd"),)


@pytest.fixture(scope="module")
def boat() -> TrimSetup:
    craft = hs.reference_boat()
    for name in ("front_foil", "elevator"):
        foil = craft.part(name, hs.Foil)
        vars(foil)["shape"] = _TwoElements(foil.sections, foil.shape.owner, foil.declared_at,
                                           name=foil.name)
    return boat_craft(craft=craft, settings=boat_solve("tripped"))


def _within(found: np.ndarray, part: np.ndarray) -> None:
    for side in (slice(0, 3), slice(3, 6)):
        scale = float(np.linalg.norm(part[side]))
        assert scale > 0.0
        assert float(np.abs(found[side] - part[side]).max()) <= RUN_BAND * scale, (found, part)


def test_each_step_of_advance_gives_the_loads_of_the_elements(gpu, boat):
    sim, craft = boat.sim, boat.craft
    trim = _solve(boat).trim
    front = craft.part("front_foil", hs.Foil)
    strut = craft.part("front_strut", hs.Strut)
    assert [item.name for item in sim.mesh.shape_of(front).elements] == ["port", "stbd"]
    assert sim.layout.part_names.index("elevator") == 2
    state = sim.state(trim)
    command, push = sim.command(trim), sim.thrust_of(trim)
    elevator = craft.part("elevator", hs.Foil)
    for _ in range(STEPS):
        out = sim.advance(state, command, outside=push)
        assert out.stepped
        for foil in (front, elevator):
            part = out.loads.of(foil)
            port, stbd = out.loads.element(foil, "port"), out.loads.element(foil, "stbd")
            assert port.wrench_body.shape == (6,) and port.strip_force_n.shape[1] == 3
            assert len(port.strip_force_n) + len(stbd.strip_force_n) == len(part.strip_force_n)
            _within(port.wrench_body + stbd.wrench_body, part.wrench_body)
            # The section drag of the strips and its moment: a foil has no junction drag, so
            # its two elements add up to its viscous wrench.
            assert np.linalg.norm(port.viscous_wrench_body[:3]) > 0.0
            _within(port.viscous_wrench_body + stbd.viscous_wrench_body,
                    part.viscous_wrench_body)
        # The strut has one element: its record, with the junction drag of the strut (its
        # viscous force is not the sum of the section drag of its strips).
        held = out.loads.of(strut)
        assert out.loads.element(strut, "front_strut") is held
        junction = held.viscous_wrench_body[:3] - held.strip_drag_n.sum(axis=0)
        assert float(np.linalg.norm(junction)) > 1e-6
