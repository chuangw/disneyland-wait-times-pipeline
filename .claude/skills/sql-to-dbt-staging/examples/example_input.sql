-- Example raw source table: a landing table for a "products" feed,
-- similar in shape to raw.products from the customer/order/product pipeline.

CREATE TABLE raw.products (
    product_id VARCHAR(50) NOT NULL,
    name VARCHAR(200),
    category VARCHAR(100),
    price NUMERIC(10,2),
    supplier VARCHAR(200),
    _extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    _source VARCHAR(50)
);
