"""Export datasets as CSV files or ZIP archives."""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path
from typing import Optional

from app.models.dataset import Dataset


class DatasetExporter:
    """Export table data to CSV and ZIP formats."""

    def to_csv(self, dataset: Dataset, table_name: str) -> str:
        table = dataset.tables.get(table_name)
        if not table:
            raise ValueError(f"Table '{table_name}' not found in dataset.")

        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=table.columns, extrasaction="ignore")
        writer.writeheader()
        for row in table.rows:
            writer.writerow(self._serialize_row(row))
        return output.getvalue()

    def to_csv_bytes(self, dataset: Dataset, table_name: str) -> bytes:
        return self.to_csv(dataset, table_name).encode("utf-8")

    def to_zip(self, dataset: Dataset) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for table_name in dataset.metadata.table_names:
                csv_content = self.to_csv(dataset, table_name)
                zf.writestr(f"{table_name}.csv", csv_content)

            readme = self._generate_readme(dataset)
            zf.writestr("README.txt", readme)

        buffer.seek(0)
        return buffer.read()

    def save_to_directory(self, dataset: Dataset, output_dir: Path) -> Path:
        output_dir.mkdir(parents=True, exist_ok=True)
        for table_name in dataset.metadata.table_names:
            csv_path = output_dir / f"{table_name}.csv"
            csv_path.write_text(self.to_csv(dataset, table_name), encoding="utf-8")

        zip_path = output_dir / f"{dataset.metadata.name.replace(' ', '_')}.zip"
        zip_path.write_bytes(self.to_zip(dataset))
        return output_dir

    @staticmethod
    def _serialize_row(row: dict) -> dict:
        return {
            k: "" if v is None else v
            for k, v in row.items()
        }

    @staticmethod
    def _generate_readme(dataset: Dataset) -> str:
        lines = [
            f"Dataset: {dataset.metadata.name}",
            f"Generated: {dataset.metadata.created_at.isoformat()}",
            f"ID: {dataset.metadata.id}",
            "",
            "Tables:",
        ]
        for name, count in dataset.metadata.row_counts.items():
            lines.append(f"  - {name}: {count} rows")
        lines.extend([
            "",
            "Files:",
        ])
        for name in dataset.metadata.table_names:
            lines.append(f"  - {name}.csv")
        return "\n".join(lines)
