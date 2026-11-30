from tempfile import TemporaryDirectory
from unittest import TestCase

from demo import request_json
from fulfilment.service import build_service, running_service


FIRST_TIME = '2026-06-01T10:00:00Z'
NEXT_TIME = '2026-06-01T11:00:00Z'


def release_body(release_id='R1', card='作者 A'):
    return {
        'release_id': release_id,
        'paper': {'width': 200, 'height': 100},
        'cut': {'axis': 'x', 'position': 100},
        'pieces': {
            'art': {'text': '潮线', 'rect': [0, 0, 100, 100]},
            'card': {'text': card, 'rect': [100, 0, 200, 100]},
        },
    }


class DeskCase(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(prefix='print-desk-test-')
        self.addCleanup(self.directory.cleanup)
        self.server_context = None
        self.addCleanup(self.stop_service)
        self.reopen(FIRST_TIME)

    def stop_service(self):
        if self.server_context is not None:
            self.server_context.__exit__(None, None, None)
            self.server_context = None

    def reopen(self, now=NEXT_TIME):
        self.stop_service()
        self.desk = build_service(self.directory.name, clock=lambda: now)
        context = running_service(self.desk)
        self.url = context.__enter__()
        self.server_context = context

    def post(self, path, body, expected=200):
        status, data = request_json(self.url, 'POST', path, body)
        self.assertEqual(status, expected, data)
        return data

    def get(self, path, expected=200):
        status, data = request_json(self.url, 'GET', path)
        self.assertEqual(status, expected, data)
        return data

    def release(self, release_id='R1', card='作者 A'):
        return self.post('/releases', release_body(release_id, card), 201)

    def load(self, job_id='J1', release_id='R1', sheets=('S1',)):
        return self.post('/jobs', {'job_id': job_id, 'release_id': release_id, 'sheets': list(sheets)}, 201)

    def clamp(self, job_id='J1', sheet_id='S1', slot='L1', cut=None):
        if cut is None:
            cut = {'axis': 'x', 'position': 100}
        return self.post('/fixture/clamps', {'job_id': job_id, 'sheet_id': sheet_id, 'slot': slot, 'cut': cut})

    def cut(self, action_id='C1', job_id='J1', sheet_id='S1', expected=200):
        return self.post('/cuts', {'action_id': action_id, 'job_id': job_id, 'sheet_id': sheet_id}, expected)

    def advance(self, action_id, kind):
        return self.post('/fixture/advance', {'action_id': action_id, 'kind': kind})

    def receive(self, receipt_id, evidence, *, sheet_id=None, kind=None, expected=200):
        return self.post('/receipts', {
            'receipt_id': receipt_id,
            'occurrence_id': evidence['occurrence_id'],
            'sheet_id': evidence['sheet_id'] if sheet_id is None else sheet_id,
            'kind': evidence['kind'] if kind is None else kind,
        }, expected)

    def claim(self, claim_id='Q1', sheet_id='S1', expected=200):
        return self.post('/claims', {'claim_id': claim_id, 'sheet_id': sheet_id}, expected)

    def start_single(self):
        self.release()
        self.load()
        self.clamp()
        self.cut()

    def start_pair(self, *, same_job):
        self.release()
        if same_job:
            self.load(sheets=('S1', 'S2'))
            second_job = 'J1'
        else:
            self.release('R2', '作者 B')
            self.load()
            self.load('J2', 'R2', ('S2',))
            second_job = 'J2'
        self.clamp()
        self.cut()
        self.clamp(second_job, 'S2')
        self.cut('C2', second_job, 'S2')

    def intake_count(self):
        with self.desk.counter.session() as connection:
            return connection.execute('SELECT COUNT(*) FROM intake_facts').fetchone()[0]

    def issued_count(self):
        with self.desk.counter.session() as connection:
            return connection.execute('SELECT COUNT(*) FROM first_receipts').fetchone()[0]
