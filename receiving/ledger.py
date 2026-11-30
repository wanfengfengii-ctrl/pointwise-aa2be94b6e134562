from dataclasses import dataclass

from desk_common import DeskError


@dataclass(frozen=True)
class ReceivedPiece:
    receipt_id: str
    occurrence_id: str
    job_id: str
    kind: str
    position: str
    sequence: int
    sheet_id: str
    action_id: str


class IntakeLedger:
    def initialize(self, connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS intake_facts (
                occurrence_id TEXT PRIMARY KEY,
                receipt_id TEXT NOT NULL UNIQUE,
                job_id TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('art', 'card')),
                position TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                sheet_id TEXT NOT NULL,
                action_id TEXT NOT NULL,
                UNIQUE (sheet_id, kind)
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS intake_requests (
                receipt_id TEXT PRIMARY KEY,
                occurrence_id TEXT NOT NULL REFERENCES intake_facts(occurrence_id)
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS intake_rejections (
                sequence INTEGER PRIMARY KEY,
                receipt_id TEXT NOT NULL,
                occurrence_id TEXT NOT NULL,
                sheet_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                reason TEXT NOT NULL
            )
        ''')

    def read_request(self, connection, receipt_id):
        row = connection.execute('''
            SELECT f.* FROM intake_requests AS r
            JOIN intake_facts AS f ON f.occurrence_id = r.occurrence_id
            WHERE r.receipt_id = ?
        ''', (receipt_id,)).fetchone()
        return ReceivedPiece(**dict(row)) if row else None

    def save_receipt(self, connection, piece):
        row = connection.execute('''
            SELECT * FROM intake_facts WHERE occurrence_id = ?
        ''', (piece.occurrence_id,)).fetchone()
        if row is None:
            previous = connection.execute('''
                SELECT 1 FROM intake_facts WHERE sheet_id = ? AND kind = ?
            ''', (piece.sheet_id, piece.kind)).fetchone()
            if previous is not None:
                raise DeskError('piece_already_received')
            connection.execute('''
                INSERT INTO intake_facts (
                    receipt_id, occurrence_id, job_id, kind, position, sequence, sheet_id, action_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                piece.receipt_id, piece.occurrence_id, piece.job_id, piece.kind,
                piece.position, piece.sequence, piece.sheet_id, piece.action_id,
            ))
            recorded = piece
        else:
            recorded = ReceivedPiece(**dict(row))
        connection.execute('''
            INSERT INTO intake_requests (receipt_id, occurrence_id) VALUES (?, ?)
        ''', (piece.receipt_id, recorded.occurrence_id))
        return recorded

    def pieces_for_sheet(self, connection, sheet_id):
        rows = connection.execute('''
            SELECT * FROM intake_facts WHERE sheet_id = ? ORDER BY kind
        ''', (sheet_id,))
        return tuple(ReceivedPiece(**dict(row)) for row in rows)

    def save_rejection(self, connection, receipt_id, occurrence_id, sheet_id, kind, reason):
        cursor = connection.execute('''
            INSERT INTO intake_rejections (receipt_id, occurrence_id, sheet_id, kind, reason)
            VALUES (?, ?, ?, ?, ?)
        ''', (receipt_id, occurrence_id, sheet_id, kind, reason))
        return cursor.lastrowid

    def read_rejections(self, connection):
        return tuple(dict(row) for row in connection.execute('SELECT * FROM intake_rejections ORDER BY sequence'))
