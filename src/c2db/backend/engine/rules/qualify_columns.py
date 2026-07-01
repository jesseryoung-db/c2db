import sqlglot.expressions as exp
from sqlglot.optimizer.qualify import qualify

from . import TARGET_DIALECT
from .registry import rule


def _unqualified_columns(tree: exp.Expression) -> int:
    return sum(1 for c in tree.find_all(exp.Column) if not c.table)


def _stars(tree: exp.Expression) -> int:
    return sum(1 for _ in tree.find_all(exp.Star))


@rule(order=20)
def qualify_columns(tree: exp.Expression, source_dialect: str) -> tuple[exp.Expression, list[str], list[str]]:
    """Attach each column to its source table so references are unambiguous on Databricks."""
    # Count meaningful work — columns that gain a table qualifier and stars that
    # get expanded — rather than any string diff, so cosmetic normalization
    # (e.g. added AS aliases) doesn't get reported as a change.
    before_unqualified = _unqualified_columns(tree)
    before_stars = _stars(tree)

    qualified = qualify(
        tree,
        dialect=TARGET_DIALECT,
        validate_qualify_columns=False,
        quote_identifiers=False,
    )

    newly_qualified = before_unqualified - _unqualified_columns(qualified)
    expanded_stars = before_stars - _stars(qualified)

    messages: list[str] = []
    if newly_qualified > 0:
        noun = "reference" if newly_qualified == 1 else "references"
        messages.append(f"qualified {newly_qualified} column {noun} with their source table")
    if expanded_stars > 0:
        messages.append("expanded * into explicit columns")

    return qualified, messages, []
