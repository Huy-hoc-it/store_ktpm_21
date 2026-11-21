"""Capture contract responses on A, then compare a second build on the same fixture."""
import argparse
import json
from pathlib import Path

from lab import application, mysql, request, sql

# Bootstrap admin is first on the new schema.
CUSTOMER_IDS = {"alice": 2, "bob": 3}
MINE = "/api/orders/me"
ADMIN = "/api/admin/orders"
FILTER = "?status=PENDING&code=%20ord-q-01%20"


def capture(base, tokens):
    responses = {}
    for actor, path, total in [
        ("alice", MINE, 125),
        ("bob", MINE + "?userId=2", 25),
        ("alice", MINE + "/search" + FILTER, 7),
        ("bob", MINE + "/search" + FILTER, 6),
        ("admin", ADMIN + "?status=SHIPPING", 38),
        ("admin", ADMIN + "/search" + FILTER, 13),
        ("admin", ADMIN + "?page=15&size=10", 150),
        ("alice", MINE + "/search?code=missing", 0),
    ]:
        status, page = request(base, path, tokens[actor])
        if status != 200 or page["totalElements"] != total:
            raise AssertionError(f"{actor} {path}: expected HTTP 200 with {total} orders, got {status}, "
                                 f"total={page.get('totalElements')}")
        if actor != "admin" and any(o["userId"] != CUSTOMER_IDS[actor] for o in page["items"]):
            raise AssertionError(f"{actor} saw someone else's order")
        responses[f"{actor} {path}"] = [status, page]
    return responses


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path)
    parser.add_argument("output", type=Path, help="New directory outside version control")
    parser.add_argument("--compare", type=Path, help="Directory captured on A")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with mysql() as (container, address, password), application(args.jar, address, password) as (base, tokens):
        sql(container, Path(__file__).with_name("fixture.sql").read_text(encoding="utf-8"))
        responses = capture(base, tokens)
        (args.output / "responses.json").write_text(json.dumps(responses, indent=2), encoding="utf-8")
        if args.compare:
            expected = json.loads((args.compare / "responses.json").read_text(encoding="utf-8"))
            if responses != expected:
                changed = [key for key in expected.keys() | responses.keys()
                           if expected.get(key) != responses.get(key)]
                raise AssertionError(f"HTTP or JSON mismatch: {changed}")
        print(f"PASS {len(responses)} HTTP snapshots", flush=True)


if __name__ == "__main__":
    main()
