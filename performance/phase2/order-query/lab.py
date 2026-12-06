"""Run a packaged application against a new, disposable MySQL 8.4 container."""
import base64
from contextlib import contextmanager
import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request


def request(base, path, token=None, body=None, method=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data, headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def sql(container, statement):
    # Only the new container's root user may inspect the server log.
    command = ['docker', 'exec', '-i', container, 'sh', '-c',
               'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot -h127.0.0.1 '
               '--batch --skip-column-names --default-character-set=utf8mb4 "$MYSQL_DATABASE"']
    result = subprocess.run(command, input=statement, text=True, encoding="utf-8",
                            capture_output=True, timeout=30, check=True)
    return result.stdout.strip()


@contextmanager
def mysql():
    env = dict(os.environ, MYSQL_USER="q_app", MYSQL_DATABASE="q_fixture",
               MYSQL_PASSWORD=secrets.token_hex(24), MYSQL_ROOT_PASSWORD=secrets.token_hex(24))
    container = subprocess.check_output([
        "docker", "run", "--rm", "-d", "-p", "127.0.0.1::3306",
        "-e", "MYSQL_USER", "-e", "MYSQL_PASSWORD", "-e", "MYSQL_DATABASE",
        "-e", "MYSQL_ROOT_PASSWORD", "mysql:8.4"
    ], env=env, text=True).strip()
    try:
        for _ in range(90):
            try:
                version = sql(container, "SELECT VERSION()")
                print(f"MySQL {version}", flush=True)
                break
            except subprocess.CalledProcessError:
                time.sleep(1)
        else:
            raise RuntimeError("MySQL did not start")
        address = subprocess.check_output(["docker", "port", container, "3306/tcp"], text=True).strip()
        yield container, address, env["MYSQL_PASSWORD"]
    finally:
        subprocess.run(["docker", "stop", container], check=True, stdout=subprocess.DEVNULL, timeout=60)


@contextmanager
def application(jar, address, db_password):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    password = "Test@9" + secrets.token_hex(16)
    email = "admin@example.test"
    env = dict(os.environ, SPRING_PROFILES_ACTIVE="mysql", SERVER_ADDRESS="127.0.0.1",
               SERVER_PORT=str(port), DB_USERNAME="q_app", DB_PASSWORD=db_password,
               DB_URL=f"jdbc:mysql://{address}/q_fixture?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=Asia/Bangkok",
               JWT_SECRET=base64.b64encode(secrets.token_bytes(48)).decode(),
               BOOTSTRAP_ADMIN_EMAIL=email, BOOTSTRAP_ADMIN_PASSWORD=password)
    with tempfile.TemporaryDirectory() as work:
        proc = subprocess.Popen(["java", "-Duser.timezone=UTC", "-jar", str(jar.resolve(strict=True))],
                                env=env, cwd=work, stdout=subprocess.DEVNULL)
        try:
            for _ in range(90):
                if proc.poll() is not None:
                    raise RuntimeError("Spring Boot failed to start")
                try:
                    status, login = request(base, "/api/auth/login", body={"email": email, "password": password})
                    if status == 200 and login["role"] == "ADMIN":
                        break
                except urllib.error.URLError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("Bootstrap admin not ready")
            tokens = {"admin": login["accessToken"]}
            for name in ("alice", "bob"):
                status, user = request(base, "/api/auth/register", body={
                    "fullName": name, "email": name + "@example.test", "password": password})
                if status != 201:
                    raise RuntimeError(f"Registration failed with HTTP {status}")
                tokens[name] = user["accessToken"]
            yield base, tokens
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
