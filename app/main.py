"""FastAPI application for the synthetic data generation engine."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
import io

from app.export.exporter import DatasetExporter
from app.generator.data_generator import DataGenerator
from app.models.dataset import (
    Dataset,
    DatasetSummary,
    GenerateRequest,
    ModifyRequest,
    TalkRequest,
)
from app.modifier.feedback_modifier import FeedbackModifier
from app.parser.ddl_parser import parse_ddl
from app.storage.dataset_store import DatasetStore
from app.talk.talk_service import TalkToDataService

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
SAMPLE_SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "sample_schemas"

app = FastAPI(
    title="Synthetic Data Generator",
    description="Generate consistent, constraint-aware synthetic data from SQL DDL schemas.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

store = DatasetStore()
exporter = DatasetExporter()
modifier = FeedbackModifier()
talk_service = TalkToDataService()

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
def serve_ui():
    index = FRONTEND_DIR / "index.html"
    if index.exists():
        return FileResponse(index)
    return {"message": "UI not found. API available at /docs"}


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": "0.2.0"}


@app.get("/api/schemas/samples")
def list_sample_schemas() -> list[dict]:
    if not SAMPLE_SCHEMAS_DIR.exists():
        return []
    samples = []
    for path in sorted(SAMPLE_SCHEMAS_DIR.glob("*")):
        if path.suffix.lower() in (".sql", ".ddl", ".txt"):
            samples.append({"name": path.name, "path": str(path.name)})
    return samples


@app.get("/api/schemas/samples/{filename}")
def get_sample_schema(filename: str) -> dict:
    path = SAMPLE_SCHEMAS_DIR / filename
    if not path.exists() or path.suffix.lower() not in (".sql", ".ddl", ".txt"):
        raise HTTPException(status_code=404, detail="Sample schema not found.")
    return {"name": filename, "content": path.read_text(encoding="utf-8")}


@app.post("/api/schema/upload")
async def upload_schema(file: UploadFile = File(...)) -> dict:
    allowed = (".sql", ".ddl", ".txt")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in allowed:
        raise HTTPException(status_code=400, detail="Only .sql, .ddl, and .txt files are supported.")

    content = (await file.read()).decode("utf-8")
    try:
        schema = parse_ddl(content)
        return {
            "filename": file.filename,
            "ddl": content,
            "table_count": len(schema.tables),
            "tables": [t.name for t in schema.tables],
            "generation_order": schema.generation_order(),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/schema/parse")
def parse_schema(ddl: str) -> dict:
    try:
        schema = parse_ddl(ddl)
        return {
            "tables": [
                {
                    "name": t.name,
                    "columns": [
                        {
                            "name": c.name,
                            "type": c.data_type.value,
                            "raw_type": c.raw_type,
                            "nullable": c.nullable,
                            "primary_key": c.primary_key,
                            "unique": c.unique,
                            "auto_increment": c.auto_increment,
                            "enum_values": c.enum_values,
                        }
                        for c in t.columns
                    ],
                    "primary_keys": t.primary_keys,
                    "foreign_keys": [
                        {
                            "column": fk.column,
                            "ref_table": fk.ref_table,
                            "ref_column": fk.ref_column,
                        }
                        for fk in t.foreign_keys
                    ],
                }
                for t in schema.tables
            ],
            "generation_order": schema.generation_order(),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/datasets/generate", response_model=Dataset)
def generate_dataset(request: GenerateRequest) -> Dataset:
    try:
        generator = DataGenerator(config=request.config)
        dataset = generator.generate(
            ddl=request.ddl,
            name=request.name,
            instructions=request.instructions,
        )
        store.save(dataset)
        return dataset
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/datasets", response_model=list[DatasetSummary])
def list_datasets() -> list[DatasetSummary]:
    return store.list_all()


@app.get("/api/datasets/{dataset_id}", response_model=Dataset)
def get_dataset(dataset_id: str) -> Dataset:
    dataset = store.load(dataset_id)
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return dataset


@app.delete("/api/datasets/{dataset_id}")
def delete_dataset(dataset_id: str) -> dict:
    if not store.delete(dataset_id):
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return {"deleted": True, "id": dataset_id}


@app.post("/api/datasets/{dataset_id}/modify", response_model=Dataset)
def modify_dataset(dataset_id: str, request: ModifyRequest) -> Dataset:
    dataset = store.load(dataset_id)
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    try:
        modified = modifier.apply(dataset, request.feedback, request.table_name)
        store.save(modified)
        return modified
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/datasets/{dataset_id}/talk")
def talk_to_data(dataset_id: str, request: TalkRequest) -> dict:
    dataset = store.load(dataset_id)
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return talk_service.ask(dataset, request.message)


@app.get("/api/datasets/{dataset_id}/talk")
def talk_to_data_context(dataset_id: str) -> dict:
    context = store.get_talk_to_data_context(dataset_id)
    if not context:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    return context


@app.get("/api/datasets/{dataset_id}/preview/{table_name}")
def preview_table(
    dataset_id: str,
    table_name: str,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict:
    rows = store.get_table_preview(dataset_id, table_name, limit)
    if rows is None:
        raise HTTPException(status_code=404, detail="Dataset or table not found.")
    dataset = store.load(dataset_id)
    columns = dataset.tables[table_name].columns if dataset and table_name in dataset.tables else []
    return {"table": table_name, "columns": columns, "rows": rows, "count": len(rows)}


@app.get("/api/datasets/{dataset_id}/export/csv/{table_name}")
def export_csv(dataset_id: str, table_name: str) -> Response:
    dataset = store.load(dataset_id)
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    try:
        content = exporter.to_csv_bytes(dataset, table_name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return Response(
        content=content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{table_name}.csv"'},
    )


@app.get("/api/datasets/{dataset_id}/export/zip")
def export_zip(dataset_id: str) -> StreamingResponse:
    dataset = store.load(dataset_id)
    if not dataset:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    zip_bytes = exporter.to_zip(dataset)
    filename = f"{dataset.metadata.name.replace(' ', '_')}.zip"
    return StreamingResponse(
        io.BytesIO(zip_bytes),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
