"""Core data generation engine with FK integrity and configurable row counts."""

from __future__ import annotations

import random
from typing import Any, Optional

from faker import Faker

from app.generator.type_handlers import TypeHandlerRegistry
from app.models.dataset import Dataset, DatasetMetadata, GenerationConfig, TableData
from app.models.schema import ColumnDef, SchemaDef, TableDef
from app.parser.ddl_parser import parse_ddl


class DataGenerator:
    """Generates synthetic table data from a parsed DDL schema."""

    def __init__(self, config: Optional[GenerationConfig] = None) -> None:
        self.config = config or GenerationConfig()
        self.faker = Faker(self.config.locale)
        if self.config.seed is not None:
            Faker.seed(self.config.seed)
            random.seed(self.config.seed)
        null_prob = self._temperature_null_probability()
        self.handlers = TypeHandlerRegistry(self.faker, null_prob)

    def _temperature_null_probability(self) -> float:
        """Higher temperature increases randomness including nulls and value variety."""
        base = self.config.null_probability
        temp = self.config.temperature
        return min(1.0, base * (0.5 + temp))

    def generate(
        self,
        ddl: str,
        name: str = "Untitled Dataset",
        instructions: Optional[str] = None,
    ) -> Dataset:
        schema = parse_ddl(ddl)
        if not schema.tables:
            raise ValueError("No tables found in DDL schema.")

        if instructions:
            self._apply_instructions(instructions)

        generated: dict[str, TableData] = {}
        pk_pools: dict[str, list[Any]] = {}

        for table_name in schema.generation_order():
            table = schema.get_table(table_name)
            if not table:
                continue
            rows, pk_values = self._generate_table(table, schema, pk_pools)
            generated[table_name] = TableData(
                table_name=table_name,
                columns=[c.name for c in table.columns],
                rows=rows,
            )
            pk_pools[table_name] = pk_values

        metadata = DatasetMetadata(
            name=name,
            ddl=ddl,
            config=self.config,
            table_names=list(generated.keys()),
            row_counts={name: len(data.rows) for name, data in generated.items()},
        )

        return Dataset(metadata=metadata, tables=generated)

    def _generate_table(
        self,
        table: TableDef,
        schema: SchemaDef,
        pk_pools: dict[str, list[Any]],
    ) -> tuple[list[dict[str, Any]], list[Any]]:
        rows: list[dict[str, Any]] = []
        pk_values: list[Any] = []
        pk_cols = table.primary_keys or [c.name for c in table.pk_columns]
        is_composite_pk = len(pk_cols) > 1

        seen_unique: dict[str, set[Any]] = {}
        for constraint in table.unique_constraints:
            for col_name in constraint:
                seen_unique[col_name] = set()

        for i in range(self.config.rows_per_table):
            row: dict[str, Any] = {}
            context: dict[str, Any] = {"table": table.name, "row_index": i}

            for col in table.columns:
                if col.name in pk_cols and not is_composite_pk and (col.auto_increment or col.primary_key):
                    value = i + 1
                elif self._is_fk_column(table, col):
                    value = self._resolve_foreign_key(table, col, pk_pools)
                else:
                    value = self._generate_unique_value(col, i, context, seen_unique)

                row[col.name] = value

            if is_composite_pk:
                pk_tuple = tuple(row[c] for c in pk_cols)
                pk_values.append(pk_tuple)
            elif pk_cols:
                pk_values.append(row[pk_cols[0]])

            rows.append(row)

        return rows, pk_values

    def _generate_unique_value(
        self,
        col: ColumnDef,
        row_index: int,
        context: dict[str, Any],
        seen_unique: dict[str, set[Any]],
    ) -> Any:
        if col.name not in seen_unique and not col.unique:
            return self.handlers.generate(col, row_index, context)

        max_attempts = 100
        for attempt in range(max_attempts):
            value = self.handlers.generate(col, row_index + attempt * 1000, context)
            if value is None:
                return None
            if col.name in seen_unique:
                if value not in seen_unique[col.name]:
                    seen_unique[col.name].add(value)
                    return value
            elif col.unique:
                return value
        return self.handlers.generate(col, row_index, context)

    def _is_fk_column(self, table: TableDef, col: ColumnDef) -> bool:
        return any(fk.column.lower() == col.name.lower() for fk in table.foreign_keys)

    def _resolve_foreign_key(
        self,
        table: TableDef,
        col: ColumnDef,
        pk_pools: dict[str, list[Any]],
    ) -> Any:
        fk = next(fk for fk in table.foreign_keys if fk.column.lower() == col.name.lower())
        pool = self._get_pk_pool(pk_pools, fk.ref_table)

        if not pool:
            if col.nullable and random.random() < self.config.null_probability:
                return None
            return 1

        if col.nullable and random.random() < self.config.null_probability * 0.5:
            return None

        return random.choice(pool)

    @staticmethod
    def _get_pk_pool(pk_pools: dict[str, list[Any]], ref_table: str) -> list[Any]:
        if ref_table in pk_pools:
            return pk_pools[ref_table]
        for name, pool in pk_pools.items():
            if name.lower() == ref_table.lower():
                return pool
        return []

    def _apply_instructions(self, instructions: str) -> None:
        """Adjust generation config based on natural-language instructions."""
        lower = instructions.lower()

        import re

        row_match = re.search(r"(\d+)\s*rows?", lower)
        if row_match:
            self.config.rows_per_table = int(row_match.group(1))

        if "no null" in lower or "without null" in lower:
            self.config.null_probability = 0.0
        elif "more null" in lower or "nullable" in lower:
            self.config.null_probability = 0.15

        seed_match = re.search(r"seed\s*[=:]?\s*(\d+)", lower)
        if seed_match:
            seed = int(seed_match.group(1))
            self.config.seed = seed
            Faker.seed(seed)
            random.seed(seed)

        locale_match = re.search(r"locale\s*[=:]?\s*(\w+)", lower)
        if locale_match:
            locale = locale_match.group(1)
            self.config.locale = locale
            self.faker = Faker(locale)
            self.handlers = TypeHandlerRegistry(self.faker, self.config.null_probability)
