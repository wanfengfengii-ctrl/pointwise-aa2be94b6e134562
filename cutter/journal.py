from dataclasses import dataclass

from desk_common import DeskError, piece_kind


@dataclass(frozen=True)
class ClampRecord:
    sheet_id: str
    slot: str
    axis: str
    position: int


@dataclass(frozen=True)
class CutAction:
    action_id: str
    job_id: str
    sheet_id: str
    slot: str
    axis: str
    position: int
    cut_done: bool = False
    art_opened: bool = False
    card_opened: bool = False

    def opened(self, kind):
        return self.art_opened if piece_kind(kind) == 'art' else self.card_opened


@dataclass(frozen=True)
class OccurrenceRecord:
    occurrence_id: str
    job_id: str
    kind: str
    position: str
    sequence: int
    sheet_id: str
    action_id: str


class CutJournal:
    def initialize(self, connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS clamps (
                sheet_id TEXT PRIMARY KEY REFERENCES sheets(sheet_id),
                slot TEXT NOT NULL UNIQUE,
                axis TEXT NOT NULL CHECK (axis IN ('x', 'y')),
                position INTEGER NOT NULL
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS cut_actions (
                action_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL REFERENCES print_jobs(job_id),
                sheet_id TEXT NOT NULL UNIQUE REFERENCES sheets(sheet_id),
                slot TEXT NOT NULL,
                axis TEXT NOT NULL CHECK (axis IN ('x', 'y')),
                position INTEGER NOT NULL,
                cut_done INTEGER NOT NULL DEFAULT 0 CHECK (cut_done IN (0, 1)),
                art_opened INTEGER NOT NULL DEFAULT 0 CHECK (art_opened IN (0, 1)),
                card_opened INTEGER NOT NULL DEFAULT 0 CHECK (card_opened IN (0, 1))
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS outlet_events (
                occurrence_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL REFERENCES print_jobs(job_id),
                kind TEXT NOT NULL CHECK (kind IN ('art', 'card')),
                position TEXT NOT NULL,
                sequence INTEGER NOT NULL CHECK (sequence > 0),
                UNIQUE (kind, sequence),
                UNIQUE (occurrence_id, kind)
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS piece_origins (
                occurrence_id TEXT PRIMARY KEY,
                sheet_id TEXT NOT NULL REFERENCES cut_actions(sheet_id),
                kind TEXT NOT NULL,
                UNIQUE (sheet_id, kind),
                FOREIGN KEY (occurrence_id, kind) REFERENCES outlet_events(occurrence_id, kind)
            )
        ''')

    def read_clamp(self, connection, sheet_id):
        row = connection.execute('SELECT * FROM clamps WHERE sheet_id = ?', (sheet_id,)).fetchone()
        return ClampRecord(**dict(row)) if row else None

    def save_clamp(self, connection, clamp):
        if self.read_sheet_action(connection, clamp.sheet_id) is not None:
            raise DeskError('sheet_already_cut')
        owner = connection.execute('SELECT sheet_id FROM clamps WHERE slot = ?', (clamp.slot,)).fetchone()
        if owner is not None and owner['sheet_id'] != clamp.sheet_id:
            raise DeskError('clamp_slot_in_use')
        connection.execute('''
            INSERT INTO clamps (sheet_id, slot, axis, position) VALUES (?, ?, ?, ?)
            ON CONFLICT(sheet_id) DO UPDATE SET
                slot = excluded.slot, axis = excluded.axis, position = excluded.position
        ''', (clamp.sheet_id, clamp.slot, clamp.axis, clamp.position))
        return clamp

    def record_action(self, connection, action):
        connection.execute('''
            INSERT INTO cut_actions (action_id, job_id, sheet_id, slot, axis, position)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (action.action_id, action.job_id, action.sheet_id, action.slot, action.axis, action.position))

    def commit_cut(self, connection, action):
        connection.execute('UPDATE cut_actions SET cut_done = 1 WHERE action_id = ?', (action.action_id,))
        connection.execute('DELETE FROM clamps WHERE sheet_id = ?', (action.sheet_id,))

    def next_sequence(self, connection, kind):
        row = connection.execute('''
            SELECT COALESCE(MAX(sequence), 0) + 1 AS sequence FROM outlet_events WHERE kind = ?
        ''', (kind,)).fetchone()
        return row['sequence']

    def commit_output(self, connection, action, kind, position, sequence):
        occurrence_id = f'{kind}-{sequence}'
        connection.execute('''
            INSERT INTO outlet_events (occurrence_id, job_id, kind, position, sequence)
            VALUES (?, ?, ?, ?, ?)
        ''', (occurrence_id, action.job_id, kind, position, sequence))
        connection.execute('''
            INSERT INTO piece_origins (occurrence_id, sheet_id, kind) VALUES (?, ?, ?)
        ''', (occurrence_id, action.sheet_id, kind))
        # The gate tracks whether this physical side has already been emptied.
        column = 'art_opened' if piece_kind(kind) == 'art' else 'card_opened'
        connection.execute(f'UPDATE cut_actions SET {column} = 1 WHERE action_id = ?', (action.action_id,))
        return OccurrenceRecord(
            occurrence_id, action.job_id, kind, position, sequence, action.sheet_id, action.action_id
        )

    @staticmethod
    def _action(row):
        if row is None:
            return None
        data = dict(row)
        for key in ('cut_done', 'art_opened', 'card_opened'):
            data[key] = bool(data[key])
        return CutAction(**data)

    def read_action(self, connection, action_id):
        row = connection.execute('SELECT * FROM cut_actions WHERE action_id = ?', (action_id,)).fetchone()
        return self._action(row)

    def read_sheet_action(self, connection, sheet_id):
        row = connection.execute('SELECT * FROM cut_actions WHERE sheet_id = ?', (sheet_id,)).fetchone()
        return self._action(row)

    def read_occurrences(self, connection, *, sheet_id=None, occurrence_id=None):
        conditions = []
        parameters = []
        if sheet_id is not None:
            conditions.append('o.sheet_id = ?')
            parameters.append(sheet_id)
        if occurrence_id is not None:
            conditions.append('e.occurrence_id = ?')
            parameters.append(occurrence_id)
        sql = '''
            SELECT e.occurrence_id, e.job_id, e.kind, e.position, e.sequence, o.sheet_id, a.action_id
            FROM outlet_events AS e
            JOIN piece_origins AS o ON o.occurrence_id = e.occurrence_id
            JOIN cut_actions AS a ON a.sheet_id = o.sheet_id AND a.job_id = e.job_id
        '''
        if conditions:
            sql += ' WHERE ' + ' AND '.join(conditions)
        rows = connection.execute(sql + ' ORDER BY e.kind, e.sequence', parameters)
        return tuple(OccurrenceRecord(**dict(row)) for row in rows)
