"""Simple natural-language Q&A over stored datasets."""

from __future__ import annotations

import re
from typing import Any, Optional

from app.models.dataset import Dataset


class TalkToDataService:
    def ask(self, dataset: Dataset, message: str) -> dict[str, Any]:
        message = message.strip()
        lower = message.lower()

        if not message:
            return self._help_response(dataset)

        if any(w in lower for w in ("how many tables", "list tables", "what tables")):
            return self._tables_response(dataset)

        row_match = re.search(r"how many rows?(?:\s+in\s+(?:the\s+)?(\w+))?", lower)
        if row_match:
            table = row_match.group(1)
            if table:
                return self._row_count_response(dataset, table)
            return self._all_row_counts(dataset)

        show_match = re.search(
            r"(?:show|preview|display|sample)(?:\s+me)?(?:\s+data from)?(?:\s+the)?(?:\s+table)?\s+(\w+)",
            lower,
        )
        if show_match:
            return self._sample_response(dataset, show_match.group(1))

        col_match = re.search(r"(?:columns|fields|schema)(?:\s+in|\s+of|\s+for)?(?:\s+the)?(?:\s+table)?\s+(\w+)", lower)
        if col_match:
            return self._columns_response(dataset, col_match.group(1))

        if "download" in lower or "export" in lower:
            return {
                "answer": "You can download this dataset as CSV or ZIP from the Data Generation tab using the export buttons.",
                "type": "info",
            }

        if "feedback" in lower or "history" in lower:
            history = dataset.metadata.feedback_history
            if not history:
                return {"answer": "No modifications have been applied to this dataset yet.", "type": "info"}
            return {
                "answer": "Modification history:\n" + "\n".join(f"- {h}" for h in history),
                "type": "history",
            }

        return self._generic_response(dataset, message)

    def _help_response(self, dataset: Dataset) -> dict[str, Any]:
        return {
            "answer": (
                f"You're exploring **{dataset.metadata.name}** with "
                f"{len(dataset.metadata.table_names)} tables.\n\n"
                "Try asking:\n"
                "- List tables\n"
                "- How many rows in Customers\n"
                "- Show me Orders\n"
                "- Columns in Products"
            ),
            "type": "help",
        }

    def _tables_response(self, dataset: Dataset) -> dict[str, Any]:
        lines = [
            f"- **{name}** ({dataset.metadata.row_counts.get(name, 0)} rows)"
            for name in dataset.metadata.table_names
        ]
        return {"answer": "Tables in this dataset:\n" + "\n".join(lines), "type": "tables"}

    def _row_count_response(self, dataset: Dataset, table_name: str) -> dict[str, Any]:
        table = self._find_table(dataset, table_name)
        if not table:
            return {"answer": f"Table '{table_name}' not found.", "type": "error"}
        return {
            "answer": f"**{table.table_name}** has **{len(table.rows)}** rows.",
            "type": "count",
            "data": {"table": table.table_name, "count": len(table.rows)},
        }

    def _all_row_counts(self, dataset: Dataset) -> dict[str, Any]:
        lines = [f"- {n}: {c} rows" for n, c in dataset.metadata.row_counts.items()]
        return {"answer": "Row counts:\n" + "\n".join(lines), "type": "counts"}

    def _sample_response(self, dataset: Dataset, table_name: str) -> dict[str, Any]:
        table = self._find_table(dataset, table_name)
        if not table:
            return {"answer": f"Table '{table_name}' not found.", "type": "error"}
        sample = table.rows[:5]
        return {
            "answer": f"Sample from **{table.table_name}** (first {len(sample)} rows):",
            "type": "sample",
            "data": {"table": table.table_name, "rows": sample, "columns": table.columns},
        }

    def _columns_response(self, dataset: Dataset, table_name: str) -> dict[str, Any]:
        table = self._find_table(dataset, table_name)
        if not table:
            return {"answer": f"Table '{table_name}' not found.", "type": "error"}
        cols = ", ".join(f"`{c}`" for c in table.columns)
        return {
            "answer": f"Columns in **{table.table_name}**: {cols}",
            "type": "schema",
            "data": {"table": table.table_name, "columns": table.columns},
        }

    def _generic_response(self, dataset: Dataset, message: str) -> dict[str, Any]:
        return {
            "answer": (
                f"I found dataset **{dataset.metadata.name}** with tables: "
                f"{', '.join(dataset.metadata.table_names)}.\n\n"
                f"Your question: \"{message}\"\n\n"
                "I can help with: listing tables, row counts, column info, and data previews. "
                "Try rephrasing your question using those keywords."
            ),
            "type": "generic",
        }

    @staticmethod
    def _find_table(dataset: Dataset, name: str):
        for table_name, table in dataset.tables.items():
            if table_name.lower() == name.lower():
                return table
        return None
