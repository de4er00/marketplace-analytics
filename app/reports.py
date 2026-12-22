from .db import sql


def rows(conn, query, **params):
    return [dict(row) for row in conn.execute(query, params)]


def bounds(conn):
    return dict(conn.execute(
        "SELECT MIN(day) AS date_from, MAX(day) AS date_to FROM "
        "(SELECT received_on AS day FROM receipts UNION ALL SELECT day FROM operations)").fetchone())


def report(conn, date_from, date_to):
    period = {"date_from": date_from, "date_to": date_to}
    slices = {"total": [], "product": [], "marketplace": [], "pair": []}
    for row in rows(conn, sql("profit"), **period):
        slices[row.pop("slice")].append(row)
    lots = rows(conn, sql("stock"), date_to=date_to)
    bought = sum(lot["received_qty"] * lot["unit_cost"] for lot in lots)
    written_off = conn.execute("SELECT COALESCE(SUM(qty * unit_cost), 0) FROM fifo_allocations WHERE day <= ?",
                               (date_to,)).fetchone()[0]
    stock_value = sum(lot["left_value"] for lot in lots)
    result = {
        "period": period,
        "total": slices["total"][0] if slices["total"] else None,
        "products": slices["product"],
        "marketplaces": slices["marketplace"],
        "pairs": slices["pair"],
        "stock": {"value": stock_value, "qty": sum(lot["left_qty"] for lot in lots), "lots": lots},
        # Всё купленное должно быть либо списано, либо лежать на складе.
        "control": {"bought": bought, "written_off": written_off, "stock": stock_value,
                    "ok": bought == written_off + stock_value},
    }
    result["notes"] = notes(result)
    return result


def notes(result):
    """Что стоит внимания с утра. Простые правила, числа берутся из того же отчёта."""
    found = []
    missing = [p for p in result["products"] if p["missing_qty"]]
    for p in missing:
        found.append({"kind": "missing", "product": p["product"], "qty": p["missing_qty"]})

    by_product = {}
    for pair in result["pairs"]:
        if pair["qty"] > 0 and pair["margin"] is not None:
            by_product.setdefault(pair["product_id"], []).append(pair)
            if pair["profit"] < 0:
                found.append({"kind": "loss", "product": pair["product"],
                              "marketplace": pair["marketplace_name"], "profit": pair["profit"]})
    for pairs in by_product.values():
        worst, best = min(pairs, key=lambda p: p["margin"]), max(pairs, key=lambda p: p["margin"])
        if best["margin"] - worst["margin"] >= 5:
            found.append({"kind": "margin_gap", "product": worst["product"],
                          "worst": per_unit(worst), "best": per_unit(best)})

    left = {}
    for lot in result["stock"]["lots"]:
        left[lot["product_id"]] = left.get(lot["product_id"], 0) + lot["left_qty"]
    for p in result["products"]:
        if left.get(p["product_id"], 0) < p["qty"]:
            found.append({"kind": "low_stock", "product": p["product"],
                          "left": left.get(p["product_id"], 0), "sold": p["qty"]})
    return found


def per_unit(pair):
    return {"marketplace": pair["marketplace_name"], "margin": pair["margin"],
            "cogs": round(pair["cogs"] / pair["qty"]), "expenses": round(pair["expenses"] / pair["qty"])}


def journal(conn, date_from, date_to):
    """Операции периода с разбивкой себестоимости по партиям."""
    period = {"date_from": date_from, "date_to": date_to}
    operations = rows(conn, """
        SELECT o.*, p.name AS product, m.name AS marketplace_name,
               o.commission + o.logistics + o.ads AS expenses,
               o.revenue - o.cogs - o.commission - o.logistics - o.ads AS profit
        FROM operations o JOIN products p ON p.id = o.product_id JOIN marketplaces m ON m.code = o.marketplace
        WHERE o.day BETWEEN :date_from AND :date_to ORDER BY o.day, o.sale_id, o.return_id""", **period)
    lots = {}
    for row in rows(conn, """
            SELECT a.sale_id, a.return_id, a.qty, a.unit_cost, r.id AS receipt_id, r.received_on
            FROM fifo_allocations a JOIN receipts r ON r.id = a.receipt_id
            WHERE a.day BETWEEN :date_from AND :date_to ORDER BY a.id""", **period):
        lots.setdefault((row.pop("sale_id"), row.pop("return_id")), []).append(row)
    for operation in operations:
        operation["lots"] = lots.get((operation["sale_id"], operation["return_id"]), [])
    receipts = rows(conn, """
        SELECT r.*, p.name AS product, r.qty * r.unit_cost AS amount
        FROM receipts r JOIN products p ON p.id = r.product_id
        WHERE r.received_on BETWEEN :date_from AND :date_to ORDER BY r.received_on, r.id""", **period)
    return {"operations": operations, "receipts": receipts}
