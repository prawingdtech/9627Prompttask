"""Per-column-type synthetic value generators."""

from __future__ import annotations

import json
import random
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from faker import Faker

from app.models.schema import ColumnDef, ColumnType


class TypeHandlerRegistry:
    def __init__(self, faker: Faker, null_probability: float = 0.05) -> None:
        self.faker = faker
        self.null_probability = null_probability

    def generate(
        self,
        column: ColumnDef,
        row_index: int,
        context: Optional[dict[str, Any]] = None,
    ) -> Any:
        if column.nullable and random.random() < self.null_probability:
            return None

        if column.auto_increment:
            return row_index + 1

        if column.default is not None:
            return self._resolve_default(column.default)

        generator = self._get_generator(column)
        return generator(column, row_index, context or {})

    def _resolve_default(self, default: str) -> Any:
        cleaned = default.strip().strip("'\"")
        upper = default.strip().upper()
        if upper in ("CURRENT_TIMESTAMP", "NOW()"):
            return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
        if upper in ("CURRENT_DATE", "TODAY"):
            return date.today().isoformat()
        if upper == "TRUE":
            return True
        if upper == "FALSE":
            return False
        if upper.startswith("UUID") or upper == "GEN_RANDOM_UUID()":
            return str(uuid.uuid4())
        try:
            if "." in cleaned:
                return float(cleaned)
            return int(cleaned)
        except ValueError:
            return cleaned

    def _get_generator(self, column: ColumnDef):
        handlers = {
            ColumnType.INTEGER: self._gen_integer,
            ColumnType.BIGINT: self._gen_integer,
            ColumnType.SMALLINT: self._gen_smallint,
            ColumnType.SERIAL: self._gen_serial,
            ColumnType.BIGSERIAL: self._gen_serial,
            ColumnType.DECIMAL: self._gen_decimal,
            ColumnType.NUMERIC: self._gen_decimal,
            ColumnType.FLOAT: self._gen_float,
            ColumnType.DOUBLE: self._gen_float,
            ColumnType.REAL: self._gen_float,
            ColumnType.VARCHAR: self._gen_varchar,
            ColumnType.CHAR: self._gen_char,
            ColumnType.TEXT: self._gen_text,
            ColumnType.BOOLEAN: self._gen_boolean,
            ColumnType.DATE: self._gen_date,
            ColumnType.TIME: self._gen_time,
            ColumnType.TIMESTAMP: self._gen_timestamp,
            ColumnType.TIMESTAMPTZ: self._gen_timestamp,
            ColumnType.DATETIME: self._gen_timestamp,
            ColumnType.ENUM: self._gen_enum,
            ColumnType.UUID: self._gen_uuid,
            ColumnType.JSON: self._gen_json,
            ColumnType.JSONB: self._gen_json,
        }
        return handlers.get(column.data_type, self._gen_fallback)

    def _gen_integer(self, col: ColumnDef, idx: int, ctx: dict) -> int:
        if self._is_name_column(col.name):
            return idx + 1
        if self._is_age_column(col.name):
            return random.randint(18, 80)
        if self._is_quantity_column(col.name):
            return random.randint(1, 100)
        return random.randint(1, 1_000_000)

    def _gen_smallint(self, col: ColumnDef, idx: int, ctx: dict) -> int:
        return random.randint(0, 32767)

    def _gen_serial(self, col: ColumnDef, idx: int, ctx: dict) -> int:
        return idx + 1

    def _gen_decimal(self, col: ColumnDef, idx: int, ctx: dict) -> float:
        precision = col.precision or 10
        scale = col.scale or 2
        max_val = 10 ** (precision - scale) - 1
        value = round(random.uniform(0, min(max_val, 99999.99)), scale)
        return value

    def _gen_float(self, col: ColumnDef, idx: int, ctx: dict) -> float:
        if self._is_price_column(col.name):
            return round(random.uniform(1.0, 9999.99), 2)
        return round(random.uniform(0.0, 1000.0), 4)

    def _gen_varchar(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        max_len = col.max_length or 255
        value = self._semantic_string(col.name, idx, ctx)
        return value[:max_len]

    def _gen_char(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        max_len = col.max_length or 1
        if max_len == 1:
            return random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        value = self._semantic_string(col.name, idx, ctx)
        return value[:max_len].ljust(max_len)

    def _gen_text(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        if self._is_description_column(col.name):
            return self.faker.paragraph(nb_sentences=3)
        return self._semantic_string(col.name, idx, ctx)

    def _gen_boolean(self, col: ColumnDef, idx: int, ctx: dict) -> bool:
        if self._is_active_column(col.name):
            return random.random() < 0.85
        return random.choice([True, False])

    def _gen_date(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        if self._is_birth_column(col.name):
            d = self.faker.date_of_birth(minimum_age=18, maximum_age=80)
        elif self._is_future_column(col.name):
            d = self.faker.date_between(start_date="today", end_date="+2y")
        else:
            d = self.faker.date_between(start_date="-5y", end_date="today")
        return d.isoformat()

    def _gen_time(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        t = time(hour=random.randint(0, 23), minute=random.randint(0, 59), second=random.randint(0, 59))
        return t.isoformat()

    def _gen_timestamp(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        if self._is_updated_column(col.name):
            dt = datetime.utcnow() - timedelta(days=random.randint(0, 30))
        else:
            dt = self.faker.date_time_between(start_date="-3y", end_date="now")
        return dt.replace(microsecond=0).isoformat()

    def _gen_enum(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        if col.enum_values:
            return random.choice(col.enum_values)
        return "Other"

    def _gen_uuid(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        return str(uuid.uuid4())

    def _gen_json(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        payload = {
            "key": self.faker.word(),
            "value": random.randint(1, 100),
            "active": random.choice([True, False]),
        }
        return json.dumps(payload)

    def _gen_fallback(self, col: ColumnDef, idx: int, ctx: dict) -> str:
        return f"{col.name}_{idx + 1}"

    def _semantic_string(self, name: str, idx: int, ctx: dict) -> str:
        lower = name.lower()
        if "email" in lower:
            return self.faker.email()
        if "phone" in lower or "mobile" in lower:
            return self.faker.phone_number()
        if "first" in lower and "name" in lower:
            return self.faker.first_name()
        if "last" in lower and "name" in lower:
            return self.faker.last_name()
        if "name" in lower and "user" in lower:
            return self.faker.user_name()
        if lower == "name" or lower.endswith("_name"):
            return self.faker.name()
        if "address" in lower or "street" in lower:
            return self.faker.street_address()
        if "city" in lower:
            return self.faker.city()
        if "state" in lower or "province" in lower:
            return self.faker.state()
        if "country" in lower:
            return self.faker.country()
        if "zip" in lower or "postal" in lower:
            return self.faker.postcode()
        if "url" in lower or "website" in lower:
            return self.faker.url()
        if "company" in lower or "organization" in lower:
            return self.faker.company()
        if "title" in lower or "job" in lower:
            return self.faker.job()
        if "status" in lower:
            return random.choice(["active", "inactive", "pending", "completed"])
        if "type" in lower or "category" in lower:
            return random.choice(["standard", "premium", "basic", "enterprise"])
        if "code" in lower or "sku" in lower:
            return f"SKU-{random.randint(1000, 9999)}"
        if "description" in lower or "comment" in lower or "note" in lower:
            return self.faker.sentence(nb_words=8)
        if "password" in lower or "hash" in lower:
            return self.faker.sha256()
        if "color" in lower or "colour" in lower:
            return self.faker.color_name()
        if "currency" in lower:
            return random.choice(["USD", "EUR", "GBP", "INR"])
        if "gender" in lower:
            return random.choice(["M", "F", "Other"])
        if "language" in lower or "locale" in lower:
            return random.choice(["en", "es", "fr", "de", "hi"])
        return f"{name}_{idx + 1}"

    @staticmethod
    def _is_name_column(name: str) -> bool:
        lower = name.lower()
        return lower in ("id",) or lower.endswith("_id") and "uuid" not in lower

    @staticmethod
    def _is_age_column(name: str) -> bool:
        return "age" in name.lower()

    @staticmethod
    def _is_quantity_column(name: str) -> bool:
        return any(k in name.lower() for k in ("quantity", "qty", "count", "stock"))

    @staticmethod
    def _is_price_column(name: str) -> bool:
        return any(k in name.lower() for k in ("price", "amount", "cost", "total", "salary"))

    @staticmethod
    def _is_description_column(name: str) -> bool:
        return any(k in name.lower() for k in ("description", "bio", "summary", "content"))

    @staticmethod
    def _is_active_column(name: str) -> bool:
        return any(k in name.lower() for k in ("active", "enabled", "is_active"))

    @staticmethod
    def _is_birth_column(name: str) -> bool:
        return any(k in name.lower() for k in ("birth", "dob", "date_of_birth"))

    @staticmethod
    def _is_future_column(name: str) -> bool:
        return any(k in name.lower() for k in ("expiry", "expire", "due", "deadline"))

    @staticmethod
    def _is_updated_column(name: str) -> bool:
        return any(k in name.lower() for k in ("updated", "modified"))
