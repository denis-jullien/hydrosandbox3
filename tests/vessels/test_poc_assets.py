"""The POC foil assets are byte copies of the Gomboc files (clone head 4be11b2)."""

import hashlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

HASHES = {
    "260723_elliptic_front_C.foil": "b350d716dd1f5dfa34d8f558bb243c3f242cf7a400d7f2aa7dbef5742c2c30d1",
    "aft_260706.foil": "994ee930c8299ed8905d6b5c97426790e717c7473e34328daeb44c3329bdc964",
}


@pytest.mark.parametrize("name", HASHES)
def test_the_foil_assets_are_the_gomboc_files(name):
    data = (ROOT / "vessels/poc/assets" / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == HASHES[name]
