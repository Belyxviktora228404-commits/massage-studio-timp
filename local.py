"""Windows launcher. Store the database and secrets outside the source tree."""
import os
import secrets
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address

os.chdir(Path(__file__).parent)
# A packaged Windows app can virtualize LocalAppData. Pin the physical directory
# locally when Explorer and the installer see different copies of the profile.
root_file = Path(".venv/studio-root.txt")
if root_file.is_file():
    ROOT = Path(root_file.read_text(encoding="utf-8-sig").strip())
    if not ROOT.is_absolute() or not (ROOT / ".env").is_file():
        raise SystemExit(f"Studio data directory unavailable. Check {root_file.resolve()}")
else:
    ROOT = Path(os.environ["LOCALAPPDATA"]) / "MassageStudioBT51"
ROOT.mkdir(exist_ok=True)
ENV = ROOT / ".env"
os.environ["STUDIO_ENV"] = str(ENV)
DATA = ROOT / "data"
BIN = Path(os.environ.get("STUDIO_PG_BIN", ROOT / "pgsql" / "bin"))
PORT = 55451


def configure():
    from cryptography.fernet import Fernet
    if not ENV.exists():
        if DATA.exists():
            raise SystemExit("Restore your .env before continuing")
        password = secrets.token_urlsafe(27)
        with ENV.open("x", encoding="utf8") as file:
            print(f"DATABASE_URL=postgresql+psycopg2://studio:{password}@127.0.0.1:{PORT}/studio", file=file)
            print("SECRET_KEY=" + secrets.token_hex(32), file=file)
            print("FERNET_KEY=" + Fernet.generate_key().decode(), file=file)
            print("DEMO_PASSWORD=" + secrets.token_urlsafe(12), file=file)
            print("SESSION_COOKIE_SECURE=true", file=file)


def portable_postgres():
    """Fetch the pinned Windows x64 distribution only on first setup."""
    import hashlib
    import io
    import tarfile
    import urllib.request
    import zipfile
    if (BIN / "initdb.exe").exists():
        return
    if "STUDIO_PG_BIN" in os.environ:
        raise SystemExit("Check STUDIO_PG_BIN")
    jar = ROOT / "pg.jar"
    expected = "789d0261833f6c1fc9ea9e0a882ba5ef5d49366144516a44ed6fd7461d08c3f8"
    if not jar.exists() or hashlib.sha256(jar.read_bytes()).hexdigest() != expected:
        url = ("https://repo.maven.apache.org/maven2/io/zonky/test/postgres/"
               "embedded-postgres-binaries-windows-amd64/18.7.0/"
               "embedded-postgres-binaries-windows-amd64-18.7.0.jar")
        print("Downloading PostgreSQL 18.7 (Windows x64)")
        urllib.request.urlretrieve(url, jar)
    if hashlib.sha256(jar.read_bytes()).hexdigest() != expected:
        raise SystemExit("PostgreSQL download checksum mismatch")
    with zipfile.ZipFile(jar) as archive:
        payload = archive.read("postgres-windows-x86_64.txz")
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:xz") as bundle:
        bundle.extractall(ROOT / "pgsql", filter="data")


def database(*, initialize=False):
    import psycopg2
    from dotenv import dotenv_values
    from urllib.parse import urlparse
    url = dotenv_values(ENV)["DATABASE_URL"]
    try:
        conn = psycopg2.connect(url.replace("+psycopg2", ""), connect_timeout=2)
    except psycopg2.OperationalError:
        pass
    else:
        conn.close()
        return
    if not DATA.exists():
        if (ROOT / "owner.pw").exists():
            raise SystemExit(f"Existing database directory is unavailable: {DATA}. Check access or restore it.")
        if not initialize:
            raise SystemExit("Database not initialized. Run first-run.cmd to finish installation.")
        pw = ROOT / "init.pw"
        try:
            file = pw.open("x", encoding="ascii")
        except FileExistsError:
            raise SystemExit("Database setup is already running or was interrupted. Check init.pw.") from None
        try:
            with file:
                file.write(secrets.token_urlsafe(32))
            subprocess.run([BIN / "initdb.exe", "-D", DATA, "-U", "postgres",
                            "-A", "scram-sha-256", "--pwfile", pw, "-E", "UTF8", "--locale=C"],
                           check=True, stdout=subprocess.DEVNULL)
            pw.rename(ROOT / "owner.pw")
        except subprocess.CalledProcessError:
            raise SystemExit("PostgreSQL setup failed. See the initdb error above.") from None
        finally:
            pw.unlink(missing_ok=True)
    if not (DATA / "PG_VERSION").is_file() or not (ROOT / "owner.pw").is_file():
        raise SystemExit(f"Incomplete PostgreSQL installation. Check {ROOT} before continuing.")
    if not (DATA / "postmaster.pid").exists():
        with (ROOT / "postgres.log").open("ab") as log:
            subprocess.Popen([BIN / "postgres.exe", "-D", DATA, "-p", str(PORT), "-h", "127.0.0.1"],
                             stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                             creationflags=subprocess.CREATE_NO_WINDOW)
    for _ in range(40):
        try:
            con = psycopg2.connect(host="127.0.0.1", port=PORT, database="postgres",
                                   user="postgres", password=(ROOT / "owner.pw").read_text())
            break
        except psycopg2.OperationalError:
            time.sleep(.5)
    else:
        raise SystemExit(f"See {ROOT / 'postgres.log'}")
    con.autocommit = True
    with con.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname='studio'")
        if not cur.fetchone():
            cur.execute("CREATE ROLE studio LOGIN PASSWORD %s", (urlparse(url).password,))
        for name in ("studio", "studio_test"):
            cur.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,))
            if not cur.fetchone():
                cur.execute("CREATE DATABASE " + name + " OWNER studio")
    con.close()


def certificate():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    keypath, certpath = ROOT / "localhost.key", ROOT / "localhost.pem"
    now = datetime.now(timezone.utc)
    if not (certpath.exists() and keypath.exists()) or x509.load_pem_x509_certificate(
            certpath.read_bytes()).not_valid_after_utc <= now:
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "localhost")])
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=180))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                    x509.IPAddress(ip_address("127.0.0.1"))]), critical=False)
                .sign(key, hashes.SHA256()))
        certpath.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        keypath.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                            serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(certpath), str(keypath)


if __name__ == "__main__":
    action = sys.argv[1]
    if action in ("setup", "db"):
        portable_postgres()
        configure()
    if not ENV.exists():
        raise SystemExit("Run setup.ps1 first")
    database(initialize=action in ("setup", "db"))
    if action == "setup":
        for task in ("database.init_db", "database.seed"):
            subprocess.run([sys.executable, "-m", task], check=True)
    elif action in ("start", "serve"):
        from application import create_app
        app = create_app()
        tls = certificate()
        if action == "start":
            import socket
            from threading import Timer
            address = "https://127.0.0.1:5051/"
            with socket.socket() as sock:
                if sock.connect_ex(("127.0.0.1", 5051)) == 0:
                    webbrowser.open(address)
                    raise SystemExit(0)
            Timer(1, webbrowser.open, args=[address]).start()
        app.run(host="127.0.0.1", port=5051, ssl_context=tls, debug=False, use_reloader=False)
