import numpy as np
import pytest

import hydrosandbox as hs

G = 9.80665


def test_public_names():
    assert hs.Sea is hs.sea.Sea and hs.WindSea is hs.sea.WindSea and hs.Swell is hs.sea.Swell


def test_k1_one_component_against_the_formulas_of_the_spec():
    # toward 30 deg
    sea = hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=210.0, phase_rad=0.3)
    w, chi = 2 * np.pi / 2.5, np.radians(30.0)
    k = w * w / G
    p = np.array([[3.0, -2.0], [0.0, 0.0], [-7.5, 11.0]])
    t, h = 4.2, np.array([0.0, 0.5, 2.0])
    psi = k * (p[:, 0] * np.cos(chi) + p[:, 1] * np.sin(chi)) - w * t + 0.3
    assert sea.height_m(p, t) == pytest.approx(0.1 * np.cos(psi), rel=1e-12, abs=1e-15)
    decay = 0.1 * w * np.exp(-k * h)
    expected = np.column_stack((decay * np.cos(chi) * np.cos(psi), decay * np.sin(chi) * np.cos(psi),
                                -decay * np.sin(psi)))
    assert sea.velocity_ms(p, h, t) == pytest.approx(expected, rel=1e-12, abs=1e-15)


def test_k1_a_sum_is_the_sum_of_its_components():
    sea = hs.Sea.jonswap(significant_height_m=1.5, peak_period_s=5.5, from_deg=60.0, seed=3)
    p, t = np.array([[10.0, 20.0], [-5.0, 0.5]]), 12.0
    eta = sum(hs.Sea.from_table([a], [w], [c], [e]).height_m(p, t) for a, w, c, e in
              zip(sea.amplitude_m, sea.omega_rads, sea.toward_rad, sea.phase_rad))
    assert sea.height_m(p, t) == pytest.approx(eta, rel=1e-12, abs=1e-14)


def test_k1_the_velocity_of_a_sum_is_the_sum_of_its_components():
    sea = hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=60.0), hs.Swell(0.6, 8.0, from_deg=110.0), seed=1)
    assert len(sea) == 450
    p, h, t = np.array([[10.0, 20.0], [-5.0, 0.5], [0.0, -30.0]]), np.array([0.0, 1.5, -0.4]), 7.0
    v = sum(hs.Sea.from_table([a], [w], [c], [e]).velocity_ms(p, h, t) for a, w, c, e in
            zip(sea.amplitude_m, sea.omega_rads, sea.toward_rad, sea.phase_rad))
    assert sea.velocity_ms(p, h, t) == pytest.approx(v, rel=1e-12, abs=1e-14)


def test_k2_a_crest_moves_at_g_over_omega_and_the_surface_velocity_is_the_rate_of_the_height():
    sea = hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=180.0)  # toward north
    c = G / (2 * np.pi / 2.5)
    assert c == pytest.approx(3.9019, rel=1e-4)
    assert sea.height_m([[0.0, 0.0]], 0.0)[0] == pytest.approx(0.1)
    assert sea.height_m([[c * 1.7, 0.0]], 1.7)[0] == pytest.approx(0.1, rel=1e-12)
    dt = 1e-6
    rate = (sea.height_m([[1.0, 0.0]], 0.3 + dt) - sea.height_m([[1.0, 0.0]], 0.3 - dt)) / (2 * dt)
    assert -sea.velocity_ms([[1.0, 0.0]], 0.0, 0.3)[0, 2] == pytest.approx(rate[0], rel=1e-6)
    east = hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=270.0)  # toward east
    v = east.velocity_ms([[0.0, 0.0]], 0.0, 0.0)[0]
    assert v[0] == pytest.approx(0.0, abs=1e-15) and v[1] == pytest.approx(0.1 * 2 * np.pi / 2.5)


def test_k4_seed_and_digest():
    def make(seed):
        return hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=60.0),
                         hs.Swell(0.6, 8.0, from_deg=110.0), seed=seed)
    a, b, c = make(1), make(1), make(2)
    assert a.digest == b.digest != c.digest and len(a) == 450 and len(a.digest) == 16
    assert a == b and a != c and len({a, b, c}) == 2
    assert a.significant_height_m == pytest.approx(np.hypot(1.5, 0.6), rel=1e-12)
    assert a.digest == "ddee1c389f2e01ca"  # changes only when the synthesis changes


def test_scaled():
    sea = hs.Sea.jonswap(significant_height_m=0.2, peak_period_s=2.5, from_deg=0.0, seed=1)
    half = sea.scaled(0.5).scaled(0.5)
    assert half.factor == 0.25 and half.significant_height_m == pytest.approx(0.05)
    assert half.height_m([[1.0, 2.0]], 3.0) == pytest.approx(0.25 * sea.height_m([[1.0, 2.0]], 3.0))
    assert sea.scaled(0.0).significant_height_m == 0.0


def test_k5_the_height_of_the_sea_is_the_same_at_each_place():
    # Band from the pre-study (8 seeds, 5 places, record of 1 h): 0.973 to 1.014. With one
    # frequency for several directions the same test gave 0.61 to 1.31.
    sea = hs.Sea.jonswap(significant_height_m=1.5, peak_period_s=5.5, from_deg=0.0, seed=4)
    t = np.arange(0.0, 3600.0, 0.5)
    for place in [(0, 0), (1000, 0), (0, 1000), (-3000, 2000), (5000, 5000)]:
        eta = np.concatenate([sea.height_m([place], ti) for ti in t])
        assert 4 * eta.std() == pytest.approx(1.5, rel=0.05)


@pytest.mark.parametrize("seed", [1.0, True, -1, None])
def test_a_wrong_seed_is_refused(seed):
    with pytest.raises(hs.InvalidDefinition, match="seed"):
        hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=0.0), seed=seed)


def test_a_sea_of_no_system_and_wrong_shapes_are_refused():
    with pytest.raises(hs.InvalidDefinition, match="system"):
        hs.Sea.of(seed=1)
    sea = hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0)
    assert sea.height_m([1.0, 2.0], 0.0).shape == (1,)
    with pytest.raises(hs.InvalidDefinition, match=r"\(P, 2\)"):
        sea.height_m(np.zeros((4, 3)), 0.0)
    with pytest.raises(hs.InvalidDefinition, match="depth"):
        sea.velocity_ms(np.zeros((4, 2)), np.zeros(3), 0.0)
    with pytest.raises(hs.InvalidDefinition, match="length"):
        hs.Sea.from_table([0.1, 0.2], [1.0], [0.0], [0.0])
    with pytest.raises(hs.InvalidDefinition, match="omega_rads"):
        hs.Sea.from_table([0.1], [0.0], [0.0], [0.0])  # a frequency must be > 0
    with pytest.raises(hs.InvalidDefinition, match="amplitude_m"):
        hs.Sea.from_table([float("nan")], [1.0], [0.0], [0.0])


def test_a_refusal_names_the_line_of_the_user():
    with pytest.raises(hs.InvalidDefinition, match=r"test_sea\.py:\d+"):
        hs.Sea.from_table([0.1], [0.0], [0.0], [0.0])
    with pytest.raises(hs.InvalidDefinition, match=r"test_sea\.py:\d+"):
        hs.Sea.jonswap(significant_height_m=-1.0, peak_period_s=5.0, from_deg=0.0, seed=1)


@pytest.mark.parametrize("bad", [["0.1"], [True], [0.1 + 0.2j], [[0.1, 0.2]]])
def test_a_table_of_text_bool_complex_or_two_dimensions_is_refused(bad):
    with pytest.raises(hs.InvalidDefinition, match="amplitude_m"):
        hs.Sea.from_table(bad, [1.0] * np.shape(bad)[-1], [0.0] * np.shape(bad)[-1],
                          [0.0] * np.shape(bad)[-1])


def test_more_refusals():
    with pytest.raises(hs.InvalidDefinition, match="amplitude_m"):
        hs.Sea.from_table([-0.1], [1.0], [0.0], [0.0])
    with pytest.raises(hs.InvalidDefinition, match="depth_m"):
        hs.Sea.from_table([0.1], [1.0], [0.0], [0.0], depth_m=0.0)
    sea = hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0)
    with pytest.raises(hs.InvalidDefinition, match="factor"):
        sea.scaled(-1.0)
    with pytest.raises(hs.InvalidDefinition, match="height_m"):
        hs.Sea.regular(height_m=0.0, period_s=2.5, from_deg=0.0)
    with pytest.raises(hs.InvalidDefinition, match="period_s"):
        hs.Sea.regular(height_m=0.2, period_s=0.0, from_deg=0.0)
    with pytest.raises(hs.InvalidDefinition, match="from_deg"):
        hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=400.0)


def test_points_depth_and_time_must_be_finite():
    sea = hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0)
    with pytest.raises(hs.InvalidDefinition, match="points_ne"):
        sea.height_m([[float("nan"), 0.0]], 0.0)
    with pytest.raises(hs.InvalidDefinition, match="depth_m"):
        sea.velocity_ms([[0.0, 0.0]], float("inf"), 0.0)
    with pytest.raises(hs.InvalidDefinition, match="time_s"):
        sea.height_m([[0.0, 0.0]], float("nan"))


def test_a_numpy_integer_seed_gives_the_same_sea():
    wind = hs.WindSea(1.5, 5.5, from_deg=60.0)
    sea = hs.Sea.of(wind, seed=np.int64(3))  # pyright: ignore[reportArgumentType]
    assert sea == hs.Sea.of(wind, seed=3) and type(sea.seed) is int and sea.seed == 3
    assert "seed 3," in str(sea.describe())
    table = hs.Sea(np.array([0.1]), np.array([1.0]), np.array([0.0]), np.array([0.0]),
                   seed=np.uint8(2))  # pyright: ignore[reportArgumentType]
    assert type(table.seed) is int and table.seed == 2


@pytest.mark.parametrize(
    "seed", [np.bool_(True), np.float64(3.0), "3", np.arange(2), np.array(1.5)]
)
def test_a_numpy_bool_a_float_or_a_text_seed_is_refused(seed):
    with pytest.raises(hs.InvalidDefinition, match="seed"):
        hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=0.0), seed=seed)


TWO_PI = 2.0 * np.pi


def _in_range(sea):
    return bool(np.all((sea.toward_rad >= 0.0) & (sea.toward_rad < TWO_PI)))


def test_each_maker_gives_directions_in_0_to_2_pi(tmp_path):
    of = hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=60.0), hs.Swell(0.6, 8.0, from_deg=110.0), seed=1)
    jonswap = hs.Sea.jonswap(significant_height_m=1.5, peak_period_s=5.5, from_deg=180.0, seed=1)
    table = hs.Sea.from_table([0.1, 0.1], [1.0, 1.1], [-1.0, 7.0], [0.0, 0.0])
    of.write(tmp_path / "of.sea.csv")
    makers = {
        "regular": hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=-170.0),
        "of": of,
        "jonswap": jonswap,
        "from_table": table,
        "read": hs.Sea.read(tmp_path / "of.sea.csv"),
        "scaled": jonswap.scaled(0.5),
    }
    for name, sea in makers.items():
        assert _in_range(sea), name
    assert np.any(np.diff(jonswap.toward_rad) < 0.0)  # cells across north are reduced
    assert hs.Sea.read(tmp_path / "of.sea.csv").digest == of.digest


def test_directions_that_differ_by_2_pi_give_one_sea():
    t = np.array([0.25, 2.0, 5.9])
    up, down = t + TWO_PI, t - TWO_PI
    # These sums are exact in fp64, so the tables differ by 2 pi exactly.
    assert np.array_equal(up - TWO_PI, t) and np.array_equal(down + TWO_PI, t)
    seas = [hs.Sea.from_table([0.1] * 3, [1.0, 1.2, 1.4], x, [0.0, 1.0, 2.0])
            for x in (t, up, down)]
    assert len({sea.digest for sea in seas}) == 1
    # A sum that is not exact (0.3 + 2 pi drops the low bits of 0.3) gives a direction within
    # one step of fp64 at 2 pi: the input differs from 0.3 + 2 pi, not the reduction.
    near = hs.Sea.from_table([0.1], [1.0], [0.3 + TWO_PI], [0.0]).toward_rad[0]
    assert abs(near - 0.3) <= np.spacing(TWO_PI)


def test_the_edges_of_the_reduction():
    sea = hs.Sea.from_table([0.1] * 3, [1.0, 1.2, 1.4], [-1e-18, -0.0, TWO_PI], [0.0] * 3)
    assert sea.toward_rad.tolist() == [0.0, 0.0, 0.0]
    assert not np.any(np.signbit(sea.toward_rad))
    again = hs.Sea.from_table(sea.amplitude_m, sea.omega_rads, sea.toward_rad, sea.phase_rad)
    assert again.toward_rad.tobytes() == sea.toward_rad.tobytes()


def test_height_and_velocity_do_not_change_with_a_shift_of_2_pi():
    sea = hs.Sea.jonswap(significant_height_m=1.5, peak_period_s=5.5, from_deg=60.0, seed=3)
    shifted = {
        "amplitude_m": sea.amplitude_m, "omega_rads": sea.omega_rads,
        "toward_rad": sea.toward_rad + TWO_PI, "phase_rad": sea.phase_rad,
    }
    # The same table with the shift kept: compute with the arrays, not through a new Sea.
    p, h, t = np.array([[10.0, 20.0], [-5.0, 0.5]]), np.array([0.0, 1.0]), 4.0
    k = shifted["omega_rads"] ** 2 / G
    psi = (k * (p[:, 0:1] * np.cos(shifted["toward_rad"]) + p[:, 1:2] * np.sin(shifted["toward_rad"]))
           - shifted["omega_rads"] * t + shifted["phase_rad"])
    eta = np.sum(shifted["amplitude_m"] * np.cos(psi), axis=1)
    assert sea.height_m(p, t) == pytest.approx(eta, rel=1e-12)
    other = hs.Sea.from_table(sea.amplitude_m, sea.omega_rads, sea.toward_rad - TWO_PI,
                              sea.phase_rad)
    assert other.height_m(p, t) == pytest.approx(sea.height_m(p, t), rel=1e-12)
    assert other.velocity_ms(p, h, t) == pytest.approx(sea.velocity_ms(p, h, t), rel=1e-12,
                                                       abs=1e-15)


SLOPE_SEAS = (
    hs.Sea.regular(height_m=0.4, period_s=4.0, from_deg=30.0, phase_rad=0.4),
    hs.Sea.jonswap(significant_height_m=1.0, peak_period_s=3.0, from_deg=0.0, seed=1),
    hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=60.0), hs.Swell(0.6, 8.0, from_deg=110.0), seed=1),
)
"""One wave, the 225 components of a JONSWAP sea and the 450 of a wind sea and a swell."""


@pytest.mark.parametrize("sea", SLOPE_SEAS, ids=("one_wave", "jonswap_225", "two_systems_450"))
def test_height_and_slope_is_the_height_and_its_central_difference(sea):
    """The height of `height_and_slope` is that of `height_m` (bit equal). With a half base d
    the slope is the central difference (eta(x + d) - eta(x - d)) / (2 d) of `height_m`, to the
    rounding of the difference (1e-12 of the size of the slope)."""
    rng = np.random.default_rng(5)
    p, t, d = rng.uniform(-20.0, 20.0, (37, 2)), 6.1, 0.01
    height, slope = sea.height_and_slope(p, t, d)
    assert height.shape == (37,) and slope.shape == (37, 2)
    assert np.array_equal(height, sea.height_m(p, t))
    step = np.array([[d, 0.0], [0.0, d]])
    difference = np.column_stack([(sea.height_m(p + s, t) - sea.height_m(p - s, t)) / (2.0 * d)
                                  for s in step])
    scale = float(np.max(np.abs(difference)))
    assert np.max(np.abs(slope - difference)) <= 1e-12 * scale


@pytest.mark.parametrize("sea", SLOPE_SEAS, ids=("one_wave", "jonswap_225", "two_systems_450"))
def test_height_and_slope_with_no_base_is_the_gradient(sea):
    """With a half base 0 (the default) the slope is the gradient of the height: -sum a k (cos
    chi, sin chi) sin psi (walree1999 eq. 4.23, the derivative of the height)."""
    p, t = np.array([[3.0, -2.0], [0.0, 0.0], [-7.5, 11.0]]), 4.2
    _, slope = sea.height_and_slope(p, t)
    k = sea.omega_rads**2 / G
    psi = (k * (p[:, :1] * np.cos(sea.toward_rad) + p[:, 1:] * np.sin(sea.toward_rad))
           - sea.omega_rads * t + sea.phase_rad)
    expected = -np.column_stack([np.sum(sea.amplitude_m * k * np.cos(sea.toward_rad)
                                        * np.sin(psi), axis=1),
                                 np.sum(sea.amplitude_m * k * np.sin(sea.toward_rad)
                                        * np.sin(psi), axis=1)])
    assert slope == pytest.approx(expected, rel=1e-10, abs=1e-13)


def test_height_and_slope_refuses_a_bad_base():
    sea = SLOPE_SEAS[0]
    for bad in (-0.01, float("nan"), float("inf")):
        with pytest.raises(hs.InvalidDefinition, match="half_base_m"):
            sea.height_and_slope(np.zeros((1, 2)), 0.0, bad)


def test_the_kept_constants_change_no_value_and_no_digest():
    """The sea keeps its wavenumbers, the cos and sin of its directions and its slope weights
    after the first call (sensors design 10.2). A value is bit equal to the formula with no kept
    constant (walree1999 eq. 4.23, the order of `_phase`), in each call; the digest does not
    change; a scaled sea keeps its own weights (they hold the amplitude)."""
    sea = SLOPE_SEAS[1]
    digest = sea.digest
    p, t, d = np.random.default_rng(6).uniform(-20.0, 20.0, (13, 2)), 2.7, 0.01

    def formula(table, factor):
        k = table.omega_rads**2 / G
        along = p[:, 0:1] * np.cos(table.toward_rad)[None, :] + p[:, 1:2] * np.sin(
            table.toward_rad)[None, :]
        psi = k[None, :] * along - table.omega_rads[None, :] * t + table.phase_rad[None, :]
        a = table.amplitude_m * factor
        weight = -a[:, None] * (np.sin(k[:, None] * np.column_stack(
            (np.cos(table.toward_rad), np.sin(table.toward_rad))) * d) / d)
        return np.sum(a[None, :] * np.cos(psi), axis=1), np.sin(psi) @ weight

    height, slope = formula(sea, 1.0)
    for _ in range(2):
        assert np.array_equal(sea.height_m(p, t), height)
        got = sea.height_and_slope(p, t, d)
        assert np.array_equal(got[0], height) and np.array_equal(got[1], slope)
    sea.height_and_slope(p, t)  # a second half base is kept apart
    assert np.array_equal(sea.height_and_slope(p, t, d)[1], slope)
    assert sea.digest == digest
    half = sea.scaled(0.5)
    height, slope = formula(sea, 0.5)
    got = half.height_and_slope(p, t, d)
    assert np.array_equal(got[0], height) and np.array_equal(got[1], slope)


@pytest.mark.parametrize("sea", SLOPE_SEAS, ids=("one_wave", "jonswap_225", "two_systems_450"))
def test_the_matrix_path_is_the_height_and_slope_to_the_rounding(sea):
    """The matrix path of a reader (`Sea._matrix_height`, `Sea._matrix_height_and_slope`;
    sensors design 10.2) gives the height and slope of `height_and_slope` to the rounding of the
    phase in another order: 1e-13 m and 1e-13 at points inside 20 m at 6.1 s (no source, the
    rounding; measured largest below 1e-14). Its two heights are bit equal."""
    rng = np.random.default_rng(5)
    p, t, d = rng.uniform(-20.0, 20.0, (37, 2)), 6.1, 0.01
    height, slope = sea.height_and_slope(p, t, d)
    matrix_height, matrix_slope = sea._matrix_height_and_slope(p, t, d)
    assert np.array_equal(matrix_height, sea._matrix_height(p, t))
    assert np.max(np.abs(matrix_height - height)) <= 1e-13
    assert np.max(np.abs(matrix_slope - slope)) <= 1e-13
