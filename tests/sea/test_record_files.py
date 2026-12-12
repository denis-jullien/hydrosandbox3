"""Record files: the generic CSV file and the Puertos del Estado text files (SIMAR, REDEXT).

All numbers are made up. No record data of Puertos del Estado is in the repository.
"""

from datetime import UTC, datetime

import pytest

import hydrosandbox as hs

T = "\t"
_NULL = "-9999.9"
_SIMAR_HEADER = [
    "Fecha (GMT)",
    "Altura Signif. del Oleaje(m)",
    "Periodo Medio(s)",
    "Periodo de Pico(s)",
    "Direcc. Media de Proced.(0=N,90=E)",
    "Mar de viento: Altura signif. Espectral(m)",
    "Mar de viento: Direcc. Media de Proced.(0=N,90=E)",
    "Mar de fondo 1: Altura signif. Espectral(m)",
    "Mar de fondo 1: Periodo Medio Espectral(s)",
    "Mar de fondo 1: Direcc. Media de Proced.(0=N,90=E)",
    "Mar de fondo 2: Altura signif. Espectral(m)",
    "Mar de fondo 2: Periodo Medio Espectral(s)",
    "Mar de fondo 2: Direcc. Media de Proced.(0=N,90=E)",
]
# The first row has a period of swell 1. The document of Puertos del Estado shows no such row:
# its example has the null value as the period of swell 1 in each row. The row is kept here to
# test the reader of a period of a swell, which a file may have.
SIMAR = (
    "\n".join(
        [
            "Valor nulo: -9999.9" + T * 12,
            T.join(_SIMAR_HEADER),
            T.join(
                ["2031 02 03 04", "1.40", "4.10", "5.60", "62", "1.30", "60", "0.50", "6.20"]
                + ["110", _NULL, _NULL, _NULL]
            ),
            T.join(
                ["2031 02 03 05", "1.10", "3.90", "5.40", "64", "0.40", "58", "1.02", "6.40"]
                + ["112", "0.00", _NULL, _NULL]
            ),
            T.join(
                ["2031 02 03 06", "1.00", "3.80", "5.30", "66", "0.95", "61", "0.30", _NULL]
                + ["115", _NULL, _NULL, _NULL]
            ),
            T.join(["2031 02 03 07"] + [_NULL] * 12),
        ]
    )
    + "\n"
)
REDEXT = (
    "\n".join(
        [
            "Valor nulo: -9999.9",
            T.join(
                [
                    "Fecha (GMT)",
                    "Altura Signif. del Oleaje (m)",
                    "Periodo Medio Tm02 (s)",
                    "Periodo de Pico (s)",
                    "Altura Máxima del Oleaje (m)",
                    "Periodo de la Ola Máxima (s)",
                    "Canal de obtencion",
                    "Direcc. media de proced. (0=N,90=E)",
                    "Direcc. de pico de proced. (0=N,90=E)",
                    "Dispersión angular en el pico de energía espectral (grados)",
                    "Canal de obtencion",
                    "Temperatura del Água (°C)",
                    "Salinidad (psu)",
                    "Velocidad media de Corriente (cm/s)",
                    "Dir. de prop. de la Corriente (0=N,90=E)",
                    "Canal de obtencion",
                    "Presion atmosférica (hpa)",
                    "Temperatura del Aire (°C)",
                    "Velocidad media del viento(m/s)",
                    "Direc. de proced. del Viento (0=N,90=E)",
                    "Canal de obtencion",
                ]
            ),
            T.join(
                ["2031 02 03 04", "1.20", "4.00", "5.50", "2.00", "5.10", "1", "70.0", "75.0"]
                + ["29.0", "1", "14.1", "36.00", "5.0", "200.0", "2", "1015.0", "13.0", "6.0"]
                + ["40.0", "2"]
            ),
        ]
    )
    + "\n"
)


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_simar_layout(tmp_path):
    records = hs.sea.read_puertos(write(tmp_path, "simar.csv", SIMAR))
    first = records[0]
    assert first.time_utc == datetime(2031, 2, 3, 4, tzinfo=UTC)
    assert first.total == hs.sea.Partition(
        1.40, from_deg=62.0, peak_period_s=5.60, zero_crossing_period_s=4.10
    )
    assert first.wind_sea == hs.sea.Partition(1.30, from_deg=60.0)
    assert first.swells == (hs.sea.Partition(0.50, from_deg=110.0, zero_crossing_period_s=6.20),)
    wind, swell = first.systems()
    assert isinstance(wind, hs.WindSea) and wind.peak_period_s == 5.60 and wind.from_deg == 60.0
    assert isinstance(swell, hs.Swell) and swell.zero_crossing_period_s == 6.20
    sea = first.sea(seed=1)
    assert "wind sea: the peak period of the total" in sea.note
    assert sea.note in str(sea.describe())
    assert len(sea) == 450
    assert sea.significant_height_m == pytest.approx((1.30**2 + 0.50**2) ** 0.5)
    assert first.sea(seed=1, split=False).significant_height_m == pytest.approx(1.40)


def test_a_row_as_the_document_shows_it_gives_a_sea_of_the_total_or_of_the_wind_sea(tmp_path):
    records = hs.sea.read_puertos(write(tmp_path, "simar.csv", SIMAR))
    row = records[2]  # a swell with a height and a direction and no period
    assert row.sea(seed=1, split=False).significant_height_m == pytest.approx(1.00)
    (wind,) = row.systems(drop_incomplete=True)
    assert isinstance(wind, hs.WindSea)
    assert wind.significant_height_m == 0.95 and wind.peak_period_s == 5.30


def test_incomplete_partitions(tmp_path):  # Review Focus 2
    records = hs.sea.read_puertos(write(tmp_path, "simar.csv", SIMAR))
    with pytest.raises(hs.InvalidDefinition, match="wind sea.*period.*drop_incomplete.*split"):
        records[1].systems()  # the wind sea is not the largest: it has no period
    (only,) = records[1].systems(drop_incomplete=True)
    assert isinstance(only, hs.Swell) and only.significant_height_m == 1.02
    with pytest.raises(hs.InvalidDefinition, match="swell 1.*period"):
        records[2].systems()
    assert records[3].total is None and records[3].wind_sea is None and records[3].swells == ()
    with pytest.raises(hs.InvalidDefinition, match="no data"):
        records[3].sea(seed=1)
    with pytest.raises(hs.InvalidDefinition, match="no data"):
        records[3].sea(seed=1, split=False)


def test_redext_layout_gives_one_system_with_the_measured_spread(tmp_path):
    (record,) = hs.sea.read_puertos(write(tmp_path, "redext.csv", REDEXT))
    assert record.wind_sea is None
    assert record.total is not None
    assert record.total.spread_deg == 29.0 and record.total.from_deg == 70.0
    assert record.systems() == ()
    assert record.total_system().s_max == pytest.approx(6.8069, rel=1e-4)
    assert record.sea(seed=3, split=False).significant_height_m == pytest.approx(1.20)
    # no partition: the sea of the total
    assert record.sea(seed=3).digest == record.sea(seed=3, split=False).digest


OTHER_LAYOUT = """# A table of the same values in another layout (spaces, short titles)
# VALOR NULO: -9999.9
AA   MM DD HH   Hm0    Tm02    Tp    DirM  Hm0_Viento Dir_Viento Hm0_Fondo Dir_Fondo
2031 02 03 04   1.40     4.1    5.6      62        1.30         60      0.50       110
"""


def test_a_file_in_another_layout_is_refused(tmp_path):  # Review Focus 1
    with pytest.raises(hs.InvalidDefinition, match="tab-separated.*Fecha \\(GMT\\)"):
        hs.sea.read_puertos(write(tmp_path, "sample.txt", OTHER_LAYOUT))
    twice = SIMAR.replace("Periodo de Pico(s)", "Periodo Medio Tm02 (s)")
    with pytest.raises(hs.InvalidDefinition, match="Periodo Medio\\(s\\).*Periodo Medio Tm02"):
        hs.sea.read_puertos(write(tmp_path, "twice.csv", twice))
    short = SIMAR.replace(T + "62" + T, T)
    with pytest.raises(hs.InvalidDefinition, match="line 3"):
        hs.sea.read_puertos(write(tmp_path, "short.csv", short))


COPERNICUS = """time,latitude,longitude,VHM0,VTPK,VTM02,VMDR,VHM0_WW,VHM0_SW1
2031-02-03T04:00:00Z,41.9,3.7,1.45,7.8,5.8,45.0,1.0,1.05
"""


def test_csv_with_the_copernicus_names(tmp_path):
    (record,) = hs.sea.read_csv(write(tmp_path, "cmems.csv", COPERNICUS), hs.sea.COPERNICUS)
    assert record.time_utc == datetime(2031, 2, 3, 4, tzinfo=UTC)
    assert record.total == hs.sea.Partition(
        1.45, from_deg=45.0, peak_period_s=7.8, zero_crossing_period_s=5.8
    )
    assert record.wind_sea == hs.sea.Partition(1.0)
    assert record.swells == (hs.sea.Partition(1.05),)
    with pytest.raises(hs.InvalidDefinition, match="swell 1.*direction"):
        record.systems()
    assert record.sea(seed=1, split=False).significant_height_m == pytest.approx(1.45)


def test_csv_with_its_own_names_and_a_missing_column(tmp_path):
    text = (
        "time,hs_m,tp_s,from_deg,wind_hs_m,wind_tm01_s,wind_from_deg\n"
        "2031-02-03T04:00:00+00:00,1.0,5.0,90,1.0,3.9,95\n"
    )
    (record,) = hs.sea.read_csv(write(tmp_path, "own.csv", text))
    (wind,) = record.systems()
    assert wind.mean_period_s == 3.9 and wind.from_deg == 95.0
    with pytest.raises(hs.InvalidDefinition, match="hs_m"):
        hs.sea.read_csv(write(tmp_path, "none.csv", "time,tp_s\n2031-02-03T04:00:00Z,5\n"))


def test_csv_times_and_values_are_checked_with_the_line(tmp_path):
    no_zone = "time,hs_m\n2031-02-03T04:00:00Z,1.0\n2031-02-03T05:00:00,1.0\n"
    with pytest.raises(hs.InvalidDefinition, match="line 3.*zone"):
        hs.sea.read_csv(write(tmp_path, "zone.csv", no_zone))
    negative = "time,hs_m\n2031-02-03T04:00:00Z,1.0\n2031-02-03T05:00:00Z,-1.0\n"
    with pytest.raises(hs.InvalidDefinition, match=r"height.*neg\.csv:3"):
        hs.sea.read_csv(write(tmp_path, "neg.csv", negative))
    (record,) = hs.sea.read_csv(
        write(tmp_path, "offset.csv", "time,hs_m\n2031-02-03T06:00:00+02:00,1.0\n")
    )
    assert record.time_utc == datetime(2031, 2, 3, 4, tzinfo=UTC)
    assert record.source == "offset.csv:2"


def test_a_missing_file_a_bom_and_a_latin_1_file(tmp_path):
    with pytest.raises(hs.InvalidDefinition, match="no file at"):
        hs.sea.read_csv(tmp_path / "none.csv")
    with pytest.raises(hs.InvalidDefinition, match="no file at"):
        hs.sea.read_puertos(tmp_path / "none.txt")
    path = tmp_path / "bom.csv"
    path.write_bytes(b"\xef\xbb\xbftime,hs_m\n2031-02-03T04:00:00Z,1.0\n")
    (record,) = hs.sea.read_csv(path)
    assert record.total == hs.sea.Partition(1.0)
    latin = tmp_path / "latin.csv"
    redext = REDEXT.encode("latin-1")  # accents in the titles
    latin.write_bytes(redext)
    (record,) = hs.sea.read_puertos(latin)
    assert record.total is not None and record.total.spread_deg == 29.0


def test_record_refuses_wrong_types():
    part = hs.sea.Partition(1.0)
    when = datetime(2031, 2, 3, tzinfo=UTC)
    with pytest.raises(hs.InvalidDefinition, match="swells"):
        hs.sea.Record(when, part, None, 5, "x:1")  # type: ignore[arg-type]
    with pytest.raises(hs.InvalidDefinition, match="swell_numbers"):
        hs.sea.Record(when, part, None, (part,), "x:1", swell_numbers=(0,))
    with pytest.raises(hs.InvalidDefinition, match="swell_numbers"):
        hs.sea.Record(when, part, None, (part,), "x:1", swell_numbers=(1, 2))


def test_a_cell_that_float_takes_by_accident_is_refused(tmp_path):
    text = "time,hs_m\n2031-02-03T04:00:00Z,1.0\n2031-02-03T05:00:00Z,1_0\n"
    with pytest.raises(hs.InvalidDefinition, match="u.csv line 3.*hs_m"):
        hs.sea.read_csv(write(tmp_path, "u.csv", text))
    simar = SIMAR.replace(T + "1.40" + T, T + "1_4" + T)
    with pytest.raises(hs.InvalidDefinition, match="u.txt line 3.*Altura"):
        hs.sea.read_puertos(write(tmp_path, "u.txt", simar))
    date = SIMAR.replace("2031 02 03 05", "2031 02 03 0_5")
    with pytest.raises(hs.InvalidDefinition, match="d.txt line 4.*date"):
        hs.sea.read_puertos(write(tmp_path, "d.txt", date))
    null = SIMAR.replace("Valor nulo: -9999.9", "Valor nulo: -9_999.9")
    with pytest.raises(hs.InvalidDefinition, match="n.txt line 1.*null"):
        hs.sea.read_puertos(write(tmp_path, "n.txt", null))


def test_the_csv_line_number_counts_only_the_new_line_character(tmp_path):
    text = "time,hs_m\r\n2031-02-03T04:00:00Z,1.0 \r\n2031-02-03T05:00:00Z,x\r\n"
    with pytest.raises(hs.InvalidDefinition, match="c.csv line 3"):
        hs.sea.read_csv(write(tmp_path, "c.csv", text))


def test_the_note_says_what_drop_incomplete_left_out(tmp_path):
    records = hs.sea.read_puertos(write(tmp_path, "simar.csv", SIMAR))
    sea = records[2].sea(seed=1, drop_incomplete=True)
    assert sea.note.endswith("; left out: swell 1 (no period)")
    assert "left out" not in records[0].sea(seed=1).note
