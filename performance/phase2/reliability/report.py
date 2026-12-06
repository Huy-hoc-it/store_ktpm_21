"""Create a comparison and a deterministic timeline for every A/B2 pair, without network access."""
import argparse
from collections import Counter
import csv
from html import escape
import json
import math
from pathlib import Path
import statistics


def read_csv(folder, name):
    with (folder / (name + ".csv")).open(encoding="utf8", newline="") as file:
        return list(csv.DictReader(file))


class Run:
    def __init__(self, folder):
        self.folder = folder
        self.meta, self.r, self.audit = [json.loads((folder / (f + ".json")).read_text(encoding="utf8"))
                                        for f in ("metadata", "recovery", "audit")]
        self.name = self.meta["version"]
        self.seconds = self.meta["seconds"]
        self.rows = read_csv(folder, "requests")
        self.events = read_csv(folder, "events")
        self.samples = read_csv(folder, "samples")
        self.adapter = [float(e["t_ms"]) for e in self.events if e["event"] == "adapter"]
        self.down = self.r["db_down_ms"]
        self.up = self.r["db_up_ms"]
        self.catalog = [r for r in self.rows if r["kind"] == "catalog"]
        self.by_second = Counter(int(float(r["t_start_ms"]) / 1000) for r in self.catalog if r["outcome"] == "ok")
        self.check()

    def check(self):
        outcomes = Counter(r["outcome"] for r in self.catalog)
        if outcomes != self.r["catalog"] or len(self.adapter) != self.r["adapter_total"]:
            raise ValueError(f"Raw counts disagree in {self.folder}")
        if not self.audit["audit_valid"]:
            raise ValueError(f"Order reconciliation failed in {self.folder}")
        if len(self.catalog) + self.meta["missed"].get("catalog", 0) != self.seconds * 10:
            raise ValueError("Unaccounted requests")
        if self.name != "A":
            if len(self.adapter) != self.r["guarded"] or self.r["open_admissions"]:
                raise ValueError("Unexpected catalog admission")
            if len(self.catalog) != self.r["guarded"] + outcomes["CATALOG_CIRCUIT_OPEN"]:
                raise ValueError("Unaccounted catalog outcome")

    def count(self, duration):
        return sum(self.down <= t < self.down + duration for t in self.adapter)

    def p95(self, kind, outcome):
        values = sorted(float(r["duration_ms"]) for r in self.rows
                        if r["kind"] == kind and (outcome is None or r["outcome"] == outcome))
        return values[math.ceil(len(values)*.95)-1] if values else None

    def stats(self, duration):
        def delay(key, ref):
            return round((self.r[key] - ref) / 1000, 3) if self.r[key] is not None else None

        outcomes = Counter(r["outcome"] for r in self.catalog)
        return dict(repeat=self.meta["repeat"], version=self.name, sent=len(self.catalog), ok=outcomes["ok"],
                    db_500=outcomes["DATABASE_ERROR"], db_503=outcomes["CATALOG_UNAVAILABLE"],
                    open_503=outcomes["CATALOG_CIRCUIT_OPEN"], timeout=outcomes["timeout"],
                    missed=self.meta["missed"].get("catalog", 0), live_ok=self.r["live_ok"],
                    probes=self.r["ready_probes"], ready_503=sum(r["kind"] == "ready" and r["status"] == "503"
                                                              for r in self.rows),
                    adapter=self.r["adapter_total"], adapter_down=self.r["adapter_down"],
                    common_s=round(duration/1000, 3), common_calls=self.count(duration),
                    detect_s=delay("ready_down_ms", self.down), open_s=delay("open_ms", self.down),
                    mysql_start_s=round(self.r["mysql_start_ms"]/1000, 3),
                    ready_s=delay("ready_up_ms", self.up), first_ok_s=delay("first_ok_ms", self.up),
                    stable_s=delay("stable_ms", self.up), closed_s=delay("closed_ms", self.up),
                    trials=self.r["trials"], wait_peak=max(int(s["waiting_peak"] or 0) for s in self.samples),
                    p95_all_ms=self.p95("catalog", None), p95_ok_ms=self.p95("catalog", "ok"),
                    p95_open_ms=self.p95("catalog", "CATALOG_CIRCUIT_OPEN"),
                    p95_ready_ms=self.p95("ready", None), audit_valid=self.audit["audit_valid"])


def chart(a, b, path):
    # Each lane uses its own version's measured times on a common, fixed scale.
    left, width = 230, 890
    unit = width / a.seconds
    mint, red, amber, navy, gray, blue = "#087D67", "#C44734", "#E59A31", "#152E48", "#546B81", "#2663AC"
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1170" height="742" viewBox="0 0 1170 742" '
           'role="img" aria-label="Trục thời gian MySQL, readiness, mạch và phản hồi danh mục A và B2">',
           '<rect width="1170" height="742" rx="16" fill="#F8FAFC"/>',
           '<g font-family="Segoe UI, Arial, sans-serif">']

    def text(x, y, message, size=15, fill=navy, weight=400, align="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{align}" '
                   f'font-weight="{weight}" fill="{fill}">{escape(str(message))}</text>')

    def rect(x, y, w, h, color):
        if w > 0 and h > 0:
            svg.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" fill="{color}"/>')

    def at(ms):
        return left + unit*ms/1000

    text(38, 40, f'Mất kết nối và phục hồi   /   Lượt {b.meta["repeat"]}', 25, navy, 700)
    text(38, 67, f'10 GET mỗi giây  ·  {b.seconds} giây  ·  MySQL {b.meta["mysql"]}  ·  '
         f'A {a.meta["app_sha"][:7]}  /  B2 {b.meta["app_sha"][:7]}', 15, gray)
    for x, label, color in ((38, "Sẵn sàng / Closed", mint), (230, "Mất kết nối / Open", red),
                            (435, "Half-Open", amber), (575, "A", gray), (650, "B2", blue)):
        rect(x, 86, 14, 14, color)
        text(x+20, 98, label, 14)
    for sec in range(0, a.seconds+1, 10 if a.seconds >= 60 else 5):
        x = at(sec*1000)
        rect(x, 138, 1, 514, "#D8E2EC")
        text(x, 133, str(sec), 13, gray, 400, "middle")
    text(38, 133, "Giây từ đầu lượt", 14, gray)
    for y, label, run, key in ((158, "MySQL  ·  A", a, "db"), (201, "MySQL  ·  B2", b, "db"),
                               (244, "Readiness  ·  B2", b, "ready"), (287, "Mạch  ·  B2", b, "circuit")):
        text(38, y+15, label, 16, navy, 600)
        if key == "circuit":
            marks = [(0, mint)]
            for event in run.events:
                if event["event"] == "transition":
                    state = event["detail"].split("to=")[1].split()[0]
                    marks.append((float(event["t_ms"]), {"CLOSED": mint, "OPEN": red, "HALF_OPEN": amber}[state]))
        else:
            marks = [(0, "#E1E8F0")]
            for r in run.rows:
                if r["kind"] != key:
                    continue
                color = mint if r["outcome"] in ("ok", "UP") else red
                if marks[-1][1] != color:
                    marks.append((float(r["t_start_ms"]) + float(r["duration_ms"]), color))
        marks.append((a.seconds*1000, mint))
        for (start, color), (end, _) in zip(marks, marks[1:]):
            rect(at(start), y, at(end)-at(start), 20, color)
            if color == amber:
                rect(at(start)-1, y-4, 3, 28, amber)
    for y, run, key in ((345, a, "adapter"), (424, b, "adapter"), (510, a, "GET"), (589, b, "GET")):
        values = (Counter(int(t/1000) for t in run.adapter) if key == "adapter" else run.by_second)
        text(38, y+21, f'{key}  ·  {run.name}', 16, navy, 600)
        text(38, y+43, "lượt vào / giây" if key == "adapter" else "GET đúng / giây", 13, gray)
        rect(at(run.down), y, at(run.up)-at(run.down), 55, "#FBE6E1")
        scale = max(10, max(values.values(), default=0))
        text(left-12, y+6, scale, 12, gray, 400, "end")
        text(left-12, y+55, 0, 12, gray, 400, "end")
        for i in range(a.seconds):
            h = values[i]*55/scale
            rect(left+i*unit, y+55-h, unit*.85, h, gray if run is a else blue)
    for key in ("stop", "start"):
        x = at(b.meta["control_ms"][key])
        svg.append(f'<path d="M{x:.1f} 140 V650" stroke="{navy}" stroke-width="1.5" stroke-dasharray="4 4"/>')
        text(x, 674, "Lệnh dừng" if key == "stop" else "Lệnh khởi động", 14, navy, 600, "middle")
    text(38, 712, "Vùng hồng là thời gian DB mất theo SELECT 1 riêng của từng lượt. GET đúng được nhóm theo giây gửi.", 15, gray)
    path.write_text("\n".join(svg + ["</g></svg>"]) + "\n", encoding="utf8")


def report(root):
    stats = []
    pairs = []
    for folder in sorted((root / "A/R").glob("[1-5]")):
        a, b = Run(folder), Run(root / "B2/R" / folder.name)
        if a.seconds != b.seconds or a.meta["runner_sha"] != b.meta["runner_sha"]:
            raise ValueError("Mismatched duration or runner")
        duration = min(a.up-a.down, b.up-b.down)
        stats.extend(run.stats(duration) for run in (a, b))
        reduction = 100*(1-b.count(duration)/a.count(duration)) if a.count(duration) else None
        pairs.append(dict(repeat=folder.name, duration_ms=round(duration, 3), A=a.count(duration),
                          B2=b.count(duration), reduction_pct=round(reduction, 2) if reduction is not None else None))
        chart(a, b, root / f"timeline-{folder.name}.svg")
    if not stats:
        raise ValueError("No complete run")
    for name, table in (("comparison", stats), ("paired", pairs)):
        with (root / f"{name}.csv").open("w", encoding="utf8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=table[0], lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
    print(f"{len(pairs)} pairs checked")
    for key in ("detect_s", "stable_s", "reduction_pct"):
        table = pairs if key == "reduction_pct" else stats[1::2]
        values = [r[key] for r in table if r[key] is not None]
        if len(values) == len(table):
            print(key, statistics.median(values), (min(values), max(values)))
        else:
            print(key, "incomplete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    report(parser.parse_args().root)
