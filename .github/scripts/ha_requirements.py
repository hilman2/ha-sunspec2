"""Print pip requirements from Home Assistant's integration manifests, one per line.

``python ha_requirements.py modbus bluetooth > ha-requirements.txt``

Home Assistant installs these packages when it loads an integration.
Tests need them earlier. SunSpec imports the core Modbus integration,
and pytest-homeassistant mocks Bluetooth adapters for every test.
Those mocks depend on the Bluetooth APIs in the matching HA release.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(f"usage: {argv[0]} <integration> [<integration> ...]", file=sys.stderr)
        return 2
    spec = importlib.util.find_spec("homeassistant")
    if spec is None or not spec.submodule_search_locations:
        print("homeassistant is not installed", file=sys.stderr)
        return 1
    components = Path(spec.submodule_search_locations[0]) / "components"
    for domain in argv[1:]:
        manifest = components / domain / "manifest.json"
        for requirement in json.loads(manifest.read_text(encoding="utf-8")).get("requirements", []):
            print(requirement)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
