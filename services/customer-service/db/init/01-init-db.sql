CREATE USER svc_customer WITH PASSWORD 'dev_customer_pw';
CREATE DATABASE customer_db OWNER svc_customer;
REVOKE ALL ON DATABASE customer_db FROM PUBLIC;
