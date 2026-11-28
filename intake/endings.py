import json

from protocol import ApiError, encode


SCHEMA = '''
CREATE TABLE IF NOT EXISTS endings (
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    station_id TEXT NOT NULL,
    terminal_beat TEXT NOT NULL,
    receipt TEXT NOT NULL,
    PRIMARY KEY (round_id, station_id)
);
'''


def get_ending(db, round_id, station_id):
    row = db.execute('SELECT terminal_beat FROM endings WHERE round_id = ? AND station_id = ?',
                     (round_id, station_id)).fetchone()
    return None if row is None else int(row[0])


def record_ending(db, round_id, station_id, receipt):
    terminal = receipt['beat']
    content = encode(receipt)
    key = (round_id, station_id)
    previous = db.execute('SELECT receipt FROM endings WHERE round_id = ? AND station_id = ?',
                          key).fetchone()
    if previous is not None:
        if previous[0] != content:
            raise ApiError(409, 'terminal_conflict')
        return
    facts = db.execute('SELECT beat FROM received_beats WHERE round_id = ? AND station_id = ?', key)
    if any(int(beat) > terminal for (beat,) in facts):
        raise ApiError(409, 'terminal_conflict')
    receipts = db.execute('SELECT content FROM observed_receipts WHERE round_id = ? AND station_id = ?', key)
    if any(json.loads(proof)['beat'] > terminal for (proof,) in receipts):
        raise ApiError(409, 'terminal_conflict')
    db.execute('INSERT INTO endings VALUES (?, ?, ?, ?)', (*key, str(terminal), content))


def is_station_complete(terminal, missing):
    return terminal is not None and not missing
