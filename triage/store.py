"""SQLite schema, full-text lookup, and transactional ticket state changes."""
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .data import RUNBOOKS

STOP_WORDS = set("a an can do for from how i in is it my of on or the to what when with should please".split())
CONTACT = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b|\b(?:\+?\d[ .()-]?){8,}\d\b")
SECRET = re.compile(r"\b(password|api[_ -]?key|token)\s*[:=]\s*\S+", re.IGNORECASE)


def redact(text):
    return CONTACT.sub("[redacted]", SECRET.sub(r"\1: [redacted]", text)).strip()


def terms(text):
    return set(re.findall(r"[a-z][a-z0-9]{1,31}", text.lower())) - STOP_WORDS


class StateConflict(Exception):
    pass


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS tickets (
                    id INTEGER PRIMARY KEY,
                    text TEXT NOT NULL, channel TEXT NOT NULL, site TEXT NOT NULL,
                    suggested_queue TEXT NOT NULL, confidence REAL NOT NULL,
                    state TEXT NOT NULL DEFAULT 'open'
                        CHECK (state IN ('open', 'review', 'approved', 'rejected')),
                    draft TEXT, queue TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS ticket_events (
                    id INTEGER PRIMARY KEY,
                    ticket_id INTEGER NOT NULL REFERENCES tickets(id),
                    action TEXT NOT NULL, actor_role TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS runbooks USING fts5(
                    slug UNINDEXED, version UNINDEXED, title, body
                );
                PRAGMA user_version = 1;
            """)
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM runbooks").fetchone()[0] == 0:
                db.executemany("INSERT INTO runbooks VALUES (?, ?, ?, ?)", RUNBOOKS)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    def search(self, text):
        query = terms(text)
        if not query:
            return []
        match = " OR ".join(f'"{word}"' for word in sorted(query)[:32])
        with self.connect() as db:
            rows = db.execute("""
                SELECT slug, version, title, body FROM runbooks
                WHERE runbooks MATCH ? ORDER BY bm25(runbooks, 0, 0, 3, 1), rowid LIMIT 3
            """, (match,)).fetchall()
        return [dict(row) for row in rows
                if len(query & terms(row["title"] + " " + row["body"])) >= 2]

    def create(self, row, suggestion, confidence, role):
        with self.connect() as db:
            ticket_id = db.execute("""
                INSERT INTO tickets (text, channel, site, suggested_queue, confidence)
                VALUES (?, ?, ?, ?, ?)
            """, (row["text"], row["channel"], row["site"], suggestion, confidence)).lastrowid
            self.event(db, ticket_id, "created", role)
        return self.get(ticket_id)

    def get(self, ticket_id):
        with self.connect() as db:
            row = db.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            return dict(row) if row else None

    def list(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM tickets ORDER BY id DESC LIMIT 100")]

    def summary(self):
        with self.connect() as db:
            return [dict(row) for row in db.execute("""
                SELECT tickets.state, COALESCE(tickets.queue, tickets.suggested_queue) AS queue,
                       COUNT(tickets.id) AS tickets, COUNT(events.id) AS decisions
                FROM tickets
                LEFT JOIN ticket_events AS events ON events.ticket_id = tickets.id
                    AND events.action IN ('approved', 'rejected')
                GROUP BY tickets.state, COALESCE(tickets.queue, tickets.suggested_queue)
                ORDER BY tickets.state, queue
            """)]

    def event(self, db, ticket_id, action, role):
        db.execute("INSERT INTO ticket_events (ticket_id, action, actor_role) VALUES (?, ?, ?)",
                   (ticket_id, action, role))

    def save_draft(self, ticket_id, draft, role):
        with self.connect() as db:
            changed = db.execute("""
                UPDATE tickets SET draft = ?, state = 'review' WHERE id = ? AND state = 'open'
            """, (draft, ticket_id)).rowcount
            if changed != 1:
                raise StateConflict("A draft can only be saved for an open ticket.")
            self.event(db, ticket_id, "drafted", role)
        return self.get(ticket_id)

    def decide(self, ticket_id, decision, queue, role):
        with self.connect() as db:
            changed = db.execute("""
                UPDATE tickets SET state = ?, queue = ? WHERE id = ? AND state = 'review'
            """, (decision, queue, ticket_id)).rowcount
            if changed != 1:
                raise StateConflict("Only a ticket awaiting review can be decided.")
            self.event(db, ticket_id, decision, role)
        return self.get(ticket_id)
