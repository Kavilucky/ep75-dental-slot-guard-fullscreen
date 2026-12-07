-- Контроль слотов стоматологии (эпизод 75, пример, не запускался на живом PostgreSQL).
-- Медицинские и персональные данные пациентов: свой сервер, закрытые копии, согласие проверяйте с юристом.

CREATE TABLE IF NOT EXISTS chairs (
    id          text PRIMARY KEY,                 -- A, B, C…
    title       text NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS appointments (
    id              bigserial PRIMARY KEY,
    chair_id        text NOT NULL REFERENCES chairs (id),
    starts_at       timestamptz NOT NULL,
    duration_min    int NOT NULL CHECK (duration_min > 0 AND duration_min <= 480),
    patient_name    text NOT NULL DEFAULT '',
    telegram_chat_id bigint,
    status          text NOT NULL DEFAULT 'booked'
                    CHECK (status IN ('booked', 'exact_yes', 'amber_risk', 'reschedule', 'cancel', 'done', 'no_show')),
    flag            text CHECK (flag IS NULL OR flag IN ('amber')),
    reminded_at     timestamptz,
    confirmed_at    timestamptz,
    notes           text NOT NULL DEFAULT '',
    UNIQUE (chair_id, starts_at)
);
CREATE INDEX IF NOT EXISTS appointments_day_idx ON appointments (starts_at);
CREATE INDEX IF NOT EXISTS appointments_open_idx ON appointments (status)
    WHERE status IN ('booked', 'amber_risk', 'reschedule');

CREATE TABLE IF NOT EXISTS waitlist (
    id              bigserial PRIMARY KEY,
    created_at      timestamptz NOT NULL DEFAULT now(),
    patient_name    text NOT NULL DEFAULT '',
    telegram_chat_id bigint,
    need_min        int NOT NULL CHECK (need_min > 0),
    chair_id        text REFERENCES chairs (id),  -- NULL = любое кресло
    chair_any       boolean NOT NULL DEFAULT false,
    status          text NOT NULL DEFAULT 'waiting'
                    CHECK (status IN ('waiting', 'invited', 'booked', 'cancelled')),
    invited_at      timestamptz
);
CREATE INDEX IF NOT EXISTS waitlist_open_idx ON waitlist (created_at) WHERE status = 'waiting';

CREATE TABLE IF NOT EXISTS settings (
    key   text PRIMARY KEY,
    value text NOT NULL
);
INSERT INTO settings (key, value) VALUES
    ('sterilization_buffer_min', '30'),
    ('remind_hours_before', '24')
ON CONFLICT (key) DO NOTHING;

CREATE TABLE IF NOT EXISTS event_log (
    id          bigserial PRIMARY KEY,
    created_at  timestamptz NOT NULL DEFAULT now(),
    kind        text NOT NULL,
    payload     jsonb NOT NULL DEFAULT '{}'
);

-- Пример (выдуманные данные, только тестовая база):
-- INSERT INTO chairs (id, title) VALUES ('A', 'Кресло 1'), ('B', 'Кресло 2') ON CONFLICT DO NOTHING;
-- INSERT INTO appointments (chair_id, starts_at, duration_min, patient_name, status)
-- VALUES ('A', (current_date + 1 + time '10:00') AT TIME ZONE 'Europe/Moscow', 120, 'Пациент (пример)', 'booked');
