from cues.issue import issue_available_cues
from cues.ledger import load_issued_cues
from cues.trial import check_trial_coverage, is_trial, issue_trial_cues, load_trial_cues
from lesson.rounds import get_round
from protocol import ApiError, integer, transaction
from recap.coverage import check_close_coverage


def read(db, round_id, from_sequence=1):
    if integer(from_sequence) < 1:
        raise ApiError(400, 'invalid_sequence')
    with transaction(db):
        snapshot = get_round(db, round_id)
        if is_trial(snapshot):
            sequence = issue_trial_cues(db, snapshot)
            coverage = check_trial_coverage(db, snapshot)
            cues = load_trial_cues(db, round_id, from_sequence)
        else:
            sequence = issue_available_cues(db, snapshot)
            coverage = check_close_coverage(db, snapshot)
            cues = [cue.wire() for cue in load_issued_cues(db, round_id, from_sequence)]
        return {'round_id': round_id, 'state': 'complete' if coverage['complete'] else 'waiting',
                'next_sequence': sequence, 'cues': cues}
