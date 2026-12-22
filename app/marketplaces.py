"""Загрузка операций с площадок.

У каждой площадки свой адаптер: он приводит её ответ к общему виду Event.
Дальше код один на всех, поэтому третья площадка - это ещё один адаптер.
"""
import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal

from . import ledger


@dataclass(frozen=True)
class Event:
    external_id: str
    kind: str  # sale или return
    order_id: str  # связывает возврат с продажей
    day: str
    sku: str
    qty: int
    unit_price: int
    expenses: dict
    raw: dict = field(repr=False)


def kopecks(amount):
    return int((Decimal(str(amount)) * 100).to_integral_value())


def ozon(response):
    for row in response["accruals"]:
        services = {s["name"]: -kopecks(s["amount"]) for s in row["services"]}
        yield Event(external_id=str(row["accrual_id"]), kind=row["type"], order_id=row["unit_number"],
                    day=row["date"], sku=str(row["sku"]), qty=row["quantity"],
                    unit_price=kopecks(row["seller_price"]["amount"]), expenses=services, raw=row)


def wb(response):
    for row in response["rows"]:
        kind = {"Продажа": "sale", "Возврат": "return"}[row["docTypeName"]]
        yield Event(external_id=f"{row['srid']}:{kind}", kind=kind, order_id=row["srid"],
                    day=row["saleDt"][:10], sku=str(row["nmId"]), qty=row["quantity"],
                    unit_price=kopecks(row["retailPrice"]),
                    expenses={"commission": kopecks(row["commission"]),
                              "logistics": kopecks(row["deliveryService"]),
                              "ads": kopecks(row["advert"])}, raw=row)


ADAPTERS = {"ozon": ozon, "wb": wb}


def load(conn, marketplace, response):
    """Повтор пропускает, изменившуюся операцию обновляет, новую добавляет. Запускать можно сколько угодно раз."""
    result = {"marketplace": marketplace, "received": 0, "created": 0, "changed": 0,
              "duplicates": 0, "problems": []}
    touched = set()

    for event in sorted(ADAPTERS[marketplace](response), key=lambda e: (e.day, e.kind == "return")):
        result["received"] += 1
        payload = json.dumps(event.raw, ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha256(payload.encode()).hexdigest()
        known = conn.execute(
            "SELECT revision, payload_hash FROM marketplace_events "
            "WHERE marketplace = ? AND external_id = ? ORDER BY revision DESC LIMIT 1",
            (marketplace, event.external_id)).fetchone()
        if known and known["payload_hash"] == digest:
            result["duplicates"] += 1
            continue

        product_id, problem = save(conn, marketplace, event)
        if problem:
            result["problems"].append(problem)
            continue
        touched.add(product_id)
        conn.execute(
            "INSERT INTO marketplace_events (marketplace, external_id, revision, payload, payload_hash) "
            "VALUES (?, ?, ?, ?, ?)",
            (marketplace, event.external_id, known["revision"] + 1 if known else 1, payload, digest))
        result["changed" if known else "created"] += 1

    for product_id in touched:
        ledger.recalculate(conn, product_id)
    return result


def save(conn, marketplace, event):
    listing = conn.execute("SELECT product_id FROM listings WHERE marketplace = ? AND external_sku = ?",
                           (marketplace, event.sku)).fetchone()
    if listing is None:
        return None, f"Карточка {event.sku} не привязана к товару, операция {event.external_id} ждёт привязки"
    product_id = listing["product_id"]

    if event.kind == "sale":
        # order_id продажи хранится в external_id: по нему её найдёт возврат.
        conn.execute(
            "INSERT INTO sales (sold_on, marketplace, product_id, qty, unit_price, external_id) "
            "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (marketplace, external_id) DO UPDATE SET "
            "sold_on = excluded.sold_on, qty = excluded.qty, unit_price = excluded.unit_price",
            (event.day, marketplace, product_id, event.qty, event.unit_price, event.order_id))
        ledger.set_expenses(conn, sale_id(conn, marketplace, event), None, event.expenses)
        return product_id, None

    parent = sale_id(conn, marketplace, event)
    if parent is None:
        return None, f"Возврат {event.external_id} пришёл раньше своей продажи {event.order_id}"
    sold, returned = conn.execute(
        "SELECT qty, (SELECT COALESCE(SUM(qty), 0) FROM returns WHERE sale_id = s.id AND external_id <> ?) "
        "FROM sales s WHERE id = ?", (event.external_id, parent)).fetchone()
    if returned + event.qty > sold:
        return None, f"Возврат {event.external_id} больше продажи {event.order_id}, проверьте у площадки"
    known = conn.execute("SELECT id FROM returns WHERE sale_id = ? AND external_id = ?",
                         (parent, event.external_id)).fetchone()
    if known:
        return_id = known["id"]
        conn.execute("UPDATE returns SET returned_on = ?, qty = ? WHERE id = ?",
                     (event.day, event.qty, return_id))
    else:
        return_id = conn.execute(
            "INSERT INTO returns (returned_on, sale_id, qty, external_id) VALUES (?, ?, ?, ?)",
            (event.day, parent, event.qty, event.external_id)).lastrowid
    ledger.set_expenses(conn, parent, return_id, event.expenses)
    return product_id, None


def sale_id(conn, marketplace, event):
    row = conn.execute("SELECT id FROM sales WHERE marketplace = ? AND external_id = ?",
                       (marketplace, event.order_id)).fetchone()
    return row["id"] if row else None
