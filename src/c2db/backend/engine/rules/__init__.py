import importlib
import pkgutil

from .registry import RegisteredRule, available_rules, registered_rules, rule  # noqa: F401

TARGET_DIALECT = "databricks"

for _module in pkgutil.iter_modules(__path__):
    if not _module.name.startswith("_") and _module.name != "registry":
        importlib.import_module(f"{__name__}.{_module.name}")
