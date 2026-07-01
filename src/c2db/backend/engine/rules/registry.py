from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import sqlglot.expressions as exp

# A rule receives the (Databricks-dialect) AST and the source dialect, and
# returns the possibly-modified tree, changelog messages, and advisory warnings.
RuleFn = Callable[[exp.Expression, str], tuple[exp.Expression, list[str], list[str]]]


@dataclass
class RegisteredRule:
    fn: RuleFn
    order: int
    name: str
    description: str


_RULES: list[RegisteredRule] = []


def rule(fn: RuleFn | None = None, *, order: int = 100, name: str | None = None):
    """Register a rule. Use bare `@rule` or `@rule(order=10, name=...)`.
    `order` controls run order (lower first); description comes from the docstring."""
    def wrap(f: RuleFn) -> RuleFn:
        _RULES.append(RegisteredRule(
            fn=f,
            order=order,
            name=name or getattr(f, "__name__", "rule"),
            description=(f.__doc__ or "").strip(),
        ))
        return f
    return wrap(fn) if fn is not None else wrap


def registered_rules() -> list[RegisteredRule]:
    return sorted(_RULES, key=lambda r: r.order)


def available_rules() -> list[dict[str, str]]:
    """Name + description for every registered rule, in run order — for the UI's
    optional-rule toggles (the names are what `convert(excluded_rules=...)` accepts)."""
    return [{"name": r.name, "description": r.description} for r in registered_rules()]
