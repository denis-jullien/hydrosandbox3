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
