"""Проверки через API на данных из задания. Ожидаемые числа посчитаны вручную."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app

ALL = {"date_from": "2026-12-01", "date_to": "2026-12-31"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "test.db")) as client:
        yield client


def report(client, **period):
    return client.get("/api/report", params={**ALL, **period}).json()


def money(row, *names):
    return tuple(row[name] / 100 for name in names)


def test_numbers_from_the_task(client):
    data = report(client)
    assert money(data["total"], "revenue", "cogs", "expenses", "profit") == (6900, 4000, 1290, 1610)
    assert data["total"]["margin"] == 23.33
    pairs = {(p["product"], p["marketplace"]): money(p, "revenue", "cogs", "expenses", "profit")
             for p in data["pairs"]}
    assert pairs == {
        ("Товар А", "ozon"): (3000, 1800, 550, 650),
        ("Товар А", "wb"): (1500, 1000, 300, 200),
        ("Товар Б", "ozon"): (2400, 1200, 440, 760),
    }
    assert data["stock"]["value"] == 2800_00 and data["stock"]["qty"] == 4
    assert data["control"]["ok"]


def test_period_filter_does_not_change_cost(client):
    """Продажа 06.12 идёт из партии по 1000, даже если первую продажу фильтр скрыл."""
    data = report(client, date_from="2026-12-06", date_to="2026-12-06")
    assert money(data["total"], "revenue", "cogs", "profit") == (1500, 1000, 200)


def test_stock_is_shown_on_the_last_day_of_period(client):
    data = report(client, date_to="2026-12-05")
    assert data["stock"]["value"] == 2 * 1000_00 + 5 * 600_00
    assert data["control"]["ok"]


def test_backdated_receipt_recalculates_later_sales(client):
    body = {"day": "2026-12-02", "product": "Товар А", "qty": 1, "unit_cost": 500}
    assert client.post("/api/receipts", json=body).status_code == 201
    data = report(client)
    assert data["total"]["cogs"] == (800 + 500 + 1000 + 1200) * 100
    assert data["control"]["ok"]


def test_sale_above_stock_is_rejected_and_nothing_changes(client):
    before = report(client)
    product = before["products"][0]["product_id"]
    sale = {"day": "2026-12-20", "marketplace": "wb", "product_id": product, "qty": 100, "unit_price": 1}
    response = client.post("/api/sales", json=sale)
    assert response.status_code == 409 and "не хватает" in response.json()["detail"]
    assert report(client) == before


def test_backdated_sale_cannot_take_stock_from_a_later_one(client):
    product = next(p["product_id"] for p in report(client)["products"] if p["product"] == "Товар А")
    sale = {"day": "2026-12-04", "marketplace": "wb", "product_id": product, "qty": 2, "unit_price": 1500}
    response = client.post("/api/sales", json=sale)
    assert response.status_code == 409 and "06.12.2026" in response.json()["detail"]


def test_second_load_skips_repeats_and_applies_changes(client):
    ozon, wb = client.post("/api/sync").json()
    assert (ozon["duplicates"], ozon["changed"], ozon["created"]) == (1, 1, 2)
    assert (wb["duplicates"], wb["changed"], wb["created"]) == (1, 0, 1)
    after = report(client)
    assert money(after["total"], "revenue", "cogs", "expenses", "profit") == (7840, 4200, 1702, 1938)
    assert after["stock"]["value"] == 2600_00 and after["control"]["ok"]

    again = client.post("/api/sync").json()
    assert [r["duplicates"] for r in again] == [4, 2]
    assert report(client) == after


def test_bad_marketplace_rows_are_reported_not_saved(client):
    from app.marketplaces import load
    from app.seed import mock

    conn, before = client.app.state.conn, report(client)
    response = mock("ozon_2")
    unknown, too_big = response["accruals"][2], response["accruals"][3]
    unknown["sku"], too_big["quantity"] = 999, 3
    result = load(conn, "ozon", {"accruals": [unknown, too_big]})
    assert result["created"] == 0 and len(result["problems"]) == 2
    assert report(client) == before


def test_marketplace_sale_above_stock_is_accepted_and_flagged(client):
    from app.marketplaces import load
    from app.seed import mock

    conn, response = client.app.state.conn, mock("wb_2")
    response["rows"][1]["quantity"] = 5
    assert load(conn, "wb", response)["created"] == 1
    data = report(client)
    assert {"kind": "missing", "product": "Товар Б", "qty": 2} in data["notes"]
    assert data["control"]["ok"]


def test_details_add_up_to_the_report(client):
    client.post("/api/sync")
    total, operations = report(client)["total"], client.get("/api/journal", params=ALL).json()["operations"]
    for name in ("revenue", "cogs", "expenses", "profit"):
        assert sum(o[name] for o in operations) == total[name]
    for o in operations:
        assert sum(lot["qty"] * lot["unit_cost"] for lot in o["lots"]) == o["cogs"]
