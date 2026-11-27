"""The viscous record of a config (design 19.36, "The config")."""

import dataclasses
import json
from typing import Any, cast

import pytest
from table_fixture import make_table

import hydrosandbox as hs

DEFAULT_IDENTITY = "6a33447ef23a8ee0"


def _config(**fields):
    return hs.Config(dt_s=0.005, model=hs.Lattice(free_wake_m=None), **fields)


def _other_table():
    table = make_table()
    cd = table.cd.copy()
    cd[0, 0, 0, 0] += 1e-3
    return dataclasses.replace(table, cd=cd)


def test_config_identity_is_the_same_with_no_viscous_record():
    config = _config()
    doc = hs.to_document(config)
    assert config.viscous is None
    assert "viscous" not in doc
    assert hs.identity(doc) == DEFAULT_IDENTITY
    assert hs.identity(hs.to_document(_config(viscous=None))) == DEFAULT_IDENTITY


def test_the_viscous_record_is_in_the_identity():
    base = hs.Viscous((make_table(),))
    ids = {
        hs.identity(hs.to_document(_config(viscous=viscous)))
        for viscous in (
            base,
            hs.Viscous((_other_table(),)),
            hs.Viscous((make_table(),), transition="free"),
            hs.Viscous((make_table(),), viscosity_m2s=1.3e-6),
        )
    }
    assert len(ids) == 4 and DEFAULT_IDENTITY not in ids
    again = hs.identity(hs.to_document(_config(viscous=hs.Viscous((make_table(),)))))
    assert again == hs.identity(hs.to_document(_config(viscous=base)))


def test_the_document_of_a_viscous_record_has_no_array():
    table = make_table()
    doc = hs.to_document(hs.Viscous((table,)))
    assert doc["transition"] == "tripped" and doc["viscosity_m2s"] == 1.189e-6
    assert doc["tables"] == [
        {
            "section": table.section,
            "name": table.name,
            "hinge_x_over_c": 0.7,
            "tool": "formula",
            "n_crit": 9.0,
            "trip_x_over_c": 0.05,
            "digest": table.digest,
        }
    ]
    assert hs.to_document(table) == doc["tables"][0]
    in_config = hs.to_document(_config(viscous=hs.Viscous((table,))))
    assert in_config["viscous"]["tables"] == doc["tables"]
    assert len(json.dumps(in_config)) < 3000


def test_viscous_refuses_a_wrong_setting_and_two_tables_of_one_section():
    table = make_table()
    for setting in ("laminar", "", None, 1):
        with pytest.raises(hs.InvalidDefinition, match="transition"):
            hs.Viscous((table,), transition=cast(Any, setting))
    for nu in (0.0, -1e-6, float("nan"), True, "x"):
        with pytest.raises(hs.InvalidDefinition, match="viscosity_m2s"):
            hs.Viscous((table,), viscosity_m2s=cast(Any, nu))
    with pytest.raises(hs.InvalidDefinition, match="one section and one hinge"):
        hs.Viscous((table, _other_table()))
    with pytest.raises(hs.InvalidDefinition, match="tables"):
        hs.Viscous(cast(Any, ("not a table",)))
    # one section with two hinges is allowed
    plain = dataclasses.replace(make_table(hinge=None), section=table.section)
    assert len(hs.Viscous((table, plain)).tables) == 2


def test_config_refuses_a_viscous_that_is_not_a_record():
    with pytest.raises(hs.InvalidDefinition, match="viscous"):
        hs.Config(dt_s=0.005, viscous=cast(Any, "tripped"))


def test_a_document_with_a_viscous_record_is_not_read_back():
    viscous = hs.Viscous((make_table(),))
    for doc in (hs.to_document(viscous), hs.to_document(_config(viscous=viscous))):
        with pytest.raises(hs.InvalidDefinition) as error:
            hs.from_document(doc)
        text = str(error.value)
        assert "digests" in text and "read_section_tables" in text and "hs.Viscous" in text
