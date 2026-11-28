from dataclasses import dataclass
import json

from lesson.rounds import RoundSnapshot
from protocol import ApiError, encode, identifier, transaction


SCHEMA = '''
CREATE TABLE IF NOT EXISTS station_identity (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    station_id TEXT NOT NULL,
    role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    round_id TEXT PRIMARY KEY,
    station_id TEXT NOT NULL,
    role TEXT NOT NULL,
    start_beat TEXT NOT NULL,
    snapshot TEXT NOT NULL,
    passed_beat TEXT,
    last_press TEXT,
    terminal_beat TEXT,
    terminal_request TEXT
);
'''


@dataclass(frozen=True)
class StationSession:
    round_id: str
    station_id: str
    role: str
    start_beat: int
    passed_beat: int | None
    last_press: int | None
    terminal_beat: int | None
    terminal_request: str | None
    mode: str | None = None

    @property
    def first_unpassed(self):
        return self.start_beat if self.passed_beat is None else self.passed_beat + 1


def require_station(db, station_id):
    identifier(station_id)
    row = db.execute('SELECT station_id, role FROM station_identity WHERE singleton=1').fetchone()
    if row is None or row[0] != station_id:
        raise ApiError(409, 'station_mismatch')
    return row[1]


def load_session(db, round_id, station_id):
    identifier(round_id)
    require_station(db, station_id)
    row = db.execute('''
        SELECT station_id, role, start_beat, passed_beat, last_press, terminal_beat, terminal_request, snapshot
        FROM sessions WHERE round_id = ?
    ''', (round_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'session_unknown')
    station, role, start, passed, last_press, terminal, terminal_request, snapshot = row
    bounds = [None if value is None else int(value) for value in (passed, last_press, terminal)]
    mode = json.loads(snapshot).get('mode')
    return StationSession(round_id, station, role, int(start), *bounds, terminal_request, mode)


def attach_round(db, snapshot, station_id):
    snapshot = RoundSnapshot.from_wire(snapshot)
    with transaction(db):
        role = require_station(db, station_id)
        if snapshot.stations[role] != station_id:
            raise ApiError(409, 'station_mismatch')
        content = encode(snapshot.wire())
        row = db.execute('SELECT snapshot FROM sessions WHERE round_id = ?',
                         (snapshot.round_id,)).fetchone()
        if row is not None:
            if row[0] != content:
                raise ApiError(409, 'round_replay_conflict')
        else:
            db.execute('''
                INSERT INTO sessions (round_id, station_id, role, start_beat, snapshot)
                VALUES (?, ?, ?, ?, ?)
            ''', (snapshot.round_id, station_id, role, str(snapshot.start_beat), content))
        return {'round_id': snapshot.round_id, 'station_id': station_id,
                'role': role, 'start_beat': snapshot.start_beat}
