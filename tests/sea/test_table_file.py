import pytest

import hydrosandbox as hs


def test_k4_write_and_read_give_the_same_table(tmp_path):
    sea = hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=60.0), hs.Swell(0.6, 8.0, from_deg=110.0), seed=1)
    path = tmp_path / "case.sea.csv"
    sea.write(path)
    back = hs.Sea.read(path)
    assert back.digest == sea.digest and back.systems == () and back.seed is None
    text = path.read_text().splitlines()
    assert text[0].startswith("# ") and "amplitude_m,omega_rads,toward_rad,phase_rad" in text


@pytest.mark.parametrize(
    "body, word",
    [
        ("omega_rads,amplitude_m\n1,2\n", "amplitude_m,omega_rads"),
        ("amplitude_m,omega_rads,toward_rad,phase_rad\n0.1,1.0,0.0\n", "line 2"),
        ("amplitude_m,omega_rads,toward_rad,phase_rad\n0.1,x,0.0,0.0\n", "line 2"),
        ("amplitude_m,omega_rads,toward_rad,phase_rad\n", "no component"),
    ],
)
def test_a_wrong_file_is_refused_with_the_place(tmp_path, body, word):
    path = tmp_path / "bad.sea.csv"
    path.write_text(body)
    with pytest.raises(hs.InvalidDefinition, match=word):
        hs.Sea.read(path)
