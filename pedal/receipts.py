from dataclasses import asdict, dataclass
import json

from pedal.ambiguous import load_declaration
from pedal.clock import advance_beat, record_terminal
from pedal.presses import record_press
from pedal.session import load_session
from protocol import ApiError, encode, identifier, integer, transaction


SCHEMA = '''
CREATE TABLE IF NOT EXISTS beat_receipts (
    round_id TEXT NOT NULL REFERENCES sessions(round_id),
    request_id TEXT NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY (round_id, request_id)
);
'''


@dataclass(frozen=True)
class BeatReceipt:
    round_id: str
    station_id: str
    action: str
    beat: int
    request_id: str
    from_beat: int | None


def _find_receipt(db, round_id, request_id):
    row = db.execute('SELECT content FROM beat_receipts WHERE round_id = ? AND request_id = ?',
                     (round_id, request_id)).fetchone()
    return None if row is None else json.loads(row[0])


def get_receipt(db, round_id, station_id, request_id):
    load_session(db, round_id, station_id)
    result = _find_receipt(db, round_id, identifier(request_id))
    if result is None:
        raise ApiError(404, 'receipt_unknown')
    return result


def beat(db, round_id, station_id, action, beat, request_id):
    integer(beat)
    identifier(request_id)
    if action not in ('press', 'advance', 'terminal'):
        raise ApiError(400, 'invalid_action')
    with transaction(db):
        session = load_session(db, round_id, station_id)
        previous = _find_receipt(db, round_id, request_id)
        if previous is not None:
            if previous.get('action') != action or previous.get('beat') != beat:
                raise ApiError(409, 'receipt_replay_conflict')
            return previous
        declaration = load_declaration(db, round_id, station_id)
        if declaration is not None:
            candidates = declaration['beats']
            if action == 'press' and beat in candidates:
                raise ApiError(409, 'beat_ambiguous')
            if action == 'terminal' and beat < candidates[1]:
                raise ApiError(409, 'terminal_before_candidates')
        first = None
        if action == 'press':
            record_press(db, session, beat, request_id)
        elif action == 'advance':
            first = advance_beat(db, session, beat, request_id)
        else:
            first = record_terminal(db, session, beat, request_id)
        receipt = asdict(BeatReceipt(round_id, station_id, action, beat, request_id, first))
        db.execute('INSERT INTO beat_receipts VALUES (?, ?, ?)', (round_id, request_id, encode(receipt)))
        return receipt
