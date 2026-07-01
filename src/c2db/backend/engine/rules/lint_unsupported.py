import sqlglot.expressions as exp

from . import TARGET_DIALECT
from .registry import rule

# Teradata's legacy ordered-analytical functions have no Databricks equivalent —
# sqlglot can't transpile them, so they pass through verbatim (as unknown
# functions) and fail at the warehouse. Each must be rewritten as a windowed
# aggregate, e.g. CSUM(x, k) -> SUM(x) OVER (ORDER BY k ROWS UNBOUNDED PRECEDING).
_TERADATA_OLAP = {"CSUM", "MSUM", "MAVG", "MDIFF", "MLINREG", "QUANTILE"}


@rule(order=90)
def lint_unsupported(tree: exp.Expression, source_dialect: str) -> tuple[exp.Expression, list[str], list[str]]:
    """Flag source constructs with no safe Databricks equivalent (e.g. ROWNUM) for human or AI review."""
    warnings: list[str] = []
    for node in tree.walk():
        if isinstance(node, exp.Command):
            warnings.append(
                f"Unrecognized statement passed through verbatim — review manually: {node.sql(dialect=TARGET_DIALECT)}"
            )
        elif isinstance(node, exp.Column) and node.name.lower() == "rownum":
            warnings.append(
                "`ROWNUM` has no Databricks equivalent — use LIMIT for row caps, or "
                "ROW_NUMBER() OVER (...) for per-group numbering."
            )
        elif isinstance(node, exp.Anonymous) and node.name.upper() in _TERADATA_OLAP:
            fn = node.name.upper()
            warnings.append(
                f"`{fn}` is a Teradata ordered-analytical function with no Databricks "
                "equivalent — rewrite it as a windowed aggregate, e.g. "
                "SUM(...) OVER (ORDER BY ... ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)."
            )

    # De-dupe while preserving order (a construct can appear several times).
    return tree, [], list(dict.fromkeys(warnings))
