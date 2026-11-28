import json

from lesson.rounds import AMBIGUOUS_BEAT
from pedal.session import load_session
from protocol import ApiError, encode, identifier, integer, transaction


SCHEMA = '''
CREATE TABLE IF NOT EXISTS ambiguous_declarations (
    round_id TEXT PRIMARY KEY REFERENCES sessions(round_id),
    request_id TEXT NOT NULL,
    first_beat TEXT NOT NULL,
    second_beat TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ambiguous_resolutions (
    round_id TEXT PRIMARY KEY REFERENCES sessions(round_id),
    request_id TEXT NOT NULL,
    beat TEXT NOT NULL
);
'''


def _find_receipt(db, round_id, request_id):
    row = db.execute('SELECT content FROM beat_receipts WHERE round_id = ? AND request_id = ?',
                     (round_id, request_id)).fetchone()
    return None if row is None else json.loads(row[0])


def _store_receipt(db, round_id, request_id, content):
    db.execute('INSERT INTO beat_receipts VALUES (?, ?, ?)', (round_id, request_id, encode(content)))


def load_declaration(db, round_id, station_id):
    row = db.execute('''
        SELECT request_id, first_beat, second_beat FROM ambiguous_declarations WHERE round_id = ?
    ''', (round_id,)).fetchone()
    if row is None:
        return None
    request_id, first, second = row
    return {'round_id': round_id, 'station_id': station_id, 'action': 'register',
            'request_id': request_id, 'beats': [int(first), int(second)]}


def load_resolution(db, round_id, station_id):
    row = db.execute('SELECT request_id, beat FROM ambiguous_resolutions WHERE round_id = ?',
                     (round_id,)).fetchone()
    if row is None:
        return None
    request_id, beat = row
    declaration = load_declaration(db, round_id, station_id)
    return {'round_id': round_id, 'station_id': station_id, 'action': 'resolve',
            'request_id': request_id, 'event_id': declaration['request_id'],
            'beat': int(beat), 'declaration': declaration}


def _beat_pair(beats):
    if not isinstance(beats, list) or len(beats) != 2:
        raise ApiError(400, 'invalid_beats')
    first, second = (integer(beat) for beat in beats)
    if not first < second:
        raise ApiError(400, 'invalid_beats')
    return [first, second]


def _register(db, session, request_id, beats):
    if session.terminal_beat is not None:
        raise ApiError(409, 'station_ended')
    if load_declaration(db, session.round_id, session.station_id) is not None:
        raise ApiError(409, 'declaration_exists')
    first, second = beats
    if first < session.start_beat:
        raise ApiError(409, 'candidate_before_start')
    if session.passed_beat is not None and first <= session.passed_beat:
        raise ApiError(409, 'beat_passed')
    if session.last_press is not None and first <= session.last_press:
        raise ApiError(409, 'press_out_of_order')
    declaration = {'round_id': session.round_id, 'station_id': session.station_id,
                   'action': 'register', 'request_id': request_id, 'beats': [first, second]}
    _store_receipt(db, session.round_id, request_id, declaration)
    db.execute('INSERT INTO ambiguous_declarations VALUES (?, ?, ?, ?)',
               (session.round_id, request_id, str(first), str(second)))
    return declaration


def _resolve(db, session, request_id, event_id, beat):
    if session.terminal_beat is None:
        raise ApiError(409, 'terminal_unconfirmed')
    declaration = load_declaration(db, session.round_id, session.station_id)
    if declaration is None:
        raise ApiError(409, 'declaration_unknown')
    if event_id != declaration['request_id']:
        raise ApiError(409, 'declaration_mismatch')
    if beat not in declaration['beats']:
        raise ApiError(409, 'beat_not_candidate')
    if load_resolution(db, session.round_id, session.station_id) is not None:
        raise ApiError(409, 'resolution_exists')
    resolution = {'round_id': session.round_id, 'station_id': session.station_id,
                  'action': 'resolve', 'request_id': request_id, 'event_id': event_id,
                  'beat': beat, 'declaration': declaration}
    _store_receipt(db, session.round_id, request_id, resolution)
    db.execute('INSERT INTO ambiguous_resolutions VALUES (?, ?, ?)',
               (session.round_id, request_id, str(beat)))
    return resolution


def ambiguous(db, round_id, station_id, action, request_id, beats=None, event_id=None, beat=None):
    identifier(request_id)
    if action == 'register':
        if beats is None or event_id is not None or beat is not None:
            raise ApiError(400, 'invalid_fields')
        beats = _beat_pair(beats)
    elif action == 'resolve':
        if beats is not None or event_id is None or beat is None:
            raise ApiError(400, 'invalid_fields')
        identifier(event_id)
        integer(beat)
    else:
        raise ApiError(400, 'invalid_action')
    with transaction(db):
        session = load_session(db, round_id, station_id)
        if session.mode != AMBIGUOUS_BEAT or session.role != 'B':
            raise ApiError(409, 'ambiguous_not_allowed')
        previous = _find_receipt(db, round_id, request_id)
        if previous is not None:
            if previous.get('action') != action:
                raise ApiError(409, 'receipt_replay_conflict')
            same = (previous.get('beats') == beats if action == 'register'
                    else previous.get('event_id') == event_id and previous.get('beat') == beat)
            if not same:
                raise ApiError(409, 'receipt_replay_conflict')
            return previous
        if action == 'register':
            return _register(db, session, request_id, beats)
        return _resolve(db, session, request_id, event_id, beat)
