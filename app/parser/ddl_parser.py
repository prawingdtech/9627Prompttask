"""SQL DDL parser: extracts tables, columns, types, and constraints from CREATE TABLE statements."""

from __future__ import annotations

import re
from typing import Optional

import sqlparse
from sqlparse.sql import Identifier, IdentifierList
from sqlparse.tokens import Keyword

from app.models.schema import (
    ColumnDef,
    ColumnType,
    ForeignKeyDef,
    SchemaDef,
    TableDef,
)

# Maps normalized SQL type names to ColumnType enum
_TYPE_MAP: dict[str, ColumnType] = {
    "int": ColumnType.INTEGER,
    "integer": ColumnType.INTEGER,
    "bigint": ColumnType.BIGINT,
    "smallint": ColumnType.SMALLINT,
    "serial": ColumnType.SERIAL,
    "bigserial": ColumnType.BIGSERIAL,
    "decimal": ColumnType.DECIMAL,
    "numeric": ColumnType.NUMERIC,
    "float": ColumnType.FLOAT,
    "double": ColumnType.DOUBLE,
    "double precision": ColumnType.DOUBLE,
    "real": ColumnType.REAL,
    "varchar": ColumnType.VARCHAR,
    "character varying": ColumnType.VARCHAR,
    "char": ColumnType.CHAR,
    "character": ColumnType.CHAR,
    "text": ColumnType.TEXT,
    "boolean": ColumnType.BOOLEAN,
    "bool": ColumnType.BOOLEAN,
    "date": ColumnType.DATE,
    "time": ColumnType.TIME,
    "timestamp": ColumnType.TIMESTAMP,
    "timestamptz": ColumnType.TIMESTAMPTZ,
    "timestamp with time zone": ColumnType.TIMESTAMPTZ,
    "timestamp without time zone": ColumnType.TIMESTAMP,
    "datetime": ColumnType.DATETIME,
    "uuid": ColumnType.UUID,
    "json": ColumnType.JSON,
    "jsonb": ColumnType.JSONB,
    "bytea": ColumnType.BYTEA,
}

_CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?"
    r"(?:[`\"']?(\w+)[`\"']?\.)?"
    r"[`\"']?(\w+)[`\"']?\s*\(",
    re.IGNORECASE,
)

_INLINE_FK_RE = re.compile(
    r"REFERENCES\s+[`\"']?(\w+)[`\"']?\s*"
    r"(?:\(\s*[`\"']?(\w+)[`\"']?\s*\))?",
    re.IGNORECASE,
)

_FK_RE = re.compile(
    r"FOREIGN\s+KEY\s*\(\s*[`\"']?(\w+)[`\"']?\s*\)\s*"
    r"REFERENCES\s+[`\"']?(\w+)[`\"']?\s*"
    r"(?:\(\s*[`\"']?(\w+)[`\"']?\s*\))?",
    re.IGNORECASE,
)

_PK_INLINE_RE = re.compile(r"PRIMARY\s+KEY", re.IGNORECASE)
_UNIQUE_RE = re.compile(r"UNIQUE", re.IGNORECASE)
_NOT_NULL_RE = re.compile(r"NOT\s+NULL", re.IGNORECASE)
_DEFAULT_RE = re.compile(r"DEFAULT\s+(.+?)(?:,|\s*$)", re.IGNORECASE)
_AUTO_INCREMENT_RE = re.compile(r"(?:AUTO_INCREMENT|AUTOINCREMENT|SERIAL|BIGSERIAL)", re.IGNORECASE)
_TABLE_PK_RE = re.compile(
    r"PRIMARY\s+KEY\s*\(\s*([^)]+)\s*\)",
    re.IGNORECASE,
)
_TABLE_UNIQUE_RE = re.compile(
    r"UNIQUE\s*(?:KEY|CONSTRAINT\s+\w+)?\s*\(\s*([^)]+)\s*\)",
    re.IGNORECASE,
)
_CHECK_RE = re.compile(r"CHECK\s*\(([^)]+)\)", re.IGNORECASE)
_ENUM_RE = re.compile(r"ENUM\s*\(([^)]+)\)", re.IGNORECASE)
_ALTER_FK_RE = re.compile(
    r"ALTER\s+TABLE\s+[`\"']?(\w+)[`\"']?\s+"
    r"ADD\s+(?:CONSTRAINT\s+\w+\s+)?FOREIGN\s+KEY\s*\(\s*[`\"']?(\w+)[`\"']?\s*\)\s*"
    r"REFERENCES\s+[`\"']?(\w+)[`\"']?\s*"
    r"(?:\(\s*[`\"']?(\w+)[`\"']?\s*\))?",
    re.IGNORECASE,
)


def parse_ddl(ddl: str) -> SchemaDef:
    """Parse one or more CREATE TABLE statements into a SchemaDef."""
    ddl = _strip_sql_comments(ddl)
    statements = sqlparse.split(ddl)
    tables: list[TableDef] = []

    for stmt in statements:
        stmt = stmt.strip()
        if not stmt:
            continue
        normalized = re.sub(r"\s+", " ", stmt, flags=re.MULTILINE).strip()
        if "CREATE TABLE" not in normalized.upper():
            continue
        table = _parse_create_table(normalized)
        if table:
            tables.append(table)

    if len(tables) > 10:
        raise ValueError(f"Schema contains {len(tables)} tables; maximum supported is 10.")

    schema = SchemaDef(tables=tables)
    _apply_alter_statements(ddl, schema)
    return schema


def _apply_alter_statements(ddl: str, schema: SchemaDef) -> None:
    ddl = _strip_sql_comments(ddl)
    for stmt in sqlparse.split(ddl):
        stmt = stmt.strip()
        if not stmt.upper().startswith("ALTER TABLE"):
            continue
        match = _ALTER_FK_RE.search(stmt)
        if not match:
            continue
        table_name, column, ref_table, ref_column = match.groups()
        table = schema.get_table(table_name)
        if not table:
            continue
        table.foreign_keys.append(
            ForeignKeyDef(
                column=column,
                ref_table=ref_table,
                ref_column=ref_column or "id",
            )
        )


def _strip_sql_comments(ddl: str) -> str:
    """Remove SQL line comments so they don't block CREATE TABLE detection."""
    lines = []
    for line in ddl.splitlines():
        stripped = re.sub(r"--.*$", "", line)
        lines.append(stripped)
    return "\n".join(lines)


def _parse_create_table(stmt: str) -> Optional[TableDef]:
    match = _CREATE_TABLE_RE.search(stmt)
    if not match:
        return None

    table_name = match.group(2)
    open_paren = stmt.index("(", match.end() - 1)
    body = _extract_paren_body(stmt, open_paren)
    if body is None:
        return None

    columns: list[ColumnDef] = []
    foreign_keys: list[ForeignKeyDef] = []
    primary_keys: list[str] = []
    unique_constraints: list[list[str]] = []

    for part in _split_definitions(body):
        part = part.strip()
        if not part:
            continue

        fk_match = _FK_RE.search(part)
        if fk_match:
            foreign_keys.append(
                ForeignKeyDef(
                    column=fk_match.group(1),
                    ref_table=fk_match.group(2),
                    ref_column=fk_match.group(3) or "id",
                )
            )
            continue

        pk_table_match = _TABLE_PK_RE.search(part)
        if pk_table_match:
            primary_keys.extend(_split_column_list(pk_table_match.group(1)))
            continue

        unique_table_match = _TABLE_UNIQUE_RE.search(part)
        if unique_table_match:
            unique_constraints.append(_split_column_list(unique_table_match.group(1)))
            continue

        if part.upper().startswith(("CONSTRAINT ", "INDEX ", "KEY ")):
            continue

        col = _parse_column_definition(part)
        if col:
            inline_fk = _INLINE_FK_RE.search(part)
            if inline_fk:
                foreign_keys.append(
                    ForeignKeyDef(
                        column=col.name,
                        ref_table=inline_fk.group(1),
                        ref_column=inline_fk.group(2) or "id",
                    )
                )
            columns.append(col)

    for col in columns:
        if col.primary_key and col.name not in primary_keys:
            primary_keys.append(col.name)
        if col.unique:
            unique_constraints.append([col.name])

    return TableDef(
        name=table_name,
        columns=columns,
        primary_keys=primary_keys,
        foreign_keys=foreign_keys,
        unique_constraints=unique_constraints,
    )


def _parse_column_definition(part: str) -> Optional[ColumnDef]:
    col_match = re.match(r"^[`\"']?(\w+)[`\"']?\s+(.+)$", part.strip(), re.IGNORECASE)
    if not col_match:
        return None

    col_name = col_match.group(1)
    rest = col_match.group(2).strip()

    type_match = re.match(
        r"([\w\s]+(?:\([^)]+\))?)",
        rest,
        re.IGNORECASE,
    )
    if not type_match:
        return None

    raw_type = type_match.group(1).strip()
    type_part = raw_type

    enum_values: list[str] = []
    enum_match = _ENUM_RE.search(part)
    if enum_match:
        enum_values = [
            v.strip().strip("'\"")
            for v in enum_match.group(1).split(",")
            if v.strip()
        ]

    data_type, max_length, precision, scale = _resolve_type(raw_type, type_part, enum_values)

    nullable = not bool(_NOT_NULL_RE.search(part))
    primary_key = bool(_PK_INLINE_RE.search(part))
    unique = bool(_UNIQUE_RE.search(part))
    auto_increment = bool(_AUTO_INCREMENT_RE.search(part)) or data_type in (
        ColumnType.SERIAL,
        ColumnType.BIGSERIAL,
    )

    default_match = _DEFAULT_RE.search(part)
    default_val = default_match.group(1).strip().rstrip(",") if default_match else None

    check_match = _CHECK_RE.search(part)
    check_constraint = check_match.group(1).strip() if check_match else None

    if primary_key or auto_increment:
        nullable = False

    return ColumnDef(
        name=col_name,
        data_type=data_type,
        raw_type=raw_type,
        nullable=nullable,
        primary_key=primary_key,
        unique=unique or primary_key,
        auto_increment=auto_increment,
        default=default_val,
        max_length=max_length,
        precision=precision,
        scale=scale,
        check_constraint=check_constraint,
        enum_values=enum_values,
    )


def _resolve_type(
    raw_type: str, type_part: str, enum_values: Optional[list[str]] = None
) -> tuple[ColumnType, Optional[int], Optional[int], Optional[int]]:
    if enum_values:
        return ColumnType.ENUM, None, None, None

    normalized = raw_type.lower().strip('`"\'')

    max_length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None

    paren_match = re.search(r"\(([^)]+)\)", type_part)
    if paren_match:
        params = [p.strip() for p in paren_match.group(1).split(",")]
        if len(params) == 1 and params[0].isdigit():
            max_length = int(params[0])
        elif len(params) == 2:
            precision = int(params[0]) if params[0].isdigit() else None
            scale = int(params[1]) if params[1].isdigit() else None

    for key, col_type in _TYPE_MAP.items():
        if normalized == key or normalized.startswith(key + "("):
            if col_type == ColumnType.VARCHAR and max_length is None:
                max_length = 255
            return col_type, max_length, precision, scale

    return ColumnType.UNKNOWN, max_length, precision, scale


def _extract_paren_body(stmt: str, open_paren: int) -> Optional[str]:
    depth = 0
    start = open_paren + 1
    for i in range(open_paren, len(stmt)):
        if stmt[i] == "(":
            depth += 1
        elif stmt[i] == ")":
            depth -= 1
            if depth == 0:
                return stmt[start:i]
    return None


def _split_definitions(body: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    depth = 0

    for char in body:
        if char == "(":
            depth += 1
            current.append(char)
        elif char == ")":
            depth -= 1
            current.append(char)
        elif char == "," and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)

    if current:
        parts.append("".join(current))

    return parts


def _split_column_list(raw: str) -> list[str]:
    return [c.strip().strip('`"\'') for c in raw.split(",") if c.strip()]
