"""Check B4 on an isolated build that includes the history endpoint."""
import argparse
from pathlib import Path

from lab import application, mysql, request, sql


def page_check(base, admin, path, wanted):
    status, old = request(base, path, admin)
    assert status == 200 and [item['id'] for item in old] == wanted
    rows = []
    for index, size in enumerate((10, 10, 5, 0)):
        status, page = request(base, path + f'/page?page={index}&size=10', admin)
        assert status == 200
        assert (page['totalElements'], page['totalPages'], page['page'], len(page['items'])) == (25, 3, index, size)
        rows.extend(page['items'])
    assert rows == old and len(set(wanted)) == 25
    return '10/10/5/0'


def transaction(container, base, token, path):
    sql(container, "SET GLOBAL log_output='TABLE'; TRUNCATE mysql.general_log; SET GLOBAL general_log=ON;")
    try:
        code, page = request(base, path + '/page?page=0&size=10', token)
    finally:
        sql(container, "SET GLOBAL general_log=OFF")
    assert code == 200 and len(page['items']) == 10
    entries = sql(container, """SELECT thread_id,lower(convert(argument using utf8mb4))
      FROM mysql.general_log WHERE user_host LIKE 'q_app[%' AND command_type IN ('Query','Execute')
      ORDER BY event_time""").splitlines()
    tags = []
    for entry in entries:
        thread, line = entry.split('\t', 1)
        query = line.replace('\\n', ' ').replace(chr(96), '').strip()
        if 'autocommit=0' in query.replace(' ', '') or query.startswith('start transaction'):
            tag = 'begin'
        elif query.startswith('commit'):
            tag = 'commit'
        elif 'from inventory_movements' in query:
            tag = 'count' if 'count(' in query else 'page'
        else:
            continue
        tags.append((thread, tag))
    print('MySQL events', tags)
    assert [tag for _, tag in tags] == ['begin', 'count', 'page', 'commit']
    assert len({t for t, _ in tags}) == 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jar", type=Path, help="B4 or a combined build with the inventory page endpoint")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Assertions are required. Run without -O.")
    with mysql() as (container, address, pw), application(args.jar, address, pw) as (base, tokens):
        admin = tokens['admin']
        path = '/api/admin/products/1/inventory'
        for _ in range(24):
            status, _ = request(base, path + '/adjustments', admin,
                                {'quantityChange': 1, 'note': 'Inventory test'}, 'POST')
            assert status == 201
        sql(container, "UPDATE inventory_movements SET created_at='2026-01-01' WHERE product_id=1")
        found = sql(container, 'SELECT id FROM inventory_movements WHERE product_id=1')
        ids = sorted(map(int, found.splitlines()))
        tied = page_check(base, admin, path, ids)
        transaction(container, base, admin, path)
        sql(container, "UPDATE inventory_movements SET created_at='2025-11-01' WHERE product_id=1 AND MOD(id,2)=0")
        staggered = page_check(base, admin, path, sorted(ids, key=lambda x: (x % 2, x)))
        print('PASS B4 history', tied, staggered, '25 ids, count and page in one transaction')


if __name__ == "__main__":
    main()
