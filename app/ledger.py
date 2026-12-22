"""Запись операций. После каждого изменения себестоимость товара пересчитывается целиком."""
from datetime import date

from . import fifo


class NotEnoughStock(Exception):
    pass


class NotEditable(Exception):
    pass


def ru(day):
    return date.fromisoformat(day).strftime("%d.%m.%Y")


def recalculate(conn, product_id):
    """Строит списания товара заново. Операция задним числом меняет всё, что было после неё."""
    def rows(query):
        return conn.execute(query, (product_id,)).fetchall()

    receipts = [fifo.Receipt(r["id"], date.fromisoformat(r["received_on"]), r["qty"], r["unit_cost"])
                for r in rows("SELECT * FROM receipts WHERE product_id = ?")]
    sales = [fifo.Sale(s["id"], date.fromisoformat(s["sold_on"]), s["qty"])
             for s in rows("SELECT * FROM sales WHERE product_id = ?")]
    returns = [fifo.Return(r["id"], r["sale_id"], date.fromisoformat(r["returned_on"]), r["qty"])
               for r in rows("SELECT r.* FROM returns r JOIN sales s ON s.id = r.sale_id "
                             "WHERE s.product_id = ?")]
    allocations, missing = fifo.allocate(receipts, sales, returns)

    conn.execute("DELETE FROM fifo_allocations WHERE sale_id IN "
                 "(SELECT id FROM sales WHERE product_id = ?)", (product_id,))
    conn.executemany(
        "INSERT INTO fifo_allocations (day, sale_id, return_id, receipt_id, qty, unit_cost) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        [(a.day.isoformat(), a.sale_id, a.return_id, a.receipt_id, a.qty, a.unit_cost)
         for a in allocations])
    conn.execute("UPDATE sales SET missing_qty = 0 WHERE product_id = ?", (product_id,))
    conn.executemany("UPDATE sales SET missing_qty = ? WHERE id = ?",
                     [(qty, sale_id) for sale_id, qty in missing.items()])


def shortage(conn, product_id):
    return conn.execute("SELECT COALESCE(SUM(missing_qty), 0) FROM sales WHERE product_id = ?",
                        (product_id,)).fetchone()[0]


def recalculate_strict(conn, product_id, before):
    """Для ручного ввода: изменение, после которого какой-то продаже не хватает товара, отклоняется."""
    recalculate(conn, product_id)
    if shortage(conn, product_id) <= before:
        return
    sale = conn.execute(
        "SELECT s.*, p.name AS product, m.name AS marketplace_name FROM sales s "
        "JOIN products p ON p.id = s.product_id JOIN marketplaces m ON m.code = s.marketplace "
        "WHERE s.product_id = ? AND s.missing_qty > 0 ORDER BY s.sold_on, s.id LIMIT 1",
        (product_id,)).fetchone()
    raise NotEnoughStock(
        f"{sale['product']}: продаже от {ru(sale['sold_on'])} ({sale['marketplace_name']}, "
        f"{sale['qty']} шт.) не хватает {sale['missing_qty']} шт. "
        "Сначала добавьте поступление с датой не позже этой продажи.")


def product_id_by_name(conn, name):
    name = " ".join(name.split())
    row = conn.execute("SELECT id FROM products WHERE name = ?", (name,)).fetchone()
    return row["id"] if row else conn.execute(
        "INSERT INTO products (name) VALUES (?)", (name,)).lastrowid


def add_receipt(conn, day, product, qty, unit_cost):
    product_id = product_id_by_name(conn, product)
    receipt_id = conn.execute(
        "INSERT INTO receipts (received_on, product_id, qty, unit_cost) VALUES (?, ?, ?, ?)",
        (day.isoformat(), product_id, qty, unit_cost)).lastrowid
    recalculate(conn, product_id)
    return receipt_id


def add_sale(conn, day, marketplace, product_id, qty, unit_price, expenses):
    before = shortage(conn, product_id)
    sale_id = conn.execute(
        "INSERT INTO sales (sold_on, marketplace, product_id, qty, unit_price) VALUES (?, ?, ?, ?, ?)",
        (day.isoformat(), marketplace, product_id, qty, unit_price)).lastrowid
    set_expenses(conn, sale_id, None, expenses)
    recalculate_strict(conn, product_id, before)
    return sale_id


def delete(conn, table, row_id):
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        return False
    if "external_id" in row.keys() and row["external_id"]:
        raise NotEditable("Эта продажа пришла с площадки. Она изменится сама, когда изменится у площадки.")
    before = shortage(conn, row["product_id"])
    conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
    recalculate_strict(conn, row["product_id"], before)
    return True


def set_expenses(conn, sale_id, return_id, expenses):
    conn.execute("DELETE FROM expenses WHERE sale_id = ? AND return_id IS ?", (sale_id, return_id))
    conn.executemany("INSERT INTO expenses (sale_id, return_id, kind, amount) VALUES (?, ?, ?, ?)",
                     [(sale_id, return_id, kind, amount) for kind, amount in expenses.items() if amount])
