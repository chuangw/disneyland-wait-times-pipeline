"""
parse_create_table.py - Deterministically parses a CREATE TABLE statement
into a structured column list (name, type, nullable, is_primary_key).

Why this exists as a separate script rather than leaving parsing to the LLM:
DDL parsing is a solved, mechanical problem -- regex/string parsing is more
reliable and reproducible for it than free-form generation, and it gives the
skill something deterministic to lean on for the one step (extracting exact
column names and types) where precision actually matters. The skill still
does the judgment-call parts itself (picking the natural key, the ingestion
timestamp, cleaning logic).

Usage:
    python parse_create_table.py "CREATE TABLE ..." 
    python parse_create_table.py --file schema.sql
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict
from typing import List


@dataclass
class Column:
    name: str
    data_type: str
    nullable: bool
    is_primary_key: bool


def parse_create_table(ddl: str) -> List[Column]:
    # Isolate the parenthesized column-definition block after CREATE TABLE.
    match = re.search(r"CREATE\s+TABLE\s+.*?\((.*)\)\s*;?\s*$", ddl, re.IGNORECASE | re.DOTALL)
    if not match:
        raise ValueError("Could not find a CREATE TABLE (...) block in the given DDL")

    body = match.group(1)

    # Split on top-level commas only (not commas inside nested parens, e.g.
    # NUMERIC(10,2) or a multi-column PRIMARY KEY(a, b)).
    parts, depth, current = [], 0, ""
    for char in body:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    if current.strip():
        parts.append(current.strip())

    table_level_pk_cols: List[str] = []
    columns: List[Column] = []

    for part in parts:
        # Table-level PRIMARY KEY (col1, col2) constraint, not a column def.
        pk_match = re.match(r"PRIMARY\s+KEY\s*\(([^)]+)\)", part, re.IGNORECASE)
        if pk_match:
            table_level_pk_cols = [c.strip().strip('"') for c in pk_match.group(1).split(",")]
            continue

        # Skip other table-level constraints (FOREIGN KEY, UNIQUE, CHECK...).
        if re.match(r"^(FOREIGN\s+KEY|UNIQUE|CHECK|CONSTRAINT)\b", part, re.IGNORECASE):
            continue

        col_match = re.match(r'^"?([A-Za-z_][A-Za-z0-9_]*)"?\s+([A-Za-z0-9_()., ]+)', part)
        if not col_match:
            continue

        name, data_type = col_match.group(1), col_match.group(2).strip()
        nullable = "NOT NULL" not in part.upper()
        is_pk = bool(re.search(r"PRIMARY\s+KEY", part, re.IGNORECASE))
        if is_pk:
            nullable = False  # a primary key is implicitly NOT NULL, even if not stated explicitly

        # Strip PRIMARY KEY / NOT NULL / UNIQUE / DEFAULT ... off the tail of
        # data_type if regex captured them as part of the type string.
        data_type = re.split(
            r"\bNOT\s+NULL\b|\bPRIMARY\s+KEY\b|\bUNIQUE\b|\bDEFAULT\b",
            data_type, flags=re.IGNORECASE,
        )[0].strip()

        columns.append(Column(name=name, data_type=data_type, nullable=nullable, is_primary_key=is_pk))

    # Apply table-level PRIMARY KEY(...) findings to matching columns.
    for col in columns:
        if col.name in table_level_pk_cols:
            col.is_primary_key = True
            col.nullable = False

    return columns


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("ddl", nargs="?", help="CREATE TABLE statement as a string")
    parser.add_argument("--file", help="Path to a .sql file containing the CREATE TABLE statement")
    args = parser.parse_args()

    if args.file:
        with open(args.file) as f:
            ddl = f.read()
    elif args.ddl:
        ddl = args.ddl
    else:
        ddl = sys.stdin.read()

    columns = parse_create_table(ddl)
    print(json.dumps([asdict(c) for c in columns], indent=2))


if __name__ == "__main__":
    main()
