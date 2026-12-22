-- Деньги хранятся в копейках целым числом, даты в ISO (ГГГГ-ММ-ДД).

CREATE TABLE products (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE marketplaces (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

-- Карточка товара на площадке: у одного товара свой номер на Ozon и свой на WB.
CREATE TABLE listings (
    marketplace  TEXT NOT NULL REFERENCES marketplaces(code),
    external_sku TEXT NOT NULL,
    product_id   INTEGER NOT NULL REFERENCES products(id),
    PRIMARY KEY (marketplace, external_sku)
);

CREATE TABLE receipts (
    id          INTEGER PRIMARY KEY,
    received_on TEXT NOT NULL,
    product_id  INTEGER NOT NULL REFERENCES products(id),
    qty         INTEGER NOT NULL CHECK (qty > 0),
    unit_cost   INTEGER NOT NULL CHECK (unit_cost >= 0)
);

-- external_id пустой у операций, введённых руками.
CREATE TABLE sales (
    id          INTEGER PRIMARY KEY,
    sold_on     TEXT NOT NULL,
    marketplace TEXT NOT NULL REFERENCES marketplaces(code),
    product_id  INTEGER NOT NULL REFERENCES products(id),
    qty         INTEGER NOT NULL CHECK (qty > 0),
    unit_price  INTEGER NOT NULL CHECK (unit_price >= 0),
    missing_qty INTEGER NOT NULL DEFAULT 0,
    external_id TEXT,
    UNIQUE (marketplace, external_id)
);

CREATE TABLE returns (
    id          INTEGER PRIMARY KEY,
    returned_on TEXT NOT NULL,
    sale_id     INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    qty         INTEGER NOT NULL CHECK (qty > 0),
    external_id TEXT
);

-- Отрицательная сумма - площадка вернула удержанное, например комиссию при возврате.
CREATE TABLE expenses (
    id        INTEGER PRIMARY KEY,
    sale_id   INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    return_id INTEGER REFERENCES returns(id) ON DELETE CASCADE,
    kind      TEXT NOT NULL CHECK (kind IN ('commission', 'logistics', 'ads')),
    amount    INTEGER NOT NULL
);

-- Расчётная таблица. Её всегда можно удалить и построить заново из операций выше.
CREATE TABLE fifo_allocations (
    id         INTEGER PRIMARY KEY,
    day        TEXT NOT NULL,
    sale_id    INTEGER NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
    return_id  INTEGER REFERENCES returns(id) ON DELETE CASCADE,
    receipt_id INTEGER NOT NULL REFERENCES receipts(id) ON DELETE CASCADE,
    qty        INTEGER NOT NULL,
    unit_cost  INTEGER NOT NULL
);

-- Ответы площадок как есть. Каждая новая версия операции - новая строка, старые не меняются.
CREATE TABLE marketplace_events (
    id           INTEGER PRIMARY KEY,
    marketplace  TEXT NOT NULL REFERENCES marketplaces(code),
    external_id  TEXT NOT NULL,
    revision     INTEGER NOT NULL,
    payload      TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    received_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (marketplace, external_id, revision)
);

CREATE INDEX receipts_by_product ON receipts (product_id, received_on);
CREATE INDEX sales_by_product    ON sales (product_id, sold_on);
CREATE INDEX sales_by_day        ON sales (sold_on);
CREATE INDEX returns_by_sale     ON returns (sale_id);
CREATE INDEX expenses_by_sale    ON expenses (sale_id, return_id);
CREATE INDEX allocations_by_sale ON fifo_allocations (sale_id, return_id);
CREATE INDEX allocations_by_lot  ON fifo_allocations (receipt_id, day);

-- Единая витрина продаж и возвратов. Сводка и детализация читают только её,
-- поэтому не могут разойтись.
CREATE VIEW operations AS
WITH facts AS (
    SELECT 'sale' AS kind, s.id AS sale_id, NULL AS return_id, s.sold_on AS day,
           s.marketplace, s.product_id, s.qty, s.unit_price, s.missing_qty, s.external_id
    FROM sales s
    UNION ALL
    SELECT 'return', s.id, r.id, r.returned_on,
           s.marketplace, s.product_id, -r.qty, s.unit_price, 0, r.external_id
    FROM returns r JOIN sales s ON s.id = r.sale_id
)
SELECT f.*,
       f.qty * f.unit_price AS revenue,
       COALESCE((SELECT SUM(a.qty * a.unit_cost) FROM fifo_allocations a
                 WHERE a.sale_id = f.sale_id AND a.return_id IS f.return_id), 0) AS cogs,
       COALESCE((SELECT SUM(e.amount) FROM expenses e
                 WHERE e.sale_id = f.sale_id AND e.return_id IS f.return_id
                   AND e.kind = 'commission'), 0) AS commission,
       COALESCE((SELECT SUM(e.amount) FROM expenses e
                 WHERE e.sale_id = f.sale_id AND e.return_id IS f.return_id
                   AND e.kind = 'logistics'), 0) AS logistics,
       COALESCE((SELECT SUM(e.amount) FROM expenses e
                 WHERE e.sale_id = f.sale_id AND e.return_id IS f.return_id
                   AND e.kind = 'ads'), 0) AS ads
FROM facts f;
