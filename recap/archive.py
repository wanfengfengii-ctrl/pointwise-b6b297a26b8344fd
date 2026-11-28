from dataclasses import dataclass
import json

from protocol import encode


SCHEMA = '''
CREATE TABLE IF NOT EXISTS recaps (
    recap_id TEXT PRIMARY KEY,
    round_id TEXT NOT NULL UNIQUE REFERENCES rounds(round_id),
    cues TEXT NOT NULL,
    totals TEXT NOT NULL,
    resolution TEXT
);
'''


@dataclass(frozen=True)
class ClosedRecap:
    recap_id: str
    round_id: str
    cues: list[dict]
    totals: dict[str, int]
    resolution: dict | None = None

    def wire(self):
        result = {'state': 'closed', 'recap_id': self.recap_id, 'round_id': self.round_id,
                  'cues': self.cues, 'totals': self.totals}
        if self.resolution is not None:
            result['resolution'] = self.resolution
        return result


def save_recap(db, recap):
    db.execute('INSERT INTO recaps VALUES (?, ?, ?, ?, ?)',
               (recap.recap_id, recap.round_id, encode(recap.cues), encode(recap.totals),
                None if recap.resolution is None else encode(recap.resolution)))


def load_recap(db, recap_id):
    row = db.execute('SELECT round_id, cues, totals, resolution FROM recaps WHERE recap_id = ?',
                     (recap_id,)).fetchone()
    if row is None:
        return None
    round_id, cues, totals, resolution = row
    return ClosedRecap(recap_id, round_id, json.loads(cues), json.loads(totals),
                       None if resolution is None else json.loads(resolution))


def recap_id_for_round(db, round_id):
    row = db.execute('SELECT recap_id FROM recaps WHERE round_id = ?', (round_id,)).fetchone()
    return None if row is None else row[0]
