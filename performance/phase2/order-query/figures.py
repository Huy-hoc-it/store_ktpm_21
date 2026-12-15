"""Regenerate the B1 handoff figures and per-run appendix without a plotting package."""
from collections import Counter
import csv
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
DATA = HERE / "results"
MAIN = HERE.parent / "results/Q-20261214T190558Z-ee587e"
EXTRA = HERE.parent / "results/Q-20261214T203454Z-81f9d7"
A, B1 = "#425875", "#027a72"
INK, DIM, RULE = "#102e43", "#456177", "#d9e3e9"
LOCAL = "MySQL 8.4.13  ·  A c5009257  /  B1 e406dd90"
KAGGLE = "Kaggle CPU  ·  A c5009257  /  B1 35c8191e"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def require(ok, where):
    if not ok:
        raise ValueError(f"Evidence mismatch: {where}")


def verify_run(path, env):
    meta = read_json(path / "metadata.json")
    audit = read_json(path / "audit.json")
    version, scenario, repeat = path.parts[-3:]
    require(audit["audit_valid"] and audit["before"] == audit["after"], path)
    require((meta["run_id"], meta["version"], meta["scenario"], meta["repeat"]) ==
            (path.parents[2].name, version, scenario, int(repeat)), path)
    require(meta["app_sha"] == env["commits"][version] and meta["runner_sha256"] == env["runner_sha256"], path)
    require((meta["warmup_seconds"], meta["measure_seconds"], meta["clients"]) == (30, 60, 20), path)
    requests = rows(path / "requests.csv")
    require(Counter(row["outcome"] for row in requests) == audit["outcomes"], path)
    require(not any(row["outcome"] == "invalid_json" for row in requests), path)
    if "parent_run" in env:
        samples = rows(path / "samples.csv")
        require(samples and all(0 <= int(s["busy_connections"]) <= env["hikari_pool"]
                                and int(s["waiting_connections"]) >= 0 for s in samples), path)
    summaries = rows(path / "summary.csv")
    require([s["group"] for s in summaries] == ["all", "success"], path)
    for record in summaries:
        durations = sorted(float(row["duration_ms"]) for row in requests
                           if record["group"] == "all" or row["outcome"] == "ok")
        n = len(durations)
        require(n == int(record["n"]) and n > 0, path)
        for p in (50, 95, 99):
            require(durations[(p * n + 99) // 100 - 1] == float(record[f"p{p}_ms"]), path)
        yield dict(run_id=meta["run_id"], version=version, scenario=scenario, repeat=repeat,
                   app_sha=meta["app_sha"], **record)


def appendix():
    records = []
    reference = {}
    for root in (MAIN, EXTRA):
        env = read_json(root / "environment.json")
        require(sha256((root / "runner.py").read_bytes()).hexdigest() == env["runner_sha256"], root)
        if root == EXTRA:
            require(env["parent_run"] == MAIN.name and env["commits"] == read_json(MAIN / "environment.json")["commits"], root)
        for group in rows(root / "comparison.csv"):
            scenario = group["scenario"]
            for version in ("A", "B1"):
                p95 = []
                for repeat in (range(1, 4) if root == MAIN else range(4, 6)):
                    path = root / version / scenario / str(repeat)
                    done = read_json(path / "done.json")
                    signature = (done["checksum"], done["probes"])
                    require(signature == reference.setdefault(scenario, signature), path)
                    records.extend(verify_run(path, env))
                    p95.append(float(records[-1]["p95_ms"]))
                require(median(p95) == float(group[version + "_p95_ms"]), scenario)
    require(len(records) == 68, "34 measured runs, two groups each")
    with (DATA / "runs.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=records[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def number(value, digits=0):
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


class Figure:
    def __init__(self, section, title, subtitle):
        self.parts = [
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 680" width="1200" height="680" '
            'role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(title)}</title><desc id="desc">{escape(subtitle)}</desc>',
            '<g font-family="Arial, DejaVu Sans, sans-serif">',
        ]
        self.box(0, 0, 1200, 680, "#ffffff")
        self.box(0, 0, 1200, 7, B1)
        self.text(52, 51, section, 18, B1, 700)
        self.text(52, 105, title, 36, INK, 700)
        self.text(52, 143, subtitle, 21, DIM)

    def box(self, x, y, width, height, color, r=0):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{width:.2f}" height="{height}" rx="{r}" fill="{color}"/>')

    def text(self, x, y, label, size=21, color=INK, weight=400, anchor="start"):
        self.parts.append(f'<text x="{x:.2f}" y="{y}" font-size="{size}" fill="{color}" '
                          f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(label))}</text>')

    def save(self, name, source, sha):
        self.box(52, 592, 1096, 2, RULE)
        self.text(52, 627, sha, 18, INK, 700)
        self.text(52, 656, source, 17, DIM)
        (DATA / f"{name}.svg").write_text("\n".join(self.parts + ["</g></svg>"]) + "\n",
                                          encoding="utf-8", newline="\n")


def architecture():
    chart = Figure("01   /   THIẾT KẾ", "Một trang đơn hàng đi qua hệ thống thế nào?",
                   "Cùng MySQL và cùng hợp đồng HTTP. Luồng ghi tiếp tục dùng OrderService.")
    for y, code, color, title, steps, result in [
        (194, "A", A, "OrderService.search", ["Đếm đơn", "Lấy ID theo trang", "Nạp từng đơn"], "2 + k SELECT"),
        (370, "B1", B1, "OrderQueryService → JdbcOrderPageReader",
         ["Đếm đơn", "Phân trang ID", "JOIN dòng hàng"], "2 SELECT"),
    ]:
        chart.text(52, y, code + "   /   " + title, 22, color, 700)
        for i, step in enumerate(steps):
            x = 52 + i * 286
            chart.box(x, y + 18, 248, 73, "#eff3f8" if code == "A" else "#ddf4ef", 8)
            chart.text(x + 124, y + 62, step, 21, color, 700, "middle")
            chart.text(x + 267, y + 62, "→", 24, DIM, 700, "middle")
        chart.box(910, y + 18, 238, 73, color, 8)
        chart.text(1029, y + 63, result, 25, "#ffffff", 700, "middle")
    chart.text(52, 316, "k là số đơn trả về. Với 100 đơn, A nạp từng đơn qua 100 lần gọi findById.", 20, DIM)
    chart.text(52, 492, "B1 chọn ID và JOIN trong cùng câu SQL thứ hai. Trang rỗng dừng sau câu đếm.", 20, DIM)
    chart.box(52, 514, 1096, 56, "#f1f6f6", 6)
    chart.text(72, 550, "Giới hạn số đơn trước khi JOIN giữ đủ mọi dòng hàng, kể cả đơn cuối trang.", 22, INK, 700)
    chart.save("read-path", "Nguồn  ·  OrderService.java (A), JdbcOrderPageReader.java (B1), results/A.csv và B1.csv", LOCAL)


def bars(chart, groups, maximum, ticks, x_label, y_label, digits):
    left, right, floor, height = 123, 1147, 492, 266
    chart.text(53, 190, y_label, 18, DIM, 700)
    for x, code, color in [(870, "A · Pha 1", A), (1012, "B1 · CQRS", B1)]:
        chart.box(x, 174, 19, 19, color, 3)
        chart.text(x + 28, 190, code, 18, INK, 700)
    for t in ticks:
        y = floor - t * height / maximum
        chart.box(left, y, right - left, 1 if t else 2, RULE)
        chart.text(left - 18, y + 6, number(t), 18, DIM, anchor="end")
    for i, (label, values) in enumerate(groups):
        x = left + (i + 0.5) * (right - left) / len(groups)
        chart.text(x, floor + 35, label, 21, INK, 700, "middle")
        for j, (value, color) in enumerate(zip(values, (A, B1))):
            mid = x - 54 + 108 * j
            size = value * height / maximum
            chart.box(mid - 42, floor - size, 84, size, color)
            chart.text(mid, floor - size - 10, number(value, digits), 20, color, 700, "middle")
    chart.text((left + right) / 2, 570, x_label, 20, DIM, 700, "middle")


def sql_chart():
    groups = []
    for size in (10, 20, 50, 100):
        series = []
        for version in ("A", "B1"):
            matching = [r for r in rows(DATA / f"{version}.csv") if r["page"] == "0" and int(r["size"]) == size]
            require({r["actor"] for r in matching} == {"alice", "admin"}, size)
            values = {int(r["orders"]) for r in matching}
            require(len(values) == 1, size)
            series.append(values.pop())
        groups.append((size, series))
    chart = Figure("02   /   CHI PHÍ TRUY VẤN", "B1 giữ 2 SELECT khi trang tăng từ 10 lên 100 đơn",
                   "Hai vai trò có cùng số SELECT dữ liệu đơn. Tách riêng SQL tra cứu user và điều khiển giao dịch.")
    bars(chart, groups, 120, range(0, 121, 20), "Số đơn trên trang đầu", "SELECT dữ liệu đơn / yêu cầu", 0)
    chart.save("selects", "Nguồn  ·  results/A.csv và results/B1.csv   /   page = 0, cột orders, xác minh lại ở B1", LOCAL)


def latency_chart():
    main = {row["scenario"]: row for row in rows(MAIN / "comparison.csv")}
    groups = []
    for n in (1000, 10000, 100000):
        row = main[f"admin100-{n}"]
        groups.append((number(n), [float(row[key + "_p95_ms"]) for key in ("A", "B1")]))
    drop = float(main["admin100-100000"]["drop_pct"])
    chart = Figure("03   /   ĐỘ TRỄ HTTP", f"Trang admin giảm {number(drop, 2)}% p95 ở quy mô 100.000 đơn",
                   "Trung vị 3 lượt trên mỗi bản  ·  100 đơn/trang  ·  20 client  ·  30 giây làm nóng và 60 giây đo.")
    bars(chart, groups, 2500, range(0, 2501, 500), "Số đơn trong cơ sở dữ liệu", "p95 thành công (ms)", 1)
    chart.save("p95", f"Nguồn  ·  {MAIN.name}/comparison.csv   /   admin100, runner 417d06cd", KAGGLE)


def demo_chart():
    runs = {version: read_json(DATA / f"demo-{version}.json") for version in ("A", "B1")}
    for key in ("responses_sha256", "snapshot"):
        require(runs["A"][key] == runs["B1"][key], key)
    chart = Figure("04   /   DEMO DỰ PHÒNG", "Khách có 125 đơn, trang vượt phạm vi trả về rỗng",
                   "GET /api/orders/me  ·  page = 0 hoặc 20  ·  Thời gian từng lần gọi khi bật log SQL, tách khỏi p95.")
    columns = [94, 206, 316, 431, 552, 698, 862, 1052]
    chart.box(52, 170, 1096, 43, INK, 5)
    for x, label in zip(columns, ["Bản", "Trang", "Cỡ", "Đơn", "Dòng", "SQL đơn", "SQL user / tổng", "GET (ms)"]):
        chart.text(x, 198, label, 18, "#ffffff", 700, "middle")
    for i, (page, size) in enumerate([(0, 10), (0, 100), (20, 10)]):
        for j, version in enumerate(("A", "B1")):
            item, = [s for s in runs[version]["samples"] if s["actor"] == "alice"
                     and s["size"] == size and s["page"] == page]
            y = 215 + 37 * (i * 2 + j)
            chart.box(52, y, 1096, 36, "#f3f6fa" if j == 0 else "#e5f6f2")
            values = [version, page, size, item["returned"], item["lines"], item["order_selects"],
                      f'{item["user_selects"]} / {item["total_sql"]}', number(item["elapsed_ms"], 2)]
            for x, label in zip(columns, values):
                chart.text(x, y + 25, label, 19, (A, B1)[j], 700, "middle")
    s = runs["B1"]["snapshot"]
    chart.text(52, 479, f'Đơn #{s["order_id"]}  ·  {s["lines"]} dòng  ·  Tổng {number(s["order_total"], 2)}', 22, INK, 700)
    chart.text(52, 513, f'{s["purchase_name"]} khi mua  {number(s["purchase_price"], 2)} × {s["quantity"]}'
               f' = {number(s["line_total"], 2)}   /   Sau khi đổi giá danh mục thành {number(s["current_price"])}', 21)
    ids = s["filtered_ids"]
    chart.text(52, 555, f'Cùng bộ lọc PENDING và ORD-Q-01  ·  Alice {len(ids["alice"])} đơn, Bob {len(ids["bob"])} đơn,'
               f' {len(set(ids["alice"]) & set(ids["bob"]))} ID chung.', 21, B1, 700)
    chart.save("demo", "Nguồn  ·  results/demo-A.json và demo-B1.json   /   Dữ liệu thử, không chứa thông tin đăng nhập", LOCAL)


if __name__ == "__main__":
    appendix()
    architecture()
    sql_chart()
    latency_chart()
    demo_chart()
    print("PASS: 34 runs, 68 summary rows and 4 SVG figures")
