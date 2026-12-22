-- Шаг 2. Схема и таблицы (раздел 4 ТЗ).
--   psql -U postgres -d shinomontazh -f db/01_schema.sql
-- ВНИМАНИЕ: скрипт удаляет схему shinomontazh вместе с данными и создаёт её заново.
SET client_encoding TO 'UTF8';

BEGIN;

DROP SCHEMA IF EXISTS shinomontazh CASCADE;
CREATE SCHEMA shinomontazh;
SET LOCAL search_path TO shinomontazh, public;

CREATE TABLE order_statuses (
    code       varchar(32)  PRIMARY KEY,
    title      varchar(100) NOT NULL UNIQUE,
    sort_order smallint     NOT NULL UNIQUE
);

CREATE TABLE accounts (
    id              uuid         PRIMARY KEY DEFAULT gen_random_uuid(),
    email           varchar(320) NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash   text         NOT NULL,
    full_name       varchar(200) NOT NULL CHECK (btrim(full_name) <> ''),
    phone           varchar(20)  CHECK (phone ~ '^\+?[0-9]{7,15}$'),
    role            varchar(16)  NOT NULL CHECK (role IN ('USER', 'OPERATOR', 'ADMIN')),
    email_confirmed boolean      NOT NULL DEFAULT false,
    is_logged_in    boolean      NOT NULL DEFAULT false,
    is_blocked      boolean      NOT NULL DEFAULT false,
    created_at      timestamptz  NOT NULL DEFAULT now(),
    updated_at      timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE services (
    id             uuid          PRIMARY KEY DEFAULT gen_random_uuid(),
    name           varchar(200)  NOT NULL CHECK (btrim(name) <> ''),
    description    varchar(1000),
    base_price     numeric(10,2) NOT NULL CHECK (base_price >= 0),
    price_per_inch numeric(10,2) NOT NULL DEFAULT 0 CHECK (price_per_inch >= 0),
    is_active      boolean       NOT NULL DEFAULT true,
    created_at     timestamptz   NOT NULL DEFAULT now(),
    updated_at     timestamptz   NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX services_name_lower_uq ON services (lower(name));

CREATE TABLE orders (
    id            uuid          PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id    uuid          NOT NULL REFERENCES accounts (id) ON DELETE RESTRICT,
    status_code   varchar(32)   NOT NULL REFERENCES order_statuses (code),
    vehicle_plate varchar(20)   NOT NULL CHECK (btrim(vehicle_plate) <> ''),
    wheel_radius  smallint      NOT NULL CHECK (wheel_radius BETWEEN 12 AND 24),
    scheduled_at  timestamptz   NOT NULL,
    comment       varchar(1000),
    completed_at  timestamptz,
    created_at    timestamptz   NOT NULL DEFAULT now(),
    updated_at    timestamptz   NOT NULL DEFAULT now(),
    CONSTRAINT orders_completed_at_chk CHECK ((status_code = 'COMPLETED') = (completed_at IS NOT NULL))
);
CREATE INDEX orders_account_id_idx  ON orders (account_id);
CREATE INDEX orders_status_code_idx ON orders (status_code);

CREATE TABLE order_items (
    id         uuid          PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id   uuid          NOT NULL REFERENCES orders (id)   ON DELETE CASCADE,
    service_id uuid          NOT NULL REFERENCES services (id) ON DELETE RESTRICT,
    quantity   smallint      NOT NULL CHECK (quantity BETWEEN 1 AND 20),
    unit_price numeric(10,2) NOT NULL CHECK (unit_price >= 0),
    created_at timestamptz   NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz   NOT NULL DEFAULT now(),
    UNIQUE (order_id, service_id)
);

CREATE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

CREATE TRIGGER accounts_updated_at    BEFORE UPDATE ON accounts    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER services_updated_at    BEFORE UPDATE ON services    FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER orders_updated_at      BEFORE UPDATE ON orders      FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER order_items_updated_at BEFORE UPDATE ON order_items FOR EACH ROW EXECUTE FUNCTION set_updated_at();

COMMIT;
