from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from . import ledger, reports, seed
from .db import HERE, connect, transaction

Money = Annotated[Decimal, Field(ge=0, le=100_000_000, decimal_places=2)]
Qty = Annotated[int, Field(gt=0, le=1_000_000)]
Day = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 1, 1))]


class NewReceipt(BaseModel):
    day: Day
    product: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    qty: Qty
    unit_cost: Money


class NewSale(BaseModel):
    day: Day
    marketplace: str
    product_id: int
    qty: Qty
    unit_price: Money
    commission: Money = Decimal(0)
    logistics: Money = Decimal(0)
    ads: Money = Decimal(0)


def kopecks(amount):
    return int(amount * 100)


def create_app(db_path=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.conn = connect(db_path)
        if not app.state.conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'products'").fetchone():
            seed.reset(app.state.conn)
        yield
        app.state.conn.close()

    app = FastAPI(title="Управленческая аналитика", lifespan=lifespan)

    def changed(action):
        conn = app.state.conn
        try:
            with transaction(conn):
                return action(conn)
        except (ledger.NotEnoughStock, ledger.NotEditable) as error:
            raise HTTPException(409, str(error))

    @app.get("/api/catalog")
    async def catalog():
        conn = app.state.conn
        return {"products": reports.rows(conn, "SELECT id, name FROM products ORDER BY name"),
                "marketplaces": reports.rows(conn, "SELECT code, name FROM marketplaces ORDER BY name"),
                "bounds": reports.bounds(conn)}

    @app.get("/api/report")
    async def report(date_from: date, date_to: date):
        return reports.report(app.state.conn, date_from.isoformat(), date_to.isoformat())

    @app.get("/api/journal")
    async def journal(date_from: date, date_to: date):
        return reports.journal(app.state.conn, date_from.isoformat(), date_to.isoformat())

    @app.post("/api/receipts", status_code=201)
    async def add_receipt(new: NewReceipt):
        return {"id": changed(lambda conn: ledger.add_receipt(
            conn, new.day, new.product, new.qty, kopecks(new.unit_cost)))}

    @app.post("/api/sales", status_code=201)
    async def add_sale(new: NewSale):
        conn = app.state.conn
        if not conn.execute("SELECT 1 FROM products WHERE id = ?", (new.product_id,)).fetchone():
            raise HTTPException(404, "Такого товара нет")
        if not conn.execute("SELECT 1 FROM marketplaces WHERE code = ?", (new.marketplace,)).fetchone():
            raise HTTPException(404, "Такой площадки нет")
        expenses = {kind: kopecks(getattr(new, kind)) for kind in ("commission", "logistics", "ads")}
        return {"id": changed(lambda conn: ledger.add_sale(
            conn, new.day, new.marketplace, new.product_id, new.qty, kopecks(new.unit_price), expenses))}

    @app.delete("/api/{table}/{row_id}", status_code=204)
    async def delete(table: Literal["receipts", "sales"], row_id: int):
        if not changed(lambda conn: ledger.delete(conn, table, row_id)):
            raise HTTPException(404, "Операция не найдена")

    @app.post("/api/sync")
    async def sync():
        """Имитация второй загрузки: повторы, правка задним числом, новые продажи и возврат."""
        return changed(lambda conn: seed.load_batch(conn, 2))

    @app.post("/api/reset", status_code=204)
    async def reset():
        seed.reset(app.state.conn)

    app.mount("/", StaticFiles(directory=HERE / "static", html=True))
    return app


app = create_app()
