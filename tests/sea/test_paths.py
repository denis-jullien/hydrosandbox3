"""A relative path of a sea file is read from the folder of the calling file (decision of Denis
2026-12-12). With no calling file (`exec` of a text) it is read from the current folder."""

import runpy

import pytest

import hydrosandbox as hs

PERIODS = "hs_low_m,hs_high_m,tp_low_s,tp_high_s,share_percent\n0.0,1.0,2.0,5.0,40.0\n"
DIRECTIONS = "hs_low_m,hs_high_m,from_low_deg,from_high_deg,share_percent\n0.0,1.0,0.0,90.0,30.0\n"
CSV = "time,hs_m\n2031-02-03T04:00:00Z,1.25\n"
T = "\t"
PUERTOS = (
    "Valor nulo: -9999.9\n"
    + T.join(["Fecha (GMT)", "Altura Signif. del Oleaje(m)", "Periodo de Pico(s)"])
    + "\n"
    + T.join(["2031 02 03 04", "1.35", "5.0"])
    + "\n"
)


@pytest.fixture
def folders(tmp_path, monkeypatch):
    """Folder A holds the script and its files; the current folder is B."""
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    monkeypatch.chdir(b)
    return a, b


def run(folder, text):
    script = folder / "script.py"
    script.write_text("import hydrosandbox as hs\n" + text, encoding="utf-8")
    return runpy.run_path(str(script))


def test_sea_read_and_write_use_the_folder_of_the_script(folders):
    a, b = folders
    hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0).write(a / "x.sea.csv")
    hs.Sea.regular(height_m=0.4, period_s=3.0, from_deg=0.0).write(b / "x.sea.csv")
    scope = run(a, "sea = hs.Sea.read('x.sea.csv')\n")
    assert scope["sea"] == hs.Sea.read(a / "x.sea.csv")
    scope = run(a, "sea = hs.Sea.regular(height_m=0.3, period_s=2.0, from_deg=0.0)\n"
                   "sea.write('y.sea.csv')\nback = hs.Sea.read('y.sea.csv')\n")
    assert (a / "y.sea.csv").is_file() and not (b / "y.sea.csv").exists()
    assert scope["back"] == scope["sea"]


def test_the_table_functions_called_directly_use_the_folder_of_the_script(folders):
    a, b = folders
    scope = run(a, "from hydrosandbox.sea.table_file import read_table, write_table\n"
                   "sea = hs.Sea.regular(height_m=0.3, period_s=2.0, from_deg=0.0)\n"
                   "write_table(sea, 'z.sea.csv')\nback = read_table('z.sea.csv')\n")
    assert (a / "z.sea.csv").is_file() and not (b / "z.sea.csv").exists()
    assert scope["back"] == scope["sea"]


def test_the_record_and_climate_readers_use_the_folder_of_the_script(folders):
    a, b = folders
    for folder, scale in ((a, 1.0), (b, 2.0)):  # B holds other files with the same names
        (folder / "r.csv").write_text(CSV.replace("1.25", str(1.25 * scale)))
        (folder / "r.txt").write_text(PUERTOS.replace("1.35", str(1.35 * scale)))
        (folder / "p.csv").write_text(PERIODS.replace("40.0", str(40.0 * scale)))
        (folder / "d.csv").write_text(DIRECTIONS.replace("30.0", str(30.0 * scale)))
    scope = run(a, "(csv,) = hs.sea.read_csv('r.csv')\n"
                   "(puertos,) = hs.sea.read_puertos('r.txt')\n"
                   "climate = hs.sea.Climate.read('p.csv', 'd.csv')\n")
    assert scope["csv"].total.significant_height_m == 1.25
    assert scope["puertos"].total.significant_height_m == 1.35
    assert scope["climate"].total_share == pytest.approx(0.40)
    assert scope["climate"].direction_share_of(0.5, 45.0) == pytest.approx(0.30)


def test_with_no_calling_file_the_current_folder_is_used(folders):
    a, b = folders
    hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0).write(a / "x.sea.csv")
    hs.Sea.regular(height_m=0.4, period_s=3.0, from_deg=0.0).write(b / "x.sea.csv")
    scope = {"hs": hs}
    exec("sea = hs.Sea.read('x.sea.csv')", scope)  # noqa: S102 - a caller with no file
    assert scope["sea"] == hs.Sea.read(b / "x.sea.csv")


@pytest.mark.parametrize(
    "call",
    [
        "hs.Sea.read('none.csv')",
        "hs.sea.read_csv('none.csv')",
        "hs.sea.read_puertos('none.csv')",
        "hs.sea.Climate.read('none.csv')",
        "hs.sea.Climate.read('p.csv', 'none.csv')",
    ],
)
def test_a_missing_file_is_refused_with_the_resolved_path(folders, call):
    a, _ = folders
    (a / "p.csv").write_text(PERIODS)
    with pytest.raises(hs.InvalidDefinition) as error:
        run(a, call + "\n")
    assert f"'none.csv' ({(a / 'none.csv').resolve()})" in str(error.value)


def test_the_name_in_a_note_a_message_and_a_place_is_the_name_as_written(tmp_path):
    hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0).write(tmp_path / "x.sea.csv")
    (tmp_path / "alias.sea.csv").symlink_to(tmp_path / "x.sea.csv")
    assert hs.Sea.read(tmp_path / "alias.sea.csv").note == "alias.sea.csv"
    (tmp_path / "r.csv").write_text(CSV)
    (tmp_path / "alias.csv").symlink_to(tmp_path / "r.csv")
    (record,) = hs.sea.read_csv(tmp_path / "alias.csv")
    assert record.source == "alias.csv:2"
    (tmp_path / "bad.csv").write_text(PERIODS + "0.0,1.0,x,6.0,1.0\n")
    (tmp_path / "aliasbad.csv").symlink_to(tmp_path / "bad.csv")
    with pytest.raises(hs.InvalidDefinition, match="aliasbad.csv line 3"):
        hs.sea.Climate.read(tmp_path / "aliasbad.csv")


def test_write_with_no_calling_file_uses_the_current_folder(folders):
    a, b = folders
    scope = {"hs": hs}
    exec(  # noqa: S102 - a caller with no file
        "hs.Sea.regular(height_m=0.2, period_s=2.5, from_deg=0.0).write('w.sea.csv')", scope
    )
    assert (b / "w.sea.csv").is_file() and not (a / "w.sea.csv").exists()
