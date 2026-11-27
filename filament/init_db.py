import os
from pathlib import Path

from .db import connect, transaction


def main():
    connection = connect("master", admin=True, autocommit=True)
    try:
        cursor = connection.cursor()
        cursor.execute(
            "IF DB_ID(N'Filamentverwaltung') IS NULL CREATE DATABASE Filamentverwaltung;"
        )
        password = os.environ["DB_APP_PASSWORD"].replace("'", "''")
        cursor.execute(
            "IF SUSER_ID(N'filament_app') IS NULL "
            f"CREATE LOGIN filament_app WITH PASSWORD = N'{password}', CHECK_POLICY = ON;"
        )
    finally:
        connection.close()

    with transaction(admin=True) as cursor:
        cursor.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
        while cursor.nextset():
            pass
    with transaction() as cursor:
        cursor.execute("SELECT TOP (0) id FROM dbo.Variant;")
    print("Datenbank, Tabellen und App-Konto sind bereit.")


if __name__ == "__main__":
    main()
