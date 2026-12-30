CREATE USER svc_notification WITH PASSWORD 'dev_notification_pw';
CREATE DATABASE notification_db OWNER svc_notification;
REVOKE ALL ON DATABASE notification_db FROM PUBLIC;
