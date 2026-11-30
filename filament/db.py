import os
import re
from contextlib import contextmanager

import pyodbc


def configured_sql_name(key, default):
    name = os.environ.get(key) or default
    if not name.strip() or "\0" in name or len(name.encode("utf-16-le")) > 256:
        raise ValueError(f"{key} muss einen gültigen SQL-Namen mit höchstens 128 UTF-16-Codeeinheiten enthalten.")
    return name


def app_login():
    return configured_sql_name("DB_APP_USER", "filament_app")


def admin_login():
    return configured_sql_name("MSSQL_ADMIN_USER", "sa")


def database_name():
    return configured_sql_name("MSSQL_DATABASE", "Filamentverwaltung")


def connect(database=None, *, admin=False, autocommit=False):
    host = os.environ.get("MSSQL_HOST", "db").strip()
    port = os.environ.get("MSSQL_PORT", "1433").strip()
    trust_certificate = os.environ.get("MSSQL_TRUST_SERVER_CERTIFICATE", "yes" if host == "db" else "no").lower()
    if not re.fullmatch(r"[a-zA-Z0-9_.:\[\]%-]+", host):
        raise ValueError("MSSQL_HOST muss eine IP-Adresse oder einen Hostnamen enthalten.")
    if not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535:
        raise ValueError("MSSQL_PORT muss zwischen 1 und 65535 liegen.")
    if trust_certificate not in ("yes", "no"):
        raise ValueError("MSSQL_TRUST_SERVER_CERTIFICATE muss yes oder no sein.")

    username = admin_login() if admin else app_login()
    env_key = "MSSQL_SA_PASSWORD" if admin else "DB_APP_PASSWORD"
    password = os.environ[env_key].replace("}", "}}")
    username = username.replace("}", "}}")
    database = (database_name() if database is None else database).replace("}", "}}")
    return pyodbc.connect(
        f"DRIVER={{ODBC Driver 18 for SQL Server}};SERVER=tcp:{host},{port};"
        f"DATABASE={{{database}}};UID={{{username}}};PWD={{{password}}};"
        f"Encrypt=yes;TrustServerCertificate={trust_certificate}",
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
