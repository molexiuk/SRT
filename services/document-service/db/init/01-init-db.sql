CREATE USER svc_document WITH PASSWORD 'dev_document_pw';
CREATE DATABASE document_db OWNER svc_document;
REVOKE ALL ON DATABASE document_db FROM PUBLIC;
