"""Writes nflverse weekly player stats to dbo.player_stats."""
import csv
import io
import json
import logging
import struct
import time

import pyodbc

TABLE = "player_stats"
KEY = ("player_id", "season", "week")
BATCH = 1000


def connect(server, database, token):
    packed = token.encode("utf-16-le")
    packed = struct.pack(f"<I{len(packed)}s", len(packed), packed)
    text = f"Driver={{ODBC Driver 18 for SQL Server}};Server={server};Database={database};Encrypt=yes;"
    for attempt in range(1, 9):
        try:
            return pyodbc.connect(text, attrs_before={1256: packed}, timeout=30)
        except pyodbc.Error as error:
            # A paused database takes about a minute to wake up.
            if attempt == 8:
                raise
            logging.warning("Database not ready (attempt %d): %s", attempt, error)
            time.sleep(15)


def table_columns(cursor):
    """Column names and SQL types, read from the database itself."""
    cursor.execute(
        "SELECT COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME = ?",
        TABLE,
    )
    return {name: f"{kind}({size})" if size else kind for name, kind, size in cursor.fetchall()}


def merge_sql(columns):
    """Updates rows that match on the key and inserts the rest."""
    fields = ", ".join(f"[{name}] {kind}" for name, kind in columns.items())
    names = ", ".join(f"[{name}]" for name in columns)
    values = ", ".join(f"s.[{name}]" for name in columns)
    updates = ", ".join(f"t.[{name}] = s.[{name}]" for name in columns if name not in KEY)
    match = " AND ".join(f"t.[{name}] = s.[{name}]" for name in KEY)
    return (
        f"MERGE dbo.{TABLE} WITH (HOLDLOCK) AS t "
        f"USING (SELECT * FROM OPENJSON(?) WITH ({fields})) AS s ON {match} "
        f"WHEN MATCHED THEN UPDATE SET {updates} "
        f"WHEN NOT MATCHED THEN INSERT ({names}) VALUES ({values});"
    )


def load(connection, text):
    """Loads the whole file or, if anything fails, none of it."""
    reader = csv.DictReader(io.StringIO(text, newline=""))
    header = reader.fieldnames or []
    missing = [name for name in KEY if name not in header]
    if missing:
        raise ValueError(f"Not a weekly player stats file: no column {', '.join(missing)}")

    cursor = connection.cursor()
    known = table_columns(cursor)
    columns = {name: known[name] for name in header if name in known}
    ignored = [name for name in header if name not in known]
    if ignored:
        logging.warning("Ignored columns that the table does not have: %s", ", ".join(ignored))

    # Blank cells are left out of the JSON, so they become NULL.
    rows = [{k: r[k] for k in columns if r[k] not in ("", "NA", None)} for r in reader]
    sql = merge_sql(columns)
    try:
        for start in range(0, len(rows), BATCH):
            cursor.setinputsizes([(pyodbc.SQL_WVARCHAR, 0, 0)])  # NVARCHAR(MAX)
            cursor.execute(sql, json.dumps(rows[start : start + BATCH]))
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return len(rows)
