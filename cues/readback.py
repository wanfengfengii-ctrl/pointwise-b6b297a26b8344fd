from cues.issue import issue_available_cues
from cues.ledger import load_issued_cues
from lesson.rounds import get_round
from protocol import ApiError, integer, transaction
from recap.coverage import check_close_coverage


def read(db, round_id, from_sequence=1):
    if integer(from_sequence) < 1:
        raise ApiError(400, 'invalid_sequence')
    with transaction(db):
        snapshot = get_round(db, round_id)
        sequence = issue_available_cues(db, snapshot)
        coverage = check_close_coverage(db, snapshot)
        cues = load_issued_cues(db, round_id, from_sequence)
        return {'round_id': round_id, 'state': 'complete' if coverage['complete'] else 'waiting',
                'next_sequence': sequence, 'cues': [cue.wire() for cue in cues]}
