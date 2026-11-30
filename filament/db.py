import os
from contextlib import contextmanager

import pyodbc

DB_NAME = "Filamentverwaltung"
APP_LOGIN = "filament_app"


def connect(database=DB_NAME, *, admin=False, autocommit=False):
    username = "sa" if admin else APP_LOGIN
    env_key = "MSSQL_SA_PASSWORD" if admin else "DB_APP_PASSWORD"
    password = os.environ[env_key].replace("}", "}}")
    return pyodbc.connect(
        "DRIVER={ODBC Driver 18 for SQL Server};SERVER=tcp:db,1433;"
        f"DATABASE={database};UID={username};PWD={{{password}}};"
        "Encrypt=yes;TrustServerCertificate=yes",
        autocommit=autocommit,
        timeout=5,
    )


@contextmanager
def transaction(*, admin=False):
    connection = connect(admin=admin)
    try:
        cursor = connection.cursor()
        cursor.execute("SET ARITHABORT ON;")
        yield cursor
        connection.commit()
    finally:
        connection.close()
