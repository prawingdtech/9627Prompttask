from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class GenerationConfig(BaseModel):
    rows_per_table: int = Field(default=1000, ge=1, le=100_000)
    seed: Optional[int] = None
    null_probability: float = Field(default=0.05, ge=0.0, le=1.0)
    locale: str = "en_US"
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)


class TableData(BaseModel):
    table_name: str
    columns: list[str]
    rows: list[dict[str, Any]]


class DatasetMetadata(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    ddl: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    config: GenerationConfig = Field(default_factory=GenerationConfig)
    table_names: list[str] = Field(default_factory=list)
    row_counts: dict[str, int] = Field(default_factory=dict)
    feedback_history: list[str] = Field(default_factory=list)


class Dataset(BaseModel):
    metadata: DatasetMetadata
    tables: dict[str, TableData] = Field(default_factory=dict)


class GenerateRequest(BaseModel):
    ddl: str
    name: str = "Untitled Dataset"
    config: GenerationConfig = Field(default_factory=GenerationConfig)
    instructions: Optional[str] = None


class ModifyRequest(BaseModel):
    feedback: str
    table_name: Optional[str] = None


class TalkRequest(BaseModel):
    message: str


class DatasetSummary(BaseModel):
    id: str
    name: str
    created_at: datetime
    updated_at: datetime
    table_names: list[str]
    row_counts: dict[str, int]
