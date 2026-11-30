import json

from proof.drafts import register_draft
from tests.support import DeskCase, release_body


class ProofTests(DeskCase):
    def test_touching_cut_line_freezes_integer_layout(self):
        body = release_body()
        release = self.post('/releases', body, 201)
        expected = {'art': [100, 10000], 'card': [100, 10000]}
        art = release['pieces']['art']
        card = release['pieces']['card']
        actual = {
            'art': [art['rect']['right'], art['area_mm2']],
            'card': [card['rect']['left'], card['area_mm2']],
        }
        self.assertEqual(actual, expected)
        self.assertEqual(self.get('/releases/R1'), release)
        feed = self.load()['feed']
        self.clamp(cut=feed['cut'])
        cut = self.cut()
        downstream_expected = {'feed_cut': {'axis': 'x', 'position': 100}, 'actual_cut': cut_expected()}
        downstream_actual = {'feed_cut': feed['cut'], 'actual_cut': cut['cut']}
        self.assertEqual(downstream_actual, downstream_expected)
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'V1', 'input': body, 'expected': expected, 'actual': actual,
            'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
            'code_paths': ['proof/geometry.py', 'proof/layout.py', 'proof/checks.py', 'press/feed.py', 'cutter/cuts.py'],
            'oracle': '两联各宽 100、高 100，分界共用 x=100。固定裁线应传至送裁和实际切口。',
        }, ensure_ascii=False))

    def test_card_crossing_rejects_release_and_job(self):
        body = release_body()
        body['pieces']['card']['rect'][0] = 99
        error = self.post('/releases', body, 422)
        self.assertEqual(error, {'error': 'proof_rejected', 'details': [{'piece': 'card', 'code': 'crosses_cut_line'}]})
        self.assertEqual(self.get('/releases/R1', 404)['error'], 'unknown_release')
        self.assertEqual(self.post('/jobs', {'job_id': 'J1', 'release_id': 'R1', 'sheets': ['S1']}, 404)['error'], 'unknown_release')
        self.get('/jobs/J1', 404)

    def test_invalid_layouts_name_the_affected_piece(self):
        cases = (
            (None, 'missing_piece'),
            ({'text': '  ', 'rect': [100, 0, 200, 100]}, 'empty_text'),
            ({'text': '卡', 'rect': [100, 0, 100, 100]}, 'empty_rectangle'),
            ({'text': '卡', 'rect': [100, 0, 201, 100]}, 'outside_paper'),
            ({'text': '卡'}, 'missing_rectangle'),
        )
        for piece, code in cases:
            with self.subTest(code=code):
                body = release_body()
                body['pieces']['card'] = piece
                error = self.post('/releases', body, 422)
                self.assertEqual(error['details'], [{'piece': 'card', 'code': code}])
                self.get('/releases/R1', 404)

    def test_frozen_snapshot_survives_a_draft_edit_and_new_release(self):
        body = release_body()
        original = self.post('/releases', body, 201)
        draft = register_draft({key: value for key, value in body.items() if key != 'release_id'})
        modified = draft.replace_piece('card', '作者 B 补记', [100, 1, 190, 80])
        self.assertEqual(draft.card.text, '作者 A')
        body['release_id'] = 'R2'
        body['pieces']['card'] = {'text': modified.card.text, 'rect': list(modified.card.rect)}
        updated = self.post('/releases', body, 201)
        self.assertEqual(updated['pieces']['card']['text'], '作者 B 补记')
        self.assertEqual(updated['pieces']['card']['rect'], {'left': 100, 'top': 1, 'right': 190, 'bottom': 80})
        self.assertEqual(updated['pieces']['card']['area_mm2'], 7110)
        self.assertEqual(self.get('/releases/R1'), original)
        self.assertEqual(self.get('/releases/R1')['pieces']['card']['text'], '作者 A')
        body['release_id'] = 'R1'
        self.assertEqual(self.post('/releases', body, 409)['error'], 'release_exists')
        self.assertEqual(self.get('/releases/R1'), original)

    def test_horizontal_layout_uses_y_and_rejects_non_integer_positions(self):
        body = release_body()
        body['cut'] = {'axis': 'y', 'position': True}
        self.assertEqual(self.post('/releases', body, 400)['error'], 'invalid_millimetres')
        body['cut']['position'] = 40
        body['pieces']['art']['rect'] = [0, 0, 200, 40]
        body['pieces']['card']['rect'] = [0, 40, 200, 100]
        release = self.post('/releases', body, 201)
        self.assertEqual(release['pieces']['art']['area_mm2'], 8000)
        self.assertEqual(release['pieces']['card']['area_mm2'], 12000)
        self.load()
        self.clamp(cut=body['cut'])
        self.assertEqual(self.cut()['cut'], body['cut'])


def cut_expected():
    return {'axis': 'x', 'position': 100}
