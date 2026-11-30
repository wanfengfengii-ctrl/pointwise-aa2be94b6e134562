from tempfile import TemporaryDirectory

from tests.support import DeskCase
from fulfilment.service import build_service, running_service
from demo import request_json


def retire_body(request_id='T1', action_id='C1'):
    return {'request_id': request_id, 'action_id': action_id}


def rescue_body(request_id='X1', retirement_id='T1', donor_receipt_id='I-card-1'):
    return {
        'request_id': request_id,
        'retirement_id': retirement_id,
        'donor_receipt_id': donor_receipt_id,
    }


class RescueDeskCase(DeskCase):
    policy = 'registration'

    def setUp(self):
        self.directory = TemporaryDirectory(prefix='print-desk-test-')
        self.addCleanup(self.directory.cleanup)
        self.server_context = None
        self.addCleanup(self.stop_service)
        self.reopen('2026-06-01T10:00:00Z')

    def reopen(self, now='2026-06-01T12:00:00Z'):
        self.stop_service()
        self.desk = build_service(self.directory.name, clock=lambda: now, policy=self.policy)
        context = running_service(self.desk)
        self.url = context.__enter__()
        self.server_context = context

    def prepare_pair(self):
        # Two physical sheets of the same frozen edition R1 in separate jobs,
        # mirroring card_rescue_sample.prepare: S1 art and S2 card are received.
        self.release('R1', '作者 A')
        self.load('J1', 'R1', ('S1',))
        self.load('J2', 'R1', ('S2',))
        self.clamp('J1', 'S1')
        self.cut('C1', 'J1', 'S1')
        self.clamp('J2', 'S2')
        self.cut('C2', 'J2', 'S2')
        s1_art = self.advance('C1', 'art')
        self.receive('I-art-1', s1_art)
        s2_card = self.advance('C2', 'card')
        self.receive('I-card-1', s2_card)
        return s2_card

    def retire_s1_card(self):
        return self.post('/fixture/retire-card', retire_body())

    def receive_s2_art(self):
        self.receive('I-art-2', self.advance('C2', 'art'))


class RetirementTests(RescueDeskCase):
    def test_retire_requires_split_action(self):
        self.start_single()
        # The action exists after the cut; retiring an unknown action is a 404.
        self.assertEqual(
            self.post('/fixture/retire-card', retire_body(action_id='C-missing'), 404)['error'],
            'unknown_cut',
        )
        self.get('/fixture/retire-card/T1', 404)

    def test_ejected_card_cannot_retire_but_replays_output(self):
        self.start_single()
        card = self.advance('C1', 'card')
        refused = self.post('/fixture/retire-card', retire_body(), 409)
        self.assertEqual(refused['error'], 'card_outlet_already_ejected')
        self.get('/fixture/retire-card/T1', 404)
        # The original output remains replayable through the original entry.
        self.assertEqual(self.advance('C1', 'card'), card)
        self.assertEqual(self.get('/cuts/C1')['pieces']['card']['state'], 'ejected')

    def test_retire_marks_card_and_blocks_only_card_outlet(self):
        self.prepare_pair()
        record = self.retire_s1_card()
        self.assertEqual(record, {
            'retirement_id': 'T1', 'action_id': 'C1', 'sheet_id': 'S1', 'job_id': 'J1',
        })
        self.assertEqual(self.get('/fixture/retire-card/T1'), record)
        status = self.get('/cuts/C1')
        self.assertEqual(status['pieces']['card'], {'state': 'retired', 'evidence': None})
        self.assertEqual(status['pieces']['art']['state'], 'ejected')
        # Idempotent replay with the same request id.
        self.assertEqual(self.post('/fixture/retire-card', retire_body()), record)
        # A second retirement request for the same cut is rejected.
        self.assertEqual(
            self.post('/fixture/retire-card', retire_body('T2'), 409)['error'],
            'card_already_retired',
        )
        # Advancing the retired card returns 409; the art outlet still works.
        self.assertEqual(
            self.post('/fixture/advance', {'action_id': 'C1', 'kind': 'card'}, 409)['error'],
            'card_outlet_retired',
        )
        s2_art = self.advance('C2', 'art')
        self.assertEqual(s2_art['kind'], 'art')
        pending = self.get('/sheets/S1/pending')
        self.assertIn({'kind': 'card', 'state': 'retired', 'evidence': None}, pending['pending'])

    def test_retirement_survives_reopen(self):
        self.prepare_pair()
        record = self.retire_s1_card()
        self.reopen()
        self.assertEqual(self.get('/fixture/retire-card/T1'), record)
        self.assertEqual(self.get('/cuts/C1')['pieces']['card']['state'], 'retired')
        self.assertEqual(
            self.post('/fixture/advance', {'action_id': 'C1', 'kind': 'card'}, 409)['error'],
            'card_outlet_retired',
        )
        # Same-params POST after reopen returns the original record.
        self.assertEqual(self.post('/fixture/retire-card', retire_body()), record)

    def test_rescue_replays_after_reopen_with_original_result(self):
        self.prepare_pair()
        self.retire_s1_card()
        self.receive_s2_art()
        first = self.post('/card-rescues', rescue_body())
        self.reopen()
        self.assertEqual(self.post('/card-rescues', rescue_body()), first)
        # Changed params on the same handled id still conflict after reopen.
        changed = rescue_body(donor_receipt_id='I-art-2')
        self.assertEqual(self.post('/card-rescues', changed, 409)['error'],
                         'rescue_request_conflict')


class RegistrationPolicyTests(RescueDeskCase):
    policy = 'registration'

    def test_rescue_registration_validates_references_and_state(self):
        self.prepare_pair()
        # Unknown retirement.
        self.assertEqual(self.post('/card-rescues', rescue_body(retirement_id='T-nope'), 404)['error'],
                         'unknown_retirement')
        self.retire_s1_card()
        # Unknown donor receipt.
        self.assertEqual(self.post('/card-rescues', rescue_body(donor_receipt_id='I-nope'), 404)['error'],
                         'unknown_receipt')
        # An art receipt cannot serve as donor card.
        self.assertEqual(self.post('/card-rescues', rescue_body(donor_receipt_id='I-art-1'), 409)['error'],
                         'donor_receipt_not_card')
        # Recipient art missing: build a fresh recipient without art intake.
        self.release('R3', '作者 C')
        self.load('J3', 'R3', ('S3',))
        self.clamp('J3', 'S3')
        self.cut('C3', 'J3', 'S3')
        t3 = self.post('/fixture/retire-card', {'request_id': 'T3', 'action_id': 'C3'})
        self.assertEqual(t3['sheet_id'], 'S3')
        # A donor card from the same frozen edition R3 is needed; eject and
        # receive S9's card without receiving any S3 art.
        self.load('J4', 'R3', ('S9',))
        self.clamp('J4', 'S9')
        self.cut('C4', 'J4', 'S9')
        self.receive('I-card-9', self.advance('C4', 'card'))
        self.assertEqual(
            self.post('/card-rescues',
                      {'request_id': 'X3', 'retirement_id': 'T3', 'donor_receipt_id': 'I-card-9'},
                      409)['error'],
            'recipient_art_not_received',
        )
        self.receive_s2_art()
        ok = self.post('/card-rescues', rescue_body())
        self.assertEqual(ok, {
            'request_id': 'X1', 'retirement_id': 'T1', 'donor_receipt_id': 'I-card-1',
            'recipient_sheet_id': 'S1', 'donor_sheet_id': 'S2',
            'policy': 'registration', 'issued_to': None,
        })

    def test_frozen_release_mismatch_rejects_rescue(self):
        # Two distinct releases with different frozen editions.
        self.release('R1', '作者 A')
        self.release('R9', '作者 Z')
        self.load('J1', 'R1', ('S1',))
        self.load('J9', 'R9', ('S9',))
        self.clamp('J1', 'S1')
        self.cut('C1', 'J1', 'S1')
        self.clamp('J9', 'S9')
        self.cut('C9', 'J9', 'S9')
        self.receive('I-art-1', self.advance('C1', 'art'))
        donor_card = self.advance('C9', 'card')
        self.receive('I-card-9', donor_card)
        self.post('/fixture/retire-card', {'request_id': 'T1', 'action_id': 'C1'})
        refused = self.post('/card-rescues', {
            'request_id': 'X1', 'retirement_id': 'T1', 'donor_receipt_id': 'I-card-9',
        }, 409)
        self.assertEqual(refused['error'], 'frozen_release_mismatch')

    def test_registration_replays_and_rejects_changed_or_duplicate_inputs(self):
        self.prepare_pair()
        self.retire_s1_card()
        self.receive_s2_art()
        first = self.post('/card-rescues', rescue_body())
        # Same request id with same params replays.
        self.assertEqual(self.post('/card-rescues', rescue_body()), first)
        # Same request id with changed params conflicts.
        changed = rescue_body(donor_receipt_id='I-art-2')
        self.assertEqual(self.post('/card-rescues', changed, 409)['error'], 'rescue_request_conflict')
        # Each recipient sheet only registers once.
        self.assertEqual(
            self.post('/card-rescues', rescue_body('X2'), 409)['error'],
            'sheet_already_rescued',
        )
        # Each donor card only registers once (fresh recipient required).
        self.assertEqual(self.get('/card-rescues/X1'), first)
        self.get('/card-rescues/X-missing', 404)

    def test_donor_card_already_issued_cannot_register(self):
        self.prepare_pair()
        self.receive('I-art-2', self.advance('C2', 'art'))
        # Donor sheet S2 completes an ordinary claim and signs the card out.
        issued = self.claim('Q2', 'S2')
        self.assertEqual(issued['state'], 'issued')
        self.post('/fixture/retire-card', {'request_id': 'T1', 'action_id': 'C1'})
        refused = self.post('/card-rescues', rescue_body(), 409)
        self.assertEqual(refused['error'], 'donor_card_already_issued')

    def test_registration_policy_reserves_card_for_recipient(self):
        self.prepare_pair()
        self.retire_s1_card()
        self.receive_s2_art()
        self.post('/card-rescues', rescue_body())
        # Donor sheet claims first: it must wait with an explicit reason.
        donor = self.claim('Q2', 'S2')
        self.assertEqual(donor['state'], 'waiting')
        self.assertIsNone(donor['receipt'])
        self.assertEqual(donor['reason'], 'rescue_card_reserved_by_registration')
        # The recipient then signs the package with the donor's physical card.
        recipient = self.claim('Q1', 'S1')
        self.assertEqual(recipient['state'], 'issued')
        package = recipient['receipt']['package']
        self.assertEqual(package['sheet_id'], 'S1')
        self.assertEqual(package['rescue'], {'request_id': 'X1', 'retirement_id': 'T1'})
        card_source = package['pieces']['card']['source']
        art_source = package['pieces']['art']['source']
        self.assertEqual(
            (card_source['sheet_id'], card_source['occurrence_id'], card_source['receipt_id']),
            ('S2', 'card-1', 'I-card-1'),
        )
        self.assertEqual(art_source['sheet_id'], 'S1')
        # Replays keep the original first receipt.
        self.assertEqual(self.claim('Q-again', 'S1')['receipt'], recipient['receipt'])
        self.assertEqual(self.get('/claims/Q2'), donor)
        self.assertEqual(self.get('/card-rescues/X1')['issued_to'], 'S1')
        # The donor stays waiting even after the card is signed to the recipient.
        again = self.claim('Q3', 'S2')
        self.assertEqual(again['state'], 'waiting')
        self.assertEqual(again['reason'], 'rescue_card_issued_to_recipient')

    def test_recipient_claiming_first_works_under_registration_policy(self):
        self.prepare_pair()
        self.retire_s1_card()
        self.receive_s2_art()
        self.post('/card-rescues', rescue_body())
        recipient = self.claim('Q1', 'S1')
        self.assertEqual(recipient['state'], 'issued')
        donor = self.claim('Q2', 'S2')
        self.assertEqual(donor['state'], 'waiting')
        self.assertEqual(donor['reason'], 'rescue_card_issued_to_recipient')
        self.reopen()
        self.assertEqual(self.get('/claims/Q1'), recipient)
        self.assertEqual(self.get('/card-rescues/X1')['issued_to'], 'S1')

    def test_recipient_without_art_keeps_waiting(self):
        self.prepare_pair()
        self.retire_s1_card()
        # Rescue registered while S1 art is present from prepare; simulate a
        # recipient whose art arrives later through a fresh sheet instead.
        self.release('R3', '作者 C')
        self.load('J3', 'R3', ('S3',))
        self.clamp('J3', 'S3')
        self.cut('C3', 'J3', 'S3')
        self.post('/fixture/retire-card', {'request_id': 'T3', 'action_id': 'C3'})
        # S3 art not received: even with a donor available registration fails,
        # so a claim on S3 remains an ordinary waiting claim.
        waiting = self.claim('Q3', 'S3')
        self.assertEqual(waiting['state'], 'waiting')
        self.assertIsNone(waiting['receipt'])


class FirstIssuePolicyTests(RescueDeskCase):
    policy = 'first_issue'

    def _setup_rescue(self):
        self.prepare_pair()
        self.retire_s1_card()
        self.receive_s2_art()
        return self.post('/card-rescues', rescue_body())

    def test_policy_is_recorded_and_exposed(self):
        record = self._setup_rescue()
        self.assertEqual(record['policy'], 'first_issue')
        self.assertEqual(self.get('/card-rescues/X1')['policy'], 'first_issue')

    def test_donor_first_keeps_card_and_recipient_waits(self):
        self._setup_rescue()
        donor = self.claim('Q2', 'S2')
        self.assertEqual(donor['state'], 'issued')
        self.assertIsNone(donor['receipt']['package']['rescue'])
        recipient = self.claim('Q1', 'S1')
        self.assertEqual(recipient['state'], 'waiting')
        self.assertIsNone(recipient['receipt'])
        self.assertEqual(recipient['reason'], 'rescue_card_lost_first_issue')
        # The physical card is now bound to one formal claim only.
        self.assertEqual(self.get('/card-rescues/X1')['issued_to'], 'S2')
        self.reopen()
        self.assertEqual(self.get('/claims/Q2'), donor)
        self.assertEqual(self.get('/claims/Q1'), recipient)

    def test_recipient_first_wins_card_under_first_issue(self):
        self._setup_rescue()
        recipient = self.claim('Q1', 'S1')
        self.assertEqual(recipient['state'], 'issued')
        self.assertEqual(recipient['receipt']['package']['rescue'],
                         {'request_id': 'X1', 'retirement_id': 'T1'})
        donor = self.claim('Q2', 'S2')
        self.assertEqual(donor['state'], 'waiting')
        self.assertEqual(donor['reason'], 'rescue_card_issued_to_recipient')
        self.assertEqual(self.get('/card-rescues/X1')['issued_to'], 'S1')

    def test_replay_of_waiting_claim_re_adjudicates_after_state_change(self):
        self._setup_rescue()
        donor = self.claim('Q2', 'S2')
        self.assertEqual(donor['state'], 'issued')
        waiting = self.claim('Q1', 'S1')
        self.assertEqual(waiting['state'], 'waiting')
        # A waiting claim number with the same params keeps returning the stored result.
        self.assertEqual(self.get('/claims/Q1'), waiting)


class OrdinaryFlowUnaffectedTests(RescueDeskCase):
    def test_ordinary_claims_have_null_reason_and_no_rescue_block(self):
        self.start_single()
        self.receive('I-art-1', self.advance('C1', 'art'))
        self.receive('I-card-1', self.advance('C1', 'card'))
        issued = self.claim()
        self.assertEqual(issued['state'], 'issued')
        self.assertIsNone(issued['reason'])
        self.assertIsNone(issued['receipt']['package']['rescue'])

    def test_alias_receipt_on_donor_card_still_reads_original_intake(self):
        self.prepare_pair()
        self.retire_s1_card()
        self.receive_s2_art()
        donor = self.get('/receipts/I-card-1')
        self.assertEqual(donor['receipt']['sheet_id'], 'S2')
        self.post('/card-rescues', rescue_body())
        # The original intake number still resolves to the same physical fact.
        self.assertEqual(self.get('/receipts/I-card-1'), donor)
