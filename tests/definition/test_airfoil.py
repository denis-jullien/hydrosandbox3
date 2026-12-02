# tests/definition/test_airfoil.py
import numpy as np
import pytest

from hydrosandbox.definition.airfoil import Airfoil
from hydrosandbox.errors import InvalidGeometry


def test_naca_values():
    a = Airfoil.naca4("0012")
    assert abs(float(a.thickness(np.array([0.3]))[0]) - 0.12) < 4e-4
    assert np.allclose(a.camber(np.linspace(0, 1, 11)), 0.0, atol=1e-12)
    c = Airfoil.naca4("4412")
    assert abs(float(c.camber(np.array([0.4]))[0]) - 0.04) < 1e-4
    assert abs(c.thickness_ratio - 0.12) < 4e-4

def _selig(a, scale=1.0, shift=(0.0, 0.0), turn=0.0):
    pts = np.array(list(a.upper[::-1]) + list(a.lower[1:]))
    c, s = np.cos(turn), np.sin(turn)
    return (pts @ np.array([[c, s], [-s, c]])) * scale + np.array(shift)

def test_dat_forms_and_normalisation(tmp_path):
    a = Airfoil.naca4("4412")
    selig = tmp_path / "selig.dat"
    np.savetxt(selig, _selig(a), header="NACA 4412", comments="")
    led = tmp_path / "lednicer.dat"
    led.write_text("NACA 4412\n%d. %d.\n\n" % (len(a.upper), len(a.lower))  # noqa: UP031
                   + "\n".join("%.8f %.8f" % p for p in a.upper) + "\n\n"  # noqa: UP031
                   + "\n".join("%.8f %.8f" % p for p in a.lower) + "\n")  # noqa: UP031
    x = np.linspace(0.05, 0.95, 19)
    ref = Airfoil.from_points("ref", _selig(a))      # the same loop through the same normalisation
    for other in (Airfoil.from_dat(selig), Airfoil.from_dat(led),
                  Airfoil.from_points("moved", _selig(a, scale=0.14, shift=(0.3, -0.2), turn=0.035))):
        assert np.allclose(other.camber(x), ref.camber(x), atol=2e-5)
        assert np.allclose(other.thickness(x), ref.thickness(x), atol=2e-5)
    assert np.allclose(ref.thickness(x), a.thickness(x), atol=2e-3)   # geometric chord against the NACA x axis

def test_bad_sections_are_refused():
    a = Airfoil.naca4("0012")
    crossed = np.array(list(a.upper[::-1]) + [(x, -y + 0.2 * (0.3 < x < 0.6)) for x, y in a.upper[1:]])
    with pytest.raises(InvalidGeometry, match="point"):
        Airfoil.from_points("crossed", crossed)


def test_lednicer_count_must_match_its_block(tmp_path):
    a = Airfoil.naca4("4412")
    led = tmp_path / "wrong_count.dat"
    led.write_text("NACA 4412\n%d. %d.\n\n" % (len(a.upper), len(a.lower) + 1)  # noqa: UP031
                   + "\n".join("%.8f %.8f" % p for p in a.upper) + "\n\n"  # noqa: UP031
                   + "\n".join("%.8f %.8f" % p for p in a.lower) + "\n")  # noqa: UP031
    with pytest.raises(InvalidGeometry, match="count"):
        Airfoil.from_dat(led)


# Added in the fix wave: the Airfoil constructor checks its values (review issue 8).

def test_an_airfoil_made_from_arrays_is_hashable_and_has_a_document():
    import json

    import hydrosandbox as hs
    from hydrosandbox.project.document import to_document
    a = Airfoil.naca4("0012")
    b = Airfoil("NACA 0012", np.array(a.upper), np.array(a.lower))  # type: ignore[arg-type]
    assert b == a and hash(b) == hash(a) and isinstance(b.upper, tuple) and isinstance(b.upper[0][0], float)
    section = hs.Section((0.0, 0.0, 0.0), 0.1, b)
    assert hash(section) == hash(hs.Section((0.0, 0.0, 0.0), 0.1, a))
    assert json.loads(json.dumps(to_document(section)))["airfoil"]["upper"][0] == list(a.upper[0])


@pytest.mark.parametrize("name", [5, None, "", "  ", ["NACA"]])
def test_an_airfoil_name_must_be_a_text(name):
    from hydrosandbox.errors import InvalidDefinition
    a = Airfoil.naca4("0012")
    with pytest.raises(InvalidDefinition, match="airfoil name .* is not a text"):
        Airfoil(name, a.upper, a.lower)


@pytest.mark.parametrize("upper", ["abc", 3.0, [(0.0, 0.0), "ab", (1.0, 0.0)], [(0.0, 0.0), (0.5, True), (1.0, 0.0)],
                                   [(0.0, 0.0), (0.5,), (1.0, 0.0)]])
def test_point_data_of_a_wrong_type_is_an_invalid_definition(upper):
    import hydrosandbox as hs
    from hydrosandbox.errors import InvalidDefinition
    with pytest.raises(InvalidDefinition, match="airfoil 'x': upper"):
        Airfoil("x", upper, Airfoil.naca4("0012").lower)
    with pytest.raises(InvalidDefinition, match="airfoil 'x': upper"):
        Airfoil("x", [(0.0, 0.0), hs.Control("c"), (1.0, 0.0)], Airfoil.naca4("0012").lower)  # type: ignore[list-item]


def test_the_two_surfaces_start_at_one_point_and_x_increases():
    a = Airfoil.naca4("0012")
    moved = ((-1.0, a.upper[0][1]), *a.upper[1:])
    with pytest.raises(InvalidGeometry, match="do not start at the same point"):
        Airfoil("x", moved, a.lower)
    back = (a.lower[0], a.lower[2], a.lower[1], *a.lower[3:])
    with pytest.raises(InvalidGeometry, match="x does not increase at lower point 2"):
        Airfoil("x", a.upper, back)
    with pytest.raises(InvalidGeometry, match="1 point"):
        Airfoil("x", a.upper[:1], a.lower)
