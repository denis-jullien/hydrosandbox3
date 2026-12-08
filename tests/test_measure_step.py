from scripts.measure_step import percentiles


def test_percentiles_of_a_known_list():
    got = percentiles([1.0, 2.0, 3.0, 4.0, 100.0])
    assert got == {"p50": 3.0, "p90": 61.6, "p99": 96.16, "mean": 22.0}
