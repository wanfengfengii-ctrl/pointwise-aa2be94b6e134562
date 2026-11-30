import sqlite3
from dataclasses import dataclass

from desk_common import DeskError


RESCUE_POLICIES = ('registration', 'first_issue')


@dataclass(frozen=True)
class RescueRecord:
    request_id: str
    retirement_id: str
    donor_receipt_id: str
    recipient_sheet_id: str
    donor_sheet_id: str
    donor_occurrence_id: str
    donor_release_id: str
    policy: str


class RescueStore:
    """Desk-side card rescue registrations and physical card usage."""

    def initialize(self, connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS card_rescues (
                request_id TEXT PRIMARY KEY,
                retirement_id TEXT NOT NULL UNIQUE,
                donor_receipt_id TEXT NOT NULL,
                recipient_sheet_id TEXT NOT NULL UNIQUE,
                donor_sheet_id TEXT NOT NULL,
                donor_occurrence_id TEXT NOT NULL UNIQUE,
                donor_release_id TEXT NOT NULL,
                policy TEXT NOT NULL CHECK (policy IN ('registration', 'first_issue'))
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS issued_cards (
                occurrence_id TEXT PRIMARY KEY,
                sheet_id TEXT NOT NULL,
                receipt_id TEXT NOT NULL
            )
        ''')

    def save_rescue(self, connection, record):
        try:
            connection.execute('''
                INSERT INTO card_rescues (
                    request_id, retirement_id, donor_receipt_id, recipient_sheet_id,
                    donor_sheet_id, donor_occurrence_id, donor_release_id, policy
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                record.request_id, record.retirement_id, record.donor_receipt_id,
                record.recipient_sheet_id, record.donor_sheet_id, record.donor_occurrence_id,
                record.donor_release_id, record.policy,
            ))
        except sqlite3.IntegrityError as error:
            raise DeskError('rescue_registration_conflict') from error
        return record

    @staticmethod
    def _row(connection, where, parameter):
        row = connection.execute(
            f'SELECT * FROM card_rescues WHERE {where} = ?', (parameter,)
        ).fetchone()
        return RescueRecord(**dict(row)) if row is not None else None

    def read(self, connection, request_id):
        return self._row(connection, 'request_id', request_id)

    def for_retirement(self, connection, retirement_id):
        return self._row(connection, 'retirement_id', retirement_id)

    def for_recipient(self, connection, sheet_id):
        return self._row(connection, 'recipient_sheet_id', sheet_id)

    def for_card(self, connection, occurrence_id):
        return self._row(connection, 'donor_occurrence_id', occurrence_id)

    def for_donor_sheet(self, connection, sheet_id):
        return self._row(connection, 'donor_sheet_id', sheet_id)

    def mark_card_issued(self, connection, occurrence_id, sheet_id, receipt_id):
        try:
            connection.execute('''
                INSERT INTO issued_cards (occurrence_id, sheet_id, receipt_id)
                VALUES (?, ?, ?)
            ''', (occurrence_id, sheet_id, receipt_id))
        except sqlite3.IntegrityError as error:
            raise DeskError('physical_card_already_issued') from error

    def issued_card(self, connection, occurrence_id):
        row = connection.execute(
            'SELECT * FROM issued_cards WHERE occurrence_id = ?', (occurrence_id,)
        ).fetchone()
        return dict(row) if row is not None else None
