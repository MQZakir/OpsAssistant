"""
Turn raw SQL results into readable natural-language answers.
"""

from datetime import datetime


def _fmt_dt(s):
    if not s:
        return "—"
    try:
        dt = datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
        return dt.strftime("%b %d %H:%M")
    except Exception:
        return str(s)


def _secs_to_hm(secs):
    if secs is None or secs == 0:
        return "0 m"
    secs = int(secs)
    h, m = divmod(secs // 60, 60)
    if h:
        return f"{h}h {m}m"
    return f"{m}m"


def _table(rows, headers):
    """Simple fixed-width table renderer."""
    if not rows:
        return "(no rows)"
    col_w = [len(h) for h in headers]
    str_rows = []
    for row in rows:
        sr = [str(c) if c is not None else "—" for c in row]
        str_rows.append(sr)
        for i, v in enumerate(sr):
            col_w[i] = max(col_w[i], len(v))

    sep  = "+-" + "-+-".join("-" * w for w in col_w) + "-+"
    head = "| " + " | ".join(h.ljust(col_w[i]) for i, h in enumerate(headers)) + " |"
    lines = [sep, head, sep]
    for sr in str_rows:
        lines.append("| " + " | ".join(v.ljust(col_w[i]) for i, v in enumerate(sr)) + " |")
    lines.append(sep)
    return "\n".join(lines)


# ── per-query-type formatters ──────────────────────────────────────────────────

def format_results(sql: str, rows: list, col_names: list, description: str) -> str:
    sql_l = sql.lower()
    n = len(rows)

    if n == 0:
        return f"No data found for: {description}.\n(The database may not cover that time window or the entity/zone doesn't exist.)"

    # ── Zone list ──────────────────────────────────────────────────────────────
    if "from zones" in sql_l and "group" not in sql_l and "join" not in sql_l:
        tbl = _table(rows, ["Zone", "Floor", "Building", "Capacity", "Type"])
        return f"Found {n} zones:\n\n{tbl}"

    # ── Entity list ───────────────────────────────────────────────────────────
    if "from entities" in sql_l and "join" not in sql_l:
        tbl = _table(rows, ["Name", "Type", "Department", "Tag ID"])
        return f"Tracking {n} entities:\n\n{tbl}"

    # ── Floor-jump anomalies ──────────────────────────────────────────────────
    if "floor_detected" in sql_l and "zone_floor" in sql_l.replace("zone.floor","zone_floor"):
        if n == 0:
            return "✅ No floor-jump anomalies detected."
        tbl = _table(
            [[r[0], r[1], r[2], r[3], _fmt_dt(r[4]), r[5], r[6]] for r in rows],
            ["Person", "Zone", "Zone Floor", "Detected Floor", "Timestamp", "RSSI", "Reader"]
        )
        return (
            f"⚠️  Found {n} floor-jump anomaly ping(s) "
            f"(reader reported a floor different from the zone's floor):\n\n{tbl}"
        )

    # ── Low RSSI ─────────────────────────────────────────────────────────────
    if "rssi" in sql_l and "reader_id" in sql_l and "floor_detected" not in sql_l:
        tbl = _table(
            [[r[0], r[1], _fmt_dt(r[2]), r[3], r[4]] for r in rows],
            ["Person", "Zone", "Timestamp", "RSSI (dBm)", "Reader"]
        )
        return f"⚠️  Found {n} low-signal ping(s):\n\n{tbl}"

    # ── Last seen ─────────────────────────────────────────────────────────────
    if "last_seen_at" in [c.lower() for c in col_names]:
        r = rows[0]
        return (
            f"📍 {r[0]} was last seen in **{r[1]}** (Floor {r[2]}) "
            f"at {_fmt_dt(r[3])} (RSSI: {r[4]} dBm)."
        )

    # ── Where is person (current) ─────────────────────────────────────────────
    if "exited_at" in [c.lower() for c in col_names] and n <= 1 and "limit 1" in sql_l:
        r = rows[0]
        exited = r[3]
        if exited is None:
            return f"📍 Currently in **{r[0]}** (Floor {r[1]}) since {_fmt_dt(r[2])}."
        return f"📍 Last known location: **{r[0]}** (Floor {r[1]}) — entered {_fmt_dt(r[2])}, left {_fmt_dt(r[3])}."

    # ── Movement trace ────────────────────────────────────────────────────────
    if "dwell_minutes" in [c.lower() for c in col_names]:
        tbl = _table(
            [[r[0], r[1], _fmt_dt(r[2]), _fmt_dt(r[3]), f"{r[4]} min"] for r in rows],
            ["Zone", "Floor", "Entered", "Exited", "Dwell"]
        )
        return f"🗺️  Movement trace ({n} stops):\n\n{tbl}"

    # ── Dwell time aggregation ────────────────────────────────────────────────
    if "total_dwell_secs" in [c.lower() for c in col_names]:
        tbl = _table(
            [[r[0], r[1], _secs_to_hm(r[2]), f"{r[3]} min", r[4]] for r in rows],
            ["Person", "Zone", "Total Dwell", "Dwell (min)", "Visits"]
        )
        summary = rows[0]
        return (
            f"⏱️  Dwell summary ({n} person-zone combination(s)).\n"
            f"Highest: **{summary[0]}** in **{summary[1]}** — {_secs_to_hm(summary[2])} "
            f"over {summary[4]} visit(s).\n\n{tbl}"
        )

    # ── Zone traffic ──────────────────────────────────────────────────────────
    if "unique_visitors" in [c.lower() for c in col_names] and "current_count" not in [c.lower() for c in col_names]:
        tbl = _table(
            [[r[0], r[1], r[2], r[3], f"{r[4]} min"] for r in rows],
            ["Zone", "Floor", "Unique Visitors", "Total Visits", "Avg Dwell"]
        )
        top = rows[0]
        return (
            f"📊 Zone traffic ({n} zone(s) with data).\n"
            f"Busiest: **{top[0]}** (Floor {top[1]}) with {top[2]} unique visitor(s).\n\n{tbl}"
        )

    # ── Current occupancy ─────────────────────────────────────────────────────
    if "current_count" in [c.lower() for c in col_names]:
        total = sum(r[3] for r in rows)
        tbl = _table(
            [[r[0], r[1], r[2] or "—", r[3], r[4] or "—"] for r in rows],
            ["Zone", "Floor", "Capacity", "Current Count", "People"]
        )
        return (
            f"🏢 Current occupancy: **{total} person(s)** across {n} zone(s).\n\n{tbl}"
        )

    # ── Who is in zone (list of events) ──────────────────────────────────────
    if "entered_at" in [c.lower() for c in col_names]:
        names = sorted(set(r[0] for r in rows))
        tbl = _table(
            [[r[0], r[1] or "—", r[2] if len(col_names) > 2 else "—",
              _fmt_dt(r[-2]), _fmt_dt(r[-1]) if len(col_names) >= 5 else "present"] for r in rows],
            ["Name", "Department", "Zone", "Entered", "Exited"]
        )
        return (
            f"👥 Found {len(names)} unique person(s) in {n} event record(s):\n"
            f"{', '.join(names)}\n\n{tbl}"
        )

    # ── Generic fallback ──────────────────────────────────────────────────────
    if col_names:
        tbl = _table([[str(v) if v is not None else "—" for v in r] for r in rows], col_names)
        return f"Results ({n} row(s)):\n\n{tbl}"

    return f"Query returned {n} row(s)."
