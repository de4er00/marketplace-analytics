"""Списание себестоимости по FIFO. Чистая логика: ни базы, ни HTTP."""
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Receipt:
    id: int
    day: date
    qty: int
    unit_cost: int  # копейки


@dataclass(frozen=True)
class Sale:
    id: int
    day: date
    qty: int


@dataclass(frozen=True)
class Return:
    id: int
    sale_id: int
    day: date
    qty: int


@dataclass(frozen=True)
class Allocation:
    """Сколько штук из какого поступления ушло в продажу. У возврата количество отрицательное."""
    day: date
    sale_id: int
    return_id: int | None
    receipt_id: int
    qty: int
    unit_cost: int


def allocate(receipts, sales, returns=()):
    """Возвращает списания и нехватку: {sale_id: сколько штук продано сверх остатка}.

    События идут по датам. Внутри дня сначала поступления, потом возвраты, потом продажи.
    Очередь у товара одна на все площадки: склад общий.
    """
    events = (
        [(r.day, 0, r.id, r) for r in receipts]
        + [(r.day, 1, r.id, r) for r in returns]
        + [(s.day, 2, s.id, s) for s in sales]
    )
    events.sort(key=lambda event: event[:3])

    lots: list[Receipt] = []
    left: list[int] = []  # остаток каждой партии
    first = 0  # до этой партии всё продано, искать там нечего
    taken: dict[int, list[list]] = {}  # sale_id -> [[номер партии, сколько ещё не вернули]]
    allocations: list[Allocation] = []
    missing: dict[int, int] = {}

    for day, _, _, event in events:
        if isinstance(event, Receipt):
            lots.append(event)
            left.append(event.qty)

        elif isinstance(event, Sale):
            need = event.qty
            taken[event.id] = []
            for i in range(first, len(lots)):
                if not need:
                    break
                qty = min(need, left[i])
                if not qty:
                    continue
                left[i] -= qty
                need -= qty
                taken[event.id].append([i, qty])
                allocations.append(Allocation(day, event.id, None, lots[i].id, qty, lots[i].unit_cost))
            while first < len(lots) and not left[first]:
                first += 1
            if need:
                missing[event.id] = need

        else:
            # Возврат кладёт товар в ту же партию и по той же цене, начиная с последней списанной.
            back = event.qty
            for item in reversed(taken.get(event.sale_id, [])):
                i, sold = item
                qty = min(back, sold)
                if not qty:
                    continue
                item[1] -= qty
                left[i] += qty
                first = min(first, i)
                back -= qty
                allocations.append(
                    Allocation(day, event.sale_id, event.id, lots[i].id, -qty, lots[i].unit_cost))

    return allocations, missing
