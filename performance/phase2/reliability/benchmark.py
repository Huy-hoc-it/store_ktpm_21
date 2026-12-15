"""Run an isolated R comparison. See README.md before running a recorded pair."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import subprocess
import time

import psutil

from audit import purchase
from lab import http, lab, wait_for
from metrics import csv_file, events, recovery, samples, summary
from timeline import measure

HERE = Path(__file__).resolve().parent
BASE = "c5009257fb3488cf63ded9209795cb85cb839354"
CIRCUIT = {"DB_PROBE_TIMEOUT_MS": "1500", "CATALOG_WINDOW": "20", "CATALOG_MIN_CALLS": "10",
           "CATALOG_FAILURE_PERCENT": "50", "CATALOG_OPEN_SECONDS": "10", "CATALOG_HALF_OPEN_CALLS": "3"}
MONITOR = {"LOGGING_LEVEL_ORG_SPRINGFRAMEWORK_ORM_JPA": "DEBUG",
           "LOGGING_LEVEL_VN_EDU_SALES_INFRASTRUCTURE_RELIABILITY": "DEBUG"}


def command(*cmd):
    return subprocess.check_output(cmd, text=True, encoding="utf8", errors="replace",
                                   stderr=subprocess.STDOUT).strip()


def sha(repo, pilot):
    if not pilot and command("git", "-C", str(repo), "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Commit tracked changes before measuring")
    return command("git", "-C", str(repo), "rev-parse", "HEAD")


def save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


@contextmanager
def sampler(api, folder):
    path = folder / "pool.csv"
    with path.open("wb") as stream:
        process = subprocess.Popen(["java", "--add-modules", "jdk.attach", str(HERE / "PoolSample.java"),
                                    str(api.pid)], stdout=stream)
        try:
            wait_for(lambda: path.stat().st_size > 0, process, 20)
            yield path
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)


def warm(port, seconds):
    # The measured SKU is never bought during warm-up.
    def get(_):
        status, product, *_ = http(port, "/api/products/2")
        if status != 200 or product["sku"] != "MS-001":
            raise AssertionError("Warm-up failed")

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(get, range(5)))
        start = time.monotonic()
        for tick in range(10 * seconds):
            time.sleep(max(0, start + tick / 10 - time.monotonic()))
            get(tick)
        time.sleep(max(0, start + seconds - time.monotonic()))


def run(repo, label, repeat, args):
    jar = repo / "target/single-store-service-0.0.1-SNAPSHOT.jar"
    app = sha(repo, args.pilot)
    runner = getattr(args, "runner_sha", None) or sha(HERE, args.pilot)
    if label == "A" and app != BASE:
        raise ValueError("Wrong baseline commit")
    if label == "B2" and app != runner:
        raise ValueError("Use the same frozen B2 checkout for the app and the runner")
    timing = (3, 10, 30) if args.pilot else (30, 60, 120)
    warmup = 2 if args.pilot else 30
    dest = args.output / label / "R" / str(repeat)
    dest.mkdir(parents=True, exist_ok=False)
    print(f"Starting {label} #{repeat}, {app}", flush=True)
    settings = MONITOR if label == "A" else {**MONITOR, **CIRCUIT}
    wrapper = [str(repo / "mvnw.cmd")] if os.name == "nt" else ["bash", str(repo / "mvnw")]
    maven = next(s for s in command(*wrapper, "--version").splitlines() if "Apache Maven" in s)
    with lab(jar, settings) as (db, port, api, log):
        version_db = db.sql("SELECT VERSION()")[0][0]
        with sampler(api, log.parent) as pool:
            warm(port, warmup)
            status, product, *_ = http(port, "/api/products/1")
            if status != 200 or product["sku"] != "KB-001" or product["stockQuantity"] != 20:
                raise AssertionError("Invalid fixture")
            if label != "A" and http(port, "/api/health/ready")[:2] != (200, {"status": "UP"}):
                raise AssertionError("Unhealthy before load")
            print("Warm-up complete. Measuring", flush=True)
            rows, control, skipped, epoch, resources = measure(db, port, api, label, product, timing)
        csv_file(dest / "requests.csv", rows)
        metrics = recovery(rows, changes := events(log, epoch, timing[-1] * 1000), control)
        csv_file(dest / "events.csv", changes)
        csv_file(dest / "samples.csv", samples(resources, pool, epoch, changes, label))
        csv_file(dest / "summary.csv", summary(rows, timing[-1]))
        save(dest / "recovery.json", metrics)
        meta = dict(run_id=args.output.name, version=label, repeat=repeat, pilot=args.pilot,
                    app_sha=app, runner_sha=runner, jar_sha256=hashlib.sha256(jar.read_bytes()).hexdigest(),
                    timestamp=datetime.fromtimestamp(epoch, timezone.utc).isoformat(), platform=platform.system(),
                    cpu=platform.processor() or platform.machine(), threads=psutil.cpu_count(), maven=maven.split(" (")[0],
                    ram_bytes=psutil.virtual_memory().total, java=command("java", "-version").splitlines()[0],
                    jvm="-Xms256m -Xmx512m", mysql=version_db, python=platform.python_version(),
                    pymysql=version("PyMySQL"), psutil=version("psutil"), http="stdlib one connection per request",
                    pool=10, connection_ms=800, validation_ms=500, connect_ms=800, timeout_s=6,
                    api_port=port, db_port=db.port, seed=2101, fixture="Flyway V1/V2, KB-001/20, MS-001/35",
                    max_in_flight=32, catalog_hz=10, db_interval_ms=200, db_connect_ms=150,
                    live_hz=1, ready_hz=int(label != "A"),
                    circuit=CIRCUIT if label != "A" else None, warmup_s=warmup, seconds=timing[-1],
                    control_ms=control, missed=skipped)
        save(dest / "metadata.json", meta)
        audit = purchase(db, port)
        save(dest / "audit.json", audit)
        (dest / "notes.md").write_text(
            f"Run {args.output.name}, {label} #{repeat}. "
            f"benchmark.py {'--pilot ' if args.pilot else ''}--repeat {args.repeat} with two local checkouts.\n\n"
            "Control times in metadata.json. Independent SELECT 1 observations in requests.csv. "
            "The audit purchase is outside the measurement. Raw process logs expire with the lab.\n", encoding="utf8")
        print(metrics, audit, flush=True)
        rejected = metrics["catalog"].get("CATALOG_CIRCUIT_OPEN", 0)
        if not audit["audit_valid"] or not metrics["stable_ms"]:
            raise AssertionError("Catalog or order recovery failed")
        if metrics["adapter_total"] != metrics["sent"] - rejected:
            raise AssertionError("Unexplained difference between JPA entry count and HTTP outcomes")
        if label != "A" and (not metrics["closed_ms"] or metrics["open_admissions"]
                            or metrics["guarded"] != metrics["adapter_total"] or not metrics["ready_down_ms"]
                            or not metrics["ready_up_ms"] or not rejected):
            raise AssertionError("Missing circuit or probe evidence")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, default=3, choices=range(1, 6))
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    pair = [(args.baseline.resolve(), "A"), (HERE.parents[2], "B2")]
    for repeat in range(1, args.repeat + 1):
        for repo, label in pair if repeat % 2 else reversed(pair):
            run(repo, label, repeat, args)
