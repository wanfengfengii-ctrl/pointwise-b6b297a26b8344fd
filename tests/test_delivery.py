import unittest

from protocol import ApiError
from tests import classroom, trace


class TestDelivery(unittest.TestCase):
    def test_notice_remains_pending_until_original_receipt(self):
        with classroom() as room:
            room.start()
            room.stage('A', 10)
            room.advance('B', 10)
            room.stage('B', 11)
            room.stage('B', 12)
            room.send('A', [10])
            notice = room.send('B', [10, 12], notices=[11])
            self.assertEqual(notice['facts'][-1], {'beat': 11, 'kind': 'pending_press', 'event_id': 'b11'})
            self.assertEqual(trace(room.read()), [])
            room.send('B', [11])
            self.assertEqual(trace(room.read()), [[1, 'pair', [['a10', 10], ['b11', 11]]]])
            self.assertEqual(room.coach('/deliver', **notice), notice)
            self.assertEqual(room.read()['next_sequence'], 2)

    def test_conflict_rolls_back_the_entire_delivery(self):
        with classroom() as room:
            room.start()
            room.stage('A', 10)
            room.stage('B', 10)
            room.stage('B', 11)
            room.send('B', [11])
            envelope = room.select('B', '/collect', [10, 11])
            good, second = envelope['facts']
            bad = second | {'receipt': second['receipt'] | {'request_id': 'substitute'}}
            with self.assertRaisesRegex(ApiError, '^fact_conflict$'):
                room.coach('/deliver', **(envelope | {'facts': [good, bad]}))
            room.send('A', [10])
            self.assertEqual(trace(room.read()), [])
            room.send('B', [10])
            self.assertEqual(trace(room.read()), [[1, 'pair', [['a10', 10], ['b10', 10]]]])
            with self.assertRaisesRegex(ApiError, '^round_unknown$'):
                room.coach('/deliver', **(envelope | {'round_id': 'wrong'}))

    def test_verified_ending_excludes_future_positions(self):
        with classroom() as room:
            room.start()
            room.stage('A', 10)
            room.end('A', 10)
            room.end('B', 10)
            room.send('A', [10], ending=True)
            room.send('B', ending=True)
            self.assertEqual(trace(room.read()), [])
            proof = {'round_id': 'R', 'station_id': 'beta', 'action': 'press',
                     'beat': 11, 'request_id': 'b11', 'from_beat': None}
            with self.assertRaisesRegex(ApiError, '^fact_outside_round$'):
                room.coach('/deliver', round_id='R', station_id='beta',
                           facts=[{'beat': 11, 'kind': 'press', 'receipt': proof}])
            room.send('B', [10])
            self.assertEqual(trace(room.read()), [[1, 'single', [['a10', 10]]]])
            self.assertEqual(room.finish()['totals'], {'pair': 0, 'single': 1})
