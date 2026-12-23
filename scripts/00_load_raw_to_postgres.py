"""Load the nine Olist CSVs into PostgreSQL as one validated snapshot."""

import csv
import io
import os
from pathlib import Path
from time import perf_counter

import pandas as pd
from dotenv import load_dotenv
from psycopg2 import sql
from sqlalchemy import URL, create_engine, inspect, text

ROOT = Path(__file__).resolve().parents[1]
CHUNK_SIZE = 10_000
DATASETS = {
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "customers": "olist_customers_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "products": "olist_products_dataset.csv",
    "geolocation": "olist_geolocation_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}
ZIP_COLUMNS = {
    "customers": "customer_zip_code_prefix",
    "sellers": "seller_zip_code_prefix",
    "geolocation": "geolocation_zip_code_prefix",
}


def copy_rows(table, connection, keys, rows):
    buffer = io.StringIO(newline="")
    csv.writer(buffer).writerows(rows)
    buffer.seek(0)
    query = sql.SQL("COPY {}.{} ({}) FROM STDIN WITH (FORMAT CSV)").format(
        sql.Identifier(table.schema),
        sql.Identifier(table.name),
        sql.SQL(", ").join(map(sql.Identifier, keys)),
    )
    with connection.connection.cursor() as cursor:
        cursor.copy_expert(query, buffer)
        return cursor.rowcount


def load_table(connection, table, path):
    started = perf_counter()
    load_table_name = f"_load_{table}"
    csv_rows = 0
    with pd.read_csv(
        path,
        dtype=str,
        chunksize=CHUNK_SIZE,
        keep_default_na=False,
        na_values=[""],
        encoding="utf-8-sig",
    ) as chunks:
        write_mode = "replace"
        for chunk in chunks:
            chunk.to_sql(
                load_table_name,
                connection,
                schema="raw",
                if_exists=write_mode,
                index=False,
                chunksize=CHUNK_SIZE,
                method=copy_rows,
            )
            csv_rows += len(chunk)
            write_mode = "append"
    if csv_rows == 0:
        raise ValueError(f"{path.name} contains no data rows")

    if inspect(connection).has_table(table, schema="raw"):
        connection.exec_driver_sql(f"TRUNCATE raw.{table}")
        columns = inspect(connection).get_columns(load_table_name, schema="raw")
        quote = connection.dialect.identifier_preparer.quote
        names = ", ".join(quote(column["name"]) for column in columns)
        connection.exec_driver_sql(
            f"INSERT INTO raw.{table} ({names}) "
            f"SELECT {names} FROM raw.{load_table_name}"
        )
        connection.exec_driver_sql(f"DROP TABLE raw.{load_table_name}")
    else:
        connection.exec_driver_sql(
            f"ALTER TABLE raw.{load_table_name} RENAME TO {table}"
        )

    db_rows = connection.exec_driver_sql(f"SELECT count(*) FROM raw.{table}").scalar_one()
    if db_rows != csv_rows:
        raise ValueError(f"raw.{table}: expected {csv_rows} rows, found {db_rows}")

    zip_column = ZIP_COLUMNS.get(table)
    if zip_column:
        invalid = connection.exec_driver_sql(
            f"SELECT count(*) FROM raw.{table} "
            f"WHERE {zip_column} IS NULL OR {zip_column} !~ '^[0-9]{{5}}$'"
        ).scalar_one()
        if invalid:
            raise ValueError(f"raw.{table}.{zip_column}: {invalid} invalid ZIP prefixes")

    return table, csv_rows, db_rows, perf_counter() - started


def main():
    load_dotenv(ROOT / ".env")
    paths = {name: ROOT / "data" / "raw" / filename for name, filename in DATASETS.items()}
    missing = [path.name for path in paths.values() if not path.is_file()]
    if missing:
        raise SystemExit("Missing files in data/raw: " + ", ".join(missing))

    engine = create_engine(
        URL.create(
            "postgresql+psycopg2",
            username=os.environ["PG_USER"],
            password=os.environ["PG_PASSWORD"],
            host=os.environ.get("PG_HOST", "127.0.0.1"),
            port=int(os.environ.get("PG_PORT", "5432")),
            database=os.environ.get("PG_DB", "olist_bi"),
        )
    )
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(184003212)"))
        connection.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS raw")
        counts = [load_table(connection, table, path) for table, path in paths.items()]

    print(f"{'Raw table':<26} {'CSV rows':>12} {'PostgreSQL rows':>16} {'Seconds':>10}")
    for table, csv_rows, db_rows, elapsed in counts:
        print(f"{table:<26} {csv_rows:>12,} {db_rows:>16,} {elapsed:>10.2f}")


if __name__ == "__main__":
    main()
