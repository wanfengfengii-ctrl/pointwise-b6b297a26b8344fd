import json

from protocol import ApiError, encode


SCHEMA = '''
CREATE TABLE IF NOT EXISTS observed_receipts (
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    station_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    content TEXT NOT NULL,
    PRIMARY KEY (round_id, station_id, request_id)
);
'''


def compare_overlap(previous, incoming):
    if previous is None:
        return 'insert'
    if previous == incoming:
        return 'keep'
    old_kind, old_event, _ = previous
    new_kind, new_event, _ = incoming
    if old_event is not None and old_event == new_event:
        if (old_kind, new_kind) == ('pending_press', 'press'):
            return 'promote'
        if (old_kind, new_kind) == ('press', 'pending_press'):
            return 'keep'
    raise ApiError(409, 'fact_conflict')


def check_press_identity(db, round_id, station_id, beat, event_id):
    row = db.execute('''
        SELECT beat FROM received_beats WHERE round_id = ? AND station_id = ? AND event_id = ?
    ''', (round_id, station_id, event_id)).fetchone()
    if row is not None and int(row[0]) != beat:
        raise ApiError(409, 'press_identity_conflict')
    proof = db.execute('''
        SELECT content FROM observed_receipts WHERE round_id = ? AND station_id = ? AND request_id = ?
    ''', (round_id, station_id, event_id)).fetchone()
    if proof is not None:
        receipt = json.loads(proof[0])
        if receipt['action'] != 'press' or receipt['beat'] != beat:
            raise ApiError(409, 'press_identity_conflict')


def remember_receipt(db, receipt):
    key = (receipt['round_id'], receipt['station_id'], receipt['request_id'])
    row = db.execute('''
        SELECT content FROM observed_receipts WHERE round_id = ? AND station_id = ? AND request_id = ?
    ''', key).fetchone()
    content = encode(receipt)
    if row is not None:
        if row[0] != content:
            raise ApiError(409, 'receipt_replay_conflict')
        return content
    press = db.execute('''
        SELECT beat FROM received_beats WHERE round_id = ? AND station_id = ? AND event_id = ?
    ''', key).fetchone()
    if press is not None and (receipt['action'] != 'press' or int(press[0]) != receipt['beat']):
        raise ApiError(409, 'press_identity_conflict')
    db.execute('INSERT INTO observed_receipts VALUES (?, ?, ?, ?)', (*key, content))
    return content
