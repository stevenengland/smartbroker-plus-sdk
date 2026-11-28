"""Report, as JSON on stdout, what a clean artifact environment installed.

Executed by the artifact tier as ``python -I _probe.py`` inside a throwaway
virtual environment; it must import nothing from the repository.
"""

import importlib
import json
import sys
from importlib import metadata, resources, util

DISTRIBUTION = "smartbroker-plus-sdk"
PUBLIC_MODULES = (
    "smartbroker_plus_sdk",
    "smartbroker_plus_sdk.trading",
    "smartbroker_plus_sdk.market",
    "smartbroker_plus_sdk.account",
    "smartbroker_plus_sdk.exceptions",
)
CLI_ONLY_MODULES = ("typer", "rich")


def _report() -> dict[str, object]:
    for name in PUBLIC_MODULES:
        importlib.import_module(name)
    package = importlib.import_module("smartbroker_plus_sdk")
    distribution = metadata.metadata(DISTRIBUTION)
    return {
        "version": metadata.version(DISTRIBUTION),
        "package_file": package.__file__,
        "imported": list(PUBLIC_MODULES),
        "missing_cli_modules": [
            name for name in CLI_ONLY_MODULES if util.find_spec(name) is None
        ],
        "py_typed": resources.files("smartbroker_plus_sdk")
        .joinpath("py.typed")
        .is_file(),
        "license_expression": distribution.get_all("License-Expression") or [],
        "license_files": distribution.get_all("License-File") or [],
        "classifiers": distribution.get_all("Classifier") or [],
        "requires_dist": distribution.get_all("Requires-Dist") or [],
        "requires_python": distribution.get_all("Requires-Python") or [],
        "httpx_version": metadata.version("httpx"),
    }


if __name__ == "__main__":
    sys.stdout.write(json.dumps(_report()))
