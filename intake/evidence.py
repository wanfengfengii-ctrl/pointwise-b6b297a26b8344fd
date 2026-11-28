from dataclasses import dataclass

from intake.ambiguous import accept_ambiguous, check_fact_vs_declaration, load_ambiguous
from intake.endings import get_ending, record_ending
from intake.enrollment import require_enrolled_station
from intake.overlaps import check_press_identity, compare_overlap, remember_receipt
from protocol import ApiError, arguments, identifier, integer, transaction


SCHEMA = '''
CREATE TABLE IF NOT EXISTS received_beats (
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    station_id TEXT NOT NULL,
    beat TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('empty','pending_press','press')),
    event_id TEXT,
    receipt TEXT,
    PRIMARY KEY (round_id, station_id, beat),
    UNIQUE (round_id, station_id, event_id)
);
'''


@dataclass(frozen=True)
class BeatEvidence:
    station_id: str
    beat: int
    kind: str
    event_id: str | None = None


def _verify_receipt(receipt, snapshot, station_id):
    arguments(receipt, ('round_id', 'station_id', 'action', 'beat', 'request_id', 'from_beat'))
    if (receipt['round_id'], receipt['station_id']) != (snapshot.round_id, station_id):
        raise ApiError(409, 'receipt_origin_mismatch')
    identifier(receipt['request_id'])
    endpoint = integer(receipt['beat'])
    first = receipt['from_beat']
    action = receipt['action']
    if action not in ('press', 'advance', 'terminal') or endpoint < snapshot.start_beat:
        raise ApiError(409, 'invalid_receipt')
    if first is not None and not snapshot.start_beat <= integer(first) <= endpoint:
        raise ApiError(409, 'invalid_receipt')
    if (action == 'press' and first is not None) or (action == 'advance' and first is None):
        raise ApiError(409, 'invalid_receipt')
    return receipt


def _accept_fact(db, snapshot, station_id, fact):
    arguments(fact, ('beat', 'kind'), ('receipt', 'event_id'))
    beat = integer(fact['beat'])
    kind = fact['kind']
    round_id = snapshot.round_id
    ending = get_ending(db, round_id, station_id)
    if beat < snapshot.start_beat or (ending is not None and beat > ending):
        raise ApiError(409, 'fact_outside_round')
    event_id = None
    proof_text = None
    if kind == 'pending_press':
        arguments(fact, ('beat', 'kind', 'event_id'))
        event_id = identifier(fact['event_id'])
    elif kind in ('empty', 'press'):
        arguments(fact, ('beat', 'kind', 'receipt'))
        receipt = _verify_receipt(fact['receipt'], snapshot, station_id)
        action = receipt['action']
        if ending is not None and receipt['beat'] > ending:
            raise ApiError(409, 'fact_outside_round')
        if kind == 'press':
            if action != 'press' or receipt['beat'] != beat:
                raise ApiError(409, 'invalid_press_proof')
            event_id = receipt['request_id']
        else:
            first = receipt['from_beat']
            if action not in ('advance', 'terminal') or first is None or not first <= beat <= receipt['beat']:
                raise ApiError(409, 'invalid_empty_proof')
        proof_text = remember_receipt(db, receipt)
        if action == 'terminal':
            record_ending(db, round_id, station_id, receipt)
    else:
        raise ApiError(400, 'invalid_fact_kind')
    if event_id is not None:
        check_press_identity(db, round_id, station_id, beat, event_id)
    key = (round_id, station_id, str(beat))
    previous = db.execute('''
        SELECT kind, event_id, receipt FROM received_beats WHERE round_id = ? AND station_id = ? AND beat = ?
    ''', key).fetchone()
    incoming = (kind, event_id, proof_text)
    change = compare_overlap(previous, incoming)
    if change == 'insert':
        db.execute('INSERT INTO received_beats VALUES (?, ?, ?, ?, ?, ?)', (*key, *incoming))
    elif change == 'promote':
        db.execute('''
            UPDATE received_beats SET kind = ?, event_id = ?, receipt = ?
            WHERE round_id = ? AND station_id = ? AND beat = ?
        ''', (*incoming, *key))


def deliver(db, round_id, station_id, facts, ending=None, ambiguous=None):
    if not isinstance(facts, list):
        raise ApiError(400, 'expected_facts')
    with transaction(db):
        snapshot, role = require_enrolled_station(db, round_id, station_id)
        declaration = resolution = None
        if ambiguous is not None:
            declaration, resolution = accept_ambiguous(db, snapshot, role, station_id, ambiguous)
        else:
            stored = load_ambiguous(db, round_id, station_id)
            if stored is not None:
                declaration, resolution = stored['declaration'], stored['resolution']
        if ending is not None:
            receipt = _verify_receipt(ending, snapshot, station_id)
            if receipt['action'] != 'terminal':
                raise ApiError(409, 'invalid_terminal_proof')
            remember_receipt(db, receipt)
            record_ending(db, round_id, station_id, receipt)
        for fact in facts:
            if declaration is not None:
                check_fact_vs_declaration(fact, declaration, resolution)
            _accept_fact(db, snapshot, station_id, fact)
        if declaration is not None:
            terminal = get_ending(db, round_id, station_id)
            if terminal is not None and terminal < declaration['beats'][1]:
                raise ApiError(409, 'ambiguous_terminal_conflict')
        result = {'round_id': round_id, 'station_id': station_id, 'facts': facts, 'ending': ending}
        if ambiguous is not None:
            result['ambiguous'] = ambiguous
        return result


def get_beat_evidence(db, snapshot, station_id, beat):
    round_id = snapshot.round_id
    ending = get_ending(db, round_id, station_id)
    if beat < snapshot.start_beat or (ending is not None and beat > ending):
        return BeatEvidence(station_id, beat, 'outside')
    row = db.execute('''
        SELECT kind, event_id FROM received_beats WHERE round_id = ? AND station_id = ? AND beat = ?
    ''', (round_id, station_id, str(beat))).fetchone()
    if row is None:
        return BeatEvidence(station_id, beat, 'unknown')
    return BeatEvidence(station_id, beat, *row)


def confirmed_presses(db, round_id):
    rows = db.execute('''
        SELECT station_id, beat, event_id FROM received_beats WHERE round_id = ? AND kind = 'press'
    ''', (round_id,))
    return [BeatEvidence(station, int(beat), 'press', event_id) for station, beat, event_id in rows]


def missing_beats(db, snapshot, station_id, first, last):
    first = max(first, snapshot.start_beat)
    ending = get_ending(db, snapshot.round_id, station_id)
    if ending is not None:
        last = min(ending, last)
    if first > last:
        return []
    rows = db.execute('''
        SELECT beat FROM received_beats WHERE round_id = ? AND station_id = ? AND kind IN ('press', 'empty')
    ''', (snapshot.round_id, station_id))
    covered = sorted(int(beat) for (beat,) in rows)
    gaps = []
    for beat in covered:
        if beat < first:
            continue
        if beat > last:
            break
        if beat > first:
            gaps.append([first, beat - 1])
        first = beat + 1
    if first <= last:
        gaps.append([first, last])
    return gaps
