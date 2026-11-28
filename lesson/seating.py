from dataclasses import dataclass

from lesson.program import load_program
from protocol import ApiError, identifier


ROLES = ('A', 'B')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS seating (
    program_id TEXT NOT NULL REFERENCES programs(program_id),
    role TEXT NOT NULL CHECK (role IN ('A','B')),
    station_id TEXT NOT NULL,
    ready INTEGER NOT NULL DEFAULT 0 CHECK (ready IN (0,1)),
    PRIMARY KEY (program_id, role),
    UNIQUE (program_id, station_id)
);
'''


@dataclass(frozen=True)
class StationBinding:
    role: str
    station_id: str
    ready: bool


def require_role(role):
    if role not in ROLES:
        raise ApiError(409, 'station_mismatch')
    return role


def load_seating(db, program_id):
    rows = db.execute('''
        SELECT role, station_id, ready FROM seating WHERE program_id = ?
    ''', (program_id,))
    return {role: StationBinding(role, station, bool(ready)) for role, station, ready in rows}


def register_station(db, program_id, role, station_id):
    load_program(db, program_id)
    require_role(role)
    identifier(station_id)
    bindings = load_seating(db, program_id)
    for current in bindings.values():
        if current.station_id == station_id:
            if current.role != role:
                raise ApiError(409, 'station_mismatch')
            return current
    db.execute('''
        INSERT INTO seating (program_id, role, station_id) VALUES (?, ?, ?)
        ON CONFLICT(program_id, role) DO UPDATE SET station_id = excluded.station_id, ready = 0
    ''', (program_id, role, station_id))
    return StationBinding(role, station_id, False)
