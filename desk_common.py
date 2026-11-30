import re
import sqlite3
from contextlib import contextmanager


PIECES = ('art', 'card')
_IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z')


class DeskError(Exception):
    def __init__(self, code, status=409, *, details=None):
        super().__init__(code)
        self.code = code
        self.status = status
        self.details = details

    def payload(self):
        result = {'error': self.code}
        if self.details is not None:
            result['details'] = self.details
        return result


def fields(value, required=(), optional=()):
    if not isinstance(value, dict):
        raise DeskError('object_required', 400)
    missing = sorted(set(required) - value.keys())
    extra = sorted(value.keys() - set(required) - set(optional))
    if missing or extra:
        raise DeskError('invalid_fields', 400, details={'missing': missing, 'extra': extra})
    return value


def identifier(value, field):
    if not isinstance(value, str) or _IDENTIFIER.fullmatch(value) is None:
        raise DeskError('invalid_identifier', 400, details={'field': field})
    return value


def integer_mm(value, field):
    if type(value) is not int or not -(2**63) <= value < 2**63:
        raise DeskError('invalid_millimetres', 400, details={'field': field})
    return value


def piece_kind(value):
    if value not in PIECES:
        raise DeskError('unknown_piece_kind', 400)
    return value


class Database:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def session(self, *, write=False):
        connection = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute('PRAGMA foreign_keys = ON')
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield connection
            connection.commit()
        except BaseException:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            connection.close()
