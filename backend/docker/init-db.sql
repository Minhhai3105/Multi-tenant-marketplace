-- Create non-superuser role with NOBYPASSRLS so PostgreSQL strictly enforces Row-Level Security.
\getenv app_password APP_DB_PASSWORD
CREATE ROLE marketplace_app LOGIN PASSWORD :'app_password'
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER DATABASE marketplace_db OWNER TO marketplace_app;
GRANT USAGE, CREATE ON SCHEMA public TO marketplace_app;
