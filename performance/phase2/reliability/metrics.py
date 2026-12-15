"""Reduce only sanitized fields; never retain response bodies or raw application logs."""
from collections import Counter
import csv
from datetime import datetime
import math
import re


def csv_file(path, rows):
    with path.open("w", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def events(log, epoch, end):
    result = []
    for line in log.read_text(encoding="utf8", errors="replace").splitlines():
        if "Creating new transaction with name [" in line and ".findById]" in line:
            event, value = "adapter", ""
        elif "catalog-read from=" in line:
            event, value = "transition", line.split("catalog-read ", 1)[1]
        elif "catalog-read call=" in line:
            event, value = "guard", line.split("state=")[-1]
        else:
            continue
        t = round((datetime.fromisoformat(line.split()[0].replace("Z", "+00:00")).timestamp() - epoch) * 1000, 1)
        if 0 <= t < end:
            result.append(dict(t_ms=t, event=event, detail=value))
    return result


def samples(resources, pool, epoch, changes, version):
    pool_rows = [(float(t)-epoch*1000, int(active), int(waiting)) for t, active, waiting
                 in csv.reader(pool.read_text().splitlines())]
    if not pool_rows:
        raise RuntimeError("Missing Hikari samples")
    state = "CLOSED" if version != "A" else ""
    result = []
    for index, (t, cpu, rss) in enumerate(resources):
        start, end = index * 1000, (index+1) * 1000
        inside = [e for e in changes if start <= e["t_ms"] < end]
        for event in inside:
            if event["event"] == "transition":
                state = re.search(r"to=(\w+)", event["detail"])[1]
        connections = [(a, w) for m, a, w in pool_rows if start <= m < end]
        result.append(dict(t_ms=t, cpu_pct=cpu, rss_bytes=rss,
                           active_peak=max((a for a, _ in connections), default=""),
                           waiting_peak=max((w for _, w in connections), default=""),
                           writes=0, state_end=state, adapter=sum(e["event"] == "adapter" for e in inside)))
    return result


def summary(rows, seconds):
    result = []
    for kind in sorted({r["kind"] for r in rows}):
        group = [r for r in rows if r["kind"] == kind]
        counts = Counter(r["outcome"] for r in group)
        for outcome in ["all", *sorted(counts)]:
            values = sorted(r["duration_ms"] for r in group if outcome == "all" or outcome == r["outcome"])
            pct = {f"p{p}_ms": values[math.ceil(p * len(values) / 100)-1] for p in (50, 95, 99)}
            result.append(dict(kind=kind, route=group[0]["route"], outcome=outcome, n=len(values),
                               seconds=seconds, rps=round(len(values)/seconds, 4),
                               share=round(len(values)/len(group), 6), **pct))
    return result


def end(row):
    return row["t_start_ms"] + row["duration_ms"]


def recovery(rows, changes, control):
    def first(kind, outcome, since):
        return next((round(end(r), 3) for r in sorted(rows, key=end)
                     if r["kind"] == kind and r["outcome"] == outcome and r["t_start_ms"] >= since), None)

    down = first("db", "DOWN", control["stop"])
    up = first("db", "UP", control["start"])
    if not down or not up or down >= up:
        raise ValueError("No confirmed MySQL outage and restart")
    catalog = [r for r in rows if r["kind"] == "catalog"]
    streak = 0
    stable = None
    for r in sorted(catalog, key=end):
        if r["t_start_ms"] < up:
            continue
        streak = streak + 1 if r["outcome"] == "ok" else 0
        if streak == 3:
            stable = end(r)
            break
    transitions = [e for e in changes if e["event"] == "transition"]
    opened = next((e["t_ms"] for e in transitions if "to=OPEN " in e["detail"]), None)
    closed = next((e["t_ms"] for e in transitions if "to=CLOSED " in e["detail"]), None)
    calls = [e["t_ms"] for e in changes if e["event"] == "adapter"]
    guards = [e for e in changes if e["event"] == "guard"]
    counts = Counter(r["outcome"] for r in catalog)
    return dict(db_down_ms=down, db_up_ms=up, mysql_start_ms=round(up-control["start"], 3),
                ready_down_ms=first("ready", "down", control["stop"]), ready_up_ms=first("ready", "ok", up),
                open_ms=opened, closed_ms=closed, first_ok_ms=first("catalog", "ok", up),
                stable_ms=round(stable, 3) if stable is not None else None,
                catalog=dict(counts), sent=len(catalog), adapter_total=len(calls),
                adapter_down=sum(down <= t < up for t in calls), guarded=len(guards),
                trials=sum(e["detail"] == "HALF_OPEN" for e in guards),
                open_admissions=sum(e["detail"] == "OPEN" for e in guards),
                live_ok=sum(r["kind"] == "live" and r["outcome"] == "ok" for r in rows),
                ready_probes=sum(r["kind"] == "ready" for r in rows))
