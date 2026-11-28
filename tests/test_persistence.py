import unittest

from tests import classroom, stage_pair_and_single, trace


class TestPersistence(unittest.TestCase):
    def test_reinitialize(self):
        with classroom() as room:
            stage_pair_and_single(room)
            room.read()
            closed = room.finish()
            revised = room.prepare('save', title='用户改过的慢拍手语练习')
            room.reopen()
            self.assertEqual(room.prepare('status'), revised)
            self.assertEqual(revised['program']['title'], '用户改过的慢拍手语练习')
            reopened = room.finish('get')
            self.assertEqual(reopened, closed)
            self.assertEqual(trace(reopened), [[1, 'pair', [['a10', 10], ['b10', 10]]],
                                               [2, 'single', [['a11', 11]]]])
            self.assertEqual(reopened['totals'], {'pair': 1, 'single': 1})

    def test_reopen_station_before_delivery(self):
        with classroom() as room:
            room.start()
            room.stage('A', 10)
            room.advance('B', 11)
            room.stage('B', 12)
            a_before = room.select('A', '/collect', [10])
            b_before = room.select('B', '/collect', [10, 11, 12])
            room.reopen()
            self.assertEqual(room.send('A', [10]), a_before)
            self.assertEqual(room.send('B', [10, 11, 12]), b_before)
            self.assertEqual(trace(room.read()), [[1, 'pair', [['a10', 10], ['b12', 12]]]])
