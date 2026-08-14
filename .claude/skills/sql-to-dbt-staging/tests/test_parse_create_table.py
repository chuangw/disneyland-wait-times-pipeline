import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from parse_create_table import parse_create_table


def test_basic_columns_and_not_null():
    ddl = """
    CREATE TABLE raw.rides (
        ride_name VARCHAR(200) NOT NULL,
        ride_id INTEGER,
        land VARCHAR(200)
    );
    """
    columns = parse_create_table(ddl)
    by_name = {c.name: c for c in columns}

    assert len(columns) == 3
    assert by_name["ride_name"].nullable is False
    assert by_name["ride_id"].nullable is True
    assert by_name["land"].data_type == "VARCHAR(200)"


def test_inline_primary_key_implies_not_null():
    ddl = """
    CREATE TABLE customers (
        customer_id INTEGER PRIMARY KEY,
        name VARCHAR(100) NOT NULL
    );
    """
    columns = parse_create_table(ddl)
    pk_col = next(c for c in columns if c.name == "customer_id")

    assert pk_col.is_primary_key is True
    assert pk_col.nullable is False  # implied by PRIMARY KEY even though not stated explicitly


def test_unique_constraint_not_leaked_into_data_type():
    ddl = """
    CREATE TABLE customers (
        customer_id INTEGER PRIMARY KEY,
        email VARCHAR(100) UNIQUE NOT NULL
    );
    """
    columns = parse_create_table(ddl)
    email_col = next(c for c in columns if c.name == "email")

    assert email_col.data_type == "VARCHAR(100)"
    assert email_col.nullable is False


def test_table_level_composite_primary_key():
    ddl = """
    CREATE TABLE order_items (
        order_id VARCHAR(50) NOT NULL,
        product_id VARCHAR(50) NOT NULL,
        quantity INTEGER NOT NULL,
        PRIMARY KEY (order_id, product_id)
    );
    """
    columns = parse_create_table(ddl)
    by_name = {c.name: c for c in columns}

    assert by_name["order_id"].is_primary_key is True
    assert by_name["product_id"].is_primary_key is True
    assert by_name["quantity"].is_primary_key is False


def test_numeric_type_with_precision_not_split_on_internal_comma():
    ddl = """
    CREATE TABLE products (
        product_id VARCHAR(50) PRIMARY KEY,
        price NUMERIC(10,2) NOT NULL
    );
    """
    columns = parse_create_table(ddl)
    price_col = next(c for c in columns if c.name == "price")

    # the comma inside NUMERIC(10,2) must not be treated as a column separator
    assert price_col.data_type == "NUMERIC(10,2)"


def test_raises_on_invalid_input():
    import pytest
    with pytest.raises(ValueError):
        parse_create_table("this is not a CREATE TABLE statement")
