# Synthetic Data Generation Engine

Phase 1 core engine that parses SQL DDL schemas and generates consistent, constraint-aware synthetic data.

## Features

- **DDL Parser** — Extracts tables, columns, data types, primary keys, foreign keys, unique constraints, and nullability from `CREATE TABLE` statements (up to 7 tables).
- **Data Generator** — Produces realistic synthetic data respecting all constraints, with configurable row counts (default 1,000 per table).
- **Feedback Modifier** — Lets users refine data through natural-language instructions (e.g., "Set all status to completed", "Increase price by 10%").
- **Export** — Download individual tables as CSV or the full dataset as a ZIP archive.
- **Persistent Storage** — Datasets are stored on disk and accessible via the Talk to Your Data API.

## Quick Start

```bash
# Install dependencies
pip install -r requirements.txt

# Run the API server
uvicorn app.main:app --reload --port 8000

# Run tests
pytest tests/ -v
```

API docs are available at `http://localhost:8000/docs`.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/schema/parse` | Parse DDL without generating data |
| POST | `/api/datasets/generate` | Generate and store a new dataset |
| GET | `/api/datasets` | List all stored datasets |
| GET | `/api/datasets/{id}` | Get full dataset |
| POST | `/api/datasets/{id}/modify` | Apply textual feedback to modify data |
| GET | `/api/datasets/{id}/talk` | Context for Talk to Your Data tab |
| GET | `/api/datasets/{id}/export/csv/{table}` | Download single table as CSV |
| GET | `/api/datasets/{id}/export/zip` | Download all tables as ZIP |

## Example: Generate Data

```bash
curl -X POST http://localhost:8000/api/datasets/generate \
  -H "Content-Type: application/json" \
  -d '{
    "ddl": "CREATE TABLE users (id SERIAL PRIMARY KEY, name VARCHAR(100), email VARCHAR(100) UNIQUE NOT NULL);",
    "name": "Users Dataset",
    "config": { "rows_per_table": 100, "seed": 42 }
  }'
```

## Example: Modify via Feedback

```bash
curl -X POST http://localhost:8000/api/datasets/{id}/modify \
  -H "Content-Type: application/json" \
  -d '{ "feedback": "Set all status to active" }'
```

## Project Structure

```
app/
├── main.py              # FastAPI application
├── models/              # Pydantic data models
├── parser/              # SQL DDL parser
├── generator/           # Data generation engine + type handlers
├── modifier/            # Textual feedback modifier
├── storage/             # Dataset persistence
└── export/              # CSV/ZIP export
sample_schemas/          # Example DDL files
tests/                   # Unit tests
```

## Supported Data Types

INTEGER, BIGINT, SMALLINT, SERIAL, DECIMAL, FLOAT, VARCHAR, CHAR, TEXT, BOOLEAN, DATE, TIME, TIMESTAMP, UUID, JSON

## Constraint Support

- Primary keys (auto-increment / serial)
- Foreign keys (referential integrity via topological generation order)
- NOT NULL / nullable columns
- UNIQUE constraints
- DEFAULT values
- Composite primary keys
- Self-referencing foreign keys
