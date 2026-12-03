CREATE TABLE Customer (
  CustomerName VARCHAR(100),
  email VARCHAR(255)
);

CREATE TABLE orders (
  id BIGSERIAL PRIMARY KEY,
  customer_id BIGINT NOT NULL REFERENCES Customer(id),
  status VARCHAR(32) NOT NULL
);
