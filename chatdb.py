"""DB-API adapter for legacy chat SQL: PostgreSQL in production, SQLite locally."""
import os
import re
import sqlite3 as _sqlite3


class _PgCursor:
    def __init__(self, cursor):
        self._cursor = cursor
        self._returned = None
        self.lastrowid = None

    def execute(self, statement, params=()):
        statement = statement.strip()
        ignore_insert = bool(re.match(r'^INSERT\s+OR\s+IGNORE\s+INTO', statement, re.I))
        statement = re.sub(r'^INSERT\s+OR\s+IGNORE\s+INTO', 'INSERT INTO', statement, flags=re.I)
        statement = re.sub(r"datetime\('now'\s*,\s*'\+4 seconds'\)", "(CURRENT_TIMESTAMP + INTERVAL '4 seconds')", statement, flags=re.I)
        statement = re.sub(r"datetime\('now'\s*,\s*'\+'\s*\|\|\s*\?\s*\|\|\s*' hours'\)", "(CURRENT_TIMESTAMP + (%s * INTERVAL '1 hour'))", statement, flags=re.I)
        statement = re.sub(r"datetime\('now'\)", 'CURRENT_TIMESTAMP', statement, flags=re.I)
        statement = statement.replace('?', '%s')
        if ignore_insert and 'ON CONFLICT' not in statement.upper():
            statement += ' ON CONFLICT DO NOTHING'
        if re.match(r'^INSERT\s+INTO\s+messages\s*\(', statement, re.I) and 'RETURNING' not in statement.upper():
            statement += ' RETURNING id'
        self._cursor.execute(statement, tuple(params or ()))
        self._returned = None
        self.lastrowid = None
        if 'RETURNING ID' in statement.upper():
            self._returned = self._cursor.fetchone()
            self.lastrowid = self._returned[0] if self._returned else None
        return self

    def fetchone(self):
        if self._returned is not None:
            row, self._returned = self._returned, None
            return row
        return self._cursor.fetchone()

    def fetchall(self):
        if self._returned is not None:
            row, self._returned = self._returned, None
            return [row] + self._cursor.fetchall()
        return self._cursor.fetchall()

    def close(self):
        self._cursor.close()


class _PgConnection:
    def __init__(self, url):
        import psycopg2
        self._conn = psycopg2.connect(url)

    def cursor(self):
        return _PgCursor(self._conn.cursor())

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


def connect(path=None):
    url = os.environ.get('DATABASE_URL', '')
    if url.startswith(('postgres://', 'postgresql://')):
        return _PgConnection(url.replace('postgres://', 'postgresql://', 1))
    return _sqlite3.connect(path or os.environ.get('CHAT_DB_PATH', 'chat.db'))


class _Compat:
    IntegrityError = _sqlite3.IntegrityError

    @staticmethod
    def connect(path=None):
        return connect(path)


sqlite3 = _Compat()
