import argparse
import json
import logging
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import urlsplit

from cutter.cuts import CutRequest, CutService
from cutter.fixture import PaperFixture
from cutter.journal import CutJournal
from cutter.outcomes import PieceEvidence, read_cut_status, resolve_output
from desk_common import Database, DeskError, fields, identifier, integer_mm, piece_kind
from fulfilment.history import read_claim
from fulfilment.receipts import issue_or_replay
from fulfilment.register import ClaimRequest, IssueRegister
from press.feed import check_feed, plan_feed
from press.jobs import JobStore
from press.progress import summarize_job_progress
from press.sheets import SheetRegistry
from proof.drafts import register_draft
from proof.geometry import CutLine
from proof.releases import ReleaseStore
from receiving.intake import IntakeRequest, accept_piece, read_intake
from receiving.ledger import IntakeLedger
from receiving.pending import list_pending_pieces
from receiving.rejections import list_rejections
from receiving.sets import read_received_set


class ReplyLost(Exception):
    pass


class CommitFaults:
    def __init__(self):
        self._lock = Lock()
        self._armed = set()

    def arm(self, operation, request_key, phase):
        if phase not in ('before_commit', 'after_commit'):
            raise ValueError('unknown commit phase')
        with self._lock:
            self._armed.add((operation, request_key, phase))

    def hit(self, operation, request_key, phase):
        with self._lock:
            key = (operation, request_key, phase)
            if key in self._armed:
                self._armed.remove(key)
                raise ReplyLost()


def _utc_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _ids(data, *names):
    return {name: identifier(data[name], name) for name in names}


class Workbench:
    def __init__(self, directory, clock):
        self.clock = clock
        self.production = Database(directory / 'production.sqlite3')
        self.counter = Database(directory / 'counter.sqlite3')
        self.releases = ReleaseStore()
        self.sheets = SheetRegistry()
        self.jobs = JobStore(self.releases, self.sheets)
        self.journal = CutJournal()
        self.fixture = PaperFixture(self.journal)
        self.cuts = CutService(self.jobs, self.fixture, self.journal)
        self.ledger = IntakeLedger()
        self.register = IssueRegister(self.counter)
        self.faults = CommitFaults()

    def initialize(self):
        with self.production.session(write=True) as connection:
            self.releases.initialize(connection)
            self.jobs.initialize(connection)
            self.journal.initialize(connection)
        with self.counter.session(write=True) as connection:
            self.ledger.initialize(connection)
            self.register.initialize(connection)

    def _job_view(self, connection, job_id):
        feed = plan_feed(connection, self.jobs, job_id)
        progress = summarize_job_progress(connection, self.sheets, self.journal, job_id)
        return {'feed': asdict(feed), 'progress': asdict(progress)}

    def _production_source(self, sheet_id):
        with self.production.session() as connection:
            registration = self.sheets.find(connection, sheet_id)
            if registration is None:
                raise DeskError('unknown_sheet', 404)
            release = self.releases.find(connection, registration.release_id)
        return registration, release

    def _lookup_output(self, occurrence_id):
        with self.production.session() as connection:
            return resolve_output(connection, self.journal, occurrence_id)

    def _release(self, body):
        data = fields(body, ('release_id', 'paper', 'cut'), ('pieces',))
        release_id = identifier(data['release_id'], 'release_id')
        draft = register_draft({key: value for key, value in data.items() if key != 'release_id'})
        with self.production.session(write=True) as connection:
            release = self.releases.freeze(connection, release_id, draft)
        return 201, asdict(release)

    def _load(self, body):
        data = fields(body, ('job_id', 'release_id', 'sheets'))
        ids = _ids(data, 'job_id', 'release_id')
        if not isinstance(data['sheets'], list):
            raise DeskError('sheet_list_required', 400)
        sheet_ids = tuple(identifier(value, 'sheets') for value in data['sheets'])
        with self.production.session(write=True) as connection:
            job = self.jobs.load(connection, **ids, sheet_ids=sheet_ids)
            view = self._job_view(connection, job.job_id)
        return 201, view

    def _clamp(self, body):
        data = fields(body, ('job_id', 'sheet_id', 'slot', 'cut'))
        ids = _ids(data, 'job_id', 'sheet_id', 'slot')
        cut = fields(data['cut'], ('axis', 'position'))
        if cut['axis'] not in ('x', 'y'):
            raise DeskError('invalid_cut_axis', 400)
        actual = CutLine(cut['axis'], integer_mm(cut['position'], 'cut.position'))
        with self.production.session(write=True) as connection:
            sheet, _ = check_feed(connection, self.jobs, ids['job_id'], ids['sheet_id'])
            clamp = self.fixture.clamp(connection, sheet, ids['slot'], actual)
        return 200, asdict(clamp)

    def _cut(self, body):
        names = ('action_id', 'job_id', 'sheet_id')
        data = fields(body, names)
        request = CutRequest(**_ids(data, *names))
        with self.production.session(write=True) as connection:
            result = self.cuts.request_cut(connection, request)
            self.faults.hit('cut', request.action_id, 'before_commit')
        self.faults.hit('cut', request.action_id, 'after_commit')
        return 200, asdict(result)

    def _advance(self, body):
        data = fields(body, ('action_id', 'kind'))
        action_id = identifier(data['action_id'], 'action_id')
        kind = piece_kind(data['kind'])
        key = (action_id, kind)
        with self.production.session(write=True) as connection:
            occurrence = self.fixture.advance(connection, action_id, kind)
            self.faults.hit('advance', key, 'before_commit')
        self.faults.hit('advance', key, 'after_commit')
        return 200, asdict(PieceEvidence.from_occurrence(occurrence))

    def _receive(self, body):
        names = ('receipt_id', 'occurrence_id', 'sheet_id')
        data = fields(body, (*names, 'kind'))
        request = IntakeRequest(**_ids(data, *names), kind=piece_kind(data['kind']))
        with self.counter.session(write=True) as connection:
            result = accept_piece(connection, self.ledger, request, self._lookup_output)
            self.faults.hit('intake', request.receipt_id, 'before_commit')
        self.faults.hit('intake', request.receipt_id, 'after_commit')
        if result.rejection is not None:
            reason = result.rejection.reason
            raise DeskError(reason, 409 if reason == 'receipt_id_conflict' else 422, details=asdict(result.rejection))
        return 200, asdict(result)

    def _claim(self, body):
        names = ('claim_id', 'sheet_id')
        request = ClaimRequest(**_ids(fields(body, names), *names))
        result = issue_or_replay(
            self.register, self.ledger, request, self._production_source, self.clock,
            lambda phase: self.faults.hit('claim', request.claim_id, phase),
        )
        return 200, asdict(result)

    def post(self, path, body):
        routes = {
            '/releases': self._release,
            '/jobs': self._load,
            '/fixture/clamps': self._clamp,
            '/cuts': self._cut,
            '/fixture/advance': self._advance,
            '/receipts': self._receive,
            '/claims': self._claim,
        }
        operation = routes.get(path)
        if operation is None:
            raise DeskError('unknown_route', 404)
        return operation(body)

    def _pending(self, sheet_id):
        with self.counter.session() as counter_connection:
            received = read_received_set(counter_connection, self.ledger, sheet_id)
            with self.production.session() as production_connection:
                if self.sheets.find(production_connection, sheet_id) is None:
                    raise DeskError('unknown_sheet', 404)
                action = self.journal.read_sheet_action(production_connection, sheet_id)
                status = None
                if action is not None:
                    status = read_cut_status(production_connection, self.journal, action.action_id)
        pending = list_pending_pieces(received, status)
        return {'received': asdict(received), 'pending': [asdict(piece) for piece in pending]}

    def get(self, path):
        parts = path.lstrip('/').split('/')
        if parts == ['rejections']:
            with self.counter.session() as connection:
                rejections = list_rejections(connection, self.ledger)
            return 200, {'rejections': [asdict(item) for item in rejections]}
        if len(parts) == 3 and parts[0] == 'sheets' and parts[2] == 'pending':
            return 200, self._pending(identifier(parts[1], 'sheet_id'))
        if len(parts) != 2:
            raise DeskError('unknown_route', 404)
        route, key = parts
        if route not in ('cuts', 'jobs', 'releases', 'receipts', 'claims'):
            raise DeskError('unknown_route', 404)
        key = identifier(key, 'id')
        if route == 'claims':
            return 200, asdict(read_claim(self.register, key))
        if route == 'receipts':
            with self.counter.session() as connection:
                return 200, asdict(read_intake(connection, self.ledger, key))
        with self.production.session() as connection:
            if route == 'jobs':
                return 200, self._job_view(connection, key)
            if route == 'releases':
                release = self.releases.find(connection, key)
                if release is None:
                    raise DeskError('unknown_release', 404)
                return 200, asdict(release)
            result = read_cut_status(connection, self.journal, key)
            if result is None:
                raise DeskError('unknown_cut', 404)
            return 200, asdict(result)


class LocalHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        logging.getLogger(__name__).debug(format, *args)

    def _body(self):
        if self.headers.get_content_type() != 'application/json':
            raise DeskError('json_content_type_required', 415)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 1024 * 1024:
                raise ValueError('invalid length')
            return json.loads(self.rfile.read(size))
        except (ValueError, UnicodeError, RecursionError) as error:
            raise DeskError('invalid_json_body', 400) from error

    def _dispatch(self, method):
        try:
            path = urlsplit(self.path).path
            if method == 'POST':
                status, body = self.server.workbench.post(path, self._body())
            else:
                status, body = self.server.workbench.get(path)
        except ReplyLost:
            self.close_connection = True
            return
        except DeskError as error:
            status, body = error.status, error.payload()
        except sqlite3.Error:
            logging.getLogger(__name__).exception('SQLite operation failed')
            status, body = 503, {'error': 'database_unavailable'}
        payload = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        self._dispatch('POST')

    def do_GET(self):
        self._dispatch('GET')


def build_service(state_dir, clock=None):
    directory = Path(state_dir)
    directory.mkdir(parents=True, exist_ok=True)
    service = Workbench(directory, _utc_now if clock is None else clock)
    service.initialize()
    return service


def make_http_server(workbench, port):
    server = ThreadingHTTPServer(('127.0.0.1', port), LocalHTTPHandler)
    server.workbench = workbench
    return server


@contextmanager
def running_service(workbench):
    with make_http_server(workbench, 0) as server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        worker.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            worker.join()


def main(argv=None):
    parser = argparse.ArgumentParser(description='社区版画节本机制印服务')
    parser.add_argument('--state', default='./desk-state')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args(argv)
    with make_http_server(build_service(args.state), args.port) as server:
        print(f'http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
