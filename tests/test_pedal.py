import unittest

from protocol import ApiError
from tests import classroom


class TestPedal(unittest.TestCase):
    def test_closed_beat(self):
        with classroom() as room:
            room.start()
            advance = room.advance('A', 11)
            before = room.select('A', '/collect', [11])
            self.assertEqual(before['facts'], [{'beat': 11, 'kind': 'empty', 'receipt': advance}])
            with self.assertRaisesRegex(ApiError, '^beat_passed$'):
                room.press('A', 11)
            self.assertEqual(room.select('A', '/collect', [11]), before)
            self.assertEqual(room.advance('A', 11), advance)

    def test_receipt_replay(self):
        with classroom() as room:
            room.start()
            room.advance('A', 10)
            original = room.press('A', 11)
            room.advance('A', 11)
            self.assertEqual(room.press('A', 11), original)
            with self.assertRaisesRegex(ApiError, '^beat_passed$'):
                room.act('A', 'press', 11, 'another')
            with self.assertRaisesRegex(ApiError, '^receipt_replay_conflict$'):
                room.act('A', 'press', 12, original['request_id'])
            self.assertEqual(room.select('A', '/collect', [11])['facts'],
                             [{'beat': 11, 'kind': 'press', 'receipt': original}])

    def test_terminal_freezes_and_preserves_original_receipts(self):
        with classroom() as room:
            room.start()
            press = room.press('A', 12)
            with self.assertRaisesRegex(ApiError, '^terminal_before_press$'):
                room.end('A', 11)
            ending = room.end('A', 12)
            self.assertEqual(ending['from_beat'], 10)
            self.assertEqual(room.end('A', 12), ending)
            self.assertEqual(room.press('A', 12), press)
            with self.assertRaisesRegex(ApiError, '^station_ended$'):
                room.press('A', 13)
            with self.assertRaisesRegex(ApiError, '^receipt_replay_conflict$'):
                room.act('A', 'terminal', 13, ending['request_id'])

    def test_bool_is_not_a_beat(self):
        with classroom() as room:
            room.start()
            with self.assertRaisesRegex(ApiError, '^invalid_integer$'):
                room.act('A', 'press', True, 'bool')
            self.assertIsNone(room.station('A', '/position', round_id='R', station_id='alpha')['passed_beat'])
