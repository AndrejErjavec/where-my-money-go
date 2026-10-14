from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from app.cache import CategoryCache, description_key
from app.csv_service import _decode, parse_transaction_context
import csv
import io


class ReviewConflict(ValueError):
    pass


def group_id(namen: str, direction: str, recipient: str) -> str:
    values = [description_key(namen), direction, description_key(recipient)]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


class ReviewStore:
    """Local observations and exact-context decisions, alongside the legacy cache."""

    def __init__(self, cache: CategoryCache):
        self.cache = cache
        self.path = cache.path
        with closing(self.connect()) as db:
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='review_groups'").fetchone()
            if not exists:
                backup_path = Path(str(self.path) + '.pre-review-v1.bak')
                if not backup_path.exists():
                    with closing(sqlite3.connect(backup_path)) as backup:
                        db.backup(backup)
            with db:
                db.executescript('''
                    CREATE TABLE IF NOT EXISTS review_imports (
                        id TEXT PRIMARY KEY, filename TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        row_count INTEGER NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS review_groups (
                        id TEXT PRIMARY KEY, namen TEXT NOT NULL, description_key TEXT NOT NULL,
                        direction TEXT NOT NULL, recipient TEXT NOT NULL, recipient_key TEXT NOT NULL
                    );
                    CREATE TABLE IF NOT EXISTS review_observations (
                        import_id TEXT NOT NULL REFERENCES review_imports(id),
                        row_index INTEGER NOT NULL, group_id TEXT NOT NULL REFERENCES review_groups(id),
                        namen TEXT NOT NULL, recipient TEXT NOT NULL, imported_tag TEXT NOT NULL,
                        PRIMARY KEY (import_id, row_index)
                    );
                    CREATE INDEX IF NOT EXISTS observations_group ON review_observations(group_id);
                    CREATE TABLE IF NOT EXISTS review_rules (
                        group_id TEXT PRIMARY KEY REFERENCES review_groups(id),
                        category TEXT, reviewed INTEGER NOT NULL DEFAULT 0,
                        revision INTEGER NOT NULL DEFAULT 0
                    );
                    CREATE TABLE IF NOT EXISTS review_batches (
                        id TEXT PRIMARY KEY, changes TEXT NOT NULL, undone INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );
                    PRAGMA user_version=1;
                ''')
                # Preserve context that predates observation storage. No counts are invented.
                legacy = db.execute('''SELECT c.namen, t.type, t.recipient
                    FROM transaction_context t JOIN confirmed_categories c
                    ON c.description_key=t.description_key''').fetchall()
                for row in legacy:
                    self._ensure_group(db, *row)
                for row in db.execute('''SELECT namen FROM confirmed_categories c
                    WHERE NOT EXISTS (SELECT 1 FROM review_groups g WHERE g.description_key=c.description_key)''').fetchall():
                    self._ensure_group(db, row['namen'], '', '')

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def _ensure_group(self, db, namen, direction, recipient):
        identity = group_id(namen, direction, recipient)
        db.execute('''INSERT OR IGNORE INTO review_groups
            (id,namen,description_key,direction,recipient,recipient_key) VALUES (?,?,?,?,?,?)''',
            (identity, namen, description_key(namen), direction, recipient, description_key(recipient)))
        return identity

    def import_csv(self, raw: bytes, filename: str) -> str:
        context = parse_transaction_context(raw)
        reader = csv.DictReader(io.StringIO(_decode(raw)), delimiter=';')
        fields = {field.strip().casefold(): field for field in reader.fieldnames or []}
        tags = [(row.get(fields.get('category', '')) or '').strip() for row in reader]
        identity = hashlib.sha256(raw).hexdigest()
        with closing(self.connect()) as db, db:
            if db.execute('SELECT id FROM review_imports WHERE id=?', (identity,)).fetchone():
                return identity
            if not context or any(not namen for namen, _, _ in context):
                raise ValueError('Every transaction must have NAMEN.')
            db.execute('INSERT INTO review_imports (id,filename,row_count) VALUES (?,?,?)',
                       (identity, Path(filename).name, len(context)))
            for index, ((namen, direction, recipient), tag) in enumerate(zip(context, tags, strict=True), 2):
                gid = self._ensure_group(db, namen, direction, recipient)
                db.execute('INSERT INTO review_observations VALUES (?,?,?,?,?,?)',
                           (identity, index, gid, namen, recipient, tag))
        return identity

    def resolve(self, context, fingerprint, allowed, missing='Unknown'):
        fallback = self.cache.lookup([namen for namen, _, _ in context], fingerprint, allowed)
        with closing(self.connect()) as db:
            exact = {row['group_id']: row['category'] for row in db.execute(
                'SELECT group_id,category FROM review_rules WHERE category IS NOT NULL')}
        return [exact.get(group_id(*item)) if exact.get(group_id(*item)) in allowed
                else fallback.get(item[0], missing) for item in context]

    def state(self, fingerprint, allowed, import_id=None):
        with closing(self.connect()) as db:
            imports = [dict(row) for row in db.execute('SELECT * FROM review_imports ORDER BY rowid DESC')]
            if import_id and not any(item['id'] == import_id for item in imports):
                raise ValueError('Import not found.')
            observations = db.execute('''SELECT o.*, i.filename FROM review_observations o
                JOIN review_imports i ON i.id=o.import_id''' +
                (' WHERE import_id=?' if import_id else ''), (import_id,) if import_id else ()).fetchall()
            by_group = defaultdict(list)
            by_name = defaultdict(set)
            groups = [dict(row) for row in db.execute('SELECT * FROM review_groups')]
            keys = {g['id']: g['description_key'] for g in groups}
            for row in observations:
                by_group[row['group_id']].append(dict(row))
                if row['imported_tag']:
                    by_name[keys[row['group_id']]].add(row['imported_tag'])
            if import_id:
                groups = [g for g in groups if g['id'] in by_group]
            elif observations:
                # Hide empty migration placeholders once actual observations exist.
                groups = [g for g in groups if g['id'] in by_group]
            rules = {row['group_id']: dict(row) for row in db.execute('SELECT * FROM review_rules')}
        fallback = self.cache.lookup([g['namen'] for g in groups], fingerprint, allowed)
        entries = []
        for g in groups:
            rule = rules.get(g['id'], {})
            exact = rule.get('category') in allowed
            tag = rule['category'] if exact else fallback.get(g['namen'], 'Unknown')
            observed = by_group[g['id']]
            reviewed = bool(rule.get('reviewed')) if exact else False
            inconsistent = not reviewed and len(by_name[g['description_key']]) > 1
            entries.append(dict(id=g['id'], namen=g['namen'], type=g['direction'], recipient=g['recipient'],
                category=tag, revision=rule.get('revision', 0), reviewed=reviewed,
                needs_review=(tag == 'Unknown' and not reviewed) or inconsistent,
                inconsistent=inconsistent, count=len(observed),
                imported_tags=dict(Counter(r['imported_tag'] for r in observed if r['imported_tag'])),
                source='exact rule' if exact else 'description cache',
                examples=observed))
        entries.sort(key=lambda g: (not g['needs_review'], -g['count'], g['namen'].casefold(), g['recipient'].casefold()))
        return dict(entries=entries, imports=imports,
                    needs_review_count=sum(g['needs_review'] for g in entries),
                    unknown_count=sum(g['category']=='Unknown' and not g['reviewed'] for g in entries),
                    inconsistent_count=sum(g['inconsistent'] for g in entries),
                    unresolved_transactions=sum(g['count'] for g in entries if g['needs_review']))

    def save(self, updates, allowed):
        if not updates:
            raise ValueError('No changes to save.')
        if len({u['id'] for u in updates}) != len(updates):
            raise ValueError('A group may only appear once per batch.')
        changes = []
        batch_id = uuid4().hex
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            for update in updates:
                if update['category'] not in allowed:
                    raise ValueError('Choose a category from the current taxonomy.')
                if not db.execute('SELECT 1 FROM review_groups WHERE id=?', (update['id'],)).fetchone():
                    raise ValueError('Group not found.')
                before = db.execute('SELECT * FROM review_rules WHERE group_id=?', (update['id'],)).fetchone()
                revision = before['revision'] if before else 0
                if revision != update['revision']:
                    raise ReviewConflict('A group changed since you opened it. Refresh to review the latest tag.')
                after_revision = revision + 1
                db.execute('''INSERT INTO review_rules VALUES (?,?,?,?) ON CONFLICT(group_id)
                    DO UPDATE SET category=excluded.category, reviewed=excluded.reviewed, revision=excluded.revision''',
                    (update['id'], update['category'], int(update.get('reviewed', True)), after_revision))
                changes.append(dict(id=update['id'], before=dict(before) if before else None,
                                    after_revision=after_revision))
            db.execute('INSERT INTO review_batches(id,changes) VALUES (?,?)', (batch_id, json.dumps(changes)))
        return dict(saved=len(changes), batch_id=batch_id)

    def undo(self, batch_id):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            batch = db.execute('SELECT * FROM review_batches WHERE id=?', (batch_id,)).fetchone()
            if not batch or batch['undone']:
                raise ValueError('This batch is unavailable or already undone.')
            changes = json.loads(batch['changes'])
            for change in changes:
                current = db.execute('SELECT * FROM review_rules WHERE group_id=?', (change['id'],)).fetchone()
                if not current or current['revision'] != change['after_revision']:
                    raise ReviewConflict('A saved group has changed again. Undo would overwrite newer edits.')
                before = change['before'] or {}
                db.execute('UPDATE review_rules SET category=?, reviewed=?, revision=revision+1 WHERE group_id=?',
                           (before.get('category'), before.get('reviewed', 0), change['id']))
            db.execute('UPDATE review_batches SET undone=1 WHERE id=?', (batch_id,))
        return dict(undone=len(changes))
