from dataclasses import asdict, dataclass
from itertools import groupby

from cues.pairing import CueMember


SCHEMA = '''
CREATE TABLE IF NOT EXISTS issued_cues (
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    sequence INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('single','pair')),
    PRIMARY KEY (round_id, sequence)
);
CREATE TABLE IF NOT EXISTS cue_members (
    round_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    ordinal INTEGER NOT NULL,
    station_id TEXT NOT NULL,
    role TEXT NOT NULL,
    beat TEXT NOT NULL,
    event_id TEXT NOT NULL,
    PRIMARY KEY (round_id, sequence, ordinal),
    UNIQUE (round_id, station_id, event_id),
    FOREIGN KEY (round_id, sequence) REFERENCES issued_cues(round_id, sequence)
);
'''


@dataclass(frozen=True)
class IssuedCue:
    sequence: int
    kind: str
    members: tuple[CueMember, ...]

    def wire(self):
        return {'sequence': self.sequence, 'kind': self.kind,
                'members': [asdict(member) for member in self.members]}


def next_sequence(db, round_id):
    return db.execute('SELECT COALESCE(MAX(sequence), 0) + 1 FROM issued_cues WHERE round_id = ?',
                      (round_id,)).fetchone()[0]


def append_cue(db, round_id, sequence, draft):
    db.execute('INSERT INTO issued_cues VALUES (?, ?, ?)', (round_id, sequence, draft.kind))
    db.executemany('INSERT INTO cue_members VALUES (?, ?, ?, ?, ?, ?, ?)', (
        (round_id, sequence, ordinal, member.station_id, member.role, str(member.beat), member.event_id)
        for ordinal, member in enumerate(draft.members, start=1)
    ))
    return IssuedCue(sequence, draft.kind, draft.members)


def used_press_keys(db, round_id):
    return set(db.execute('SELECT station_id, event_id FROM cue_members WHERE round_id = ?',
                          (round_id,)))


def load_issued_cues(db, round_id, from_sequence=1):
    rows = db.execute('''
        SELECT c.sequence, c.kind, m.station_id, m.role, m.beat, m.event_id
        FROM issued_cues AS c JOIN cue_members AS m
        ON c.round_id = m.round_id AND c.sequence = m.sequence
        WHERE c.round_id = ? AND c.sequence >= ?
        ORDER BY c.sequence, m.ordinal
    ''', (round_id, min(from_sequence, 2**63 - 1)))
    cues = []
    for (sequence, kind), members in groupby(rows, key=lambda row: row[:2]):
        if sequence >= from_sequence:
            ingredients = tuple(CueMember(station, role, int(beat), event_id)
                                for _, _, station, role, beat, event_id in members)
            cues.append(IssuedCue(sequence, kind, ingredients))
    return cues
