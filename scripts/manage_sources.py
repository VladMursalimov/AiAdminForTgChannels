import argparse
import sqlite3
from pathlib import Path


def get_connection() -> sqlite3.Connection:
    db_path = Path(__file__).resolve().parent.parent / "data" / "bot.db"
    return sqlite3.connect(db_path)


def list_sources() -> None:
    conn = get_connection()
    rows = conn.execute(
        "SELECT id, name, url, source_type, is_active FROM sources ORDER BY id"
    ).fetchall()
    conn.close()

    if not rows:
        print("No sources found")
        return

    for row in rows:
        print(row)


def add_source(name: str, url: str, source_type: str) -> None:
    conn = get_connection()
    existing = conn.execute(
        "SELECT id FROM sources WHERE name = ? AND url = ? AND source_type = ?",
        (name, url, source_type),
    ).fetchone()

    if existing:
        print(f"Source already exists: id={existing[0]} {name}")
        conn.close()
        return

    cursor = conn.execute(
        "INSERT INTO sources (name, url, source_type) VALUES (?, ?, ?)",
        (name, url, source_type),
    )
    conn.commit()
    conn.close()
    print(f"Added source id={cursor.lastrowid}: {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage Telegram bot content sources")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("list")

    add_parser = subparsers.add_parser("add")
    add_parser.add_argument("name")
    add_parser.add_argument("url")
    add_parser.add_argument("source_type", choices=["rss", "telegram", "telegram_dm"])

    args = parser.parse_args()

    if args.command == "list":
        list_sources()
    elif args.command == "add":
        add_source(args.name, args.url, args.source_type)


if __name__ == "__main__":
    main()