import json
import unittest

from protocol import ApiError
from tests import classroom, load_example, replay, trace


NORMAL = [[1, 'pair', [['a10', 10], ['b10', 10]]], [2, 'single', [['a11', 11]]]]
DELAYED = [[1, 'pair', [['a10', 10], ['b11', 11]]], [2, 'single', [['b12', 12]]]]
EMPTY = [[1, 'pair', [['a10', 10], ['b12', 12]]]]


def report(case_id, source, expected, actual, downstream_expected, downstream_actual, code_paths):
    value = {'case_id': case_id, 'input': source, 'expected': expected, 'actual': actual,
             'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
             'code_paths': code_paths,
             'oracle': '手排最早未用踩踏，查对台两拍窗，再按实际提示逐条手数类型'}
    print('POINTWISE_SCENARIO ' + json.dumps(value, ensure_ascii=True, sort_keys=True))


def check_example(assertions, case_id, source, expected_reads, expected_cues, totals):
    reads, closed = replay(source)
    actual_reads = [{'state': result['state'], 'cues': trace(result)} for result in reads]
    downstream = {'state': closed['state'], 'cues': trace(closed), 'totals': closed['totals']}
    downstream_expected = {'state': 'closed', 'cues': expected_cues, 'totals': totals}
    assertions.assertEqual(actual_reads, expected_reads)
    assertions.assertEqual(downstream, downstream_expected)
    report(case_id, source, expected_reads, actual_reads, downstream_expected, downstream,
           ['pedal/delivery.py', 'intake/evidence.py', 'cues/eligibility.py', 'cues/issue.py', 'recap/close.py'])


class TestPractice(unittest.TestCase):
    def test_normal_pair(self):
        check_example(self, 'v4', load_example('normal.json'),
                      [{'state': 'waiting', 'cues': NORMAL[:1]}, {'state': 'complete', 'cues': NORMAL}],
                      NORMAL, {'pair': 1, 'single': 1})

    def test_delayed_earlier_press(self):
        check_example(self, 'v5', load_example('reordered.json')['delayed'],
                      [{'state': 'waiting', 'cues': []}, {'state': 'waiting', 'cues': DELAYED[:1]},
                       {'state': 'complete', 'cues': DELAYED}], DELAYED, {'pair': 1, 'single': 1})

    def test_proven_empty_beats(self):
        with classroom() as room:
            room.start()
            room.stage('A', 10)
            room.advance('B', 11)
            room.stage('B', 12)
            room.send('A', [10])
            room.send('B', [10, 11, 12])
            result = room.read()
            self.assertEqual(trace(result), EMPTY)
            self.assertEqual(result['next_sequence'], 2)
            position = room.station('A', '/position', round_id='R', station_id='alpha')
            self.assertEqual(position['passed_beat'], 10)
            self.assertIsNone(position['terminal_beat'])

    def test_empty_delivery(self):
        check_example(self, 'v6.empty_delivery', load_example('reordered.json')['empty'],
                      [{'state': 'waiting', 'cues': []}, {'state': 'waiting', 'cues': EMPTY},
                       {'state': 'complete', 'cues': EMPTY}], EMPTY, {'pair': 1, 'single': 0})

    def test_overlap(self):
        with classroom() as room:
            room.start()
            room.stage('A', 10)
            room.stage('B', 10)
            room.send('A', [10])
            received = room.send('B', [10])
            self.assertEqual(room.send('B', [10]), received)
            receipt = received['facts'][0]['receipt'] | {'request_id': 'other'}
            with self.assertRaisesRegex(ApiError, '^fact_conflict$'):
                room.coach('/deliver', **(received | {'facts': [{'beat': 10, 'kind': 'press', 'receipt': receipt}]}))
            with self.assertRaisesRegex(ApiError, '^station_mismatch$'):
                room.coach('/deliver', **(received | {'station_id': 'unbound'}))
            self.assertEqual(trace(room.read()), NORMAL[:1])
            self.assertEqual(room.send('B', [10]), received)


def main():
    names = ('test_normal_pair', 'test_delayed_earlier_press', 'test_empty_delivery')
    suite = unittest.TestSuite(TestPractice(name) for name in names)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
