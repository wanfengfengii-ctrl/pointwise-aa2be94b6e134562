from http.client import RemoteDisconnected

from tests.support import DeskCase, FIRST_TIME, NEXT_TIME


class FulfilmentTests(DeskCase):
    def assert_waiting(self, result):
        self.assertEqual(result['state'], 'waiting')
        self.assertIsNone(result['receipt'])

    def assert_package(self, result, sheet, art_id, card_id, card_text):
        self.assertEqual(result['state'], 'issued')
        receipt = result['receipt']
        self.assertEqual(receipt['receipt_id'], f'P-{sheet}')
        package = receipt['package']
        self.assertEqual(package['sheet_id'], sheet)
        self.assertEqual(package['pieces']['art']['text'], '潮线')
        self.assertEqual(package['pieces']['card']['text'], card_text)
        for kind, occurrence in (('art', art_id), ('card', card_id)):
            source = package['pieces'][kind]['source']
            self.assertEqual((source['sheet_id'], source['kind'], source['occurrence_id']), (sheet, kind, occurrence))
            self.assertEqual(source['job_id'], package['job_id'])
        return receipt

    def test_single_sheet_accepts_reverse_order_and_waits_for_intake(self):
        self.start_single()
        card = self.advance('C1', 'card')
        self.receive('I-card', card)
        self.assert_waiting(self.claim())
        pending = self.get('/sheets/S1/pending')['pending']
        self.assertEqual(pending, [{'kind': 'art', 'state': 'awaiting_output', 'evidence': None}])
        art = self.advance('C1', 'art')
        self.assert_waiting(self.claim())
        pending = self.get('/sheets/S1/pending')['pending']
        self.assertEqual(pending, [{'kind': 'art', 'state': 'awaiting_intake', 'evidence': art}])
        self.assertEqual(self.receive('I-art', art)['state'], 'ready')
        result = self.claim()
        receipt = self.assert_package(result, 'S1', 'art-1', 'card-1', '作者 A')
        self.assertEqual(receipt['package']['release_id'], 'R1')
        self.assertEqual(receipt['package']['pieces']['card']['source']['action_id'], 'C1')
        self.assertEqual(self.get('/claims/Q1'), result)
        self.assertEqual(self.get('/sheets/S1/pending')['pending'], [])
        self.assertEqual(self.issued_count(), 1)

    def test_wrong_kind_cannot_receive_the_missing_card(self):
        self.start_single()
        art = self.advance('C1', 'art')
        refused = self.receive('I-wrong', art, kind='card', expected=422)
        self.assertEqual(refused['error'], 'wrong_piece_kind')
        self.assertEqual(self.intake_count(), 0)
        self.get('/receipts/I-wrong', 404)
        self.assertEqual(self.get('/rejections')['rejections'], [{
            'sequence': 1, 'receipt_id': 'I-wrong', 'occurrence_id': 'art-1',
            'sheet_id': 'S1', 'kind': 'card', 'reason': 'wrong_piece_kind',
        }])
        self.receive('I-right', art)
        self.assert_waiting(self.claim())
        self.assertEqual(self.get('/sheets/S1/pending')['received']['missing'], ['card'])
        self.assertEqual(self.issued_count(), 0)

    def test_unknown_unemitted_and_wrong_origin_evidence_do_not_enter_intake(self):
        self.start_pair(same_job=True)
        for receipt_id, occurrence_id in (('I-fake', 'missing-99'), ('I-future', 'card-1')):
            with self.subTest(receipt_id=receipt_id):
                result = self.receive(receipt_id, {
                    'occurrence_id': occurrence_id, 'sheet_id': 'S1', 'kind': 'card',
                }, expected=422)
                self.assertEqual(result['error'], 'unknown_occurrence')
        other_card = self.advance('C2', 'card')
        self.assertEqual(self.receive('I-other', other_card, sheet_id='S1', expected=422)['error'], 'wrong_sheet_origin')
        self.assertEqual(self.intake_count(), 0)
        self.assert_waiting(self.claim())
        self.assertEqual(self.get('/sheets/S1/pending')['received']['missing'], ['art', 'card'])
        self.assertEqual(self.receive('I-valid', other_card)['receipt']['sheet_id'], 'S2')
        self.assertEqual(self.intake_count(), 1)

    def _interleaved(self, *, same_job):
        self.start_pair(same_job=same_job)
        s1_art = self.advance('C1', 'art')
        s2_card = self.advance('C2', 'card')
        self.assertEqual((s1_art['sheet_id'], s1_art['occurrence_id']), ('S1', 'art-1'))
        self.assertEqual((s2_card['sheet_id'], s2_card['occurrence_id']), ('S2', 'card-1'))
        self.assertEqual(self.get('/cuts/C2')['pieces']['card']['evidence'], s2_card)
        self.receive('I1', s1_art)
        self.receive('I2', s2_card)
        self.assert_waiting(self.claim())
        self.assert_waiting(self.get('/claims/Q1'))
        self.assertEqual(self.issued_count(), 0)

        self.receive('I3', self.advance('C2', 'art'))
        s2 = self.claim('Q2', 'S2')
        expected_card = '作者 A' if same_job else '作者 B'
        receipt = self.assert_package(s2, 'S2', 'art-2', 'card-1', expected_card)
        self.assertEqual(receipt['package']['job_id'], 'J1' if same_job else 'J2')
        self.assertEqual(receipt['package']['release_id'], 'R1' if same_job else 'R2')
        self.assert_waiting(self.claim())
        self.assertEqual(self.issued_count(), 1)

        self.receive('I4', self.advance('C1', 'card'))
        s1 = self.claim()
        self.assert_package(s1, 'S1', 'art-1', 'card-2', '作者 A')
        self.assertEqual(self.get('/claims/Q2'), s2)
        self.assertEqual(self.intake_count(), 4)
        self.assertEqual(self.issued_count(), 2)

    def test_interleaved_physical_origins_with_distinct_cards(self):
        self._interleaved(same_job=False)

    def test_same_job_and_release_still_require_each_physical_sheet(self):
        self._interleaved(same_job=True)

    def test_cut_commit_boundary_on_both_sides_of_response_loss(self):
        self.start_pair(same_job=False)
        self.receive('I1', self.advance('C1', 'art'))
        self.receive('I2', self.advance('C2', 'card'))
        self.receive('I3', self.advance('C2', 'art'))
        s2 = self.claim('Q2', 'S2')
        self.assert_package(s2, 'S2', 'art-2', 'card-1', '作者 B')
        self.assert_waiting(self.claim())
        self.desk.faults.arm('advance', ('C1', 'card'), 'before_commit')
        with self.assertRaises(RemoteDisconnected):
            self.advance('C1', 'card')
        self.reopen()
        self.assertEqual(self.cut()['pieces']['card'], {'state': 'pending', 'evidence': None})
        self.assertEqual(self.get('/sheets/S1/pending')['pending'][0]['state'], 'awaiting_output')
        speculative = {'occurrence_id': 'card-2', 'sheet_id': 'S1', 'kind': 'card'}
        self.assertEqual(self.receive('I-speculative', speculative, expected=422)['error'], 'unknown_occurrence')
        self.assert_waiting(self.claim())
        self.assertEqual(self.issued_count(), 1)

        self.desk.faults.arm('advance', ('C1', 'card'), 'after_commit')
        with self.assertRaises(RemoteDisconnected):
            self.advance('C1', 'card')
        self.reopen()
        card = self.get('/cuts/C1')['pieces']['card']['evidence']
        self.assertEqual((card['occurrence_id'], card['sheet_id'], card['sequence']), ('card-2', 'S1', 2))
        self.assertEqual(self.cut()['pieces']['card']['evidence'], card)
        self.assertEqual(self.advance('C1', 'card'), card)
        self.assertEqual(self.get('/sheets/S1/pending')['pending'][0]['state'], 'awaiting_intake')
        self.assert_waiting(self.claim())
        first_intake = self.receive('I4', card)
        self.assertEqual(self.receive('I4', card), first_intake)
        first = self.claim()
        self.assert_package(first, 'S1', 'art-1', 'card-2', '作者 A')
        self.assertEqual(self.claim(), first)
        self.assertEqual(self.get('/claims/Q2'), s2)
        self.assertEqual(self.intake_count(), 4)
        self.assertEqual(self.issued_count(), 2)

    def test_redelivered_occurrence_uses_original_fact_and_single_issue(self):
        self.start_single()
        art = self.advance('C1', 'art')
        self.desk.faults.arm('intake', 'I1', 'after_commit')
        with self.assertRaises(RemoteDisconnected):
            self.receive('I1', art)
        self.reopen()
        stored = self.get('/receipts/I1')
        self.assertEqual(self.receive('I1', art), stored)
        alias = self.receive('I2', art)
        self.assertEqual(alias['receipt_id'], 'I2')
        self.assertEqual(alias['receipt'], stored['receipt'])
        self.assertEqual(alias['receipt']['receipt_id'], 'I1')
        self.assertEqual(self.get('/receipts/I2'), alias)
        self.assertEqual(self.intake_count(), 1)
        self.assert_waiting(self.claim())
        self.receive('I3', self.advance('C1', 'card'))
        first = self.claim()
        self.assertEqual(self.claim('Q2', 'S1')['receipt'], first['receipt'])
        self.assertEqual(self.intake_count(), 2)
        self.assertEqual(self.issued_count(), 1)

    def test_bound_receipt_and_claim_numbers_reject_changed_inputs(self):
        self.start_pair(same_job=True)
        art = self.advance('C1', 'art')
        card = self.advance('C1', 'card')
        original = self.receive('I1', art)
        self.assertEqual(self.receive('I1', card, expected=409)['error'], 'receipt_id_conflict')
        self.assertEqual(self.get('/receipts/I1'), original)
        self.assertEqual(self.intake_count(), 1)
        pending = self.claim()
        self.assert_waiting(pending)
        self.assertEqual(self.claim('Q1', 'S2', 409)['error'], 'claim_id_conflict')
        self.assertEqual(self.get('/claims/Q1'), pending)
        self.receive('I2', card)
        issued = self.claim()
        self.assertEqual(self.claim('Q1', 'S2', 409)['error'], 'claim_id_conflict')
        self.assertEqual(self.get('/claims/Q1'), issued)
        self.assertEqual(self.issued_count(), 1)

    def test_claim_replays_original_snapshot_after_lost_response_and_reopen(self):
        self.start_single()
        waiting = self.claim()
        self.assert_waiting(waiting)
        self.receive('I1', self.advance('C1', 'art'))
        self.receive('I2', self.advance('C1', 'card'))
        self.assertEqual(self.get('/claims/Q1'), waiting)
        self.assertEqual(self.issued_count(), 0)
        self.desk.faults.arm('claim', 'Q1', 'after_commit')
        with self.assertRaises(RemoteDisconnected):
            self.claim()
        committed = self.get('/claims/Q1')
        receipt = self.assert_package(committed, 'S1', 'art-1', 'card-1', '作者 A')
        self.assertEqual(receipt['issued_at'], FIRST_TIME)
        self.assertEqual(receipt['first_claim_id'], 'Q1')
        self.reopen(NEXT_TIME)
        self.assertEqual(self.get('/claims/Q1'), committed)
        self.assertEqual(self.claim(), committed)
        alias = self.claim('Q-after', 'S1')
        self.assertEqual(alias['receipt'], receipt)
        self.assertEqual(self.get('/claims/Q-after'), alias)
        self.assertEqual(self.issued_count(), 1)

    def test_reinitialization_preserves_operator_registration_and_pending_state(self):
        self.start_single()
        self.release('R-extra', '交班新增作者')
        custom = self.load('J-extra', 'R-extra', ('S-extra',))
        art = self.advance('C1', 'art')
        self.receive('I-bad', art, kind='card', expected=422)
        received = self.receive('I1', art)
        pending = self.claim()
        status = self.get('/cuts/C1')
        rejects = self.get('/rejections')
        for _ in range(2):
            self.reopen()
            self.assertEqual(self.get('/jobs/J-extra'), custom)
            self.assertEqual(self.get('/releases/R-extra')['pieces']['card']['text'], '交班新增作者')
            self.assertEqual(self.get('/cuts/C1'), status)
            self.assertEqual(self.get('/receipts/I1'), received)
            self.assertEqual(self.get('/claims/Q1'), pending)
            self.assertEqual(self.get('/rejections'), rejects)
            self.assertEqual(self.intake_count(), 1)
            self.assertEqual(self.issued_count(), 0)
        self.receive('I2', self.advance('C1', 'card'))
        self.assert_package(self.claim(), 'S1', 'art-1', 'card-1', '作者 A')
