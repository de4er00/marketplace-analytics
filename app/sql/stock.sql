-- Остатки по партиям на конец дня :date_to.
SELECT r.id AS receipt_id, r.received_on, r.product_id, p.name AS product,
       r.qty AS received_qty, r.unit_cost,
       r.qty - COALESCE(SUM(a.qty), 0) AS left_qty,
       (r.qty - COALESCE(SUM(a.qty), 0)) * r.unit_cost AS left_value
FROM receipts r
JOIN products p ON p.id = r.product_id
LEFT JOIN fifo_allocations a ON a.receipt_id = r.id AND a.day <= :date_to
WHERE r.received_on <= :date_to
GROUP BY r.id
ORDER BY p.name, r.received_on, r.id;
