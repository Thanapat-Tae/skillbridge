from pathlib import Path
import tomllib

import skillbridge


def test_version_matches_package_metadata():
    path = Path(__file__).resolve().parents[1] / "pyproject.toml"
    with path.open("rb") as config:
        project = tomllib.load(config)["project"]
    assert skillbridge.__version__ == project["version"] == "1.0.0rc1"
