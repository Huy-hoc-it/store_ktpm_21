"""Run one isolated A/C matrix on Kaggle CPU. No external DB or HTTP target."""

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from matrix import BASE, KINDS, plan, settings, validate_meter

HERE = Path(__file__).resolve().parent
PHASE = HERE.parent
PERF = PHASE.parent
Q_SOURCE = PHASE / "results/Q-20261214T190558Z-ee587e/runner.py"
sys.path.insert(0, str(PHASE / "reliability"))
sys.path.insert(0, str(PERF))


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*argv, env=None, **kwargs):
    return subprocess.run(list(map(str, argv)), check=True, env=env, **kwargs)


def admin_login(base, email, password):
    import requests

    for _ in range(30):
        r = requests.post(
            base + "/api/auth/login", json={"email": email, "password": password}, timeout=6
        )
        if r.status_code == 200:
            return r.json()["accessToken"]
        time.sleep(0.5)
    raise RuntimeError("Bootstrap admin unavailable")


def inventory(ctx):
    db = ctx.db
    db.sql(
        "UPDATE performance_schema.setup_instruments SET ENABLED='YES', TIMED='YES' "
        "WHERE NAME='transaction'",
        admin=True,
    )
    db.sql(
        "UPDATE performance_schema.setup_consumers SET ENABLED='YES' "
        "WHERE NAME='events_transactions_current'",
        admin=True,
    )
    env = dict(
        os.environ,
        INVENTORY_BASE_URL=ctx.url,
        INVENTORY_DB_NAME="store_r",
        INVENTORY_DB_HOST="127.0.0.1",
        INVENTORY_DB_PORT=str(db.port),
        INVENTORY_DB_USER="runner",
        INVENTORY_DB_PASSWORD=db.password,
        INVENTORY_MYSQL_APP_USER="runner",
        INVENTORY_MONITOR_USER="root",
        INVENTORY_MONITOR_PASSWORD=db.admin,
        BOOTSTRAP_ADMIN_EMAIL=ctx.email,
        BOOTSTRAP_ADMIN_PASSWORD=ctx.password,
    )
    cmd = [
        sys.executable,
        "-B",
        PHASE / "inventory/benchmark.py",
        "--version",
        ctx.label,
        "--sha",
        ctx.app_sha,
        "--runner-sha",
        ctx.runner_sha,
        "--environment",
        "Kaggle CPU",
        "--repeats",
        "1",
        "--repeat-offset",
        ctx.repeat - 1,
        "--pid",
        ctx.api.pid,
        "--output",
        ctx.dest,
    ]
    if ctx.pilot:
        cmd += ["--sizes", 1000, "--requests", 4, "--concurrent-requests", 1]
    command(*cmd, env=env)
    result = read(ctx.dest / "adjustments.json")
    contention = read(ctx.dest / "contention.json")
    check(
        all(v["valid_for_comparison"] for v in result) and contention["audit_valid"],
        "I failed SQL or inventory reconciliation",
    )
    invalid = [k for k, v in read(ctx.dest / "history_reads.json").items() if not v["valid"]]
    if invalid:
        print("GET incomplete for", invalid, "Keep POST and GET conclusions separate.", flush=True)


def load(ctx):
    db, cfg = ctx.db, ctx.config
    for table in ("data_lock_waits", "data_locks"):
        db.sql(f"GRANT SELECT ON performance_schema.{table} TO 'runner'@'127.0.0.1'", admin=True)
    env = dict(
        os.environ,
        B3_MYSQL_DATABASE="store_r",
        B3_MYSQL_HOST="127.0.0.1",
        B3_MYSQL_USER="runner",
        B3_MYSQL_PASSWORD=db.password,
        B3_MYSQL_PORT=str(db.port),
    )
    cmd = [
        sys.executable,
        "-B",
        PHASE / "benchmark_load.py",
        "--base-url",
        ctx.url,
        "--app-sha",
        ctx.app_sha,
        "--runner-sha",
        ctx.runner_sha,
        "--version",
        ctx.label,
        "--pool-size",
        10,
        "--rate",
        cfg["rate"],
        "--slots",
        cfg["slots"],
        "--burst",
        cfg["burst"],
        "--timeout",
        6,
        "--probe-interval",
        0.2,
        "--sample-mysql",
        "--sample-row-locks",
    ]
    if ctx.label == "C":
        mode = ("T" if cfg["throttle"] else "") + ("B" if cfg["bulkhead"] else "")
        cmd.extend(["--mode", mode or "L0"])
    warm = ctx.dest.parent / (ctx.dest.name + "-warm")
    command(
        *cmd,
        "--clients",
        4 if ctx.pilot else 10,
        "--skus",
        100,
        "--seconds",
        3 if ctx.pilot else 30,
        "--out",
        warm,
        env=env,
    )
    if ctx.label == "C" and cfg["throttle"]:
        time.sleep(0.5 + cfg["burst"] / cfg["rate"])
    command(
        *cmd,
        "--clients",
        ctx.clients,
        "--skus",
        ctx.skus,
        "--seconds",
        5 if ctx.pilot else 60,
        "--out",
        ctx.dest,
        env=env,
    )
    audit = read(ctx.dest / "audit.json")
    check(
        audit["commit_per_second"] is not None
        and not audit["post_outcomes"].get("BUSINESS_CONFLICT")
        and audit["get_probes"] > 0,
        "L: unknown commits, stockout or no GET probes",
    )


def query(ctx):
    """Use the frozen B1 fixture, SQL probes and HTTP load against this run's private MySQL."""
    import httpx

    spec = importlib.util.spec_from_file_location("frozen_q", Q_SOURCE)
    q = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(q)

    def query_sql(statement, database=None):
        p = command(
            "mysql",
            "--no-defaults",
            "--protocol=TCP",
            "-h127.0.0.1",
            "-P",
            ctx.db.port,
            "-uroot",
            "-BN",
            "store_r",
            input=statement + "\n",
            text=True,
            stdout=subprocess.PIPE,
            env=dict(os.environ, MYSQL_PWD=ctx.db.admin),
        )
        return p.stdout.strip()

    @contextmanager
    def current_server(_jar, _work):
        with httpx.Client(base_url=ctx.url, timeout=6, trust_env=False) as client:
            tokens = {"admin": ctx.token}
            for actor in ("alice", "bob", "warm"):
                r = client.post(
                    "/api/auth/register",
                    json={"email": actor + "@example.test", "password": ctx.password, "fullName": actor},
                )
                check(r.status_code == 201, "Cannot create Q fixture")
                tokens[actor] = r.json()["accessToken"]
            yield "store_r", ctx.api, client, tokens, ctx.password

    # Only bind transport and lifecycle. The saved runner and its measurements stay unchanged.
    q.HOST, q.PORT, q.sql, q.server = ctx.url, ctx.port, query_sql, current_server
    env = dict(commits=ctx.commits, runner_sha256=ctx.runner_sha, fixture_sha256=digest(Q_SOURCE))
    q.run_one(
        ctx.tmp,
        ctx.output,
        env,
        ctx.case,
        (ctx.orders, ctx.actor, 100),
        ctx.label,
        ctx.repeat,
        ctx.pilot,
    )
    if ctx.label == "C":
        with (ctx.dest / "probes.csv").open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                check(
                    int(r["order_selects"]) <= (3 if int(r["returned"]) else 2), "Q SQL limit exceeded"
                )
    other = ctx.output / ("A" if ctx.label == "C" else "C") / ctx.case / str(ctx.repeat) / "done.json"
    if other.exists():
        prev, current = read(other), read(ctx.dest / "done.json")
        check(all(prev[k] == current[k] for k in ("probes", "checksum")), "A/C Q data or JSON differs")


def mixed(ctx):
    import kaggle_run as old

    old.HOST = ctx.url
    public_ids = [1, 2]
    ctx.dest.mkdir(parents=True)
    for phase, n, seconds in [
        ("warm", 3 if ctx.pilot else 10, 5 if ctx.pilot else 30),
        ("mix", 5 if ctx.pilot else 60, 12 if ctx.pilot else 300),
    ]:
        users = old.prepare_fixtures(n, ctx.token, public_ids)
        before = ctx.db.sql("SELECT COUNT(*) FROM orders")[0][0]
        with tempfile.TemporaryDirectory(dir=ctx.tmp) as folder:
            path = Path(folder) / "users.json"
            save(path, users)
            env = dict(
                os.environ,
                LOAD_FIXTURES_PATH=str(path),
                PYTHONPATH=str(PERF) + os.pathsep + os.environ.get("PYTHONPATH", ""),
                MIX_SAMPLES=str(ctx.dest / (phase + "-requests.csv")),
            )
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "locust",
                    "-f",
                    str(HERE / "mixed_workload.py"),
                    "--headless",
                    "--host",
                    ctx.url,
                    "-u",
                    str(n),
                    "-r",
                    "5",
                    "-t",
                    f"{seconds}s",
                    "--stop-timeout",
                    "15",
                    "--csv",
                    str(Path(folder) / phase),
                    "--only-summary",
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=seconds + 120,
            )
            # Only export aggregate stats and explicitly whitelisted HTTP fields.
            shutil.copyfile(Path(folder) / (phase + "_stats.csv"), ctx.dest / (phase + "-stats.csv"))
        with (ctx.dest / (phase + "-requests.csv")).open(encoding="utf8") as f:
            rows = list(csv.DictReader(f))
        committed = ctx.db.sql("SELECT COUNT(*) FROM orders")[0][0] - before
        sales = ctx.db.sql("SELECT COUNT(*) FROM inventory_movements WHERE movement_type='SALE'")[0][0]
        bad = ctx.db.sql("""SELECT COUNT(*) FROM products p WHERE p.sku LIKE 'LOAD-%'
            AND p.stock_quantity <> 100000-(SELECT COUNT(*) FROM order_items i WHERE i.product_id=p.id)""")[
            0
        ][0]
        created = sum(r["status"] == "201" and r["name"] == "POST /api/orders" for r in rows)
        valid = (
            bool(rows)
            and result.returncode in (0, 1)
            and committed == created
            and sales == before + created
            and not bad
        )
        save(
            ctx.dest / (phase + "-audit.json"),
            dict(
                audit_valid=valid,
                confirmed=created,
                orders=committed,
                errors=sum(r["failed"] == "1" for r in rows),
                requests=len(rows),
                seconds=seconds,
                users=n,
            ),
        )
        check(valid, "MIX: missing rows or unmatched orders/stock")


def compile_meter(repo, jar):
    classes = repo / "target" / "meter"
    if not (classes / "Meter.class").exists():
        classes.mkdir(exist_ok=True)
        with zipfile.ZipFile(jar) as files:
            for name in files.namelist():
                if name.startswith("BOOT-INF/lib/") and name.endswith(".jar"):
                    files.extract(name, repo / "target")
        cp = os.pathsep.join([str(repo / "target/classes"), str(repo / "target/BOOT-INF/lib/*")])
        command("javac", "--release", 21, "-cp", cp, "-d", classes, HERE / "Meter.java")
    return classes


def run_case(ctx):
    import benchmark as reliability
    from lab import lab

    flags = settings(ctx.config, ctx.label)
    for key in list(os.environ):
        if key.startswith("ORDER_"):
            del os.environ[key]
    os.environ.update(flags)
    if ctx.kind == "R":
        reliability.run(ctx.repo, ctx.label, ctx.repeat, ctx)
    else:
        ctx.email = "admin@example.test"
        ctx.password = "Test!9" + secrets.token_hex(12)
        app_settings = {} if ctx.label == "A" else dict(reliability.CIRCUIT)
        meter = None
        if ctx.kind == "L":
            meter = compile_meter(ctx.repo, ctx.jar)
            cfg = ctx.config
            mode = ("T" if cfg["throttle"] else "") + ("B" if cfg["bulkhead"] else "")
            recording = ctx.tmp / ("meter-" + secrets.token_hex(8) + ".csv")
            app_settings.update(
                B3_MODE="A" if ctx.label == "A" else mode or "L0", B3_METER=str(recording)
            )
        with lab(
            ctx.jar, app_settings, bootstrap=(ctx.email, ctx.password), heap="1024m", meter=meter
        ) as (
            db,
            port,
            api,
            log,
        ):
            ctx.db, ctx.port, ctx.api = db, port, api
            ctx.url = f"http://127.0.0.1:{port}"
            ctx.token = admin_login(ctx.url, ctx.email, ctx.password)
            check(db.sql("SELECT VERSION()")[0][0].startswith("8."), "MySQL 8 required")
            {"I": inventory, "L": load, "Q": query, "MIX": mixed}[ctx.kind](ctx)
            if meter:
                time.sleep(0.5)
        if meter:
            start = (
                datetime.fromisoformat(read(ctx.dest / "metadata.json")["utc_start"]).timestamp() * 1000
            )
            with recording.open(encoding="utf8") as f:
                rows = [row for row in csv.DictReader(f) if int(row["unix_ms"]) >= start]
            validate_meter(rows, cfg["slots"] if ctx.label == "C" and cfg["bulkhead"] else None)
            with (ctx.dest / "jvm.csv").open("w", encoding="utf8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    save(
        ctx.dest / "completed.json",
        dict(
            version=ctx.label,
            app_sha=ctx.app_sha,
            runner_sha=ctx.runner_sha,
            repeat=ctx.repeat,
            scenario=ctx.case,
            pilot=ctx.pilot,
            order_config=flags,
            jar_sha256=digest(ctx.jar),
            finished_utc=datetime.now(timezone.utc).isoformat(),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--kinds", nargs="+", choices=KINDS, default=list(KINDS))
    args = parser.parse_args()
    manifest = read(args.plan)
    pilot = manifest["pilot"]
    cfg = manifest["config"]
    check(isinstance(pilot, bool) and manifest["commits"]["A"] == BASE, "Wrong baseline or mode")
    if not pilot:
        check(Path("/kaggle/working").is_dir(), "Official runs require Kaggle CPU")
    schedule = list(plan(cfg, args.kinds, pilot))
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    frozen = output / "manifest.json"
    if frozen.exists():
        check(read(frozen) == manifest, "Refusing a change of settings or session")
    else:
        save(frozen, manifest)
    for item in schedule:
        label = item["label"]
        repo = args.workspace.resolve() / label
        app_sha = manifest["commits"][label]
        jar = repo / "target/single-store-service-0.0.1-SNAPSHOT.jar"
        head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        check(head == app_sha and digest(jar) == manifest["jars"][label], "Commit or JAR mismatch")
        dest = output / item["path"]
        print(item["path"], flush=True)
        if (dest / "completed.json").exists():
            continue
        check(not dest.exists(), "Incomplete run. Preserve the evidence and use a new run ID.")
        ctx = SimpleNamespace(
            **item,
            config=cfg,
            output=output,
            pilot=pilot,
            app_sha=app_sha,
            runner_sha=manifest["runner_sha"],
            commits=manifest["commits"],
            repo=repo,
            jar=jar,
            dest=dest,
            tmp=args.workspace.resolve(),
        )
        run_case(ctx)


if __name__ == "__main__":
    main()
