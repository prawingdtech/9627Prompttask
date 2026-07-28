"""Apply textual user feedback to modify generated datasets."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from app.models.dataset import Dataset


class FeedbackModifier:
    """
    Interprets natural-language feedback and applies transformations to dataset rows.
    Supports common patterns; extensible for LLM-backed interpretation in later phases.
    """

    def apply(self, dataset: Dataset, feedback: str, table_name: Optional[str] = None) -> Dataset:
        feedback = feedback.strip()
        if not feedback:
            return dataset

        target_tables = self._filter_tables(dataset, table_name)
        scoped = Dataset(metadata=dataset.metadata, tables=target_tables)

        lower = feedback.lower()
        handlers: list[tuple[Callable[[str], bool], Callable[[Dataset, str], None]]] = [
            (self._match_set_column, self._apply_set_column),
            (self._match_replace, self._apply_replace),
            (self._match_nullify, self._apply_nullify),
            (self._match_filter_delete, self._apply_filter_delete),
            (self._match_increase, self._apply_increase),
            (self._match_decrease, self._apply_decrease),
            (self._match_randomize, self._apply_randomize),
            (self._match_duplicate_rows, self._apply_duplicate_rows),
            (self._match_cap_rows, self._apply_cap_rows),
        ]

        applied = False
        for matcher, handler in handlers:
            if matcher(lower):
                handler(scoped, feedback)
                applied = True
                break

        if not applied:
            self._apply_generic_status_feedback(scoped, feedback)

        for name, table in scoped.tables.items():
            dataset.tables[name] = table

        label = f"[{table_name}] {feedback}" if table_name else feedback
        dataset.metadata.feedback_history.append(label)
        dataset.metadata.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        dataset.metadata.row_counts = {
            name: len(table.rows) for name, table in dataset.tables.items()
        }
        return dataset

    @staticmethod
    def _filter_tables(dataset: Dataset, table_name: Optional[str]) -> dict:
        if not table_name:
            return dict(dataset.tables)
        for name, table in dataset.tables.items():
            if name.lower() == table_name.lower():
                return {name: table}
        raise ValueError(f"Table '{table_name}' not found in dataset.")

    def _match_set_column(self, lower: str) -> bool:
        return bool(
            re.search(
                r"(set|change|update|make)\s+.+\s+(to|=)\s+",
                lower,
            )
        )

    def _apply_set_column(self, dataset: Dataset, feedback: str) -> None:
        patterns = [
            r"(?:set|change|update|make)\s+(?:all\s+)?(?:the\s+)?(\w+)\s+(?:column\s+)?(?:to|=)\s+['\"]?([^'\"]+)['\"]?",
            r"(?:set|change|update|make)\s+(?:all\s+)?(\w+)\s+in\s+(\w+)\s+(?:to|=)\s+['\"]?([^'\"]+)['\"]?",
        ]

        for pattern in patterns:
            match = re.search(pattern, feedback, re.IGNORECASE)
            if not match:
                continue

            groups = match.groups()
            if len(groups) == 2:
                col_name, value = groups
                table_filter = None
            else:
                col_name, table_filter, value = groups

            value = self._coerce_value(value.strip())
            for table_name, table in dataset.tables.items():
                if table_filter and table_name.lower() != table_filter.lower():
                    continue
                if col_name not in table.columns and col_name.lower() not in [c.lower() for c in table.columns]:
                    continue
                actual_col = self._resolve_column(table.columns, col_name)
                for row in table.rows:
                    row[actual_col] = value
            return

    def _match_replace(self, lower: str) -> bool:
        return "replace" in lower or "substitute" in lower

    def _apply_replace(self, dataset: Dataset, feedback: str) -> None:
        match = re.search(
            r"replace\s+['\"]?([^'\"]+)['\"]?\s+with\s+['\"]?([^'\"]+)['\"]?"
            r"(?:\s+in\s+(?:the\s+)?(\w+)\s+(?:column|table))?",
            feedback,
            re.IGNORECASE,
        )
        if not match:
            return

        old_val, new_val, target = match.groups()
        for table in dataset.tables.values():
            for row in table.rows:
                for key, val in list(row.items()):
                    if target and key.lower() != target.lower():
                        continue
                    if isinstance(val, str) and old_val in val:
                        row[key] = val.replace(old_val, new_val)

    def _match_nullify(self, lower: str) -> bool:
        return "null" in lower and any(w in lower for w in ("set", "make", "clear"))

    def _apply_nullify(self, dataset: Dataset, feedback: str) -> None:
        match = re.search(
            r"(?:set|make|clear)\s+(?:all\s+)?(\w+)\s+(?:values?\s+)?(?:to\s+)?null",
            feedback,
            re.IGNORECASE,
        )
        if not match:
            return
        col_name = match.group(1)
        for table in dataset.tables.values():
            actual_col = self._resolve_column(table.columns, col_name)
            if actual_col:
                for row in table.rows:
                    row[actual_col] = None

    def _match_filter_delete(self, lower: str) -> bool:
        return any(w in lower for w in ("delete", "remove", "drop")) and "row" in lower

    def _apply_filter_delete(self, dataset: Dataset, feedback: str) -> None:
        match = re.search(
            r"(?:delete|remove|drop)\s+rows?\s+where\s+(\w+)\s*(=|>|<|>=|<=|!=)\s*['\"]?([^'\"]+)['\"]?",
            feedback,
            re.IGNORECASE,
        )
        if not match:
            return

        col_name, op, value = match.groups()
        value = self._coerce_value(value.strip())

        for table in dataset.tables.values():
            actual_col = self._resolve_column(table.columns, col_name)
            if not actual_col:
                continue
            table.rows = [
                row for row in table.rows
                if not self._compare(row.get(actual_col), op, value)
            ]

    def _match_increase(self, lower: str) -> bool:
        return "increase" in lower or "raise" in lower

    def _apply_increase(self, dataset: Dataset, feedback: str) -> None:
        match = re.search(
            r"(?:increase|raise)\s+(\w+)\s+by\s+(\d+(?:\.\d+)?)\s*(%|percent)?",
            feedback,
            re.IGNORECASE,
        )
        if not match:
            return

        col_name, amount, is_pct = match.groups()
        amount = float(amount)
        for table in dataset.tables.values():
            actual_col = self._resolve_column(table.columns, col_name)
            if not actual_col:
                continue
            for row in table.rows:
                val = row.get(actual_col)
                if isinstance(val, (int, float)):
                    if is_pct:
                        row[actual_col] = round(val * (1 + amount / 100), 2)
                    else:
                        row[actual_col] = val + amount

    def _match_decrease(self, lower: str) -> bool:
        return "decrease" in lower or "reduce" in lower or "lower" in lower

    def _apply_decrease(self, dataset: Dataset, feedback: str) -> None:
        match = re.search(
            r"(?:decrease|reduce|lower)\s+(\w+)\s+by\s+(\d+(?:\.\d+)?)\s*(%|percent)?",
            feedback,
            re.IGNORECASE,
        )
        if not match:
            return

        col_name, amount, is_pct = match.groups()
        amount = float(amount)
        for table in dataset.tables.values():
            actual_col = self._resolve_column(table.columns, col_name)
            if not actual_col:
                continue
            for row in table.rows:
                val = row.get(actual_col)
                if isinstance(val, (int, float)):
                    if is_pct:
                        row[actual_col] = round(val * (1 - amount / 100), 2)
                    else:
                        row[actual_col] = max(0, val - amount)

    def _match_randomize(self, lower: str) -> bool:
        return "randomize" in lower or "random" in lower

    def _apply_randomize(self, dataset: Dataset, feedback: str) -> None:
        import random

        match = re.search(r"randomize\s+(?:the\s+)?(\w+)", feedback, re.IGNORECASE)
        if not match:
            return

        col_name = match.group(1)
        for table in dataset.tables.values():
            actual_col = self._resolve_column(table.columns, col_name)
            if not actual_col:
                continue
            values = [row[actual_col] for row in table.rows if row.get(actual_col) is not None]
            if values:
                random.shuffle(values)
                idx = 0
                for row in table.rows:
                    if row.get(actual_col) is not None:
                        row[actual_col] = values[idx % len(values)]
                        idx += 1

    def _match_duplicate_rows(self, lower: str) -> bool:
        return "duplicate" in lower

    def _apply_duplicate_rows(self, dataset: Dataset, feedback: str) -> None:
        match = re.search(
            r"duplicate\s+(?:rows?\s+)?(?:in\s+)?(\w+)?",
            feedback,
            re.IGNORECASE,
        )
        count_match = re.search(r"(\d+)\s+times?", feedback, re.IGNORECASE)
        times = int(count_match.group(1)) if count_match else 1
        table_name = match.group(1) if match and match.group(1) else None

        targets = (
            [dataset.tables[table_name]]
            if table_name and table_name in dataset.tables
            else list(dataset.tables.values())
        )
        for table in targets:
            copies = [dict(row) for row in table.rows for _ in range(times)]
            table.rows.extend(copies)

    def _match_cap_rows(self, lower: str) -> bool:
        return "limit" in lower or "cap" in lower or "only keep" in lower

    def _apply_cap_rows(self, dataset: Dataset, feedback: str) -> None:
        match = re.search(r"(?:limit|cap|only keep)\s+(?:to\s+)?(\d+)\s+rows?", feedback, re.IGNORECASE)
        if not match:
            return
        cap = int(match.group(1))
        for table in dataset.tables.values():
            table.rows = table.rows[:cap]

    def _apply_generic_status_feedback(self, dataset: Dataset, feedback: str) -> None:
        """Handle domain-specific feedback like 'make all users active'."""
        lower = feedback.lower()
        if "active" in lower and any(w in lower for w in ("make", "set", "all")):
            for table in dataset.tables.values():
                for col in table.columns:
                    if "status" in col.lower() or "active" in col.lower():
                        for row in table.rows:
                            if "status" in col.lower():
                                row[col] = "active"
                            elif "active" in col.lower() or col.lower().startswith("is_"):
                                row[col] = True

    @staticmethod
    def _resolve_column(columns: list[str], name: str) -> Optional[str]:
        for col in columns:
            if col.lower() == name.lower():
                return col
        return None

    @staticmethod
    def _coerce_value(raw: str) -> Any:
        if raw.lower() in ("null", "none"):
            return None
        if raw.lower() in ("true", "yes"):
            return True
        if raw.lower() in ("false", "no"):
            return False
        try:
            if "." in raw:
                return float(raw)
            return int(raw)
        except ValueError:
            return raw

    @staticmethod
    def _compare(left: Any, op: str, right: Any) -> bool:
        try:
            if op == "=":
                return left == right
            if op == "!=":
                return left != right
            if op == ">":
                return left > right
            if op == "<":
                return left < right
            if op == ">=":
                return left >= right
            if op == "<=":
                return left <= right
        except TypeError:
            return False
        return False
