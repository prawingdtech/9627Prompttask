"""Tests for the DDL parser."""

import pytest

from app.parser.ddl_parser import parse_ddl


ECOMMERCE_DDL = open("sample_schemas/ecommerce.sql").read()


def test_parse_table_count():
    schema = parse_ddl(ECOMMERCE_DDL)
    assert len(schema.tables) == 5


def test_parse_table_names():
    schema = parse_ddl(ECOMMERCE_DDL)
    names = {t.name for t in schema.tables}
    assert names == {"customers", "categories", "products", "orders", "order_items"}


def test_parse_columns():
    schema = parse_ddl(ECOMMERCE_DDL)
    customers = schema.get_table("customers")
    assert customers is not None
    col_names = [c.name for c in customers.columns]
    assert "id" in col_names
    assert "email" in col_names
    assert "first_name" in col_names


def test_parse_primary_keys():
    schema = parse_ddl(ECOMMERCE_DDL)
    customers = schema.get_table("customers")
    assert "id" in customers.primary_keys


def test_parse_foreign_keys():
    schema = parse_ddl(ECOMMERCE_DDL)
    orders = schema.get_table("orders")
    assert len(orders.foreign_keys) >= 1
    fk = orders.foreign_keys[0]
    assert fk.column == "customer_id"
    assert fk.ref_table == "customers"


def test_parse_nullable():
    schema = parse_ddl(ECOMMERCE_DDL)
    customers = schema.get_table("customers")
    email = customers.get_column("email")
    phone = customers.get_column("phone")
    assert email is not None and not email.nullable
    assert phone is not None and phone.nullable


def test_generation_order():
    schema = parse_ddl(ECOMMERCE_DDL)
    order = schema.generation_order()
    assert order.index("customers") < order.index("orders")
    assert order.index("categories") < order.index("products")
    assert order.index("products") < order.index("order_items")


def test_max_tables_limit():
    tables = "\n".join(
        f"CREATE TABLE t{i} (id SERIAL PRIMARY KEY, val VARCHAR(10));"
        for i in range(11)
    )
    with pytest.raises(ValueError, match="maximum supported is 10"):
        parse_ddl(tables)


def test_empty_ddl():
    schema = parse_ddl("")
    assert len(schema.tables) == 0
