CREATE USER svc_catalog WITH PASSWORD 'dev_catalog_pw';
CREATE DATABASE catalog_db OWNER svc_catalog;
REVOKE ALL ON DATABASE catalog_db FROM PUBLIC;
