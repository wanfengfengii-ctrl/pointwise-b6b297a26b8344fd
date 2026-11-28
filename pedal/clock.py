from pedal.presses import read_presses
from pedal.session import load_session
from protocol import ApiError, transaction


SCHEMA = '''
CREATE TABLE IF NOT EXISTS passed_spans (
    round_id TEXT NOT NULL REFERENCES sessions(round_id),
    request_id TEXT NOT NULL,
    first_beat TEXT NOT NULL,
    last_beat TEXT NOT NULL,
    PRIMARY KEY (round_id, request_id)
);
'''


def _pass_through(db, session, beat, request_id):
    first = session.first_unpassed
    db.execute('INSERT INTO passed_spans VALUES (?, ?, ?, ?)',
               (session.round_id, request_id, str(first), str(beat)))
    db.execute('UPDATE sessions SET passed_beat = ? WHERE round_id = ?',
               (str(beat), session.round_id))
    return first


def advance_beat(db, session, beat, request_id):
    if session.terminal_beat is not None:
        raise ApiError(409, 'station_ended')
    if beat < session.first_unpassed:
        raise ApiError(409, 'beat_passed')
    return _pass_through(db, session, beat, request_id)


def record_terminal(db, session, beat, request_id):
    if session.terminal_beat is not None:
        raise ApiError(409, 'station_ended')
    if beat < session.start_beat or beat < session.first_unpassed - 1:
        raise ApiError(409, 'terminal_before_position')
    if session.last_press is not None and beat < session.last_press:
        raise ApiError(409, 'terminal_before_press')
    first = None
    if beat >= session.first_unpassed:
        first = _pass_through(db, session, beat, request_id)
    db.execute('UPDATE sessions SET terminal_beat = ?, terminal_request = ? WHERE round_id = ?',
               (str(beat), request_id, session.round_id))
    return first


def get_position(db, round_id, station_id):
    with transaction(db, write=False):
        session = load_session(db, round_id, station_id)
        return {'round_id': round_id, 'station_id': station_id, 'start_beat': session.start_beat,
                'passed_beat': session.passed_beat, 'terminal_beat': session.terminal_beat}


def read_passed_beats(db, session, beats):
    rows = db.execute('SELECT first_beat, last_beat, request_id FROM passed_spans WHERE round_id = ?',
                      (session.round_id,))
    spans = sorted((int(first), int(last), request_id) for first, last, request_id in rows)
    presses = read_presses(db, session)
    evidence = {}
    span_index = 0
    for beat in sorted(beats):
        while span_index < len(spans) and spans[span_index][1] < beat:
            span_index += 1
        if span_index < len(spans) and spans[span_index][0] <= beat:
            evidence[beat] = (presses.get(beat), spans[span_index][2])
    return evidence
