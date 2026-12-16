"""Offline only. Never combine pilot data, incomplete pairs or different workloads."""

import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

from matrix import plan, settings


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def rows(path):
    with path.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def write(path, fields, data):
    with path.open("w", encoding="utf8", newline="") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(data)


def mix_metrics(data, audit):
    if not data or len(data) != audit["requests"] or audit["seconds"] <= 0:
        raise ValueError("Invalid MIX sample count or duration")
    success = [r for r in data if r["failed"] == "0" and 200 <= int(r["status"]) < 300]
    if sum(r["failed"] == "1" for r in data) != audit["errors"]:
        raise ValueError("Inconsistent MIX error count")
    yield "throughput_rps", len(data) / audit["seconds"]
    yield "success_rps", len(success) / audit["seconds"]
    yield "error_pct", 100 * audit["errors"] / len(data)
    for name in sorted({r["name"] for r in data}):
        for prefix, samples in (("", data), ("success/", success)):
            key = name + "/" + prefix
            durations = sorted(float(r["duration_ms"]) for r in samples if r["name"] == name)
            yield key + "n", len(durations)
            if durations:
                for p in (50, 95, 99):
                    yield key + f"p{p}_ms", durations[math.ceil(p * len(durations) / 100) - 1]


def measures(root, task):
    folder = root / task["path"]
    kind = task["kind"]
    if kind == "I":
        for r in read(folder / "adjustments.json"):
            size = r["history_size"]
            yield f"{size}/p95_post_ms", r["p95_success_ms"]
            yield f"{size}/rows_per_post", r["mysql_rows_sent"] / r["successes"]
        for size, entry in read(folder / "history_reads.json").items():
            yield f"{size}/get_valid", int(entry["valid"])
            if entry["valid"]:
                for what in ("legacy", "first", "deep", "page_traversal"):
                    if what in entry:
                        yield f"{size}/{what}_ms", entry[what]["elapsed_ms"]
    elif kind == "Q":
        q = read(folder / "done.json")
        for key in ("n", "p95_ms", "success_rps", "error_count", "timeouts"):
            yield key, q[key]
        for x in rows(folder / "probes.csv"):
            if x["actor"] == task["actor"] and x["kind"] == "first" and x["returned"] == "100":
                yield "order_selects_100", int(x["order_selects"])
    elif kind == "R":
        r = read(folder / "recovery.json")
        yield "stable_s", (r["stable_ms"] - r["db_up_ms"]) / 1000
        if r["ready_down_ms"] is not None:
            yield "detect_s", (r["ready_down_ms"] - r["db_down_ms"]) / 1000
        yield "adapter_total", r["adapter_total"]
        other = root / ("C" if task["label"] == "A" else "A") / "R" / str(task["repeat"])
        if (other / "completed.json").exists():
            b = read(other / "recovery.json")
            duration = min(x["db_up_ms"] - x["db_down_ms"] for x in (r, b))
            events = rows(folder / "events.csv")
            yield (
                "common_adapter_calls",
                sum(
                    e["event"] == "adapter" and 0 <= float(e["t_ms"]) - r["db_down_ms"] < duration
                    for e in events
                ),
            )
    elif kind == "L":
        a = read(folder / "audit.json")
        post = a["post_outcomes"]
        total = sum(post.values())
        yield "commit_s", a["commit_per_second"]
        yield "get_pct", 100 * a["get_valid"] / a["get_probes"] if a["get_probes"] else None
        yield "post_timeout_pct", 100 * post.get("TIMEOUT", 0) / total if total else None
        rejected = post.get("ORDER_RATE_EXCEEDED", 0) + post.get("ORDER_CAPACITY_EXCEEDED", 0)
        yield "rejected_pct", 100 * rejected / total if total else None
        yield "recovery_s", a["get_recovery_seconds"]
        yield "missed", a["missed_probe_intervals"]
        yield "rate_429", post.get("ORDER_RATE_EXCEEDED", 0)
        yield "capacity_503", post.get("ORDER_CAPACITY_EXCEEDED", 0)
        if (folder / "jvm.csv").exists():
            jvm = rows(folder / "jvm.csv")
            yield "peak_hikari_wait", max(int(r["hikari_waiting"]) for r in jvm)
            if jvm[0]["slots_used"]:
                yield "peak_slots", max(int(r["slots_used"]) for r in jvm)
        if (folder / "samples.csv").exists():
            waits = [
                int(x["mysql_row_lock_waits"])
                for x in rows(folder / "samples.csv")
                if x["mysql_row_lock_waits"] != ""
            ]
            if waits:
                yield "peak_lock_wait", max(waits)
        for x in rows(folder / "summary.csv"):
            if (x["kind"], x["outcome"]) in (("probe", "200"), ("write", "201")):
                yield x["kind"] + "_p95_ms", float(x["p95_ms"])
    elif kind == "MIX":
        audit = read(folder / "mix-audit.json")
        data = rows(folder / "mix-requests.csv")
        yield from mix_metrics(data, audit)


def summarize(root, destination=None):
    root = Path(root)
    out = root if destination is None else Path(destination)
    meta = read(root / "manifest.json")
    tasks = list(plan(meta["config"], meta["kinds"], meta["pilot"]))
    missing = []
    table = []
    grouped = defaultdict(lambda: {"A": [], "C": []})
    for t in tasks:
        done = root / t["path"] / "completed.json"
        if not done.exists():
            missing.append(t["path"])
            continue
        stamp = read(done)
        label = t["label"]
        if (
            stamp["pilot"] != meta["pilot"]
            or stamp["runner_sha"] != meta["runner_sha"]
            or stamp["app_sha"] != meta["commits"][label]
            or stamp["jar_sha256"] != meta["jars"][label]
            or stamp["order_config"] != settings(meta["config"], label)
            or stamp["version"] != label
            or stamp["scenario"] != t["case"]
            or stamp["repeat"] != t["repeat"]
        ):
            raise ValueError("Inconsistent evidence: " + t["path"])
        for metric, value in measures(root, t):
            table.append(
                dict(case=t["case"], version=label, repeat=t["repeat"], metric=metric, value=value)
            )
            if value is not None:
                grouped[(t["case"], metric)][label].append(value)
    write(out / "runs.csv", ["case", "version", "repeat", "metric", "value"], table)
    summary = []
    n = 1 if meta["pilot"] else 3
    for (case, key), values in grouped.items():
        row = {"case": case, "metric": key}
        for label, items in values.items():
            row[label + "_n"] = len(items)
            if len(items) == n:
                row[label + "_median"] = median(items)
                row[label + "_min"] = min(items)
                row[label + "_max"] = max(items)
        if "A_median" in row and "C_median" in row:
            row["C_minus_A"] = row["C_median"] - row["A_median"]
            if row["A_median"] and (key.endswith("p95_ms") or key.endswith("p95_post_ms")):
                row["p95_reduction_pct"] = -100 * row["C_minus_A"] / row["A_median"]
            if row["A_median"] and key in ("success_rps", "commit_s", "throughput_rps"):
                row["throughput_gain_pct"] = 100 * row["C_minus_A"] / row["A_median"]
        summary.append(row)
    write(
        out / "comparison.csv",
        [
            "case",
            "metric",
            "A_n",
            "C_n",
            "A_median",
            "C_median",
            "C_minus_A",
            "A_min",
            "A_max",
            "C_min",
            "C_max",
            "p95_reduction_pct",
            "throughput_gain_pct",
        ],
        summary,
    )
    report = dict(pilot=meta["pilot"], complete=not missing, expected=len(tasks), missing=missing)
    (out / "progress.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report
