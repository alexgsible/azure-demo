"""Give each function's identity read/write access to the databases it uses.

Azure roles do not cover data inside SQL, so this runs after terraform apply,
signed in as the pipeline identity, which is the SQL administrator.

Usage: python grant_sql_access.py <file holding the sql_access output as JSON>
"""
import json
import re
import sys
import time
import uuid

ROLES = ("db_datareader", "db_datawriter")
PREFIX = "id-func-"  # Only users with this prefix are ever changed here.


def plan_statements(wanted, existing):
    """wanted: {name: client_id}; existing: {name: sid bytes}. Returns SQL."""
    statements = []
    sids = {name: uuid.UUID(client_id).bytes_le for name, client_id in wanted.items()}
    for name in wanted:
        if not re.fullmatch(r"id-func-[a-z0-9-]+", name):
            raise ValueError(f"unexpected identity name: {name}")
    for name, sid in existing.items():
        # Access was removed, or the identity was rebuilt with a new ID.
        if name.startswith(PREFIX) and sids.get(name) != bytes(sid)[:16]:
            statements.append(f"DROP USER [{name.replace(']', ']]')}]")
    for name, sid in sids.items():
        if name not in existing or bytes(existing[name])[:16] != sid:
            statements.append(f"CREATE USER [{name}] WITH SID = 0x{sid.hex()}, TYPE = E")
        statements += [f"ALTER ROLE {role} ADD MEMBER [{name}]" for role in ROLES]
    return statements


def connect(server, database):
    import struct

    import mssql_python
    from azure.identity import AzureCliCredential

    token = AzureCliCredential().get_token("https://database.windows.net/.default").token.encode("utf-16-le")
    packed = struct.pack(f"<I{len(token)}s", len(token), token)
    conn = f"Server={server};Database={database};Encrypt=yes;"
    for attempt in range(1, 11):
        try:
            return mssql_python.connect(conn, autocommit=True, attrs_before={1256: packed})
        except mssql_python.Error as error:
            # A paused database takes about a minute to wake up.
            if attempt == 10:
                raise
            print(f"{database}: not ready (attempt {attempt}): {error}")
            time.sleep(20)


def main():
    with open(sys.argv[1], encoding="utf-8") as file:
        access = json.load(file)
    for database, info in access.items():
        wanted = {user["name"]: user["client_id"] for user in info["users"]}
        connection = connect(info["server"], database)
        cursor = connection.cursor()
        cursor.execute("SELECT name, sid FROM sys.database_principals WHERE type = 'E'")
        existing = {row[0]: row[1] for row in cursor.fetchall()}
        for statement in plan_statements(wanted, existing):
            print(f"{database}: {statement}")
            cursor.execute(statement)
        connection.close()
    print("SQL access is up to date.")


if __name__ == "__main__":
    main()
