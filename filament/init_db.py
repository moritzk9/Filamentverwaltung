import os
from pathlib import Path

from .db import admin_login, app_login, connect, database_name, transaction


def bootstrap(database, login):
    quoted_database = "[" + database.replace("]", "]]") + "]"
    quoted_login = "[" + login.replace("]", "]]") + "]"
    connection = connect("master", admin=True, autocommit=True)
    try:
        cursor = connection.cursor()
        cursor.execute(
            "DECLARE @database sysname = ?, @statement nvarchar(max) = ?; "
            "IF DB_ID(@database) IS NULL EXEC (@statement);",
            database,
            f"CREATE DATABASE {quoted_database};",
        )
        password = os.environ["DB_APP_PASSWORD"].replace("'", "''")
        cursor.execute(
            "DECLARE @login sysname = ?, @statement nvarchar(max) = ?; "
            "IF SUSER_ID(@login) IS NULL EXEC (@statement);",
            login,
            f"CREATE LOGIN {quoted_login} WITH PASSWORD = N'{password}', CHECK_POLICY = ON;",
        )
    finally:
        connection.close()


def main():
    database = database_name()
    if database.strip().casefold() in {"master", "model", "msdb", "tempdb"}:
        raise ValueError("MSSQL_DATABASE muss eine eigene Anwendungsdatenbank bezeichnen.")
    login = app_login()
    if admin_login() != login:
        bootstrap(database, login)

    with transaction(admin=True) as cursor:
        cursor.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"), login)
        while cursor.nextset():
            pass
    with transaction() as cursor:
        cursor.execute("SELECT TOP (0) id FROM dbo.Variant;")
    print("Datenbank, Tabellen und App-Konto sind bereit.")


if __name__ == "__main__":
    main()
