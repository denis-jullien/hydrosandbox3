import numpy as np
import pytest

from hydrosandbox.errors import InvalidGeometry
from hydrosandbox.solver.reference.junction import JunctionWake
from hydrosandbox.solver.reference.wake import StepWake

RINGS = np.zeros((6, 4, 3))


def _junction(triangles):
    ints = np.zeros(triangles, dtype=np.int64)
    return JunctionWake(lead=np.zeros((3, 2, 3)), patch_corners=np.zeros((triangles, 4, 3)),
                        patch_strip=ints, patch_edge=ints + 1, seg_index=ints[:0],
                        seg_strip=ints[:0], seg_weight=np.zeros(0))


def test_a_plain_wake_has_no_core_and_no_patch():
    wake = StepWake(RINGS)
    assert wake.core_m is None and wake.part is None and wake.junction is None
    assert not wake.patched
    assert not wake.corners.flags.writeable


def test_the_arrays_are_copies():
    rings = RINGS.copy()
    wake = StepWake(rings)
    rings[0, 0, 0] = 1.0
    assert wake.corners[0, 0, 0] == 0.0


@pytest.mark.parametrize(("kwargs", "field"), [
    ({"corners": np.zeros((6, 3, 3))}, "corners"),
    ({"corners": RINGS, "core_m": np.zeros((6, 4))}, "part"),
    ({"corners": RINGS, "part": np.zeros(6, dtype=np.int64)}, "core_m"),
    ({"corners": RINGS, "core_m": np.zeros((5, 4)), "part": np.zeros(6, dtype=np.int64)}, "core_m"),
    ({"corners": RINGS, "core_m": np.zeros((6, 4)), "part": np.zeros(5, dtype=np.int64)}, "part"),
    ({"corners": RINGS, "patch_core_m": np.zeros((2, 4)),
      "patch_part": np.zeros(2, dtype=np.int64)}, "junction"),
])
def test_a_wake_of_wrong_arrays_is_refused(kwargs, field):
    with pytest.raises(InvalidGeometry) as error:
        StepWake(**kwargs)
    assert error.value.data["field"] == field


def test_a_patch_with_a_wake_core_and_no_patch_core_is_refused():
    with pytest.raises(InvalidGeometry, match="patch_core_m") as error:
        StepWake(RINGS, core_m=np.zeros((6, 4)), part=np.zeros(6, dtype=np.int64),
                 junction=_junction(2))
    assert error.value.data["field"] == "patch_core_m"


def test_patch_radii_need_their_parts_and_the_count_of_triangles():
    core = {"core_m": np.zeros((6, 4)), "part": np.zeros(6, dtype=np.int64)}
    with pytest.raises(InvalidGeometry) as error:
        StepWake(RINGS, **core, junction=_junction(2), patch_core_m=np.zeros((2, 4)))
    assert error.value.data["field"] == "patch_part"
    with pytest.raises(InvalidGeometry) as error:
        StepWake(RINGS, **core, junction=_junction(2), patch_core_m=np.zeros((3, 4)),
                 patch_part=np.zeros(3, dtype=np.int64))
    assert error.value.data["field"] == "patch_core_m"


def test_the_legal_cases():
    core = {"core_m": np.zeros((6, 4)), "part": np.zeros(6, dtype=np.int64)}
    assert not StepWake(RINGS, **core, junction=_junction(0)).patched
    assert StepWake(RINGS, junction=_junction(2)).patched
    assert StepWake(RINGS, **core, junction=_junction(2), patch_core_m=np.zeros((2, 4)),
                    patch_part=np.zeros(2, dtype=np.int64)).patched
