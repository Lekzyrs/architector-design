"""SQLite storage for local mock interviews and their reports."""

from contextlib import contextmanager
import json
import logging
import os
import sqlite3
import time

from block_contracts import ContractError
from project_store import ProjectStore


DIRECTORY = 'workspace/interviews'
DATABASE = DIRECTORY + '/sessions.sqlite3'
LOG = logging.getLogger(__name__)
INSERT = '''INSERT INTO interviews (id, revision, payload, updated_at) VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING'''


def record(session, updated_at):
    return session['id'], session['revision'], json.dumps(session, ensure_ascii=False, allow_nan=False), updated_at


def migrate(db, directory):
    if db.execute('PRAGMA user_version').fetchone()[0] == 1:
        return
    db.execute('BEGIN IMMEDIATE')
    if db.execute('PRAGMA user_version').fetchone()[0] == 1:
        return
    db.execute('''CREATE TABLE IF NOT EXISTS interviews (
                  id TEXT PRIMARY KEY, revision INTEGER NOT NULL,
                  payload TEXT NOT NULL CHECK(json_valid(payload)), updated_at REAL NOT NULL)''')
    db.execute('CREATE INDEX IF NOT EXISTS interview_date ON interviews(updated_at DESC)')
    for path in directory.glob('*.json'):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            session = json.loads(path.read_text(encoding='utf-8'))
            if (not isinstance(session, dict) or session.get('id') != path.stem or
                    type(session.get('revision')) is not int or session['revision'] < 1 or
                    not {'language', 'followups', 'stage', 'question', 'reference', 'rounds', 'report'} <= session.keys()):
                raise ValueError()
            row = record(session, path.stat().st_mtime)
        except (OSError, ValueError, UnicodeError):
            LOG.warning('Could not import prior interview %s', path.name)
            continue
        db.execute(INSERT, row)
    db.execute('PRAGMA user_version = 1')


class InterviewStore:
    def __init__(self, root):
        self.path = ProjectStore(root).path(DATABASE)

    @contextmanager
    def database(self):
        db = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            except FileExistsError:
                pass
            db = sqlite3.connect(self.path, timeout=8)
            db.row_factory = sqlite3.Row
            with db:
                migrate(db, self.path.parent)
            with db:
                yield db
        except (OSError, sqlite3.Error) as error:
            LOG.error('Interview database operation failed: %s', error)
            raise ContractError('Не удалось открыть или сохранить локальную базу интервью.', 503) from None
        finally:
            if db is not None:
                db.close()

    def get(self, session_id):
        with self.database() as db:
            row = db.execute('SELECT payload FROM interviews WHERE id = ?', (session_id,)).fetchone()
        return json.loads(row['payload']) if row else None

    def insert(self, session):
        with self.database() as db:
            return db.execute(INSERT, record(session, time.time())).rowcount == 1

    def update(self, session, previous_revision):
        session_id, revision, payload, updated_at = record(session, time.time())
        with self.database() as db:
            return db.execute('''UPDATE interviews SET revision = ?, payload = ?, updated_at = ?
                                 WHERE id = ? AND revision = ?''',
                              (revision, payload, updated_at, session_id, previous_revision)).rowcount == 1

    def history(self):
        with self.database() as db:
            rows = db.execute('''SELECT id, updated_at,
                                        json_extract(payload, '$.question.title') AS title,
                                        json_extract(payload, '$.stage') AS stage,
                                        json_extract(payload, '$.report.score') AS score,
                                        json_extract(payload, '$.report.max_score') AS max_score
                                 FROM interviews ORDER BY updated_at DESC, id''')
            return [dict(row) for row in rows]
