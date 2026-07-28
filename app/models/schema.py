from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class ColumnType(str, Enum):
    INTEGER = "integer"
    BIGINT = "bigint"
    SMALLINT = "smallint"
    SERIAL = "serial"
    BIGSERIAL = "bigserial"
    DECIMAL = "decimal"
    NUMERIC = "numeric"
    FLOAT = "float"
    DOUBLE = "double"
    REAL = "real"
    VARCHAR = "varchar"
    CHAR = "char"
    TEXT = "text"
    BOOLEAN = "boolean"
    DATE = "date"
    TIME = "time"
    TIMESTAMP = "timestamp"
    TIMESTAMPTZ = "timestamptz"
    DATETIME = "datetime"
    ENUM = "enum"
    UUID = "uuid"
    JSON = "json"
    JSONB = "jsonb"
    BYTEA = "bytea"
    UNKNOWN = "unknown"


class ColumnDef(BaseModel):
    name: str
    data_type: ColumnType
    raw_type: str
    nullable: bool = True
    primary_key: bool = False
    unique: bool = False
    auto_increment: bool = False
    default: Optional[str] = None
    max_length: Optional[int] = None
    precision: Optional[int] = None
    scale: Optional[int] = None
    check_constraint: Optional[str] = None
    enum_values: list[str] = Field(default_factory=list)


class ForeignKeyDef(BaseModel):
    column: str
    ref_table: str
    ref_column: str
    on_delete: Optional[str] = None
    on_update: Optional[str] = None


class TableDef(BaseModel):
    name: str
    columns: list[ColumnDef] = Field(default_factory=list)
    primary_keys: list[str] = Field(default_factory=list)
    foreign_keys: list[ForeignKeyDef] = Field(default_factory=list)
    unique_constraints: list[list[str]] = Field(default_factory=list)

    def get_column(self, name: str) -> Optional[ColumnDef]:
        for col in self.columns:
            if col.name.lower() == name.lower():
                return col
        return None

    @property
    def pk_columns(self) -> list[ColumnDef]:
        return [c for c in self.columns if c.primary_key or c.name in self.primary_keys]


class SchemaDef(BaseModel):
    tables: list[TableDef] = Field(default_factory=list)

    def get_table(self, name: str) -> Optional[TableDef]:
        for table in self.tables:
            if table.name.lower() == name.lower():
                return table
        return None

    def table_names(self) -> list[str]:
        return [t.name for t in self.tables]

    def generation_order(self) -> list[str]:
        """Topological sort: parent tables before child tables (FK dependencies)."""
        deps: dict[str, set[str]] = {t.name: set() for t in self.tables}
        for table in self.tables:
            for fk in table.foreign_keys:
                if fk.ref_table.lower() != table.name.lower():
                    deps[table.name].add(fk.ref_table)

        order: list[str] = []
        visited: set[str] = set()
        temp: set[str] = set()

        def visit(name: str) -> None:
            if name in temp:
                return
            if name in visited:
                return
            temp.add(name)
            for dep in deps.get(name, set()):
                if self.get_table(dep):
                    visit(dep)
            temp.discard(name)
            visited.add(name)
            order.append(name)

        for table in self.tables:
            visit(table.name)

        return order
