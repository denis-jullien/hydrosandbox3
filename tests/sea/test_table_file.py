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


def test_a_bom_a_latin_1_line_and_crlf_are_read(tmp_path):
    sea = hs.Sea.of(hs.WindSea(1.5, 5.5, from_deg=60.0), seed=1)
    path = tmp_path / "case.sea.csv"
    sea.write(path)
    body = path.read_bytes()
    (tmp_path / "bom.sea.csv").write_bytes(b"\xef\xbb\xbf" + body)
    (tmp_path / "latin.sea.csv").write_bytes("# Côte\n".encode("latin-1") + body)
    (tmp_path / "crlf.sea.csv").write_bytes(body.replace(b"\n", b"\r\n"))
    for name in ("bom.sea.csv", "latin.sea.csv", "crlf.sea.csv"):
        assert hs.Sea.read(tmp_path / name).digest == sea.digest, name


HEADER = "amplitude_m,omega_rads,toward_rad,phase_rad"


@pytest.mark.parametrize("cell", ["nan", "inf", "-inf", "1_0", "١"])
def test_a_cell_that_is_not_a_finite_number_is_refused_with_its_line(tmp_path, cell):
    path = tmp_path / "bad.sea.csv"
    path.write_text(f"# x\n{HEADER}\n0.1,1.0,0.0,0.0\n0.1,{cell},0.0,0.0\n", encoding="utf-8")
    with pytest.raises(hs.InvalidDefinition, match="bad.sea.csv line 4"):
        hs.Sea.read(path)


def test_the_line_number_counts_only_the_new_line_character(tmp_path):
    path = tmp_path / "bad.sea.csv"
    path.write_text(f"# a b\x0cc\n{HEADER}\n0.1,x,0.0,0.0\n", encoding="utf-8")
    with pytest.raises(hs.InvalidDefinition, match="line 3"):
        hs.Sea.read(path)
