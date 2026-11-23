"""HTTP and MySQL fixtures for a disposable Single Store database."""

import os
from contextlib import closing
from uuid import uuid4

import pymysql
import requests
from pymysql.cursors import DictCursor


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
    if count < 1:
        raise ValueError("The fixture requires an opening balance")
    with closing(connect()) as connection, connection.cursor() as cursor:
        connection.begin()
        cursor.execute("SELECT created_by_user_id FROM inventory_movements WHERE product_id=%s", (product_id,))
        actor = cursor.fetchone()["created_by_user_id"]
        for first in range(1, count, 1000):
            values = []
            for index in range(first, min(count, first + 1000)):
                change = 1 if index % 2 else -1
                before = 10 if change > 0 else 11
                values.append((product_id, "ADJUSTMENT_IN" if change > 0 else "ADJUSTMENT_OUT",
                               change, before, before + change, f"FIXTURE-{product_id}-{index}", actor))
            cursor.executemany(
                "INSERT INTO inventory_movements(product_id,movement_type,quantity_change,stock_before,"
                "stock_after,reference_code,created_by_user_id,created_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,CURRENT_TIMESTAMP(6))", values,
            )
        stock = 10 + (count - 1) % 2
        cursor.execute("UPDATE products SET stock_quantity=%s WHERE id=%s", (stock, product_id))
        connection.commit()
    return stock


def history_reads():
    rows = sql(
        "SELECT DIGEST_TEXT, COUNT_STAR, SUM_ROWS_SENT, SUM_ROWS_EXAMINED "
        "FROM performance_schema.events_statements_summary_by_digest "
        "WHERE SCHEMA_NAME=DATABASE() AND DIGEST_TEXT LIKE 'SELECT%' "
        "AND DIGEST_TEXT LIKE '%FROM %inventory_movements%'", monitor=True,
    )
    return {
        row["DIGEST_TEXT"]: (row["COUNT_STAR"], row["SUM_ROWS_SENT"], row["SUM_ROWS_EXAMINED"])
        for row in rows
    }


def read_delta(before, after):
    return {
        key: tuple(current - prior for current, prior in zip(counts, before.get(key, (0, 0, 0))))
        for key, counts in after.items() if counts[0] > before.get(key, (0, 0, 0))[0]
    }
