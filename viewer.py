"""Локальный просмотр учебной БД в DBeaver Community для Windows x64."""
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import urllib.request
import zipfile
from xml.etree import ElementTree as ET

import psycopg2
import local

HOME = Path.home() / "DBeaver-Studio"
WORK = HOME / "studio-local"
PASS = local.ROOT / "viewer.pgpass"
EXE = HOME / "dbeaver/dbeaver.exe"
NAME = "Studio PostgreSQL"


def download(name, url, checksum):
    path = HOME / name
    if not path.exists():
        print("Downloading", name, flush=True)
        urllib.request.urlretrieve(url, path.with_suffix(".part"))
        path.with_suffix(".part").rename(path)
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest().upper() != checksum:
            raise SystemExit(f"Checksum mismatch: {path}")
    return path


def install():
    HOME.mkdir(exist_ok=True)
    if not EXE.exists():
        archive = download("dbeaver.zip",
            "https://github.com/dbeaver/dbeaver/releases/download/26.3.1/dbeaver-ce-26.3.1-windows-x86_64.zip",
            "E1042B54580D055EBFA45E838583F1AD7C93CB53DBB03A7EE482DBB5BF72EA12")
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(HOME)
    jar = download("postgresql.jar",
        "https://repo.maven.apache.org/maven2/org/postgresql/postgresql/42.7.15/postgresql-42.7.15.jar",
        "9776FCA62DFC84F312D5C1AFF9791F6F3CF56D518A8ECA4A3A8DCA7A95EF8881")
    drivers = WORK / ".metadata/.config/drivers.xml"
    drivers.parent.mkdir(parents=True, exist_ok=True)
    root = ET.parse(drivers).getroot() if drivers.exists() else ET.Element("drivers")
    provider = root.find("provider[@id='postgresql']")
    if provider is None:
        provider = ET.SubElement(root, "provider", id="postgresql")
    driver = provider.find("driver[@id='postgres-jdbc']")
    if driver is None:
        driver = ET.SubElement(provider, "driver", id="postgres-jdbc", custom="false",
                               name="PostgreSQL", port="5432", categories="sql",
                               url="jdbc:postgresql://{host}[:{port}]/[{database}]",
                               **{"class": "org.postgresql.Driver"})
    # The built-in Maven dependencies live in a different cache for packaged apps.
    # This dedicated workspace needs only the already verified JDBC jar.
    changed = False
    for artifact in ("org.postgresql:postgresql", "net.postgis:postgis-jdbc",
                     "net.postgis:postgis-geometry", "com.github.waffle:waffle-jna"):
        path = f"maven:/{artifact}:RELEASE"
        lib = driver.find(f"library[@path='{path}']")
        if lib is None:
            lib = ET.SubElement(driver, "library", type="jar", path=path, custom="false")
        if lib.get("disabled") != "true":
            lib.set("disabled", "true")
            changed = True
    if not any(lib.get("path", "").replace("${home}", str(Path.home())) == str(jar)
               for lib in driver.findall("library")):
        ET.SubElement(driver, "library", type="jar", path=str(jar), custom="true")
        changed = True
    if changed:
        tmp = drivers.with_suffix(".tmp")
        ET.ElementTree(root).write(tmp, encoding="utf-8", xml_declaration=True)
        tmp.replace(drivers)


def prepare():
    if not local.ENV.exists():
        raise SystemExit("Run first-run.cmd first.")
    local.database()
    if PASS.exists():
        return
    password = secrets.token_urlsafe(32)
    with psycopg2.connect(host="127.0.0.1", port=local.PORT, dbname="studio", user="postgres",
                          password=(local.ROOT / "owner.pw").read_text()) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE ROLE studio_viewer LOGIN PASSWORD %s", (password,))
            cur.execute("ALTER ROLE studio_viewer SET default_transaction_read_only = on")
            cur.execute("GRANT CONNECT ON DATABASE studio TO studio_viewer")
            cur.execute("CREATE SCHEMA demo AUTHORIZATION studio")
            cur.execute("SET LOCAL ROLE studio")
            cur.execute("CREATE VIEW demo.users AS SELECT id, username, role, active FROM public.users")
            cur.execute("GRANT USAGE ON SCHEMA public, demo TO studio_viewer")
            cur.execute("""GRANT SELECT ON demo.users, public.appointments, public.employees,
                        public.shifts, public.techniques, public.employee_techniques, public.plans,
                        public.roles, public.subscriptions, public.subscription_events,
                        public.audit_events TO studio_viewer""")
    PASS.write_text(f"127.0.0.1:{local.PORT}:studio:studio_viewer:{password}\n", encoding="ascii")


def launch():
    config = WORK / "General/.dbeaver/data-sources.json"
    existing = json.loads(config.read_text(encoding="utf-8-sig"))["connections"] if config.exists() else {}
    connection = f"name={NAME}|connect=true"
    if any(item.get("name") == NAME for item in existing.values()):
        connection += "|create=false"
    else:
        connection += (f"|driver=postgres-jdbc|host=127.0.0.1|port={local.PORT}|database=studio"
                       "|user=studio_viewer|auth=postgres_pgpass|save=true|savePassword=true")
    subprocess.Popen([EXE, "-data", WORK, "-nl", "ru", "-nosplash", "-con", connection,
                      "-f", Path("database/demo.sql").resolve()],
                     env={**os.environ, "PGPASSFILE": str(PASS)})


if __name__ == "__main__":
    prepare()
    install()
    launch()
