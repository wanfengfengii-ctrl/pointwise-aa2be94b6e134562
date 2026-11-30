from tests.support import DeskCase


class ProductionTests(DeskCase):
    def test_same_release_registers_independent_sheets_in_feed_order(self):
        self.release()
        loaded = self.load(sheets=('S1', 'S2'))
        self.assertEqual(loaded['feed']['sheets'], ['S1', 'S2'])
        self.assertEqual(loaded['feed']['release_id'], 'R1')
        self.assertEqual(loaded['progress']['sheets'], [
            {'sheet_id': 'S1', 'feed_index': 1, 'state': 'registered', 'ejected': []},
            {'sheet_id': 'S2', 'feed_index': 2, 'state': 'registered', 'ejected': []},
        ])
        self.assertEqual(self.get('/jobs/J1'), loaded)
        self.clamp()
        self.cut()
        self.assertEqual(self.advance('C1', 'art')['sheet_id'], 'S1')
        unchanged = self.get('/jobs/J1')['progress']['sheets'][1]
        self.assertEqual(unchanged, loaded['progress']['sheets'][1])

    def test_reused_sheet_rejects_the_entire_new_job(self):
        self.release()
        original = self.load()
        refused = self.post('/jobs', {'job_id': 'J2', 'release_id': 'R1', 'sheets': ['S2', 'S1']}, 409)
        self.assertEqual(refused['error'], 'sheet_already_registered')
        self.assertEqual(refused['details'], {'sheet_id': 'S1'})
        self.get('/jobs/J2', 404)
        self.assertEqual(self.get('/jobs/J1'), original)
        duplicate = self.post('/jobs', {'job_id': 'J2', 'release_id': 'R1', 'sheets': ['S2', 'S2']}, 409)
        self.assertEqual(duplicate['error'], 'duplicate_sheet_in_job')
        self.get('/jobs/J2', 404)
        self.assertEqual(self.load('J2', sheets=('S2',))['feed']['sheets'], ['S2'])

    def test_partial_outlets_and_progress_count_only_actual_commits(self):
        self.release()
        self.load(sheets=('S1', 'S2'))
        self.clamp()
        initial = self.cut()
        self.assertEqual(initial['state'], 'split')
        self.assertEqual(initial['pieces'], {kind: {'state': 'pending', 'evidence': None} for kind in ('art', 'card')})
        progress = self.get('/jobs/J1')['progress']
        self.assertEqual((progress['registered'], progress['waiting'], progress['in_cut'], progress['complete']), (2, 1, 1, 0))
        self.assertEqual(progress['outlet_counts'], {'art': 0, 'card': 0})

        art = self.advance('C1', 'art')
        partial = self.get('/cuts/C1')
        self.assertEqual(partial['pieces']['art'], {'state': 'ejected', 'evidence': art})
        self.assertEqual(partial['pieces']['card'], {'state': 'pending', 'evidence': None})
        self.assertEqual((art['position'], art['sequence']), ('art-tray', 1))
        progress = self.get('/jobs/J1')['progress']
        self.assertEqual(progress['complete'], 0)
        self.assertEqual(progress['outlet_counts'], {'art': 1, 'card': 0})
        self.assertEqual([row['ejected'] for row in progress['sheets']], [['art'], []])

        card = self.advance('C1', 'card')
        self.assertEqual((card['position'], card['sequence']), ('card-tray', 1))
        progress = self.get('/jobs/J1')['progress']
        self.assertEqual((progress['waiting'], progress['in_cut'], progress['complete']), (1, 0, 1))
        self.assertEqual(progress['outlet_counts'], {'art': 1, 'card': 1})
        self.assertEqual([row['state'] for row in progress['sheets']], ['complete', 'registered'])

    def test_wrong_job_does_not_cut_a_clamped_sheet(self):
        self.release()
        self.load()
        self.load('J2', sheets=('S2',))
        self.clamp()
        error = self.cut('C-wrong', 'J2', 'S1', 409)
        self.assertEqual(error['error'], 'sheet_belongs_to_another_job')
        self.get('/cuts/C-wrong', 404)
        self.assertEqual(self.post('/fixture/advance', {'action_id': 'C-wrong', 'kind': 'art'}, 404)['error'], 'unknown_cut')
        for job in ('J1', 'J2'):
            progress = self.get(f'/jobs/{job}')['progress']
            self.assertEqual((progress['waiting'], progress['in_cut'], progress['complete']), (1, 0, 0))
            self.assertEqual(progress['outlet_counts'], {'art': 0, 'card': 0})
        self.cut()
        self.assertEqual(self.advance('C1', 'art')['occurrence_id'], 'art-1')

    def test_clamp_and_action_conflicts_preserve_actual_state(self):
        self.release()
        self.load(sheets=('S1', 'S2'))
        self.assertEqual(self.cut(expected=409)['error'], 'sheet_not_clamped')
        self.get('/cuts/C1', 404)
        self.clamp(cut={'axis': 'x', 'position': 99})
        self.assertEqual(self.cut(expected=409)['error'], 'clamp_line_mismatch')
        self.get('/cuts/C1', 404)
        busy = self.post('/fixture/clamps', {
            'job_id': 'J1', 'sheet_id': 'S2', 'slot': 'L1', 'cut': {'axis': 'x', 'position': 100},
        }, 409)
        self.assertEqual(busy['error'], 'clamp_slot_in_use')
        self.clamp()
        self.cut()
        first = self.advance('C1', 'art')
        self.clamp('J1', 'S2')
        self.assertEqual(self.cut('C1', 'J1', 'S2', 409)['error'], 'cut_id_conflict')
        self.assertEqual(self.cut('new-id', 'J1', 'S1', 409)['error'], 'sheet_already_cut')
        self.get('/cuts/new-id', 404)
        self.assertEqual(self.get('/jobs/J1')['progress']['sheets'][1]['state'], 'registered')
        self.assertEqual(self.get('/cuts/C1')['pieces']['art']['evidence'], first)
        self.cut('C2', 'J1', 'S2')
        self.assertEqual(self.advance('C2', 'art')['sequence'], 2)

    def test_status_reads_and_action_replays_do_not_advance_outlets(self):
        self.start_single()
        initial = self.get('/cuts/C1')
        self.assertEqual(self.get('/cuts/C1'), initial)
        self.assertEqual(self.cut(), initial)
        self.assertEqual(self.get('/cuts/no-action', 404)['error'], 'unknown_cut')
        self.assertTrue(all(piece['evidence'] is None for piece in initial['pieces'].values()))
        art = self.advance('C1', 'art')
        partial = self.get('/cuts/C1')
        self.assertEqual(self.get('/cuts/C1'), partial)
        self.assertEqual(self.cut(), partial)
        self.assertEqual(self.advance('C1', 'art'), art)
        self.assertEqual(self.get('/cuts/C1')['pieces']['card']['evidence'], None)
        self.assertEqual(self.advance('C1', 'card')['occurrence_id'], 'card-1')
