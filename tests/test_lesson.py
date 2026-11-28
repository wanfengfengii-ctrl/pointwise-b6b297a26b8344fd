import unittest

from protocol import ApiError
from tests import STATIONS, classroom


class TestLesson(unittest.TestCase):
    def test_two_stations_start(self):
        with classroom() as room:
            snapshot = room.start()
            self.assertEqual(snapshot, {'round_id': 'R', 'program_id': 'P', 'start_beat': 10,
                                        'stations': STATIONS})
            for role, station in STATIONS.items():
                position = room.station(role, '/position', round_id='R', station_id=station)
                self.assertEqual(position, {'round_id': 'R', 'station_id': station, 'start_beat': 10,
                                            'passed_beat': None, 'terminal_beat': None})

    def test_missing_station(self):
        with classroom() as room:
            room.setup()
            room.ready('A')
            with self.assertRaisesRegex(ApiError, '^stations_not_ready$'):
                room.coach('/start', program_id='P', round_id='R', start_beat=10)
            with self.assertRaisesRegex(ApiError, '^round_unknown$'):
                room.read()
            for role, station in STATIONS.items():
                with self.assertRaisesRegex(ApiError, '^session_unknown$'):
                    room.station(role, '/position', round_id='R', station_id=station)

    def test_start_replay(self):
        with classroom() as room:
            snapshot = room.start(-1)
            original = room.press('A', -1)
            room.advance('A', -1)
            room.prepare('bind', role='A', station_id='replacement')
            self.assertEqual(room.coach('/start', program_id='P', round_id='R', start_beat=-1), snapshot)
            with self.assertRaisesRegex(ApiError, '^round_replay_conflict$'):
                room.coach('/start', program_id='P', round_id='R', start_beat=0)
            for role, station in STATIONS.items():
                room.station(role, '/attach', **snapshot)
                position = room.station(role, '/position', round_id='R', station_id=station)
                self.assertEqual(position['start_beat'], -1)
                self.assertEqual(position['passed_beat'], -1 if role == 'A' else None)
            with self.assertRaisesRegex(ApiError, '^round_replay_conflict$'):
                room.station('A', '/attach', **(snapshot | {'start_beat': 0}))
            self.assertEqual(room.press('A', -1), original)

    def test_wrong_ready_identity(self):
        with classroom() as room:
            room.setup()
            ready = room.ready('A')
            with self.assertRaisesRegex(ApiError, '^station_mismatch$'):
                room.prepare('ready', role='B', station_id=STATIONS['A'])
            self.assertEqual(room.prepare('status'), ready)
            self.assertTrue(ready['stations']['A']['ready'])
            self.assertFalse(ready['stations']['B']['ready'])
