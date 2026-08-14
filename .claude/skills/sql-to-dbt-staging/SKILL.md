---
name: sql-to-dbt-staging
description: Scaffolds a dbt staging model (.sql) and matching schema.yml test stubs from a raw source table's schema -- a CREATE TABLE statement, a column list, or a description of a raw/landing table. Use this whenever asked to create, generate, or scaffold a dbt staging model, or to turn a raw table's SQL definition into dbt staging SQL.
---

# SQL → dbt Staging Model Scaffolder

## What this skill does

Given a raw source table's schema (a `CREATE TABLE` statement, a column list, or a
plain-English description of a landing/raw table), generate:

1. A dbt staging model (`stg_<table>.sql`) that cleans and de-duplicates the raw
   table -- nothing more. Staging models never contain business logic, joins to
   other staging models, or aggregation. Their only job is: make the raw data
   trustworthy and consistently typed.
2. A matching `schema.yml` block with test stubs (`not_null`, `unique`,
   `relationships` where a foreign-key-shaped column is present).

This encodes a specific, consistent house style -- observed directly across two
real dbt projects, not generic dbt advice. Follow it exactly rather than
inventing a different pattern.

## The house style, worked from two real examples

Both real staging models below follow the identical shape. Study this pattern,
don't just skim it -- every staging model this skill generates should look
structurally identical to these two, adapted to the new table's actual columns.

**Example A** (`stg_rides.sql`, from a Disneyland wait-times pipeline):
```sql
-- Cleans raw.rides. Deduped by ride_name (our cross-source join key --
-- see the note in sql/init_database.sql on why ride_id isn't reliable
-- across both the CSV backfill and the API).

with source as (
    select * from {{ source('raw', 'rides') }}
),

deduped as (
    select
        *,
        row_number() over (
            partition by lower(trim(ride_name))
            order by _extracted_at desc
        ) as rn
    from source
)

select
    trim(ride_name)          as ride_name,
    ride_id,
    land,
    park_id,
    _source
from deduped
where rn = 1
  and ride_name is not null
```

**Example B** (`stg_customers.sql`, from a customer/order/product pipeline):
```sql
-- Cleans and de-duplicates raw.customers before it feeds the SCD2 snapshot.
-- If the extractor lands the same customer_id twice in one run (retry,
-- overlapping windows), keep only the most recently extracted row.

with source as (
    select * from {{ source('raw', 'customers') }}
),

deduped as (
    select
        *,
        row_number() over (
            partition by customer_id
            order by _extracted_at desc
        ) as rn
    from source
)

select
    customer_id,
    trim(name)               as name,
    lower(trim(email))       as email,
    registration_date,
    coalesce(status, 'unknown') as status,
    last_updated
from deduped
where rn = 1
  and customer_id is not null
```

**What's constant across both, and must appear in every model this skill generates:**
- A `source as (select * from {{ source('raw', '<table>') }})` CTE -- always
  reads from a dbt source, never a hardcoded schema.table string.
- A `deduped as (...)` CTE using `row_number() over (partition by <natural key> order by <ingestion timestamp column> desc)`.
  - The partition key is the table's natural/business key (a `customer_id`,
    a `ride_name`, an `order_id` -- whatever uniquely identifies one real-world
    entity). If the key is a string, wrap it in `lower(trim(...))` inside the
    partition clause specifically, so near-duplicates (casing/whitespace) collapse together.
  - The order-by column is whatever ingestion-timestamp field the raw table has
    (`_extracted_at`, `loaded_at`, `ingested_at`, `created_at` -- use whichever
    is actually present). If no such column exists, ask the user which column
    should break ties, don't guess.
- A final `select` that: trims/lowercases string columns as appropriate,
  applies sensible defaults via `coalesce()` for columns where a null default
  makes sense (matching Example B's `coalesce(status, 'unknown')`), and leaves
  numeric/date/boolean columns untouched unless there's a clear cleaning need.
- `from deduped where rn = 1 and <natural key> is not null` -- always the final
  two lines.

## What NOT to do

- Don't join to other staging models or sources. Staging is 1:1 with a single raw table.
- Don't aggregate (`group by`, `sum`, `avg`, etc.) -- that belongs in marts.
- Don't invent business logic (status mappings, category assignment, calculated
  fields) unless the user explicitly describes that logic. If you're unsure
  whether something is "cleaning" or "business logic," it's business logic --
  leave it for the marts layer and say so.
- Don't guess at a natural key or ingestion-timestamp column if the schema
  doesn't make it obvious -- ask.

## Generating the schema.yml block

For the natural/business key column: `not_null` and `unique`.
For any other clearly-required column (declared `NOT NULL` in the source
schema, or obviously always-populated like a timestamp): `not_null`.
For any column that's clearly a foreign key into another staging model that
already exists in this project (e.g. a `customer_id` column when `stg_customers`
exists): add a `relationships` test pointing at it.

Output format, matching both real projects' style:
```yaml
version: 2

models:
  - name: stg_<table>
    columns:
      - name: <natural_key>
        tests: [not_null, unique]
      - name: <other_required_column>
        tests: [not_null]
```

## Workflow

1. If given a `CREATE TABLE` statement, first run
   `scripts/parse_create_table.py` against it to get a deterministic column
   list (name, type, nullability) -- don't hand-parse the DDL yourself when
   this tool is available, it's more reliable for that specific step.
2. Identify the natural key and the ingestion-timestamp column. Ask the user
   if either is ambiguous rather than guessing.
3. Generate `stg_<table>.sql` following the house style above exactly.
4. Generate the matching `schema.yml` test block.
5. If a `_sources.yml` (or similarly-named sources file) exists in the
   project's `models/staging/` directory, check whether the raw table is
   already declared as a source there -- if not, add it, following that
   file's existing format.
6. Show the user both generated files and briefly explain any judgment calls
   made (e.g. "used `email` as a secondary not_null test since it looked
   required but wasn't the natural key").

See `examples/` for a complete worked input → output pair.
