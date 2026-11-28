from dataclasses import dataclass

from protocol import ApiError


SCHEMA = '''
CREATE TABLE IF NOT EXISTS presses (
    round_id TEXT NOT NULL REFERENCES sessions(round_id),
    beat TEXT NOT NULL,
    request_id TEXT NOT NULL,
    PRIMARY KEY (round_id, beat),
    UNIQUE (round_id, request_id)
);
'''


@dataclass(frozen=True)
class PressFact:
    round_id: str
    station_id: str
    beat: int
    request_id: str


def record_press(db, session, beat, request_id):
    if session.terminal_beat is not None:
        raise ApiError(409, 'station_ended')
    if beat < session.first_unpassed:
        raise ApiError(409, 'beat_passed')
    if session.last_press is not None and beat <= session.last_press:
        raise ApiError(409, 'press_out_of_order')
    db.execute('INSERT INTO presses VALUES (?, ?, ?)', (session.round_id, str(beat), request_id))
    db.execute('UPDATE sessions SET last_press = ? WHERE round_id = ?',
               (str(beat), session.round_id))
    return PressFact(session.round_id, session.station_id, beat, request_id)


def read_presses(db, session):
    rows = db.execute('SELECT beat, request_id FROM presses WHERE round_id = ?',
                      (session.round_id,))
    return {int(beat): PressFact(session.round_id, session.station_id, int(beat), request_id)
            for beat, request_id in rows}
