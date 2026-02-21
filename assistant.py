#!/usr/bin/env python3
"""
Usage:
    python assistant.py                        # interactive REPL
    python assistant.py "who is in the lobby"  # single question
    python assistant.py --demo                 # run demo questions
"""

import sqlite3
import sys
import textwrap
import argparse
from query_engine import translate
from formatter import format_results

DB_PATH = "ops_assistant.db"


HELP_TEXT = """
Example questions you can ask:
  • Who is in the lobby right now?
  • Who was in Meeting Room 1 today?
  • Where is Alice Chen?
  • Where has Bob Martinez been in the last 2 hours?
  • How long did Carol White spend in Open Office A today?
  • Show me dwell time for everyone in the cafeteria yesterday
  • How busy was Meeting Room 2 today?
  • What is the current occupancy?
  • Show movement of Grace Lee today
  • When was Jack Thompson last seen?
  • Show floor-jump anomalies
  • Show low RSSI pings in the last hour
  • List all zones
  • List all people
"""

DEMO_QUESTIONS = [
    "List all zones",
    "Who is currently in the lobby?",
    "Who was in Meeting Room 1 today?",
    "Where is Alice Chen?",
    "How long did Bob Martinez spend in Open Office A today?",
    "How busy was the cafeteria today?",
    "Show me the movement of Grace Lee today",
    "What is the current occupancy?",
    "Show floor-jump anomalies",
    "Show low RSSI pings in the last 30 minutes",
    "When was Jack Thompson last seen?",
]


def run_query(question: str, conn: sqlite3.Connection, verbose=True) -> str:
    """Translate question → SQL → run → format → return answer string."""

    # Translate
    try:
        sql, params, description = translate(question)
    except ValueError as e:
        return f"❓ {e}"

    # Execute
    try:
        cur = conn.cursor()
        cur.execute(sql, params)
        rows = cur.fetchall()
        col_names = [d[0] for d in cur.description] if cur.description else []
    except sqlite3.Error as e:
        return f"💥 SQL error: {e}\n\nSQL was:\n{sql}"

    # Format answer
    answer = format_results(sql, rows, col_names, description)

    if verbose:
        # Show the SQL that ran
        display_sql = sql
        if params:
            for p in params:
                display_sql = display_sql.replace("?", f"'{p}'", 1)
        sql_block = textwrap.indent(display_sql.strip(), "    ")
        return (
            f"\n{'─'*60}\n"
            f"📝 SQL:\n{sql_block}\n\n"
            f"{'─'*60}\n"
            f"💬 Answer:\n{answer}\n"
        )
    return answer


def interactive(conn):
    while True:
        try:
            q = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break
        if not q:
            continue
        if q.lower() in ("quit", "exit", "bye"):
            print("Goodbye!")
            break
        if q.lower() in ("help", "?", "h"):
            print(HELP_TEXT)
            continue
        print(run_query(q, conn))


def demo(conn):
    print("=== DEMO MODE ===\n")
    for q in DEMO_QUESTIONS:
        print(f"\n{'='*60}")
        print(f"Q: {q}")
        print(run_query(q, conn))
        input("  [press Enter for next question]")


def main():
    parser = argparse.ArgumentParser(description="Ops Assistant – Indoor Location Chatbot")
    parser.add_argument("question", nargs="?", help="Single question to answer (non-interactive)")
    parser.add_argument("--demo", action="store_true", help="Run demo questions interactively")
    parser.add_argument("--db", default=DB_PATH, help=f"SQLite DB path (default: {DB_PATH})")
    args = parser.parse_args()

    try:
        conn = sqlite3.connect(args.db)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error as e:
        print(f"Cannot open database '{args.db}': {e}")
        print("Run: python generate_data.py to create the database first.")
        sys.exit(1)

    # Verify it has data
    try:
        count = conn.execute("SELECT COUNT(*) FROM zones").fetchone()[0]
        if count == 0:
            print("Database exists but is empty. Run: python generate_data.py")
            sys.exit(1)
    except sqlite3.OperationalError:
        print(f"Database '{args.db}' does not have the expected schema.")
        print("Run: python generate_data.py to initialize.")
        sys.exit(1)

    if args.demo:
        demo(conn)
    elif args.question:
        print(run_query(args.question, conn))
    else:
        interactive(conn)

    conn.close()


if __name__ == "__main__":
    main()
