-- Шаг 1. Создание базы данных (выполняется при подключении к служебной БД postgres).
--   psql -U postgres -d postgres -f db/00_create_database.sql
SET client_encoding TO 'UTF8';
CREATE DATABASE shinomontazh ENCODING 'UTF8' TEMPLATE template0;
