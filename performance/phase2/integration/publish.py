"""Verify one extracted A/C run and publish derived tables without rewriting the evidence."""

import argparse
import csv
import math
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

from matrix import BASE, order_mode, plan, validate_meter
from summarize import read, rows, summarize, write


def check_task(root, task, meta):
    folder = root / task["path"]
    kind = task["kind"]
    pilot = meta["pilot"]
    audit = read(folder / ("mix-audit.json" if kind == "MIX" else "audit.json"))
    records = audit if isinstance(audit, list) else [audit]
    if not records or not all(a["audit_valid"] is True for a in records):
        raise ValueError("Invalid audit: " + task["path"])
    if kind == "MIX":
        valid = (audit["users"], audit["seconds"]) == ((5, 12) if pilot else (60, 300))
        if not pilot:
            valid &= audit.get("seed") == 2100 + task["repeat"]
            valid &= audit["confirmed"] == audit["orders"] == audit.get("sales")
    elif kind == "I":
        sizes = [1000] if pilot else [1000, 10000, 50000, 100000]
        adj = read(folder / "adjustments.json")
        valid = [r["history_size"] for r in adj] == sizes
        valid &= all(
            r["valid_for_comparison"] and r["samples"] == (4 if pilot else 100) for r in adj
        )
        valid &= read(folder / "contention.json")["audit_valid"]
    elif kind == "Q":
        q = read(folder / "metadata.json")
        valid = (q["orders"], q["clients"], q["measure_seconds"]) == (
            task["orders"],
            5 if pilot else 20,
            5 if pilot else 60,
        )
        if task["label"] == "C":
            a = read(root / "A" / task["case"] / str(task["repeat"]) / "done.json")
            c = read(folder / "done.json")
            valid &= all(a[key] == c[key] for key in ("checksum", "probes"))
    elif kind == "L":
        cfg = meta["config"]
        load = read(folder / "metadata.json")
        valid = (load["clients"], load["skus"], load["seconds"]) == (
            task["clients"],
            task["skus"],
            5 if pilot else 60,
        )
        if task["label"] == "C":
            valid &= load["mode"] == order_mode(cfg)
            valid &= all(
                load[k] == cfg[k] for k in ("throttle", "bulkhead", "slots", "rate", "burst")
            )
        enabled = task["label"] == "C" and cfg["bulkhead"]
        validate_meter(rows(folder / "jvm.csv"), cfg["slots"] if enabled else None)
    else:
        r = read(folder / "metadata.json")
        valid = r["pilot"] is pilot and r["seconds"] == (30 if pilot else 120)
    if not valid:
        raise ValueError("Unexpected workload or mismatched evidence: " + task["path"])


def endpoint_stats(root, task):
    folder = root / task["path"]
    path = folder / ("mix-requests.csv" if task["kind"] == "MIX" else "requests.csv")
    counts = Counter()
    groups = defaultdict(list)
    with path.open(encoding="utf8", newline="") as stream:
        for r in csv.DictReader(stream):
            if r.get("kind") == "db":
                continue
            endpoint = r.get("name") or r["route"]
            scope = "/".join(
                filter(
                    None,
                    [r.get("scenario"), r.get("history_size"), r.get("operation") or r.get("kind")],
                )
            )
            if task["kind"] == "I":
                counts[r["scenario"], r["history_size"]] += 1
            elif task["kind"] != "MIX":
                counts[r["kind"]] += 1
            key = (scope, endpoint)
            duration = float(r["duration_ms"])
            if not math.isfinite(duration) or duration < 0:
                raise ValueError("Invalid duration: " + task["path"])
            ok = (
                r["status"].startswith("2")
                and r.get("failed", "0") == "0"
                and r.get("outcome", "ok") in ("ok", "success")
                and not r.get("error_code")
            )
            groups[key, "all"].append(duration)
            successes = groups[key, "success"]
            if ok:
                successes.append(duration)
    kind = task["kind"]
    matches = bool(groups)
    if kind == "I":
        for adj in read(folder / "adjustments.json"):
            matches &= counts["adjustments", str(adj["history_size"])] == adj["samples"]
    elif kind == "Q":
        totals = next(r for r in rows(folder / "summary.csv") if r["group"] == "all")
        matches &= sum(counts.values()) == int(totals["n"])
    elif kind == "L":
        audit = read(folder / "audit.json")
        matches &= counts["write"] == sum(audit["post_outcomes"].values())
        matches &= counts["probe"] == audit["get_probes"]
    elif kind == "R":
        matches &= counts["catalog"] == read(folder / "recovery.json")["sent"]
    if not matches:
        raise ValueError("Missing requests: " + task["path"])
    for ((scope, endpoint), group), values in sorted(groups.items()):
        values.sort()
        n = len(values)
        result = dict(
            case=task["case"],
            version=task["label"],
            repeat=task["repeat"],
            scope=scope,
            endpoint=endpoint,
            group=group,
            n=n,
        )
        for p in (50, 95, 99):
            result[f"p{p}_ms"] = values[math.ceil(p * n / 100) - 1] if n else ""
        yield result


TITLES = {
    "p95_ms": "Đọc đơn thành công · p95 (ms)",
    "order_selects_100": "SELECT cho trang 100 đơn",
    "common_adapter_calls": "Lượt gọi adapter khi DB mất kết nối",
    "stable_s": "Phục hồi ổn định (giây)",
    "commit_s": "Đơn đã ghi mỗi giây",
    "get_pct": "GET hợp lệ (%)",
    "post_timeout_pct": "POST hết thời gian (%)",
    "rejected_pct": "POST bị từ chối do giới hạn (%)",
    "success_rps": "Yêu cầu thành công mỗi giây",
    "error_pct": "Tỷ lệ lỗi (%)",
}


def title_for(metric):
    if metric.endswith("/p95_post_ms"):
        return f"{int(metric.split('/')[0]):,} phiếu · p95 ghi (ms)".replace(",", ".")
    return TITLES.get(metric)


def number(value):
    if value == "":
        return "—"
    return f"{float(value):.3f}".rstrip("0").rstrip(".").replace(".", ",")


def chart(path, title, data):
    height = 102 + 84 * len(data)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{height}" '
        f'viewBox="0 0 960 {height}" font-family="Arial,sans-serif" fill="#172f48">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="22" y="33" font-size="21" font-weight="bold">{escape(title)}</text>',
        '<text x="22" y="60" font-size="15">A · Pha 1      C · Tích hợp      '
        "Mỗi hàng có thang riêng, bắt đầu từ 0.</text>",
    ]
    for i, (name, a, c) in enumerate(data):
        y = 100 + i * 84
        svg.append(f'<text x="22" y="{y + 12}" font-size="16">{escape(name)}</text>')
        maximum = max(a, c) or 1
        for label, v, color in [("A", a, "#416391"), ("C", c, "#047664")]:
            width = 390 * v / maximum
            svg.append(
                f'<text x="405" y="{y}">{label}</text>'
                f'<rect x="430" y="{y - 14}" width="{width:.2f}" height="16" fill="{color}"/>'
                f'<text x="{442 + width:.2f}" y="{y}">{number(v)}</text>'
            )
            y += 25
    path.write_text("\n".join(svg + ["</svg>"]), encoding="utf8", newline="\n")


def render(out, meta, count):
    mode = "PILOT · chỉ chạy thử" if meta["pilot"] else "Đo chính thức · trung vị ba vòng"
    summary = rows(out / "comparison.csv")
    lines = [
        f"# A/C trên Kaggle CPU · {mode}",
        "",
        f"Đợt `{meta['id']}` gồm {count} lượt thuộc {', '.join(meta['kinds'])}. "
        f"A tại `{meta['commits']['A'][:7]}`, C tại `{meta['commits']['C'][:7]}`.",
        "",
        f"Bộ đo SHA-256 `{meta['runner_sha']}`.",
        "",
        "[Từng lượt](runs.csv) · [Đối chiếu](comparison.csv) · [Phân vị từng API](endpoints.csv)",
        "",
        "Với ba vòng, bảng ghi trung vị và khoảng nhỏ nhất–lớn nhất. Dấu — chỉ dữ liệu thiếu hoặc không áp dụng. "
        "Cột cuối là C trừ A theo cùng đơn vị. Với tỷ lệ, chênh lệch tính bằng điểm phần trăm. "
        "Các lượt qua kiểm tra dữ liệu vẫn có thể có lỗi HTTP hoặc không đạt mục tiêu.",
        "",
    ]
    if meta["pilot"]:
        lines.extend(["**Một lượt mỗi bản. Không dùng để nghiệm thu hiệu năng.**", ""])
    if "MIX" in meta["kinds"]:
        lines.extend(
            [
                "Trong MIX, mỗi API có nhóm toàn bộ mẫu và nhóm `success` gồm các phản hồi "
                "2xx hợp lệ. `throughput_rps` đếm mọi yêu cầu. `success_rps` chỉ đếm nhóm thành công.",
                "",
            ]
        )
    cases = list(dict.fromkeys(row["case"] for row in summary))
    for case in cases:
        lines.extend([f"## {case}", "", "| Chỉ số | A | C | C − A |", "|---|---:|---:|---:|"])
        bars = []
        for row in summary:
            if row["case"] != case:
                continue
            metric = row["metric"]
            name = title_for(metric)
            values = []
            for label in ("A", "C"):
                v = number(row[label + "_median"])
                if v != "—" and not meta["pilot"]:
                    v += f" [{number(row[label + '_min'])}–{number(row[label + '_max'])}]"
                elif v == "—" and row[label + "_n"] != "0":
                    v += f" ({row[label + '_n']} lượt)"
                values.append(v)
            lines.append(
                f"| {name or metric} | {values[0]} | {values[1]} | {number(row['C_minus_A'])} |"
            )
            if name and row["A_median"] and row["C_median"]:
                bars.append((name, float(row["A_median"]), float(row["C_median"])))
        lines.append("")
        if bars:
            chart(out / f"{case}.svg", f"{case} · {mode}", bars)
            lines.extend([f"![So sánh {case}]({case}.svg)", ""])
    (out / "README.md").write_text("\n".join(lines), encoding="utf8", newline="\n")


def publish(root, destination):
    root, destination = Path(root).resolve(), Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(root):
        raise ValueError("Choose a new directory outside the source run")
    meta = read(root / "manifest.json")
    if (
        meta["commits"]["A"] != BASE
        or meta["commits"]["C"] == BASE
        or meta["accelerator"] != "None"
    ):
        raise ValueError("Unexpected A/C baseline or accelerator")
    tasks = list(plan(meta["config"], meta["kinds"], meta["pilot"]))
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        out = Path(temp) / "report"
        out.mkdir()
        status = summarize(root, out)
        if not status["complete"] or status != read(root / "progress.json"):
            raise ValueError(f"Incomplete or inconsistent run: {status}")
        for task in tasks:
            check_task(root, task, meta)
        write(
            out / "endpoints.csv",
            [
                "case",
                "version",
                "repeat",
                "scope",
                "endpoint",
                "group",
                "n",
                "p50_ms",
                "p95_ms",
                "p99_ms",
            ],
            (r for t in tasks for r in endpoint_stats(root, t)),
        )
        render(out, meta, len(tasks))
        out.rename(destination)
    return destination / "README.md"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(publish(args.root, args.destination))
