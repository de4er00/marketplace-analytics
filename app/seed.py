"""Тестовые данные из задания. Продажи и расходы приходят тем же путём, что и ответы площадок."""
import json
from datetime import date

from .db import HERE, create_schema, transaction
from .ledger import add_receipt
from .marketplaces import load

RECEIPTS = [
    (date(2026, 12, 1), "Товар А", 1, 800_00),
    (date(2026, 12, 3), "Товар А", 3, 1000_00),
    (date(2026, 12, 4), "Товар Б", 5, 600_00),
]
LISTINGS = [
    ("ozon", "1648201133", "Товар А"), ("ozon", "1648201140", "Товар Б"),
    ("wb", "218840517", "Товар А"), ("wb", "218840533", "Товар Б"),
]
TABLES = ("marketplace_events", "fifo_allocations", "expenses", "returns", "sales",
          "receipts", "listings", "products", "marketplaces")


def mock(name):
    return json.loads((HERE / "mock" / f"{name}.json").read_text(encoding="utf-8"))


def load_batch(conn, number):
    return [load(conn, code, mock(f"{code}_{number}")) for code in ("ozon", "wb")]


def reset(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'products'").fetchone():
        create_schema(conn)
    with transaction(conn):
        for table in TABLES:
            conn.execute(f"DELETE FROM {table}")
        conn.executemany("INSERT INTO marketplaces VALUES (?, ?)", [("ozon", "Ozon"), ("wb", "WB")])
        for receipt in RECEIPTS:
            add_receipt(conn, *receipt)
        conn.executemany("INSERT INTO listings SELECT ?, ?, id FROM products WHERE name = ?", LISTINGS)
        load_batch(conn, 1)
