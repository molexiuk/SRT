CREATE USER svc_workflow WITH PASSWORD 'dev_workflow_pw';
CREATE DATABASE workflow_db OWNER svc_workflow;
REVOKE ALL ON DATABASE workflow_db FROM PUBLIC;
