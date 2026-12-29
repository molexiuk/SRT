-- =============================================================================
-- SRT Local Postgres 16 Bootstrap — Isolated Database & Role per Microservice
-- Plus dedicated databases for Temporal Server (temporal & temporal_visibility)
-- =============================================================================

CREATE USER svc_identity WITH PASSWORD 'dev_identity_pw';
CREATE DATABASE identity_db OWNER svc_identity;

CREATE USER svc_entitlement WITH PASSWORD 'dev_entitlement_pw';
CREATE DATABASE entitlement_db OWNER svc_entitlement;

CREATE USER svc_catalog WITH PASSWORD 'dev_catalog_pw';
CREATE DATABASE catalog_db OWNER svc_catalog;

CREATE USER svc_request WITH PASSWORD 'dev_request_pw';
CREATE DATABASE request_db OWNER svc_request;

CREATE USER svc_workflow WITH PASSWORD 'dev_workflow_pw';
CREATE DATABASE workflow_db OWNER svc_workflow;

CREATE USER svc_document WITH PASSWORD 'dev_document_pw';
CREATE DATABASE document_db OWNER svc_document;

CREATE USER svc_notification WITH PASSWORD 'dev_notification_pw';
CREATE DATABASE notification_db OWNER svc_notification;

CREATE USER svc_audit WITH PASSWORD 'dev_audit_pw';
CREATE DATABASE audit_db OWNER svc_audit;

CREATE USER svc_customer WITH PASSWORD 'dev_customer_pw';
CREATE DATABASE customer_db OWNER svc_customer;

CREATE USER svc_product WITH PASSWORD 'dev_product_pw';
CREATE DATABASE product_db OWNER svc_product;

CREATE USER svc_temporal WITH PASSWORD 'dev_temporal_pw';
CREATE DATABASE temporal OWNER svc_temporal;
CREATE DATABASE temporal_visibility OWNER svc_temporal;

-- Revoke PUBLIC connect so services cannot even connect to sibling databases
REVOKE ALL ON DATABASE identity_db FROM PUBLIC;
REVOKE ALL ON DATABASE entitlement_db FROM PUBLIC;
REVOKE ALL ON DATABASE catalog_db FROM PUBLIC;
REVOKE ALL ON DATABASE request_db FROM PUBLIC;
REVOKE ALL ON DATABASE workflow_db FROM PUBLIC;
REVOKE ALL ON DATABASE document_db FROM PUBLIC;
REVOKE ALL ON DATABASE notification_db FROM PUBLIC;
REVOKE ALL ON DATABASE audit_db FROM PUBLIC;
REVOKE ALL ON DATABASE customer_db FROM PUBLIC;
REVOKE ALL ON DATABASE product_db FROM PUBLIC;
REVOKE ALL ON DATABASE temporal FROM PUBLIC;
REVOKE ALL ON DATABASE temporal_visibility FROM PUBLIC;
