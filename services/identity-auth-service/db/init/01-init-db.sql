CREATE USER svc_identity WITH PASSWORD 'dev_identity_pw';
CREATE DATABASE identity_db OWNER svc_identity;
REVOKE ALL ON DATABASE identity_db FROM PUBLIC;
