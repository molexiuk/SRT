CREATE USER svc_request WITH PASSWORD 'dev_request_pw';
CREATE DATABASE request_db OWNER svc_request;
REVOKE ALL ON DATABASE request_db FROM PUBLIC;
