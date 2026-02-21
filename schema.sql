-- ============================================================
--  Ops Assistant: Indoor Location Database Schema
-- ============================================================

-- Zones: named areas on a specific floor
CREATE TABLE IF NOT EXISTS zones (
    zone_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    floor       INTEGER NOT NULL,
    building    TEXT NOT NULL DEFAULT 'HQ',
    capacity    INTEGER,
    zone_type   TEXT CHECK(zone_type IN ('office','meeting','lobby','warehouse','common')) DEFAULT 'office'
);

-- Entities: people or assets being tracked
CREATE TABLE IF NOT EXISTS entities (
    entity_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    entity_type TEXT CHECK(entity_type IN ('person','asset')) DEFAULT 'person',
    department  TEXT,
    tag_id      TEXT UNIQUE  -- BLE/UWB tag identifier
);

-- Pings: raw signal observations (entity seen near a reader)
CREATE TABLE IF NOT EXISTS pings (
    ping_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_id   INTEGER NOT NULL REFERENCES entities(entity_id),
    zone_id     INTEGER NOT NULL REFERENCES zones(zone_id),
    ts          DATETIME NOT NULL,          -- UTC timestamp
    rssi        INTEGER,                    -- signal strength dBm (e.g. -50 to -100)
    floor_detected INTEGER,                 -- floor reported by reader (may differ from zone.floor)
    reader_id   TEXT                        -- which antenna/reader saw it
);

CREATE INDEX IF NOT EXISTS idx_pings_entity_ts ON pings(entity_id, ts);
CREATE INDEX IF NOT EXISTS idx_pings_zone_ts   ON pings(zone_id, ts);
CREATE INDEX IF NOT EXISTS idx_pings_ts        ON pings(ts);

-- Zone Events: derived stay/dwell records (entry → exit per entity per zone)
CREATE TABLE IF NOT EXISTS zone_events (
    event_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_id   INTEGER NOT NULL REFERENCES entities(entity_id),
    zone_id     INTEGER NOT NULL REFERENCES zones(zone_id),
    entered_at  DATETIME NOT NULL,
    exited_at   DATETIME,                   -- NULL means still present
    dwell_secs  INTEGER                     -- computed on exit
);

CREATE INDEX IF NOT EXISTS idx_zone_events_entity ON zone_events(entity_id);
CREATE INDEX IF NOT EXISTS idx_zone_events_zone   ON zone_events(zone_id);
CREATE INDEX IF NOT EXISTS idx_zone_events_time   ON zone_events(entered_at, exited_at);
