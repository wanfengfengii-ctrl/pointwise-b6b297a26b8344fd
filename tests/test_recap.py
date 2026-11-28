import unittest

from protocol import ApiError
from tests import classroom, stage_pair_and_single, trace


class TestRecap(unittest.TestCase):
    def test_missing_terminal(self):
        with classroom() as room:
            room.start()
            for role in ('A', 'B'):
                room.stage(role, 10)
                room.send(role, [10])
            self.assertEqual(trace(room.read()), [[1, 'pair', [['a10', 10], ['b10', 10]]]])
            room.end('A', 10)
            room.send('A', ending=True)
            waiting = room.finish()
            self.assertEqual(waiting['state'], 'waiting')
            self.assertNotIn('recap_id', waiting)
            self.assertEqual(waiting['coverage']['stations'],
                             {'B': {'station_id': 'beta', 'terminal_beat': None, 'missing': None}})
            with self.assertRaisesRegex(ApiError, '^recap_unknown$'):
                room.finish('get')
            room.end('B', 10)
            room.send('B', ending=True)
            result = room.finish()
            self.assertEqual(result['recap_id'], 'C')
            self.assertEqual(result['totals'], {'pair': 1, 'single': 0})

    def test_reopen_recap(self):
        with classroom(process_coach=True) as room:
            submitted = stage_pair_and_single(room)
            read = room.read()
            expected = [[1, 'pair', [['a10', 10], ['b10', 10]]], [2, 'single', [['a11', 11]]]]
            self.assertEqual(trace(read), expected)
            closed = room.finish()
            self.assertEqual(room.finish('get'), closed)
            room.reopen()
            self.assertEqual(room.finish('get'), closed)
            self.assertEqual(room.finish(), closed)
            for envelope in submitted.values():
                self.assertEqual(room.coach('/deliver', **envelope), envelope)
            self.assertEqual(room.read(), read)
            self.assertEqual(trace(closed), expected)
            self.assertEqual(closed['totals'], {'pair': 1, 'single': 1})
            with self.assertRaisesRegex(ApiError, '^recap_replay_conflict$'):
                room.finish(round_id='another')
            with self.assertRaisesRegex(ApiError, '^round_closed$'):
                room.finish(recap='another')

    def test_terminal_gap(self):
        with classroom() as room:
            room.start()
            room.stage('A', 10)
            room.end('A', 10)
            room.advance('B', 10)
            room.stage('B', 11)
            room.end('B', 11)
            room.send('A', [10], ending=True)
            room.send('B', [10], ending=True)
            waiting = room.finish()
            self.assertEqual(waiting['state'], 'waiting')
            self.assertEqual(waiting['coverage']['stations']['B']['missing'], [[11, 11]])
            self.assertEqual(trace(room.read()), [])
            with self.assertRaisesRegex(ApiError, '^recap_unknown$'):
                room.finish('get')
            room.send('B', [11])
            self.assertEqual(trace(room.read()), [[1, 'pair', [['a10', 10], ['b11', 11]]]])
            self.assertEqual(room.finish()['totals'], {'pair': 1, 'single': 0})

    def test_unissued(self):
        with classroom() as room:
            stage_pair_and_single(room)
            pending = room.finish()
            self.assertEqual(pending['state'], 'waiting')
            self.assertEqual(pending['coverage']['stations'], {})
            self.assertEqual(pending['coverage']['unissued'], [['alpha', 'a10'], ['alpha', 'a11'], ['beta', 'b10']])
            with self.assertRaisesRegex(ApiError, '^recap_unknown$'):
                room.finish('get')
            result = room.read()
            self.assertEqual(result['state'], 'complete')
            self.assertEqual(room.finish()['cues'], result['cues'])
