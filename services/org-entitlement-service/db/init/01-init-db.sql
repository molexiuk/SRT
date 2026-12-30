CREATE USER svc_entitlement WITH PASSWORD 'dev_entitlement_pw';
CREATE DATABASE entitlement_db OWNER svc_entitlement;
REVOKE ALL ON DATABASE entitlement_db FROM PUBLIC;
