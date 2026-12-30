CREATE USER svc_temporal WITH PASSWORD 'dev_temporal_pw';
CREATE DATABASE temporal OWNER svc_temporal;
CREATE DATABASE temporal_visibility OWNER svc_temporal;
REVOKE ALL ON DATABASE temporal FROM PUBLIC;
REVOKE ALL ON DATABASE temporal_visibility FROM PUBLIC;
