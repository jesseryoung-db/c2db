import sqlglot.expressions as exp


def format_sql(tree: exp.Expression, dialect: str) -> str:
    return tree.sql(dialect=dialect, pretty=True)
