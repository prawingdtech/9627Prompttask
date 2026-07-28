"""Tests for the data generation engine."""

import pytest

from app.generator.data_generator import DataGenerator
from app.models.dataset import GenerationConfig
from app.modifier.feedback_modifier import FeedbackModifier
from app.export.exporter import DatasetExporter

ECOMMERCE_DDL = open("sample_schemas/ecommerce.sql").read()


@pytest.fixture
def small_config():
    return GenerationConfig(rows_per_table=50, seed=42, null_probability=0.0)


def test_generate_dataset(small_config):
    gen = DataGenerator(config=small_config)
    dataset = gen.generate(ECOMMERCE_DDL, name="Test Ecommerce")
    assert len(dataset.tables) == 5
    assert dataset.metadata.row_counts["customers"] == 50


def test_foreign_key_integrity(small_config):
    gen = DataGenerator(config=small_config)
    dataset = gen.generate(ECOMMERCE_DDL, name="FK Test")

    customer_ids = {r["id"] for r in dataset.tables["customers"].rows}
    for order in dataset.tables["orders"].rows:
        assert order["customer_id"] in customer_ids

    product_ids = {r["id"] for r in dataset.tables["products"].rows}
    category_ids = {r["id"] for r in dataset.tables["categories"].rows}
    for product in dataset.tables["products"].rows:
        assert product["category_id"] in category_ids

    order_ids = {r["id"] for r in dataset.tables["orders"].rows}
    for item in dataset.tables["order_items"].rows:
        assert item["order_id"] in order_ids
        assert item["product_id"] in product_ids


def test_primary_key_uniqueness(small_config):
    gen = DataGenerator(config=small_config)
    dataset = gen.generate(ECOMMERCE_DDL, name="PK Test")
    for table_name, table in dataset.tables.items():
        ids = [r["id"] for r in table.rows]
        assert len(ids) == len(set(ids)), f"Duplicate PKs in {table_name}"


def test_unique_email(small_config):
    gen = DataGenerator(config=small_config)
    dataset = gen.generate(ECOMMERCE_DDL, name="Unique Test")
    emails = [r["email"] for r in dataset.tables["customers"].rows]
    assert len(emails) == len(set(emails))


def test_modify_set_column(small_config):
    gen = DataGenerator(config=small_config)
    dataset = gen.generate(ECOMMERCE_DDL, name="Modify Test")
    modifier = FeedbackModifier()
    modified = modifier.apply(dataset, "Set all status to completed")
    statuses = {r["status"] for r in modified.tables["orders"].rows}
    assert statuses == {"completed"}


def test_modify_increase_price(small_config):
    gen = DataGenerator(config=small_config)
    dataset = gen.generate(ECOMMERCE_DDL, name="Price Test")
    original_prices = [r["price"] for r in dataset.tables["products"].rows[:5]]

    modifier = FeedbackModifier()
    modified = modifier.apply(dataset, "Increase price by 10%")
    new_prices = [r["price"] for r in modified.tables["products"].rows[:5]]

    for orig, new in zip(original_prices, new_prices):
        assert abs(new - round(orig * 1.1, 2)) < 0.01


def test_export_csv(small_config):
    gen = DataGenerator(config=small_config)
    dataset = gen.generate(ECOMMERCE_DDL, name="Export Test")
    exp = DatasetExporter()
    csv = exp.to_csv(dataset, "customers")
    lines = csv.strip().split("\n")
    assert lines[0].startswith("id,")
    assert len(lines) == 51  # header + 50 rows


def test_export_zip(small_config):
    gen = DataGenerator(config=small_config)
    dataset = gen.generate(ECOMMERCE_DDL, name="Zip Test")
    exp = DatasetExporter()
    zip_bytes = exp.to_zip(dataset)
    assert len(zip_bytes) > 100
    assert zip_bytes[:2] == b"PK"


def test_instructions_row_count():
    config = GenerationConfig(rows_per_table=100, seed=42)
    gen = DataGenerator(config=config)
    dataset = gen.generate(
        ECOMMERCE_DDL,
        name="Instructions Test",
        instructions="Generate 25 rows per table",
    )
    assert dataset.metadata.row_counts["customers"] == 25


def test_date_format(small_config):
    gen = DataGenerator(config=small_config)
    dataset = gen.generate(ECOMMERCE_DDL, name="Date Test")
    for row in dataset.tables["customers"].rows:
        dob = row.get("date_of_birth")
        if dob:
            assert len(dob) == 10  # YYYY-MM-DD
            assert dob[4] == "-" and dob[7] == "-"
