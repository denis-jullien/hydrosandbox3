import pytest

import hydrosandbox as hs

PERIODS = """hs_low_m,hs_high_m,tp_low_s,tp_high_s,share_percent
0.0,1.0,2.0,5.0,50.0
0.0,1.0,5.0,inf,26.0
1.0,1.5,4.0,5.0,7.2
1.0,1.5,5.0,10.0,8.0
1.5,2.0,5.0,6.0,1.4
"""
DIRECTIONS = """hs_low_m,hs_high_m,from_low_deg,from_high_deg,share_percent
1.0,inf,337.5,22.5,5.0
1.0,inf,22.5,90.0,12.0
"""
PERIODS_HEADER = PERIODS.splitlines()[0]
DIRECTIONS_HEADER = DIRECTIONS.splitlines()[0]


@pytest.fixture
def climate(tmp_path):
    (tmp_path / "p.csv").write_text(PERIODS)
    (tmp_path / "d.csv").write_text(DIRECTIONS)
    return hs.sea.Climate.read(tmp_path / "p.csv", tmp_path / "d.csv", name="made up")


def test_shares(climate):
    assert climate.total_share == pytest.approx(0.926)
    assert climate.share_of(1.2, 4.5) == pytest.approx(0.072)
    assert climate.share_of(1.5, 5.0) == pytest.approx(0.014)  # low edges are inside
    assert climate.share_of(1.2, 3.0) == 0.0 and climate.share_of(3.0, 6.0) == 0.0
    assert climate.direction_share_of(1.2, 350.0) == pytest.approx(0.05)
    assert climate.direction_share_of(1.2, 10.0) == pytest.approx(0.05)
    assert climate.direction_share_of(0.5, 10.0) == 0.0


def test_share_of_a_sea(climate):
    sea = hs.Sea.of(hs.WindSea(1.2, 4.5, from_deg=60.0), hs.Swell(0.3, 8.0, from_deg=100.0), seed=1)
    assert climate.share(sea) == pytest.approx(climate.share_of((1.2**2 + 0.3**2) ** 0.5, 4.5))
    with pytest.raises(hs.InvalidDefinition, match="share_of"):
        climate.share(hs.Sea.from_table([0.1], [1.0], [0.0], [0.0]))


def test_cases(climate):
    cases = climate.cases(least_share=0.05)
    assert [c.share for c in cases] == pytest.approx([0.50, 0.26, 0.08, 0.072])
    assert (cases[0].significant_height_m, cases[0].peak_period_s) == (0.5, 3.5)
    assert cases[1].peak_period_s == 5.0  # an open cell: its low edge


@pytest.mark.parametrize(
    "line, word",
    [
        ("1.0,1.5,4.5,6.0,1.0", "overlap"),
        ("2.0,3.0,5.0,6.0,-1.0", "share"),
        ("2.0,3.0,5.0,6.0,20.0", "100"),
        ("2.0,1.0,5.0,6.0,1.0", "hs_low_m"),
    ],
)
def test_a_wrong_table_is_refused_with_its_line(tmp_path, line, word):
    (tmp_path / "p.csv").write_text(PERIODS + line + "\n")
    with pytest.raises(hs.InvalidDefinition, match=f"line 7.*{word}|{word}.*line 7"):
        hs.sea.Climate.read(tmp_path / "p.csv")


def test_no_direction_table(tmp_path):
    (tmp_path / "p.csv").write_text(PERIODS)
    with pytest.raises(hs.InvalidDefinition, match="direction"):
        hs.sea.Climate.read(tmp_path / "p.csv").direction_share_of(1.2, 10.0)


@pytest.mark.parametrize(
    "text, word",
    [
        ("wrong,header\n0,1,2,3,4\n", "hs_low_m,hs_high_m,tp_low_s"),
        (PERIODS_HEADER + "\n0.0,1.0,2.0,5.0\n", "5 fields"),
        (PERIODS_HEADER + "\n0.0,1.0,2.0,x,5.0\n", "number"),
        (PERIODS_HEADER + "\ninf,inf,2.0,5.0,5.0\n", "hs_low_m"),
        (PERIODS_HEADER + "\n-1.0,1.0,2.0,5.0,5.0\n", "hs_low_m"),
        (PERIODS_HEADER + "\n0.0,1.0,5.0,2.0,5.0\n", "tp_low_s"),
    ],
)
def test_a_wrong_line_is_refused_with_its_place(tmp_path, text, word):
    (tmp_path / "p.csv").write_text(text)
    with pytest.raises(hs.InvalidDefinition, match=f"p.csv.*line [12].*{word}|{word}.*line [12]"):
        hs.sea.Climate.read(tmp_path / "p.csv")


def test_comments_blank_lines_and_line_numbers(tmp_path):
    text = "# a note\n\n" + PERIODS_HEADER + "\n# x\n0.0,1.0,2.0,5.0,50.0\n0.5,1.0,3.0,4.0,1.0\n"
    (tmp_path / "p.csv").write_text(text)
    with pytest.raises(hs.InvalidDefinition, match="line 6.*overlap"):
        hs.sea.Climate.read(tmp_path / "p.csv")


def test_direction_cells_overlap_across_north(tmp_path):
    (tmp_path / "p.csv").write_text(PERIODS)
    (tmp_path / "d.csv").write_text(DIRECTIONS + "1.0,2.0,0.0,10.0,1.0\n")
    with pytest.raises(hs.InvalidDefinition, match="line 4.*overlap"):
        hs.sea.Climate.read(tmp_path / "p.csv", tmp_path / "d.csv")


def test_direction_edges_and_reduction(climate):
    assert climate.direction_share_of(1.2, 370.0) == pytest.approx(0.05)  # 370 is 10
    assert climate.direction_share_of(1.2, 22.5) == pytest.approx(0.12)  # low edge inside
    assert climate.direction_share_of(1.2, 200.0) == 0.0


def test_a_total_below_100_is_kept_and_a_missing_file_stays(tmp_path):
    (tmp_path / "p.csv").write_text(PERIODS_HEADER + "\n0.0,1.0,2.0,5.0,10.0\n")
    assert hs.sea.Climate.read(tmp_path / "p.csv").total_share == pytest.approx(0.1)
    with pytest.raises(hs.InvalidDefinition, match="no file at"):
        hs.sea.Climate.read(tmp_path / "none.csv")


def test_a_bom_a_latin_1_line_and_crlf_are_read(tmp_path):
    body = PERIODS.encode("utf-8")
    (tmp_path / "bom.csv").write_bytes(b"\xef\xbb\xbf" + body)
    (tmp_path / "latin.csv").write_bytes("# Côte\n".encode("latin-1") + body)
    (tmp_path / "crlf.csv").write_bytes(body.replace(b"\n", b"\r\n"))
    for name in ("bom.csv", "latin.csv", "crlf.csv"):
        assert hs.sea.Climate.read(tmp_path / name).total_share == pytest.approx(0.926), name


@pytest.mark.parametrize("cell", ["1_0", "nan", "١"])
def test_a_cell_that_float_takes_by_accident_is_refused(tmp_path, cell):
    (tmp_path / "p.csv").write_text(PERIODS_HEADER + f"\n0.0,1.0,2.0,5.0,{cell}\n")
    with pytest.raises(hs.InvalidDefinition, match="p.csv line 2.*number"):
        hs.sea.Climate.read(tmp_path / "p.csv")


@pytest.mark.parametrize(
    "call",
    [
        lambda c: c.share_of(float("nan"), 4.5),
        lambda c: c.share_of(1.2, float("nan")),
        lambda c: c.direction_share_of(float("nan"), 10.0),
        lambda c: c.direction_share_of(1.2, float("nan")),
    ],
)
def test_a_nan_height_period_or_direction_is_refused(climate, call):
    with pytest.raises(hs.InvalidDefinition, match="not a finite number"):
        call(climate)
