"""HTTP and MySQL fixtures for a disposable Single Store database."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from uuid import uuid4

import pymysql
import requests
from pymysql.cursors import DictCursor


def order_body(*items, recipient="Inventory test"):
    return {
        "recipientName": recipient, "recipientPhone": "0900000000", "shippingAddress": "Test address",
        "items": [{"productId": product, "quantity": quantity} for product, quantity in items],
    }


def concurrently(base_url, *actions):
    start = Barrier(len(actions), timeout=10)

    def run(action):
        client = Store(base_url)
        with client.session:
            start.wait()
            return action(client)

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return list(pool.map(run, actions))


class Store:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()

    def call(self, method, path, expected, token=None, body=None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = self.session.request(method, self.base_url + path, headers=headers, json=body, timeout=20)
        if response.status_code != expected:
            raise AssertionError(f"{method} {path}: expected {expected}, received {response.status_code}")
        return response.json() if response.content else None

    def admin(self):
        return self.call("POST", "/api/auth/login", 200, body={
            "email": os.environ["BOOTSTRAP_ADMIN_EMAIL"], "password": os.environ["BOOTSTRAP_ADMIN_PASSWORD"],
        })["accessToken"]

    def customer(self):
        return self.call("POST", "/api/auth/register", 201, body={
            "email": f"inventory-{uuid4().hex}@example.test", "password": f"Inv!9{uuid4().hex}",
            "fullName": "Inventory test customer",
        })["accessToken"]

    def product(self, token, stock=10):
        return self.call("POST", "/api/products", 201, token, {
            "name": "Inventory test product", "sku": f"INV-{uuid4().hex}",
            "price": 100, "stockQuantity": stock,
        })["id"]

    def adjust(self, token, product_id, change, note, expected=201):
        return self.call("POST", inventory_path(product_id) + "/adjustments", expected, token, {
            "quantityChange": change, "note": note,
        })


def connect(monitor=False):
    prefix = "INVENTORY_MONITOR_" if monitor else "INVENTORY_DB_"
    return pymysql.connect(
        host=os.environ.get("INVENTORY_DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("INVENTORY_DB_PORT", "3306")),
        user=os.environ[prefix + "USER"], password=os.environ[prefix + "PASSWORD"],
        database=os.environ.get("INVENTORY_DB_NAME", "single_store_team"),
        cursorclass=DictCursor, autocommit=True, connect_timeout=5, read_timeout=30, write_timeout=30,
    )


def sql(statement, parameters=None, *, monitor=False):
    with closing(connect(monitor)) as connection, connection.cursor() as cursor:
        cursor.execute(statement, parameters)
        return cursor.fetchall()


def inventory_path(product_id):
    return f"/api/admin/products/{product_id}/inventory"


def movements(product_id):
    return sql("SELECT * FROM inventory_movements WHERE product_id=%s ORDER BY created_at,id", (product_id,))


def seed_history(product_id, count):
    """Create exactly count movements including the opening balance of a stock-10 product."""
    if not 1 <= count <= 100000:
        raise ValueError("History size must be in the range 1 to 100000")
    with closing(connect()) as connection, connection.cursor() as cursor:
        connection.begin()
        cursor.execute("SELECT created_by_user_id FROM inventory_movements WHERE product_id=%s", (product_id,))
        actor = cursor.fetchone()["created_by_user_id"]
        cursor.execute(
            "INSERT INTO inventory_movements(product_id,movement_type,quantity_change,stock_before,"
            "stock_after,reference_code,created_by_user_id,created_at) "
            "WITH digits AS (SELECT 0 AS d UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 "
            "UNION ALL SELECT 4 UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 "
            "UNION ALL SELECT 8 UNION ALL SELECT 9), "
            "numbers AS (SELECT a.d+10*b.d+100*c.d+1000*e.d+10000*f.d AS n "
            "FROM digits a CROSS JOIN digits b CROSS JOIN digits c CROSS JOIN digits e CROSS JOIN digits f) "
            "SELECT %s, IF(MOD(n,2)=1,'ADJUSTMENT_IN','ADJUSTMENT_OUT'), "
            "IF(MOD(n,2)=1,1,-1), 11-MOD(n,2), 10+MOD(n,2), CONCAT('FIXTURE-',%s,'-',n), "
            "%s, CURRENT_TIMESTAMP(6) FROM numbers WHERE n BETWEEN 1 AND %s ORDER BY n",
            (product_id, product_id, actor, count - 1),
        )
        stock = 10 + (count - 1) % 2
        cursor.execute("UPDATE products SET stock_quantity=%s WHERE id=%s", (stock, product_id))
        connection.commit()
    return stock


def history_reads():
    rows = sql(
        "SELECT DIGEST_TEXT, COUNT_STAR, SUM_ROWS_SENT, SUM_ROWS_EXAMINED "
        "FROM performance_schema.events_statements_summary_by_digest "
        "WHERE SCHEMA_NAME=DATABASE() AND DIGEST_TEXT LIKE %s",
        ("SELECT `id` , `product_id` , `order_id`% FROM `inventory_movements` WHERE%",),
        monitor=True,
    )
    return {
        row["DIGEST_TEXT"]: (row["COUNT_STAR"], row["SUM_ROWS_SENT"], row["SUM_ROWS_EXAMINED"])
        for row in rows
    }


def read_delta(before, after):
    deltas = {}
    for key, counts in after.items():
        previous = before.get(key, (0,) * len(counts))
        if len(previous) != len(counts):
            raise ValueError(f"Inconsistent SQL statistics for {key}")
        if counts[0] > previous[0]:
            deltas[key] = tuple(count - prior for count, prior in zip(counts, previous, strict=True))
    return deltas
