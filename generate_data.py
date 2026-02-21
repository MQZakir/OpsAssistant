"""
Creates ops_assistant.db and populates it with realistic sample data.
"""

import sqlite3
import random
from datetime import datetime, timedelta, timezone
import os

DB_PATH = "ops_assistant.db"
SCHEMA_PATH = "schema.sql"

# ── helpers ──────────────────────────────────────────────────────────────────

def utcnow():
    return datetime.now(timezone.utc)

def fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")

# ── seed data ─────────────────────────────────────────────────────────────────

ZONES = [
    # (name, floor, building, capacity, zone_type)
    ("Lobby",          1, "HQ", 50,  "lobby"),
    ("Reception",      1, "HQ", 10,  "common"),
    ("Open Office A",  2, "HQ", 40,  "office"),
    ("Open Office B",  2, "HQ", 40,  "office"),
    ("Meeting Room 1", 2, "HQ",  8,  "meeting"),
    ("Meeting Room 2", 2, "HQ",  8,  "meeting"),
    ("Meeting Room 3", 3, "HQ", 20,  "meeting"),
    ("Executive Suite",3, "HQ", 15,  "office"),
    ("Server Room",    3, "HQ",  4,  "office"),
    ("Warehouse A",    1, "HQ",100,  "warehouse"),
    ("Cafeteria",      1, "HQ", 80,  "common"),
    ("Gym",            4, "HQ", 30,  "common"),
]

PEOPLE = [
    ("Alice Chen",    "Engineering",  "T-001"),
    ("Bob Martinez",  "Engineering",  "T-002"),
    ("Carol White",   "Engineering",  "T-003"),
    ("David Kim",     "HR",           "T-004"),
    ("Eva Patel",     "HR",           "T-005"),
    ("Frank Nguyen",  "Facilities",   "T-006"),
    ("Grace Lee",     "Sales",        "T-007"),
    ("Henry Brooks",  "Sales",        "T-008"),
    ("Iris Johnson",  "Executive",    "T-009"),
    ("Jack Thompson", "IT",           "T-010"),
    ("Karen Adams",   "Engineering",  "T-011"),
    ("Leo Scott",     "Security",     "T-012"),
]

ASSETS = [
    ("Laptop-Cart-1", "asset", "IT",         "A-001"),
    ("AED-Unit-1",    "asset", "Facilities", "A-002"),
    ("Camera-Kit-1",  "asset", "Marketing",  "A-003"),
]

# ── main ──────────────────────────────────────────────────────────────────────

def main():
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print(f"Removed existing {DB_PATH}")

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    with open(SCHEMA_PATH) as f:
        conn.executescript(f.read())
    print("Schema created.")

    # Insert zones
    for name, floor, building, cap, ztype in ZONES:
        cur.execute(
            "INSERT INTO zones(name,floor,building,capacity,zone_type) VALUES(?,?,?,?,?)",
            (name, floor, building, cap, ztype)
        )
    conn.commit()
    zone_rows = {r[1]: r[0] for r in cur.execute("SELECT zone_id,name FROM zones")}

    # Insert entities
    for name, dept, tag in PEOPLE:
        cur.execute(
            "INSERT INTO entities(name,entity_type,department,tag_id) VALUES(?,?,?,?)",
            (name, "person", dept, tag)
        )
    for name, etype, dept, tag in ASSETS:
        cur.execute(
            "INSERT INTO entities(name,entity_type,department,tag_id) VALUES(?,?,?,?)",
            (name, etype, dept, tag)
        )
    conn.commit()
    entity_rows = {r[1]: r[0] for r in cur.execute("SELECT entity_id,name FROM entities")}

    now = utcnow()
    pings = []
    zone_events = []

    # ── simulate movements over last 48 hours ────────────────────────────────
    random.seed(42)

    def simulate_person(entity_id, hours_back=48):
        """Simulate a person's movement generating pings and zone_events."""
        start_time = now - timedelta(hours=hours_back)
        t = start_time

        # working-hours zones vs. all zones
        work_zones   = ["Open Office A","Open Office B","Meeting Room 1",
                        "Meeting Room 2","Meeting Room 3"]
        transit_zones= ["Lobby","Reception","Cafeteria"]
        all_zones    = list(zone_rows.keys())

        schedule = []  # list of (zone_name, duration_minutes)
        while t < now:
            hour = t.hour
            if 8 <= hour < 18:                            # working hours
                zone = random.choice(work_zones + transit_zones)
                dur  = random.randint(10, 90)
            else:
                if random.random() < 0.05:               # rare after-hours
                    zone = random.choice(all_zones)
                    dur  = random.randint(5, 30)
                else:
                    t += timedelta(minutes=30)
                    continue
            schedule.append((zone, dur, t))
            t += timedelta(minutes=dur + random.randint(1, 5))

        for zone_name, dur_min, entry_t in schedule:
            z_id   = zone_rows[zone_name]
            exit_t = entry_t + timedelta(minutes=dur_min)
            if exit_t > now:
                exit_t = None

            zone_events.append((
                entity_id, z_id,
                fmt(entry_t),
                fmt(exit_t) if exit_t else None,
                dur_min * 60 if exit_t else None
            ))

            # emit pings every ~30-60 s during stay
            ping_t = entry_t
            end_ping = exit_t if exit_t else now
            while ping_t < end_ping:
                rssi = random.randint(-75, -40)
                floor_z = cur.execute(
                    "SELECT floor FROM zones WHERE zone_id=?", (z_id,)
                ).fetchone()[0]
                # inject occasional floor-jump anomaly (5% chance)
                if random.random() < 0.05:
                    bad_floor = floor_z + random.choice([-1, 1, 2])
                else:
                    bad_floor = floor_z
                pings.append((
                    entity_id, z_id, fmt(ping_t),
                    rssi, bad_floor, f"RDR-{z_id:02d}"
                ))
                ping_t += timedelta(seconds=random.randint(30, 90))

    for name, eid in entity_rows.items():
        simulate_person(eid, hours_back=48)

    # inject some low-RSSI pings (data quality issue)
    for i in range(30):
        eid = random.choice(list(entity_rows.values()))
        zid = random.choice(list(zone_rows.values()))
        ts  = now - timedelta(minutes=random.randint(0, 1440))
        pings.append((eid, zid, fmt(ts), random.randint(-99, -90),
                       cur.execute("SELECT floor FROM zones WHERE zone_id=?",(zid,)).fetchone()[0],
                       f"RDR-{zid:02d}"))

    cur.executemany(
        "INSERT INTO pings(entity_id,zone_id,ts,rssi,floor_detected,reader_id) VALUES(?,?,?,?,?,?)",
        pings
    )
    cur.executemany(
        "INSERT INTO zone_events(entity_id,zone_id,entered_at,exited_at,dwell_secs) VALUES(?,?,?,?,?)",
        zone_events
    )
    conn.commit()

    # ── summary ───────────────────────────────────────────────────────────────
    print(f"  zones        : {cur.execute('SELECT COUNT(*) FROM zones').fetchone()[0]}")
    print(f"  entities     : {cur.execute('SELECT COUNT(*) FROM entities').fetchone()[0]}")
    print(f"  pings        : {cur.execute('SELECT COUNT(*) FROM pings').fetchone()[0]}")
    print(f"  zone_events  : {cur.execute('SELECT COUNT(*) FROM zone_events').fetchone()[0]}")
    print(f"\nDatabase ready → {DB_PATH}")
    conn.close()

if __name__ == "__main__":
    main()
