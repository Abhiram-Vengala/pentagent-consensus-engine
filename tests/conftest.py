import json
from pathlib import Path

import pytest

from pentagent.config import load_profile
from pentagent.protocol import HOME, load_protocol
from pentagent.schemas import InformationPackage


@pytest.fixture(scope="session")
def protocol():
    return load_protocol("grant-v1.0")


@pytest.fixture(scope="session")
def package():
    p = HOME / "data/sample_packages/synthetic_grant_01.json"
    return InformationPackage.model_validate(json.loads(p.read_text(encoding="utf-8")))


@pytest.fixture
def make_profile():
    def _make(options: dict[str, dict] | None = None, **top):
        prof = load_profile("fake")
        data = prof.model_dump()
        for e in data["evaluators"]:
            e["options"] = {**e["options"], **(options or {}).get(e["id"], {})}
        data.update(top)
        from pentagent.config import Profile
        return Profile.model_validate(data)
    return _make


@pytest.fixture
def runs(tmp_path):
    return tmp_path / "runs"


@pytest.fixture(scope="session")
def horizon():
    return load_protocol("horizon-ria-v1.0")


@pytest.fixture(scope="session")
def horizon_package():
    p = HOME / "data/sample_packages/synthetic_horizon_ria_01.json"
    return InformationPackage.model_validate(json.loads(p.read_text(encoding="utf-8")))
