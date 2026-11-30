import sqlite3
from dataclasses import dataclass

from desk_common import DeskError


@dataclass(frozen=True)
class RetirementRecord:
    retirement_id: str
    action_id: str
    sheet_id: str
    job_id: str


class RetirementStore:
    """Permanent stop-output records for the card outlet of a split sheet."""

    def initialize(self, connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS card_retirements (
                retirement_id TEXT PRIMARY KEY,
                action_id TEXT NOT NULL UNIQUE,
                sheet_id TEXT NOT NULL UNIQUE,
                job_id TEXT NOT NULL
            )
        ''')

    def save(self, connection, record):
        try:
            connection.execute('''
                INSERT INTO card_retirements (retirement_id, action_id, sheet_id, job_id)
                VALUES (?, ?, ?, ?)
            ''', (record.retirement_id, record.action_id, record.sheet_id, record.job_id))
        except sqlite3.IntegrityError as error:
            raise DeskError('card_already_retired') from error
        return record

    def read(self, connection, retirement_id):
        row = connection.execute(
            'SELECT * FROM card_retirements WHERE retirement_id = ?', (retirement_id,)
        ).fetchone()
        return RetirementRecord(**dict(row)) if row is not None else None

    def for_action(self, connection, action_id):
        row = connection.execute(
            'SELECT * FROM card_retirements WHERE action_id = ?', (action_id,)
        ).fetchone()
        return RetirementRecord(**dict(row)) if row is not None else None

    def for_sheet(self, connection, sheet_id):
        row = connection.execute(
            'SELECT * FROM card_retirements WHERE sheet_id = ?', (sheet_id,)
        ).fetchone()
        return RetirementRecord(**dict(row)) if row is not None else None

    def require_for_sheet(self, connection, sheet_id):
        record = self.for_sheet(connection, sheet_id)
        if record is None:
            raise DeskError('unknown_retirement', 404)
        return record
