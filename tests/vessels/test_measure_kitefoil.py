"""`scripts/measure_kitefoil.py` gives the numbers that `vessels/kitefoil/kitefoil.py` holds
"measured one time" (final review of stage 3, design review I5). Mark `cad_slow`: it opens the
STEP file and cuts the first set of the stabiliser (about 4 s), in one store of this module."""

import pytest

import hydrosandbox as hs
from hydrosandbox.cad import solid_file
from hydrosandbox.cad.solid_file import SolidSource
from hydrosandbox.store import Store
from scripts.measure_kitefoil import CRAFT_FILE, measure

pytestmark = pytest.mark.cad_slow


@pytest.fixture(scope="module")
def store(tmp_path_factory: pytest.TempPathFactory) -> Store:
    """One store for this file; the memory of the process is emptied first (as
    `tests/vessels/test_kitefoil_file.py`)."""
    solid_file.forget()
    return Store(tmp_path_factory.mktemp("measure_store"))


def test_the_script_gives_the_numbers_of_the_craft_file(store):
    craft = hs.load(CRAFT_FILE).craft
    found = measure(store)
    names = [solid.name for solid in found.solids]
    assert names == ["Skin mit Leitprofilen[1]", "Skin mit Leitprofilen[2]",
                     "Skin mit Leitprofilen[3]", "Sweep-Körper[1]"]
    # The flap: the craft file writes the span_m rounded to 1e-10 m, so within 5e-11 m.
    (elevator,) = craft.part("stabiliser", hs.Foil).flaps
    assert elevator.span_m is not None
    ((element, written),) = elevator.span_m
    assert element == "stabiliser"
    assert found.elevator_span_m == pytest.approx(written, abs=5e-11)
    # The mast: the craft file writes the box of the mast rounded to 1e-7 m (0.9086245 and
    # 0.0024990), so the inset is within 5e-8 m.
    source = craft.part("mast", hs.Strut).source
    assert isinstance(source, SolidSource) and source.inset_m is not None
    assert found.mast_inset_m == pytest.approx(source.inset_m, abs=5e-8)
