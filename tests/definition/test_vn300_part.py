"""The `Vn300` part: geometry only (position and two axes), turned with the craft axes, in the
sensors layer."""

import pytest

import hydrosandbox as hs
from hydrosandbox.definition.parts import DOWN, FORWARD, BodyDirection
from hydrosandbox.errors import InvalidDefinition

AF = hs.Airfoil.naca4("0012")
Z_UP = hs.Axes("+x", "-y", "-z")


def _craft(*extra, axes=None):
    strut = hs.Strut("strut", sections=(hs.Section((0.0, 0.0, 0.0), 0.1, AF),
                                        hs.Section((0.0, 0.0, 0.5), 0.1, AF)))
    kwargs = {} if axes is None else {"axes": axes}
    return hs.Craft("c", [strut, *extra], body=hs.Body(70.0, (0.0, 0.0, 0.0),
                                                       gyradius_m=(1.0, 2.0, 3.0)), **kwargs)


def test_valid_part_builds_with_default_axes():
    part = hs.Vn300("imu", (0.1, 0.0, -0.2))
    assert part.position_m == (0.1, 0.0, -0.2)
    assert part.x_axis == FORWARD and isinstance(part.x_axis, BodyDirection)
    assert part.z_axis == DOWN and isinstance(part.z_axis, BodyDirection)
    assert part.on is None


@pytest.mark.parametrize("name", ["", "a.b", 3])
def test_name_is_checked_as_for_a_height_radar(name):
    with pytest.raises(InvalidDefinition) as caught:
        hs.Vn300(name, (0.0, 0.0, 0.0))
    with pytest.raises(InvalidDefinition) as radar:
        hs.HeightRadar(name, (0.0, 0.0, 0.0))
    assert type(caught.value) is type(radar.value)


@pytest.mark.parametrize("place", [(0.0, 0.0), "abc", (0.0, 0.0, float("nan"))])
def test_position_is_checked(place):
    with pytest.raises(InvalidDefinition, match="position_m"):
        hs.Vn300("imu", place)


@pytest.mark.parametrize(("x_axis", "z_axis", "field"), [
    ((1.0, 0.0, 0.0), (1.0, 0.0, 1.0), "z_axis"),
    ((1.0, 0.0, 1.0), (0.0, 0.0, 1.0), "z_axis"),
    ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), "x_axis"),
    ((1.0, 0.0, 0.0), (0.0, 0.0, 0.0), "z_axis"),
])
def test_axes_that_are_not_orthogonal_are_refused_with_the_field_named(x_axis, z_axis, field):
    with pytest.raises(InvalidDefinition, match=field):
        hs.Vn300("imu", (0.0, 0.0, 0.0), x_axis=x_axis, z_axis=z_axis)


def test_orthogonal_axes_of_any_length_are_accepted():
    part = hs.Vn300("imu", (0.0, 0.0, 0.0), x_axis=(0.0, 2.0, 0.0), z_axis=(0.0, 0.0, 3.0))
    assert part.x_axis == (0.0, 2.0, 0.0)


def test_the_sensors_layer_is_the_only_layer_that_a_vn300_changes():
    plain = _craft()
    with_imu = _craft(hs.Vn300("imu", (0.1, 0.0, -0.2)))
    for layer in ("shape", "mechanism", "mass", "propulsion", "actuation", "references"):
        assert getattr(with_imu.ids, layer) == getattr(plain.ids, layer), layer
    assert with_imu.ids.sensors != plain.ids.sensors
    assert with_imu.ids.whole != plain.ids.whole


def test_the_axes_are_in_the_sensors_layer():
    a = _craft(hs.Vn300("imu", (0.0, 0.0, 0.0)))
    b = _craft(hs.Vn300("imu", (0.0, 0.0, 0.0), x_axis=(0.0, 1.0, 0.0), z_axis=(0.0, 0.0, 1.0)))
    assert a.ids.sensors != b.ids.sensors
    assert a.ids.shape == b.ids.shape and a.ids.mechanism == b.ids.mechanism


def test_z_up_turn_gives_the_turned_place_and_axes():
    craft = _craft(
        hs.Vn300("imu", (0.3, -0.2, -0.1), x_axis=(0.0, -1.0, 0.0), z_axis=(0.0, 0.0, -1.0)),
        hs.Vn300("default", (0.0, 0.0, 0.0)),
        axes=Z_UP,
    )
    imu = craft.part("imu", hs.Vn300)
    assert imu.position_m == (0.3, 0.2, 0.1)
    assert imu.x_axis == (0.0, 1.0, 0.0)
    assert imu.z_axis == (0.0, 0.0, 1.0)
    assert not isinstance(imu.x_axis, BodyDirection)
    default = craft.part("default", hs.Vn300)
    assert default.x_axis == FORWARD and isinstance(default.x_axis, BodyDirection)
    assert default.z_axis == DOWN and isinstance(default.z_axis, BodyDirection)


def test_vn300_is_exported():
    assert hs.Vn300 is not None and "Vn300" in hs.__all__
