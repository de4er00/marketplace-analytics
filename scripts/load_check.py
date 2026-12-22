"""Замер на большой базе: 100 000 продаж, 200 товаров, 4 000 поступлений.

Запуск: python -m scripts.load_check
"""
import random
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

from app import ledger, reports
from app.db import connect, create_schema, transaction

SALES, PRODUCTS, LOTS = 100_000, 200, 20
START = date(2026, 1, 1)


def timed(title, action):
    started = time.perf_counter()
    result = action()
    print(f"{title}: {time.perf_counter() - started:.2f} с")
    return result


def fill(conn):
    rnd = random.Random(1)
    with transaction(conn):
        conn.executemany("INSERT INTO marketplaces VALUES (?, ?)", [("ozon", "Ozon"), ("wb", "WB")])
        conn.executemany("INSERT INTO products VALUES (?, ?)", [(i, f"Товар {i}") for i in range(1, PRODUCTS + 1)])
        conn.executemany(
            "INSERT INTO receipts (received_on, product_id, qty, unit_cost) VALUES (?, ?, ?, ?)",
            [((START + timedelta(days=lot * 17)).isoformat(), product, 60, rnd.randint(300, 900) * 100)
             for product in range(1, PRODUCTS + 1) for lot in range(LOTS)])
        conn.executemany(
            "INSERT INTO sales (id, sold_on, marketplace, product_id, qty, unit_price) VALUES (?, ?, ?, ?, ?, ?)",
            [(i, (START + timedelta(days=rnd.randrange(350))).isoformat(), rnd.choice(("ozon", "wb")),
              rnd.randint(1, PRODUCTS), rnd.randint(1, 2), 1500_00) for i in range(1, SALES + 1)])
        conn.executemany(
            "INSERT INTO expenses (sale_id, kind, amount) VALUES (?, ?, ?)",
            [(i, kind, rnd.randint(50, 200) * 100) for i in range(1, SALES + 1)
             for kind in ("commission", "logistics", "ads")])


def recalculate_all(conn):
    with transaction(conn):
        for product in range(1, PRODUCTS + 1):
            ledger.recalculate(conn, product)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        conn = connect(Path(folder) / "load.db")
        create_schema(conn)
        fill(conn)
        timed("Пересчёт FIFO по всем товарам", lambda: recalculate_all(conn))
        timed("Отчёт за год", lambda: reports.report(conn, "2026-01-01", "2026-12-31"))
        timed("Отчёт за месяц", lambda: reports.report(conn, "2026-11-01", "2026-11-30"))
        conn.close()
