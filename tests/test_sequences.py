from concurrent.futures import ThreadPoolExecutor
import unittest

from protocol import ApiError
from tests import classroom, trace


FIRST = [1, 'pair', [['a10', 10], ['b11', 11]]]


class TestSequences(unittest.TestCase):
    def test_no_overtake(self):
        with classroom() as room:
            room.start()
            room.stage('A', 10)
            room.advance('A', 13)
            room.stage('A', 14)
            room.advance('B', 10)
            room.stage('B', 11)
            room.stage('B', 12)
            room.advance('B', 13)
            room.stage('B', 14)
            room.send('A', [10, 14])
            room.send('B', [10, 12, 14])
            pending = room.read(from_sequence=2)
            self.assertEqual((pending['state'], pending['next_sequence'], trace(pending)), ('waiting', 1, []))
            room.send('B', [11])
            self.assertEqual(trace(room.read()), [FIRST])
            room.send('A', [11, 12, 13])
            room.send('B', [13])
            self.assertEqual(trace(room.read()), [FIRST, [2, 'pair', [['b12', 12], ['a14', 14]]]])
            for role in ('A', 'B'):
                room.end(role, 14)
                room.send(role, ending=True)
            self.assertEqual(trace(room.read(from_sequence=3)), [[3, 'single', [['b14', 14]]]])

    def test_consume_pair(self):
        with classroom() as room:
            room.start()
            room.stage('A', 10)
            room.stage('A', 11)
            room.advance('B', 10)
            room.stage('B', 11)
            room.stage('B', 12)
            room.send('A', [10])
            room.send('B', [10, 11])
            self.assertEqual(trace(room.read()), [FIRST])
            room.send('A', [11])
            room.send('B', [12])
            second = [2, 'pair', [['a11', 11], ['b12', 12]]]
            self.assertEqual(trace(room.read(from_sequence=2)), [second])
            self.assertEqual(trace(room.read()), [FIRST, second])

    def test_longest_prefix(self):
        with classroom() as room:
            room.start()
            for role in ('A', 'B'):
                room.stage(role, 10)
                room.stage(role, 11)
                room.send(role, [11, 10])
            with self.assertRaisesRegex(ApiError, '^invalid_sequence$'):
                room.read(from_sequence=0)
            after = room.read(from_sequence=3)
            self.assertEqual((after['next_sequence'], trace(after)), (3, []))
            result = room.read()
            self.assertEqual(trace(result), [[1, 'pair', [['a10', 10], ['b10', 10]]],
                                             [2, 'pair', [['a11', 11], ['b11', 11]]]])

    def test_window_boundary(self):
        for partner, expected in [(12, [[1, 'pair', [['a10', 10], ['b12', 12]]]]),
                                  (13, [[1, 'single', [['a10', 10]]]])]:
            with self.subTest(partner=partner), classroom() as room:
                room.start()
                room.stage('A', 10)
                room.advance('B', partner - 1)
                room.stage('B', partner)
                room.send('A', [10])
                room.send('B', range(10, partner + 1))
                self.assertEqual(trace(room.read()), expected)

    def test_beta_at_same_beat_waits_for_alpha(self):
        with classroom() as room:
            room.start()
            room.stage('B', 10)
            room.send('B', [10])
            self.assertEqual(trace(room.read()), [])
            room.stage('A', 10)
            room.send('A', [10])
            cue, = room.read()['cues']
            self.assertEqual([member['role'] for member in cue['members']], ['A', 'B'])

    def test_parallel_read_keeps_one_sequence(self):
        with classroom() as room:
            room.start()
            for role in ('A', 'B'):
                room.stage(role, 10)
                room.send(role, [10])
            with ThreadPoolExecutor(max_workers=4) as executor:
                results = list(executor.map(lambda _: room.read(), range(4)))
            expected = [[1, 'pair', [['a10', 10], ['b10', 10]]]]
            for result in results:
                self.assertEqual(trace(result), expected)
                self.assertEqual(result['next_sequence'], 2)
