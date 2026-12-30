CREATE USER svc_product WITH PASSWORD 'dev_product_pw';
CREATE DATABASE product_db OWNER svc_product;
REVOKE ALL ON DATABASE product_db FROM PUBLIC;
