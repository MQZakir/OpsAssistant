"""
Rule-based natural language → SQL translator for indoor location queries.
Each handler returns (sql, params, description) or raises ValueError.
"""

import re
from datetime import datetime, timedelta, timezone


# Time helpers
def _utcnow():
    return datetime.now(timezone.utc)

def _time_window(text: str):
    """
    Detect time-window phrases and return (start_str, end_str) as ISO strings,
    or (None, None) if no window phrase found.
    """
    t = text.lower()
    now = _utcnow()

    if "last 30 minutes" in t or "last 30 mins" in t:
        start = now - timedelta(minutes=30)
        return start.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M:%S")
    if "last hour" in t:
        start = now - timedelta(hours=1)
        return start.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M:%S")
    if "last 2 hours" in t:
        start = now - timedelta(hours=2)
        return start.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M:%S")
    if "yesterday" in t:
        d = (now - timedelta(days=1)).date()
        return f"{d} 00:00:00", f"{d} 23:59:59"
    if "today" in t:
        d = now.date()
        return f"{d} 00:00:00", now.strftime("%Y-%m-%d %H:%M:%S")
    if "last 24 hours" in t or "last day" in t:
        start = now - timedelta(hours=24)
        return start.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M:%S")
    if "last 48 hours" in t or "last 2 days" in t:
        start = now - timedelta(hours=48)
        return start.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M:%S")
    if "last week" in t:
        start = now - timedelta(days=7)
        return start.strftime("%Y-%m-%d %H:%M:%S"), now.strftime("%Y-%m-%d %H:%M:%S")
    return None, None


def _extract_zone(text: str):
    """Try to pull a zone name from the question via fuzzy keyword match."""
    known_zone_keywords = {
        "lobby":           "Lobby",
        "reception":       "Reception",
        "open office a":   "Open Office A",
        "open office b":   "Open Office B",
        "office a":        "Open Office A",
        "office b":        "Open Office B",
        "meeting room 1":  "Meeting Room 1",
        "meeting room 2":  "Meeting Room 2",
        "meeting room 3":  "Meeting Room 3",
        "meeting room":    "Meeting Room 1", 
        "executive suite": "Executive Suite",
        "executive":       "Executive Suite",
        "server room":     "Server Room",
        "warehouse":       "Warehouse A",
        "cafeteria":       "Cafeteria",
        "gym":             "Gym",
    }
    t = text.lower()
    for kw, zone in sorted(known_zone_keywords.items(), key=lambda x: -len(x[0])):
        if kw in t:
            return zone
    return None


def _extract_person(text: str):
    """Try to pull a person's first or full name from the question."""
    known = [
        "Alice Chen", "Bob Martinez", "Carol White", "David Kim",
        "Eva Patel", "Frank Nguyen", "Grace Lee", "Henry Brooks",
        "Iris Johnson", "Jack Thompson", "Karen Adams", "Leo Scott",
    ]
    t = text.lower()
    for person in known:
        if person.lower() in t or person.split()[0].lower() in t:
            return person
    return None


# Query handlers

def q_who_is_in_zone(text):
    """Who is in <zone> [right now / time window]?"""
    patterns = [
        r"\bwho (is|are|was|were) in\b",
        r"\bwho.*\bin\b.*\bzone\b",
        r"\bpeople in\b",
        r"\bstaff in\b",
        r"\boccupants?\b",
        r"\bpresent in\b",
        r"\bcurrently in\b",
    ]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None

    zone = _extract_zone(text)
    start, end = _time_window(text)
    now_str = _utcnow().strftime("%Y-%m-%d %H:%M:%S")

    if zone:
        zone_clause = "AND z.name = ?"
        zone_params = [zone]
    else:
        zone_clause = ""
        zone_params = []

    if start and end:
        sql = f"""
            SELECT DISTINCT e.name, e.department, z.name AS zone, ze.entered_at, ze.exited_at
            FROM zone_events ze
            JOIN entities e ON e.entity_id = ze.entity_id
            JOIN zones z ON z.zone_id = ze.zone_id
            WHERE e.entity_type = 'person'
            {zone_clause}
            AND ze.entered_at BETWEEN ? AND ?
            ORDER BY ze.entered_at DESC;
            """
        params = zone_params + [start, end]
        desc = f"People in {zone or 'all zones'} between {start} and {end}"
    else:
        sql = f"""
            SELECT DISTINCT e.name, e.department, z.name AS zone, ze.entered_at
            FROM zone_events ze
            JOIN entities e ON e.entity_id = ze.entity_id
            JOIN zones z ON z.zone_id = ze.zone_id
            WHERE e.entity_type = 'person'
            {zone_clause}
            AND ze.exited_at IS NULL
            ORDER BY ze.entered_at DESC;
            """
        params = zone_params
        desc = f"People currently in {zone or 'all zones'}"

    return sql.strip(), params, desc


def q_where_is_person(text):
    """Where is <person>? / Where has <person> been?"""
    patterns = [r"\bwhere (is|was|has)\b", r"\blocation of\b", r"\bfind\b.*\b(alice|bob|carol|david|eva|frank|grace|henry|iris|jack|karen|leo)\b"]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None

    person = _extract_person(text)
    if not person:
        return None

    start, end = _time_window(text)

    if start and end:
        sql = """
            SELECT z.name AS zone, z.floor, ze.entered_at, ze.exited_at,
                COALESCE(ze.dwell_secs, 0) AS dwell_secs
            FROM zone_events ze
            JOIN entities e ON e.entity_id = ze.entity_id
            JOIN zones z ON z.zone_id = ze.zone_id
            WHERE e.name = ?
            AND ze.entered_at BETWEEN ? AND ?
            ORDER BY ze.entered_at;
            """
        params = [person, start, end]
        desc = f"Movement of {person} between {start} and {end}"
    else:
        sql = """
            SELECT z.name AS zone, z.floor, ze.entered_at, ze.exited_at
            FROM zone_events ze
            JOIN entities e ON e.entity_id = ze.entity_id
            JOIN zones z ON z.zone_id = ze.zone_id
            WHERE e.name = ?
            AND ze.exited_at IS NULL
            ORDER BY ze.entered_at DESC
            LIMIT 1;
            """
        params = [person]
        desc = f"Current location of {person}"

    return sql.strip(), params, desc


def q_dwell_time(text):
    """How long did <person/anyone> spend in <zone>?"""
    patterns = [
        r"\bhow long\b",
        r"\bdwell\b",
        r"\btime spent\b",
        r"\bspent in\b",
        r"\bduration\b",
        r"\bminutes? in\b",
        r"\bhours? in\b",
    ]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None

    person = _extract_person(text)
    zone   = _extract_zone(text)
    start, end = _time_window(text)

    filters = []
    params  = []

    if person:
        filters.append("e.name = ?")
        params.append(person)

    if zone:
        filters.append("z.name = ?")
        params.append(zone)

    if start and end:
        filters.append("ze.entered_at BETWEEN ? AND ?")
        params += [start, end]

    where = "WHERE " + " AND ".join(filters) if filters else ""

    sql = f"""
        SELECT e.name, z.name AS zone,
            SUM(COALESCE(ze.dwell_secs,0)) AS total_dwell_secs,
            ROUND(SUM(COALESCE(ze.dwell_secs,0)) / 60.0, 1) AS total_dwell_minutes,
            COUNT(*) AS visit_count
        FROM zone_events ze
        JOIN entities e ON e.entity_id = ze.entity_id
        JOIN zones z ON z.zone_id = ze.zone_id
        {where}
        GROUP BY e.name, z.name
        ORDER BY total_dwell_secs DESC;
        """
    parts = []
    if person: parts.append(person)
    if zone:   parts.append(zone)
    if start:  parts.append(f"{start}–{end}")
    desc = "Dwell time for " + (", ".join(parts) if parts else "everyone/all zones")
    return sql.strip(), params, desc


def q_zone_traffic(text):
    """How busy / traffic / headcount in zone?"""
    patterns = [
        r"\bhow (busy|crowded|full)\b",
        r"\bheadcount\b",
        r"\btraffic\b",
        r"\bhow many (people|persons|staff|visitors)\b",
        r"\bcount.*people\b",
        r"\bvisit(s|ors)?\b.*\bin\b",
        r"\bpopular\b",
        r"\bbusiest\b",
    ]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None

    zone  = _extract_zone(text)
    start, end = _time_window(text)

    if zone:
        zone_filter = "AND z.name = ?"
        zone_params = [zone]
    else:
        zone_filter = ""
        zone_params = []

    if start and end:
        time_filter = "AND ze.entered_at BETWEEN ? AND ?"
        time_params = [start, end]
    else:
        time_params = []
        time_filter = ""

    sql = f"""
        SELECT z.name AS zone, z.floor,
            COUNT(DISTINCT ze.entity_id) AS unique_visitors,
            COUNT(*) AS total_visits,
            ROUND(AVG(COALESCE(ze.dwell_secs,0))/60.0,1) AS avg_dwell_minutes
        FROM zone_events ze
        JOIN zones z ON z.zone_id = ze.zone_id
        WHERE 1=1 {zone_filter} {time_filter}
        GROUP BY z.name, z.floor
        ORDER BY unique_visitors DESC;
        """
    params = zone_params + time_params
    desc = f"Traffic stats for {zone or 'all zones'}" + (f" ({start} to {end})" if start else "")
    return sql.strip(), params, desc


def q_movement_between(text):
    """Movement between two times / path of a person."""
    patterns = [
        r"\bmovements?\b",
        r"\bpath\b",
        r"\bjourney\b",
        r"\bwhere.*\bwent\b",
        r"\btraced?\b",
        r"\broute\b",
    ]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None

    person = _extract_person(text)
    start, end = _time_window(text)
    if not person:
        return None

    time_clause = ""
    params = [person]
    if start and end:
        time_clause = "AND ze.entered_at BETWEEN ? AND ?"
        params += [start, end]

    sql = f"""
        SELECT z.name AS zone, z.floor, ze.entered_at, ze.exited_at,
            ROUND(COALESCE(ze.dwell_secs,0)/60.0,1) AS dwell_minutes
        FROM zone_events ze
        JOIN entities e ON e.entity_id = ze.entity_id
        JOIN zones z ON z.zone_id = ze.zone_id
        WHERE e.name = ?
        {time_clause}
        ORDER BY ze.entered_at;
        """
    desc = f"Movement trace for {person}" + (f" ({start} to {end})" if start else "")
    return sql.strip(), params, desc


def q_floor_jump_anomaly(text):
    """Data quality: floor jumps — entity ping on wrong floor."""
    patterns = [
        r"floor.?jump",
        r"floor.?anomal",
        r"wrong floor",
        r"floor.?mismatch",
        r"data quality",
        r"\banomal",
        r"\bimpossibl",
        r"\bsuspicious",
    ]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None

    start, end = _time_window(text)
    time_clause = ""
    params = []
    if start and end:
        time_clause = "AND p.ts BETWEEN ? AND ?"
        params = [start, end]

    sql = f"""
        SELECT e.name, z.name AS zone, z.floor AS zone_floor,
            p.floor_detected, p.ts, p.rssi, p.reader_id
        FROM pings p
        JOIN entities e ON e.entity_id = p.entity_id
        JOIN zones z ON z.zone_id = p.zone_id
        WHERE p.floor_detected != z.floor
        {time_clause}
        ORDER BY p.ts DESC
        LIMIT 100;
        """
    desc = "Floor-jump anomalies" + (f" ({start} to {end})" if start else "")
    return sql.strip(), params, desc


def q_low_rssi(text):
    """Data quality: low RSSI / weak signal pings."""
    patterns = [
        r"\blow rssi\b",
        r"\bweak signal\b",
        r"\bpoor signal\b",
        r"\brssi\b",
        r"\bsignal strength\b",
        r"\bsignal quality\b",
    ]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None

    start, end = _time_window(text)
    person = _extract_person(text)
    threshold = -85

    # try to parse custom threshold
    m = re.search(r"(-\d+)\s*dbm", text, re.I)
    if m:
        threshold = int(m.group(1))

    filters = [f"p.rssi < {threshold}"]
    params  = []
    if start and end:
        filters.append("p.ts BETWEEN ? AND ?")
        params += [start, end]
    if person:
        filters.append("e.name = ?")
        params.append(person)

    where = " AND ".join(filters)
    sql = f"""
        SELECT e.name, z.name AS zone, p.ts, p.rssi, p.reader_id
        FROM pings p
        JOIN entities e ON e.entity_id = p.entity_id
        JOIN zones z ON z.zone_id = p.zone_id
        WHERE {where}
        ORDER BY p.rssi ASC
        LIMIT 100;
        """
    desc = f"Low-RSSI pings (below {threshold} dBm)"
    return sql.strip(), params, desc


def q_zone_occupancy_now(text):
    """Current occupancy / how many people are here right now."""
    patterns = [
        r"\bright now\b",
        r"\bcurrent(ly)?\b",
        r"\boccupanc\b",
        r"\bon.?site\b",
        r"\bin the building\b",
        r"\bpresent\b",
        r"\bat this moment\b",
    ]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None

    zone = _extract_zone(text)
    if zone:
        extra = "AND z.name = ?"
        params = [zone]
    else:
        extra = ""
        params = []

    sql = f"""
        SELECT z.name AS zone, z.floor, z.capacity,
            COUNT(DISTINCT ze.entity_id) AS current_count,
            GROUP_CONCAT(e.name, ', ') AS people
        FROM zone_events ze
        JOIN entities e ON e.entity_id = ze.entity_id
        JOIN zones z ON z.zone_id = ze.zone_id
        WHERE ze.exited_at IS NULL
        AND e.entity_type = 'person'
        {extra}
        GROUP BY z.name, z.floor, z.capacity
        ORDER BY current_count DESC;
        """
    desc = f"Current occupancy for {zone or 'all zones'}"
    return sql.strip(), params, desc


def q_list_zones(text):
    patterns = [r"\blist.*zones?\b", r"\ball zones?\b", r"\bshow.*zones?\b", r"\bwhat zones?\b"]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None
    sql = "SELECT name, floor, building, capacity, zone_type FROM zones ORDER BY floor, name;"
    return sql, [], "All zones"


def q_list_people(text):
    patterns = [r"\blist.*people\b", r"\ball people\b", r"\bwho.*tracked\b", r"\blist.*staff\b",
                r"\blist.*entity\b", r"\blist.*entities\b"]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None
    sql = "SELECT name, entity_type, department, tag_id FROM entities ORDER BY entity_type, name;"
    return sql, [], "All tracked entities"


def q_last_seen(text):
    """When was <person> last seen?"""
    patterns = [r"\blast seen\b", r"\blast.*spotted\b", r"\bmost recent\b.*location"]
    if not any(re.search(p, text, re.I) for p in patterns):
        return None

    person = _extract_person(text)
    if not person:
        return None

    sql = """
        SELECT e.name, z.name AS last_zone, z.floor,
            p.ts AS last_seen_at, p.rssi
        FROM pings p
        JOIN entities e ON e.entity_id = p.entity_id
        JOIN zones z ON z.zone_id = p.zone_id
        WHERE e.name = ?
        AND p.ts = (
            SELECT MAX(p2.ts) FROM pings p2
            JOIN entities e2 ON e2.entity_id = p2.entity_id
            WHERE e2.name = ?
        )
        ORDER BY p.ts DESC
        LIMIT 1;
        """
    return sql.strip(), [person, person], f"Last seen record for {person}"


# ── dispatcher ────────────────────────────────────────────────────────────────

HANDLERS = [
    q_list_zones,
    q_list_people,
    q_last_seen,
    q_floor_jump_anomaly,
    q_low_rssi,
    q_where_is_person,
    q_movement_between,
    q_dwell_time,
    q_zone_traffic,
    q_zone_occupancy_now,
    q_who_is_in_zone,
]


    
# Runs all handlers in priority order.
# Returns (sql, params, description) or raises ValueError.
def translate(question: str):
    for handler in HANDLERS:
        result = handler(question)
        if result is not None:
            return result
    raise ValueError(
        "I couldn't map that question to a query. Try asking about:\n"
        "  • Who is in a zone (now / today / yesterday / last 30 minutes)\n"
        "  • Where is <person>\n"
        "  • How long did <person> spend in <zone>\n"
        "  • Movement / path of <person>\n"
        "  • How busy / traffic in <zone>\n"
        "  • Current occupancy\n"
        "  • Floor-jump anomalies\n"
        "  • Low-RSSI pings\n"
        "  • List zones / list people\n"
        "  • When was <person> last seen"
    )
