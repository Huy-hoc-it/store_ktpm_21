"""Build pinned A and B4 and run six isolated rounds in one Kaggle CPU session."""

import argparse
import base64
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import median
from time import monotonic, sleep

import requests

REPO = Path(__file__).resolve().parents[3]
BASELINE = "c5009257fb3488cf63ded9209795cb85cb839354"
PORT = "18082"
BASE_URL = f"http://127.0.0.1:{PORT}"
JVM_OPTIONS = ["-Xms256m", "-Xmx1024m"]


def output(*command, cwd=REPO, input_text=None):
    return subprocess.check_output(command, cwd=cwd, input=input_text, text=True).strip()


def mysql(statement):
    return output("mysql", "-uroot", "--batch", "--skip-column-names", input_text=statement)


def build(sha, directory):
    directory.mkdir()
    archive = directory / "source.tar"
    subprocess.run(["git", "archive", "-o", str(archive), sha], cwd=REPO, check=True)
    subprocess.run(["tar", "-xf", str(archive), "-C", str(directory)], check=True)
    archive.unlink()
    subprocess.run(["bash", "mvnw", "-B", "--no-transfer-progress", "-DskipTests", "package"],
                   cwd=directory, check=True)
    jar, = directory.glob("target/single-store-service-*.jar")
    return jar


def wait_for_api(process, schema):
    deadline = monotonic() + 180
    with requests.Session() as session:
        while monotonic() < deadline and process.poll() is None:
            try:
                if session.get(BASE_URL + "/api/health", timeout=2).status_code == 200:
                    versions = mysql("SELECT GROUP_CONCAT(version ORDER BY installed_rank) "
                                     f"FROM {schema}.flyway_schema_history WHERE success=1;")
                    if versions != "1,2":
                        raise RuntimeError(f"Unexpected Flyway versions: {versions}")
                    return
            except requests.RequestException:
                pass
            sleep(2)
    raise RuntimeError("API failed to start on the test database")


def run_round(number, version, repeat, sha, jar, destination, logs):
    unique = secrets.token_hex(6)
    schema = f"inventory_{unique}"
    user = f"inv_app_{unique}"
    monitor = f"inv_mon_{unique}"
    password = secrets.token_hex(24)
    monitor_pw = secrets.token_hex(24)
    mysql(f"CREATE DATABASE {schema} CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;")
    try:
        mysql(f"CREATE USER '{user}'@'localhost' IDENTIFIED BY '{password}';"
              f"GRANT ALL ON {schema}.* TO '{user}'@'localhost';"
              f"CREATE USER '{monitor}'@'localhost' IDENTIFIED BY '{monitor_pw}';"
              f"GRANT SELECT ON performance_schema.* TO '{monitor}'@'localhost';"
              f"GRANT SELECT ON {schema}.* TO '{monitor}'@'localhost';")
        env = {
            **os.environ, "SPRING_PROFILES_ACTIVE": "mysql", "SERVER_PORT": PORT,
            "SERVER_ADDRESS": "127.0.0.1", "SPRING_DATASOURCE_HIKARI_MAXIMUM_POOL_SIZE": "10",
            "DB_URL": f"jdbc:mysql://127.0.0.1:3306/{schema}?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=UTC",
            "DB_USERNAME": user, "DB_PASSWORD": password,
            "BOOTSTRAP_ADMIN_EMAIL": "benchmark-admin@example.test",
            "BOOTSTRAP_ADMIN_PASSWORD": "Test@9" + password,
            "JWT_SECRET": base64.b64encode(secrets.token_bytes(48)).decode("ascii"),
            "INVENTORY_BASE_URL": BASE_URL, "INVENTORY_DB_PORT": "3306", "INVENTORY_DB_NAME": schema,
            "INVENTORY_DB_USER": user, "INVENTORY_DB_PASSWORD": password, "INVENTORY_MYSQL_APP_USER": user,
            "INVENTORY_MONITOR_USER": monitor, "INVENTORY_MONITOR_PASSWORD": monitor_pw,
        }
        name = f"{number:02d}-{version}-repeat-{repeat}"
        log_path = logs / f"{name}.log"
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(["java", *JVM_OPTIONS, "-jar", str(jar)],
                                       env=env, stdout=log, stderr=subprocess.STDOUT)
            try:
                wait_for_api(process, schema)
                subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("benchmark.py")),
                                "--version", version, "--sha", sha, "--environment", "Kaggle CPU",
                                "--pid", str(process.pid), "--requests", "100", "--repeats", "1",
                                "--repeat-offset", str(repeat - 1), "--output", str(destination / name)],
                               env=env, check=True, cwd=REPO)
            except (RuntimeError, subprocess.CalledProcessError):
                print(f"Round {name} failed; see private log {log_path}", file=sys.stderr)
                raise
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
    finally:
        mysql(f"DROP USER IF EXISTS '{user}'@'localhost', '{monitor}'@'localhost'; DROP DATABASE {schema};")


def compare(destination, rounds):
    by_size = {}
    for number, (version, repeat) in enumerate(rounds, 1):
        run = destination / f"{number:02d}-{version}-repeat-{repeat}" / "adjustments.json"
        for result in json.loads(run.read_text(encoding="utf-8")):
            size = result["history_size"]
            pair = by_size.setdefault(size, {"A": [], "B4": []})
            pair[version].append(result["p95_success_ms"] if result["valid_for_comparison"] else None)
    comparison = {}
    for size, pair in by_size.items():
        result = {"p95_by_repeat_ms": pair, "decrease_percent": None}
        if all(len(values) == 3 and None not in values for values in pair.values()):
            result["p95_median_ms"] = {version: median(values) for version, values in pair.items()}
            a, b4 = (result["p95_median_ms"][version] for version in ("A", "B4"))
            result["decrease_percent"] = 100 * (a - b4) / a
        comparison[size] = result
    (destination / "comparison.json").write_text(json.dumps(comparison, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--b4", required=True, help="Pinned full SHA for the B4 application")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "linux" or not Path("/kaggle/working").is_dir():
        parser.error("Run this comparison in a Kaggle Linux notebook")
    if output("git", "rev-parse", args.b4 + "^{commit}") != args.b4:
        parser.error("--b4 must be the full commit SHA")
    mysql_version = mysql("SELECT VERSION();")
    if not mysql_version.startswith("8."):
        parser.error(f"Expected MySQL 8, found {mysql_version}")
    java_version = subprocess.check_output(["java", "--version"], text=True)
    if not java_version.splitlines()[0].split()[1].startswith("21."):
        parser.error("Install and select JDK 21")
    mysql("UPDATE performance_schema.setup_instruments SET ENABLED='YES', TIMED='YES' WHERE NAME='transaction';"
          "UPDATE performance_schema.setup_consumers SET ENABLED='YES' WHERE NAME='events_transactions_current';")
    destination = args.output.resolve()
    destination.mkdir(parents=True)
    rounds = [("A", 1), ("B4", 1), ("B4", 2), ("A", 2), ("A", 3), ("B4", 3)]
    shas = {"A": BASELINE, "B4": args.b4}
    machine = {
        "shas": shas, "runner_sha": output("git", "rev-parse", "HEAD"), "rounds": rounds,
        "cpu": output("lscpu"), "ram": Path("/proc/meminfo").read_text().splitlines()[0],
        "java": java_version, "mysql": mysql_version, "jvm_options": JVM_OPTIONS, "hikari_pool_size": 10,
        "requests": requests.__version__,
    }
    (destination / "environment.json").write_text(json.dumps(machine, indent=2), encoding="utf-8")
    (destination / "notes.md").write_text(
        "A–B4, B4–A, A–B4. JVM và schema mới theo lượt. Thời gian build, seed và warm-up nằm ngoài cửa sổ đo.\n"
        "Log ứng dụng lưu trong thư mục tạm riêng. Kiểm tra các lượt không hợp lệ trước khi công bố.\n",
        encoding="utf-8",
    )
    logs = Path(tempfile.mkdtemp(prefix="inventory-kaggle-logs-"))
    with tempfile.TemporaryDirectory(prefix="inventory-kaggle-") as tmp:
        working = Path(tmp)
        jars = {version: build(sha, working / version) for version, sha in shas.items()}
        for number, (version, repeat) in enumerate(rounds, 1):
            run_round(number, version, repeat, shas[version], jars[version], destination, logs)
    compare(destination, rounds)


if __name__ == "__main__":
    main()
