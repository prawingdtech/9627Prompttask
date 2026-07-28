"""Persist generated datasets for later access (Talk to Your Data tab)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from app.models.dataset import Dataset, DatasetMetadata, DatasetSummary, TableData


class DatasetStore:
    """File-based storage for generated datasets."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = base_dir or Path("data/datasets")
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _dataset_dir(self, dataset_id: str) -> Path:
        path = self.base_dir / dataset_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save(self, dataset: Dataset) -> Dataset:
        ddir = self._dataset_dir(dataset.metadata.id)

        meta_path = ddir / "metadata.json"
        meta_path.write_text(dataset.metadata.model_dump_json(indent=2))

        for table_name, table_data in dataset.tables.items():
            table_path = ddir / f"{table_name}.json"
            table_path.write_text(table_data.model_dump_json(indent=2))

        return dataset

    def load(self, dataset_id: str) -> Optional[Dataset]:
        ddir = self.base_dir / dataset_id
        if not ddir.exists():
            return None

        meta_path = ddir / "metadata.json"
        if not meta_path.exists():
            return None

        metadata = DatasetMetadata.model_validate_json(meta_path.read_text())
        tables: dict[str, TableData] = {}

        for table_name in metadata.table_names:
            table_path = ddir / f"{table_name}.json"
            if table_path.exists():
                tables[table_name] = TableData.model_validate_json(table_path.read_text())

        return Dataset(metadata=metadata, tables=tables)

    def delete(self, dataset_id: str) -> bool:
        ddir = self.base_dir / dataset_id
        if not ddir.exists():
            return False
        for f in ddir.iterdir():
            f.unlink()
        ddir.rmdir()
        return True

    def list_all(self) -> list[DatasetSummary]:
        summaries: list[DatasetSummary] = []
        if not self.base_dir.exists():
            return summaries

        for ddir in sorted(self.base_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if not ddir.is_dir():
                continue
            meta_path = ddir / "metadata.json"
            if not meta_path.exists():
                continue
            try:
                metadata = DatasetMetadata.model_validate_json(meta_path.read_text())
                summaries.append(
                    DatasetSummary(
                        id=metadata.id,
                        name=metadata.name,
                        created_at=metadata.created_at,
                        updated_at=metadata.updated_at,
                        table_names=metadata.table_names,
                        row_counts=metadata.row_counts,
                    )
                )
            except Exception:
                continue

        return summaries

    def get_table_preview(
        self, dataset_id: str, table_name: str, limit: int = 10
    ) -> Optional[list[dict]]:
        dataset = self.load(dataset_id)
        if not dataset or table_name not in dataset.tables:
            return None
        return dataset.tables[table_name].rows[:limit]

    def get_talk_to_data_context(self, dataset_id: str) -> Optional[dict]:
        """Build context payload for the Talk to Your Data tab."""
        dataset = self.load(dataset_id)
        if not dataset:
            return None

        schema_summary = []
        sample_data = {}

        for table_name, table_data in dataset.tables.items():
            schema_summary.append({
                "table": table_name,
                "columns": table_data.columns,
                "row_count": len(table_data.rows),
            })
            sample_data[table_name] = table_data.rows[:5]

        return {
            "dataset_id": dataset_id,
            "name": dataset.metadata.name,
            "ddl": dataset.metadata.ddl,
            "schema": schema_summary,
            "sample_data": sample_data,
            "feedback_history": dataset.metadata.feedback_history,
            "row_counts": dataset.metadata.row_counts,
        }
