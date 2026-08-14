# sql-to-dbt-staging (Claude Skill)

A [Claude Skill](https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview)
that scaffolds a dbt staging model and matching `schema.yml` test stubs from a raw
source table's schema -- a `CREATE TABLE` statement, a column list, or a plain
description of a landing table.

## Why

Writing the same staging-model boilerplate by hand for every new raw table (dedupe
logic, `source()` reference, string cleaning, test stubs) is repetitive and easy to
get subtly inconsistent across a project. This Skill encodes the exact house style
used across two real dbt projects
([data-pipeline-portfolio](../../../..) and this one) so new staging models come out
structurally identical to the hand-written ones, every time.

## What's here

```
SKILL.md                          The skill itself -- instructions + house-style examples
scripts/parse_create_table.py     Deterministic CREATE TABLE parser (column name/type/
                                   nullability/primary-key extraction) -- used as a
                                   reliable first step before the model-generation
                                   judgment calls
tests/test_parse_create_table.py  pytest tests for the parser (6 tests, all passing --
                                   including two real bugs the tests caught: PRIMARY KEY
                                   not implying NOT NULL, and UNIQUE leaking into the
                                   parsed data type)
examples/                         A complete worked input -> output pair
```

## Try the parser directly

```bash
cd scripts
python parse_create_table.py "CREATE TABLE customers (customer_id INTEGER PRIMARY KEY, email VARCHAR(100) UNIQUE NOT NULL);"
```

## Run the tests

```bash
cd .. && pytest tests/
```

## Using the skill

With Claude Code (or any tool that discovers `.claude/skills/`), this Skill is
picked up automatically from this path. Ask Claude to "scaffold a dbt staging model
for this table" and paste a `CREATE TABLE` statement -- see `examples/` for what
the output should look like.
