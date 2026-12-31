"""Opens the stats database for the loader and the web API."""
import contextlib
import logging
import os
import struct
import time

import pyodbc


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


@contextlib.contextmanager
def session(credential):
    """A connection that closes when the with block ends, even after an error."""
    token = credential.get_token("https://database.windows.net/.default").token
    connection = connect(os.environ["SQL_STATS_SERVER"], os.environ["SQL_STATS_DATABASE"], token)
    try:
        yield connection
    finally:
        connection.close()
