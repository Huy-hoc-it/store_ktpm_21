"""A private MySQL process and one unmodified Spring Boot jar per run."""
import base64
from contextlib import contextmanager
from http.client import HTTPConnection
import json
import os
import re
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import time

import pymysql


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(check, process, timeout=60):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if process.poll() is not None:
            raise RuntimeError(f"Child exited with code {process.returncode}")
        if check():
            return
        time.sleep(.15)
    raise TimeoutError("Startup timed out")


def http(port, path, payload=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    conn = HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        body = None if payload is None else json.dumps(payload)
        conn.request("GET" if body is None else "POST", path, body, headers)
        response = conn.getresponse()
        raw = response.read()
        return response.status, json.loads(raw) if raw else {}, response.getheader("Retry-After"), len(raw)
    finally:
        conn.close()


class Database:
    """No external DSN, service name, PID or data directory is accepted."""
    def __init__(self, home):
        server = shutil.which("mysqld")
        if not server:
            raise RuntimeError("Add the MySQL 8 bin directory to PATH")
        self.port = free_port()
        self.data = home / "data"
        self.password = secrets.token_hex(20)
        self.admin = secrets.token_hex(20)
        self.process = None
        self.command = [server, "--no-defaults", f"--datadir={self.data}", "--bind-address=127.0.0.1",
                        f"--port={self.port}", "--mysqlx=OFF", "--innodb-buffer-pool-size=128M",
                        f"--pid-file={home / 'mysql.pid'}", f"--log-error={home / 'mysql.log'}"]
        if os.name != "nt":
            self.command += [f"--socket={home / 'mysql.sock'}", f"--secure-file-priv={home}"]
            if os.geteuid() == 0:
                shutil.chown(home, user="mysql")
                self.command.append("--user=mysql")
        subprocess.run(self.command + ["--initialize-insecure"], check=True, timeout=90)
        init = home / "first-start.sql"
        init.write_text(
            f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{self.admin}';\n"
            "CREATE DATABASE store_r;\n"
            f"CREATE USER 'runner'@'127.0.0.1' IDENTIFIED BY '{self.password}';\n"
            "GRANT ALL ON store_r.* TO 'runner'@'127.0.0.1';\n", encoding="ascii")
        init.chmod(0o600)
        if os.name != "nt" and os.geteuid() == 0:
            shutil.chown(init, user="mysql")
        self.start(f"--init-file={init}")
        try:
            wait_for(self.up, self.process)
        except BaseException:
            self.close()
            raise
        finally:
            init.unlink(missing_ok=True)

    def start(self, *extra):
        if self.process and self.process.poll() is None:
            raise RuntimeError("Previous lab MySQL is still running")
        self.process = subprocess.Popen(self.command + list(extra))

    def sql(self, statement, admin=False, connect_timeout=1):
        with pymysql.connect(host="127.0.0.1", port=self.port, database="store_r",
                             user="root" if admin else "runner",
                             password=self.admin if admin else self.password,
                             connect_timeout=connect_timeout, read_timeout=2, write_timeout=2) as db:
            with db.cursor() as cur:
                cur.execute(statement)
                return cur.fetchall()

    def up(self):
        try:
            return self.sql("SELECT 1", connect_timeout=.15) == ((1,),)
        except pymysql.MySQLError:
            return False

    def stop(self):
        data, port, schema = self.sql("SELECT @@datadir, @@port, DATABASE()")[0]
        if (self.process.poll() is not None or Path(data).resolve() != self.data.resolve()
                or port != self.port or schema != "store_r"):
            raise RuntimeError("Refusing to stop an unverified database")
        self.sql("SHUTDOWN", admin=True)
        self.process.wait(timeout=25)

    def close(self):
        if self.process.poll() is None:
            try:
                self.stop()
            finally:
                if self.process.poll() is None:
                    self.process.terminate()
                    self.process.wait(timeout=15)


@contextmanager
def lab(jar, settings=None, *, bootstrap=None, heap="512m", meter=None):
    with tempfile.TemporaryDirectory(prefix="store-r-") as directory:
        home = Path(directory).resolve()
        db = Database(home)
        try:
            port = free_port()
            settings = settings or {}
            env = dict(os.environ)
            env.update(SPRING_PROFILES_ACTIVE="mysql", SERVER_ADDRESS="127.0.0.1", SERVER_PORT=str(port),
                       DB_URL=f"jdbc:mysql://127.0.0.1:{db.port}/store_r?useSSL=false&allowPublicKeyRetrieval=true"
                              "&connectTimeout=800&serverTimezone=Asia/Bangkok",
                       DB_USERNAME="runner", DB_PASSWORD=db.password,
                       BOOTSTRAP_ADMIN_EMAIL="", BOOTSTRAP_ADMIN_PASSWORD="",
                       JWT_SECRET=base64.b64encode(secrets.token_bytes(48)).decode(),
                       SPRING_APPLICATION_JSON=json.dumps({"spring.datasource.hikari": {
                           "register-mbeans": True, "maximum-pool-size": 10,
                           "connection-timeout": 800, "validation-timeout": 500}}), **settings)
            log = home / "api.log"
            if bootstrap:
                env.update(BOOTSTRAP_ADMIN_EMAIL=bootstrap[0], BOOTSTRAP_ADMIN_PASSWORD=bootstrap[1])
            launch = ["-jar", str(Path(jar).resolve())]
            if meter is not None:
                launch = [f"-Dloader.path={meter}", "-Dloader.main=Meter", "-cp", str(Path(jar).resolve()),
                          "org.springframework.boot.loader.launch.PropertiesLauncher"]
            with log.open("wb") as output:
                api = subprocess.Popen(["java", "-Xms256m", "-Xmx" + heap, *launch],
                                       env=env, stdout=output, stderr=subprocess.STDOUT)
                try:
                    def live():
                        try:
                            return http(port, "/api/health")[0] == 200
                        except OSError:
                            return False

                    try:
                        wait_for(live, api, 120)
                    except (RuntimeError, TimeoutError) as failure:
                        errors = re.findall(r"(?:Caused by: |Reason: |^)([\w.]+(?:Exception|Error)):",
                                            log.read_text(encoding="utf8", errors="replace"), re.M)
                        raise RuntimeError(f"JVM startup failed: {errors[-6:]}") from failure
                    versions = db.sql("SELECT version, success FROM flyway_schema_history ORDER BY installed_rank")
                    tables = {t for t, in db.sql("SHOW TABLES")}
                    if versions != (("1", 1), ("2", 1)) or tables != {
                            "flyway_schema_history", "users", "products", "orders", "order_items",
                            "inventory_movements", "cart_items"}:
                        raise RuntimeError("Unexpected schema or migrations")
                    yield db, port, api, log
                finally:
                    if api.poll() is None:
                        api.terminate()
                        api.wait(timeout=30)
        finally:
            db.close()
