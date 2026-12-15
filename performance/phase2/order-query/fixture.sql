-- List fixture for an empty, migrated schema. Q-06 only confirms orders, without moving stock.
INSERT INTO products (id, sku, name, price, stock_quantity) VALUES
    (101, 'Q1', 'Updated A', 99, 0), (102, 'Q2', 'Updated B', 99, 0),
    (103, 'Q3', 'Updated C', 99, 0), (104, 'Q4', 'Updated D', 99, 0),
    (105, 'Q5', 'Updated E', 99, 0);

INSERT INTO orders (id, order_code, user_id, recipient_name, recipient_phone,
                    shipping_address, status, total_amount, created_at, updated_at)
WITH RECURSIVE ids(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM ids WHERE n < 150)
SELECT n, CONCAT('ORD-Q-', LPAD(n, 4, '0')), u.id, 'Fixture', '0000000000', 'Test address',
       ELT(1 + MOD(n, 4), 'PENDING', 'CONFIRMED', 'SHIPPING', 'COMPLETED'), 0,
       TIMESTAMPADD(DAY, MOD(n, 3), '2026-10-01 10:00:00'), '2026-10-04 10:00:00'
FROM ids JOIN users u ON u.email = IF(n <= 125, 'alice@example.test', 'bob@example.test');

INSERT INTO order_items (id, order_id, product_id, product_name, unit_price, quantity)
SELECT 10 * o.id + 106 - p.id, o.id, p.id, CONCAT('Món ', p.sku), p.id + 0.25, p.id - 100
FROM orders o JOIN products p ON p.id BETWEEN 101 AND 101 + MOD(o.id - 1, 5);

UPDATE orders o SET total_amount = (
    SELECT SUM(unit_price * quantity) FROM order_items WHERE order_id = o.id
), updated_at = '2026-10-04 10:00:00';
