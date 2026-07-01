"""Shared test setup.

`c2db._metadata` is generated at build time (and gitignored), so it is absent in
a plain checkout. Importing the backend app/router pulls it in transitively, so
register a lightweight stub when it's missing — enough for route-level tests.
"""

import importlib.util
import sys
import types
from pathlib import Path

if importlib.util.find_spec("c2db") and not importlib.util.find_spec("c2db._metadata"):
    stub = types.ModuleType("c2db._metadata")
    # setattr (vs. direct attribute assignment) keeps the type checker happy —
    # ModuleType has no statically-known app_name/app_slug/etc. attributes.
    for _name, _value in {
        "app_name": "c2db",
        "app_slug": "c2db",
        "api_prefix": "/api",
        "dist_dir": Path(__file__).parent / "__nonexistent_dist__",
    }.items():
        setattr(stub, _name, _value)
    sys.modules["c2db._metadata"] = stub
