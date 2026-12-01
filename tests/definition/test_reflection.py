"""The reflection rules: the sections of a mirrored part and the axis of a mirrored joint."""

import hydrosandbox as hs
from hydrosandbox.definition.reflection import reflect, reflected_axis


def test_a_canted_axis_with_each_rule():
    assert reflected_axis((0.1, 0.2, 0.9), antisymmetric=True) == (0.1, -0.2, 0.9)
    assert reflected_axis((0.1, 0.2, 0.9), antisymmetric=False) == (-0.1, 0.2, -0.9)


def test_reflect_gives_the_mirror_image_in_the_reverse_order():
    rows = (hs.Section((0.1, 0.2, 0.3), 0.1, hs.Airfoil.naca4("0012"), 0.01, declared_at="a:2"),
            hs.Section((0.0, 0.5, 0.3), 0.2, hs.Airfoil.naca4("4412"), 0.02, declared_at="a:3"))
    image = reflect(rows)
    assert [s.le_m for s in image] == [(0.0, -0.5, 0.3), (0.1, -0.2, 0.3)]
    assert [(s.chord_m, s.twist_rad, s.declared_at) for s in image] == [
        (0.2, 0.02, "a:3"), (0.1, 0.01, "a:2")]
    assert image[0].airfoil is rows[1].airfoil
    assert reflect(image) == rows
