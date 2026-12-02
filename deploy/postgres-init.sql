CREATE TABLE customers (id TEXT PRIMARY KEY, name TEXT NOT NULL, tier TEXT NOT NULL, created_at DATE NOT NULL);
CREATE TABLE orders (id TEXT PRIMARY KEY, customer_id TEXT REFERENCES customers(id), total_usd NUMERIC(10,2) NOT NULL, status TEXT NOT NULL, created_at DATE NOT NULL);
INSERT INTO customers VALUES ('c1','Acme Corp','gold','2024-01-10'),('c2','Globex','silver','2024-03-02'),('c3','Initech','bronze','2024-05-21');
INSERT INTO orders VALUES ('o1','c1',120.50,'paid','2024-06-01'),('o2','c1',75.00,'shipped','2024-06-12'),('o3','c2',310.25,'paid','2024-06-15'),('o4','c3',42.00,'refunded','2024-07-01');

-- Read-only role used by the MCP postgres server. SELECT only, no DDL/DML.
CREATE ROLE mcp_ro LOGIN PASSWORD 'mcp_ro_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE appdb TO mcp_ro;
GRANT USAGE ON SCHEMA public TO mcp_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO mcp_ro;
ALTER ROLE mcp_ro SET default_transaction_read_only = on;
ALTER ROLE mcp_ro SET statement_timeout = '5s';
