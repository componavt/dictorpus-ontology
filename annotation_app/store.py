"""Transactional responses, optimistic concurrency, and append-only revision history."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class ConflictError(RuntimeError):
    pass


class ReviewStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS responses (
                    dataset TEXT NOT NULL, card INTEGER NOT NULL, revision INTEGER NOT NULL,
                    payload TEXT NOT NULL, updated_at TEXT NOT NULL,
                    PRIMARY KEY (dataset, card)
                );
                CREATE TABLE IF NOT EXISTS history (
                    dataset TEXT NOT NULL, card INTEGER NOT NULL, revision INTEGER NOT NULL,
                    payload TEXT NOT NULL, updated_at TEXT NOT NULL, event TEXT NOT NULL,
                    PRIMARY KEY (dataset, card, revision)
                );
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA busy_timeout=15000')
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self, dataset, card):
        with self.connect() as db:
            row = db.execute('SELECT * FROM responses WHERE dataset=? AND card=?', (dataset, card)).fetchone()
        if row is None:
            return None
        return dict(response=json.loads(row['payload']), revision=row['revision'], updated_at=row['updated_at'])

    def all(self, dataset):
        with self.connect() as db:
            rows = db.execute('SELECT * FROM responses WHERE dataset=? ORDER BY card', (dataset,)).fetchall()
        return {row['card']: dict(response=json.loads(row['payload']), revision=row['revision'],
                                 updated_at=row['updated_at']) for row in rows}

    def save(self, dataset, card, response, expected_revision, event='edit'):
        payload = json.dumps(response, ensure_ascii=False, sort_keys=True)
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            previous = db.execute('SELECT revision,payload FROM responses WHERE dataset=? AND card=?',
                                  (dataset, card)).fetchone()
            actual = previous['revision'] if previous else 0
            if actual != expected_revision:
                raise ConflictError('This card was updated in another session')
            if previous and previous['payload'] == payload:
                return actual
            revision = actual + 1
            db.execute('INSERT OR REPLACE INTO responses VALUES (?,?,?,?,?)',
                       (dataset, card, revision, payload, now))
            db.execute('INSERT INTO history VALUES (?,?,?,?,?,?)',
                       (dataset, card, revision, payload, now, event))
        return revision

    def import_once(self, dataset, card, response):
        try:
            self.save(dataset, card, response, 0, 'import')
        except ConflictError:
            pass

    def history(self, dataset, card):
        with self.connect() as db:
            rows = db.execute('SELECT * FROM history WHERE dataset=? AND card=? ORDER BY revision DESC',
                              (dataset, card)).fetchall()
        return [dict(revision=r['revision'], updated_at=r['updated_at'], event=r['event'],
                     response=json.loads(r['payload'])) for r in rows]
