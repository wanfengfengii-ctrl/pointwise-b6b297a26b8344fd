from dataclasses import asdict, dataclass
import json

from lesson.readiness import get_readiness
from lesson.seating import ROLES
from protocol import ApiError, arguments, encode, identifier, integer, transaction


SCHEMA = '''
CREATE TABLE IF NOT EXISTS rounds (
    round_id TEXT PRIMARY KEY,
    program_id TEXT NOT NULL REFERENCES programs(program_id),
    start_beat TEXT NOT NULL,
    stations TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class RoundSnapshot:
    program_id: str
    round_id: str
    start_beat: int
    stations: dict[str, str]

    @classmethod
    def from_wire(cls, body):
        arguments(body, ('program_id', 'round_id', 'start_beat', 'stations'))
        stations = arguments(body['stations'], ROLES)
        for station in stations.values():
            identifier(station)
        if stations['A'] == stations['B']:
            raise ApiError(409, 'station_mismatch')
        return cls(identifier(body['program_id']), identifier(body['round_id']),
                   integer(body['start_beat']), dict(stations))

    def wire(self):
        return asdict(self)


def _find_round(db, round_id):
    row = db.execute('SELECT program_id, start_beat, stations FROM rounds WHERE round_id = ?',
                     (round_id,)).fetchone()
    if row is None:
        return None
    program_id, start_beat, stations = row
    return RoundSnapshot(program_id, round_id, int(start_beat), json.loads(stations))


def get_round(db, round_id):
    snapshot = _find_round(db, identifier(round_id))
    if snapshot is None:
        raise ApiError(404, 'round_unknown')
    return snapshot


def start(db, program_id, round_id, start_beat):
    identifier(program_id)
    identifier(round_id)
    integer(start_beat)
    with transaction(db):
        previous = _find_round(db, round_id)
        if previous is not None:
            if (previous.program_id, previous.start_beat) != (program_id, start_beat):
                raise ApiError(409, 'round_replay_conflict')
            return previous.wire()
        bindings = get_readiness(db, program_id)['stations']
        if any(binding is None or not binding['ready'] for binding in bindings.values()):
            raise ApiError(409, 'stations_not_ready')
        stations = {role: bindings[role]['station_id'] for role in ROLES}
        db.execute('INSERT INTO rounds VALUES (?, ?, ?, ?)',
                   (round_id, program_id, str(start_beat), encode(stations)))
        return RoundSnapshot(program_id, round_id, start_beat, stations).wire()
