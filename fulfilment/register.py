import json
from dataclasses import asdict, dataclass

from desk_common import DeskError


@dataclass(frozen=True)
class ClaimRequest:
    claim_id: str
    sheet_id: str


@dataclass(frozen=True)
class StoredReceipt:
    receipt_id: str
    first_claim_id: str
    issued_at: str
    package: dict


class IssueRegister:
    def __init__(self, database):
        self.database = database

    def initialize(self, connection):
        connection.execute('''
            CREATE TABLE IF NOT EXISTS first_receipts (
                sheet_id TEXT PRIMARY KEY,
                receipt_id TEXT NOT NULL UNIQUE,
                first_claim_id TEXT NOT NULL,
                issued_at TEXT NOT NULL,
                package_json TEXT NOT NULL,
                UNIQUE (sheet_id, receipt_id)
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS claims (
                claim_id TEXT PRIMARY KEY,
                sheet_id TEXT NOT NULL,
                receipt_id TEXT,
                FOREIGN KEY (sheet_id, receipt_id) REFERENCES first_receipts(sheet_id, receipt_id)
            )
        ''')

    def transaction(self):
        return self.database.session(write=True)

    def open_claim(self, connection, request):
        opened = self.find_claim(connection, request.claim_id)
        if opened is not None:
            original, receipt = opened
            if original != request:
                raise DeskError('claim_id_conflict')
            return receipt
        connection.execute(
            'INSERT INTO claims (claim_id, sheet_id) VALUES (?, ?)', (request.claim_id, request.sheet_id)
        )
        return None

    def save_first_receipt(self, connection, request, package, issued_at):
        receipt = StoredReceipt(f'P-{request.sheet_id}', request.claim_id, issued_at, asdict(package))
        connection.execute('''
            INSERT INTO first_receipts (sheet_id, receipt_id, first_claim_id, issued_at, package_json)
            VALUES (?, ?, ?, ?, ?)
        ''', (
            request.sheet_id, receipt.receipt_id, receipt.first_claim_id, receipt.issued_at,
            json.dumps(receipt.package, ensure_ascii=False),
        ))
        return receipt

    def link_claim(self, connection, request, receipt):
        connection.execute('''
            UPDATE claims SET receipt_id = ? WHERE claim_id = ?
        ''', (receipt.receipt_id, request.claim_id))

    @staticmethod
    def _receipt(row):
        if row is None or row['receipt_id'] is None:
            return None
        return StoredReceipt(
            row['receipt_id'], row['first_claim_id'], row['issued_at'], json.loads(row['package_json'])
        )

    def find_claim(self, connection, claim_id):
        row = connection.execute('''
            SELECT c.claim_id, c.sheet_id, r.receipt_id, r.first_claim_id, r.issued_at, r.package_json
            FROM claims AS c LEFT JOIN first_receipts AS r ON r.receipt_id = c.receipt_id
            WHERE c.claim_id = ?
        ''', (claim_id,)).fetchone()
        if row is None:
            return None
        return ClaimRequest(row['claim_id'], row['sheet_id']), self._receipt(row)

    def find_for_sheet(self, connection, sheet_id):
        row = connection.execute('SELECT * FROM first_receipts WHERE sheet_id = ?', (sheet_id,)).fetchone()
        return self._receipt(row)
