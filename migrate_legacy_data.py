"""One-time import of the old SQLite site/chat databases into Render PostgreSQL.
Run locally after setting DATABASE_URL. Source DB files are intentionally not committed.
"""
import argparse
import os
import sqlite3
import psycopg2
from psycopg2 import sql

TABLES = {
    "portfolio": ["project", "felix_plugin", "felix_release", "felix_settings", "felix_install"],
    "chat": ["users", "sessions", "chats", "chat_members", "messages", "presence", "typing", "read_state", "reactions"],
}


def import_table(source, target, table):
    src = sqlite3.connect(source)
    src.row_factory = sqlite3.Row
    try:
        rows = src.execute(f'SELECT * FROM "{table}"').fetchall()
        if not rows:
            print(f"{table}: 0 rows")
            return
        source_columns = list(rows[0].keys())
        with target.cursor() as cur:
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=%s", (table,))
            target_columns = {r[0] for r in cur.fetchall()}
            columns = [c for c in source_columns if c in target_columns]
            if not columns:
                print(f"{table}: skipped (no compatible columns)")
                return
            query = sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT DO NOTHING").format(
                sql.Identifier(table),
                sql.SQL(", ").join(map(sql.Identifier, columns)),
                sql.SQL(", ").join(sql.Placeholder() for _ in columns),
            )
            for row in rows:
                values = [row[c] for c in columns]
                # Old chat DB used login as a required legacy field; keep usernames unique
                # in the new schema without dropping accounts that shared an email prefix.
                if table == "users" and "username" in columns:
                    idx = columns.index("username")
                    email = row["email"] or "user@example.invalid"
                    legacy_login = row["login"] if "login" in source_columns else None
                    base = (values[idx] or legacy_login or email.split("@")[0] or "user").lower()
                    base = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in base)[:20] or "user"
                    candidate = base
                    suffix = 1
                    while True:
                        cur.execute("SELECT 1 FROM users WHERE username=%s AND email<>%s", (candidate, email))
                        if not cur.fetchone():
                            break
                        candidate = f"{base[:16]}{suffix}"
                        suffix += 1
                    values[idx] = candidate
                cur.execute(query, values)
        target.commit()
        print(f"{table}: imported {len(rows)} rows (conflicts skipped)")
    finally:
        src.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--portfolio", default="portfolio.db")
    parser.add_argument("--chat", default="chat.db")
    args = parser.parse_args()
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    database_url = database_url.replace("postgres://", "postgresql://", 1)
    target = psycopg2.connect(database_url)
    try:
        for label, path in (("portfolio", args.portfolio), ("chat", args.chat)):
            if not os.path.isfile(path):
                print(f"{label}: source file not found, skipped: {path}")
                continue
            for table in TABLES[label]:
                import_table(path, target, table)
        with target.cursor() as cur:
            for table in ("project", "felix_plugin", "felix_release", "felix_settings", "felix_install", "messages"):
                cur.execute(
                    sql.SQL("SELECT setval(pg_get_serial_sequence(%s, 'id'), COALESCE((SELECT MAX(id) FROM {}), 1), EXISTS(SELECT 1 FROM {}))").format(
                        sql.Identifier(table), sql.Identifier(table)
                    ),
                    (table,),
                )
        target.commit()
        print("Migration finished. Verify row counts before switching traffic.")
    finally:
        target.close()


if __name__ == "__main__":
    main()
