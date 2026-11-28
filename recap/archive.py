from dataclasses import dataclass
import json

from protocol import encode


SCHEMA = '''
CREATE TABLE IF NOT EXISTS recaps (
    recap_id TEXT PRIMARY KEY,
    round_id TEXT NOT NULL UNIQUE REFERENCES rounds(round_id),
    cues TEXT NOT NULL,
    totals TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class ClosedRecap:
    recap_id: str
    round_id: str
    cues: list[dict]
    totals: dict[str, int]

    def wire(self):
        return {'state': 'closed', 'recap_id': self.recap_id, 'round_id': self.round_id,
                'cues': self.cues, 'totals': self.totals}


def save_recap(db, recap):
    db.execute('INSERT INTO recaps VALUES (?, ?, ?, ?)',
               (recap.recap_id, recap.round_id, encode(recap.cues), encode(recap.totals)))


def load_recap(db, recap_id):
    row = db.execute('SELECT round_id, cues, totals FROM recaps WHERE recap_id = ?', (recap_id,)).fetchone()
    if row is None:
        return None
    round_id, cues, totals = row
    return ClosedRecap(recap_id, round_id, json.loads(cues), json.loads(totals))


def recap_id_for_round(db, round_id):
    row = db.execute('SELECT recap_id FROM recaps WHERE round_id = ?', (round_id,)).fetchone()
    return None if row is None else row[0]
