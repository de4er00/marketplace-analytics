from datetime import date

from app.fifo import Receipt, Return, Sale, allocate


def d(day):
    return date(2026, 12, day)


LOTS = [Receipt(1, d(1), 1, 800), Receipt(2, d(3), 3, 1000)]


def cost(allocations, sale_id):
    return sum(a.qty * a.unit_cost for a in allocations if a.sale_id == sale_id)


def test_sale_takes_oldest_lots_first():
    allocations, missing = allocate(LOTS, [Sale(1, d(5), 2), Sale(2, d(6), 1)])
    assert cost(allocations, 1) == 800 + 1000
    assert cost(allocations, 2) == 1000
    assert missing == {}


def test_order_of_input_does_not_matter():
    sales = [Sale(1, d(5), 2), Sale(2, d(6), 1)]
    assert allocate(LOTS, sales) == allocate(LOTS[::-1], sales[::-1])


def test_later_receipt_cannot_cover_earlier_sale():
    allocations, missing = allocate([Receipt(1, d(10), 5, 500)], [Sale(1, d(9), 2)])
    assert allocations == []
    assert missing == {1: 2}


def test_receipt_of_the_same_day_is_available():
    allocations, missing = allocate([Receipt(1, d(9), 5, 500)], [Sale(1, d(9), 2)])
    assert cost(allocations, 1) == 1000 and missing == {}


def test_returned_unit_is_sold_again_first():
    """Партия была распродана, возврат снова делает её первой в очереди."""
    allocations, _ = allocate(LOTS, [Sale(1, d(5), 2), Sale(2, d(8), 1)], [Return(1, 1, d(7), 2)])
    assert cost(allocations, 1) == 0
    assert cost(allocations, 2) == 800


def test_return_goes_back_to_its_lot_at_its_cost():
    allocations, _ = allocate(LOTS, [Sale(1, d(5), 2), Sale(2, d(8), 3)], [Return(1, 1, d(7), 1)])
    returned = [a for a in allocations if a.return_id == 1]
    assert [(a.receipt_id, a.qty, a.unit_cost) for a in returned] == [(2, -1, 1000)]
    assert cost(allocations, 2) == 3000
