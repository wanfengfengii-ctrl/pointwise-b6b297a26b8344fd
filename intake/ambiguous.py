import json

from intake.endings import get_ending
from lesson.rounds import AMBIGUOUS_BEAT
from protocol import ApiError, arguments, encode, identifier, integer


SCHEMA = '''
CREATE TABLE IF NOT EXISTS ambiguous_evidence (
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    station_id TEXT NOT NULL,
    declaration TEXT NOT NULL,
    resolution TEXT,
    PRIMARY KEY (round_id, station_id)
);
'''


def load_ambiguous(db, round_id, station_id=None):
    if station_id is None:
        row = db.execute('SELECT station_id, declaration, resolution FROM ambiguous_evidence '
                         'WHERE round_id = ?', (round_id,)).fetchone()
    else:
        row = db.execute('SELECT station_id, declaration, resolution FROM ambiguous_evidence '
                         'WHERE round_id = ? AND station_id = ?', (round_id, station_id)).fetchone()
    if row is None:
        return None
    station, declaration, resolution = row
    return {'station_id': station, 'declaration': json.loads(declaration),
            'resolution': None if resolution is None else json.loads(resolution)}


def _validate_declaration(snapshot, station_id, declaration):
    arguments(declaration, ('round_id', 'station_id', 'action', 'request_id', 'beats'))
    if declaration['action'] != 'register':
        raise ApiError(400, 'invalid_action')
    if (declaration['round_id'], declaration['station_id']) != (snapshot.round_id, station_id):
        raise ApiError(409, 'receipt_origin_mismatch')
    identifier(declaration['request_id'])
    beats = declaration['beats']
    if not isinstance(beats, list) or len(beats) != 2:
        raise ApiError(400, 'invalid_beats')
    first, second = (integer(beat) for beat in beats)
    if not first < second:
        raise ApiError(400, 'invalid_beats')
    if first < snapshot.start_beat:
        raise ApiError(409, 'candidate_before_start')
    return declaration


def _validate_resolution(snapshot, station_id, resolution):
    arguments(resolution, ('round_id', 'station_id', 'action', 'request_id', 'event_id',
                           'beat', 'declaration'))
    if resolution['action'] != 'resolve':
        raise ApiError(400, 'invalid_action')
    if (resolution['round_id'], resolution['station_id']) != (snapshot.round_id, station_id):
        raise ApiError(409, 'receipt_origin_mismatch')
    identifier(resolution['request_id'])
    identifier(resolution['event_id'])
    beat = integer(resolution['beat'])
    declaration = resolution['declaration']
    if not isinstance(declaration, dict):
        raise ApiError(400, 'invalid_ambiguous')
    declaration = _validate_declaration(snapshot, station_id, declaration)
    if resolution['event_id'] != declaration['request_id'] or beat not in declaration['beats']:
        raise ApiError(409, 'invalid_resolution')
    return declaration


def _request_ids(declaration, resolution):
    request_ids = {declaration['request_id']}
    if resolution is not None:
        request_ids.add(resolution['request_id'])
    return request_ids


def check_fact_vs_declaration(fact, declaration, resolution):
    """Reject one incoming fact that contradicts a known declaration."""
    if not isinstance(fact, dict):
        return
    if fact.get('beat') in declaration['beats']:
        raise ApiError(409, 'ambiguous_fact_conflict')
    request_ids = _request_ids(declaration, resolution)
    receipt = fact.get('receipt')
    if isinstance(receipt, dict) and receipt.get('request_id') in request_ids:
        raise ApiError(409, 'ambiguous_fact_conflict')
    if fact.get('event_id') in request_ids:
        raise ApiError(409, 'ambiguous_fact_conflict')


def _check_stored_facts(db, snapshot, station_id, declaration, resolution):
    candidates = set(declaration['beats'])
    request_ids = _request_ids(declaration, resolution)
    rows = db.execute('SELECT beat, event_id FROM received_beats WHERE round_id = ? AND station_id = ?',
                      (snapshot.round_id, station_id))
    for beat_text, event_id in rows:
        if int(beat_text) in candidates or event_id in request_ids:
            raise ApiError(409, 'ambiguous_fact_conflict')
    rows = db.execute('SELECT request_id FROM observed_receipts WHERE round_id = ? AND station_id = ?',
                      (snapshot.round_id, station_id))
    if any(request_id in request_ids for (request_id,) in rows):
        raise ApiError(409, 'ambiguous_fact_conflict')
    terminal = get_ending(db, snapshot.round_id, station_id)
    if terminal is not None and terminal < declaration['beats'][1]:
        raise ApiError(409, 'ambiguous_terminal_conflict')


def accept_ambiguous(db, snapshot, role, station_id, ambiguous):
    """Validate and store an ambiguous package; return the effective declaration and resolution."""
    if snapshot.mode != AMBIGUOUS_BEAT or role != 'B':
        raise ApiError(409, 'ambiguous_unexpected')
    if not isinstance(ambiguous, dict):
        raise ApiError(400, 'invalid_ambiguous')
    action = ambiguous.get('action')
    if action == 'register':
        declaration, resolution = _validate_declaration(snapshot, station_id, ambiguous), None
    elif action == 'resolve':
        declaration = _validate_resolution(snapshot, station_id, ambiguous)
        resolution = ambiguous
    else:
        raise ApiError(400, 'invalid_action')
    stored = load_ambiguous(db, snapshot.round_id, station_id)
    if stored is not None:
        if stored['declaration'] != declaration:
            raise ApiError(409, 'declaration_conflict')
        if resolution is not None and stored['resolution'] is not None \
                and stored['resolution'] != resolution:
            raise ApiError(409, 'resolution_conflict')
    if resolution is None and stored is not None:
        resolution = stored['resolution']
    _check_stored_facts(db, snapshot, station_id, declaration, resolution)
    if stored is None:
        db.execute('INSERT INTO ambiguous_evidence VALUES (?, ?, ?, ?)',
                   (snapshot.round_id, station_id, encode(declaration),
                    None if resolution is None else encode(resolution)))
    elif resolution is not None and stored['resolution'] is None:
        db.execute('UPDATE ambiguous_evidence SET resolution = ? WHERE round_id = ? AND station_id = ?',
                   (encode(resolution), snapshot.round_id, station_id))
    return declaration, resolution
