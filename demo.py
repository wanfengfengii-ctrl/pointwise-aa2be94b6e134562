import json
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from fulfilment.service import build_service, running_service


def request_json(url, method, path, body=None):
    destination = urlsplit(url)
    connection = HTTPConnection(destination.hostname, destination.port, timeout=5)
    try:
        if body is None:
            connection.request(method, path)
        else:
            payload = json.dumps(body, ensure_ascii=False).encode('utf-8')
            connection.request(method, path, payload, {'Content-Type': 'application/json'})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def at_desk(url, path, body=None):
    status, result = request_json(url, 'GET' if body is None else 'POST', path, body)
    if status not in (200, 201):
        raise RuntimeError(f'{path} returned {status}: {result}')
    return result


def prepare_sheet(url, sample, sheet):
    release_id = sheet['release_id']
    job_id = sheet['job_id']
    sheet_id = sheet['sheet_id']
    release = at_desk(url, '/releases', {
        'release_id': release_id,
        'paper': sample['paper'],
        'cut': sample['cut'],
        'pieces': {'art': sample['art'], 'card': {'text': sheet['card'], 'rect': sample['card_rect']}},
    })
    at_desk(url, '/jobs', {'job_id': job_id, 'release_id': release_id, 'sheets': [sheet_id]})
    at_desk(url, '/fixture/clamps', {'job_id': job_id, 'sheet_id': sheet_id, 'slot': 'L1', 'cut': release['cut']})
    return at_desk(url, '/cuts', {'job_id': job_id, 'sheet_id': sheet_id, 'action_id': sheet['action_id']})


def take_piece(url, action_id, kind):
    piece = at_desk(url, '/fixture/advance', {'action_id': action_id, 'kind': kind})
    occurrence = piece['occurrence_id']
    return at_desk(url, '/receipts', {
        'receipt_id': 'I-' + occurrence,
        'occurrence_id': occurrence,
        'sheet_id': piece['sheet_id'],
        'kind': kind,
    })


def claim_card(claim):
    receipt = claim['receipt']
    if receipt is None:
        raise RuntimeError(f"{claim['claim_id']} has no issued package")
    card = receipt['package']['pieces']['card']
    return [card['text'], card['source']['sheet_id'], card['source']['occurrence_id']]


def main():
    sample = json.loads(Path(__file__).with_name('sample.json').read_text(encoding='utf-8'))
    first_request = {'claim_id': 'Q1', 'sheet_id': 'S1'}
    with TemporaryDirectory(prefix='print-desk-demo-') as directory:
        desk = build_service(directory, clock=lambda: '2026-06-01T10:00:00Z')
        with running_service(desk) as url:
            cuts = [prepare_sheet(url, sample, sheet) for sheet in sample['sheets']]
            first_art = take_piece(url, 'C1', 'art')
            second_card = take_piece(url, 'C2', 'card')
            early = at_desk(url, '/claims', first_request)
            take_piece(url, 'C2', 'art')
            second = at_desk(url, '/claims', {'claim_id': 'Q2', 'sheet_id': 'S2'})
        desk = build_service(directory, clock=lambda: '2026-06-01T11:00:00Z')
        with running_service(desk) as url:
            take_piece(url, 'C1', 'card')
            first = at_desk(url, '/claims', first_request)
            replayed = at_desk(url, '/claims/Q2')

    expected = {'cut_positions': [100, 100], 'first_received_sheets': ['S1', 'S2']}
    actual = {
        'cut_positions': [cut['cut']['position'] for cut in cuts],
        'first_received_sheets': [first_art['receipt']['sheet_id'], second_card['receipt']['sheet_id']],
    }
    downstream_expected = {
        'early_s1': 'waiting', 'early_receipt': None,
        's2_card': ['作者 B', 'S2', 'card-1'], 's1_card': ['作者 A', 'S1', 'card-2'],
        'replayed_s2': True,
    }
    downstream_actual = {
        'early_s1': early['state'], 'early_receipt': early['receipt'],
        's2_card': claim_card(second), 's1_card': claim_card(first), 'replayed_s2': replayed == second,
    }
    if actual != expected or downstream_actual != downstream_expected:
        raise RuntimeError(f'unexpected demonstration result: {actual}, {downstream_actual}')
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': 'V7',
        'input': {'sample': sample, 'first_occurrences': ['S1/art', 'S2/card', 'S2/art', 'S1/card']},
        'expected': expected,
        'actual': actual,
        'downstream_expected': downstream_expected,
        'downstream_actual': downstream_actual,
        'code_paths': ['proof/layout.py', 'cutter/outlets.py', 'receiving/intake.py', 'fulfilment/receipts.py'],
        'oracle': '按样例登记手工核对。来源口顺次交 S2 再交 S1，S1 首次申请时仅收到作品。',
    }, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
