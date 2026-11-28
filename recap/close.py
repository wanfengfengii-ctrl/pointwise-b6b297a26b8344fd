from dataclasses import asdict

from cues.eligibility import RoundFacts
from cues.ledger import load_issued_cues
from cues.trial import TrialFacts, check_trial_coverage, is_trial, scenario_drafts
from intake.ambiguous import load_ambiguous
from lesson.rounds import get_round
from protocol import ApiError, identifier, transaction
from recap.archive import ClosedRecap, load_recap, recap_id_for_round, save_recap
from recap.coverage import check_close_coverage
from recap.totals import count_cue_types


def _trial_recap(db, snapshot, recap_id):
    package = load_ambiguous(db, snapshot.round_id)
    declaration = package['declaration']
    resolution = package['resolution']
    view = TrialFacts(RoundFacts(db, snapshot), declaration, resolution['beat'])
    drafts = scenario_drafts(view, snapshot)
    cues = [{'sequence': sequence, 'kind': draft.kind,
             'members': [asdict(member) for member in draft.members]}
            for sequence, draft in enumerate(drafts, start=1)]
    return ClosedRecap(recap_id, snapshot.round_id, cues, asdict(count_cue_types(drafts)), resolution)


def finish(db, round_id, recap_id, action='sign'):
    identifier(round_id)
    identifier(recap_id)
    if action not in ('sign', 'get'):
        raise ApiError(400, 'invalid_action')
    with transaction(db, write=action == 'sign'):
        existing = load_recap(db, recap_id)
        if existing is not None:
            if existing.round_id != round_id:
                raise ApiError(409, 'recap_replay_conflict')
            return existing.wire()
        snapshot = get_round(db, round_id)
        if action == 'get':
            raise ApiError(404, 'recap_unknown')
        if recap_id_for_round(db, round_id) is not None:
            raise ApiError(409, 'round_closed')
        trial = is_trial(snapshot)
        coverage = check_trial_coverage(db, snapshot) if trial else check_close_coverage(db, snapshot)
        if not coverage['complete']:
            return {'state': 'waiting', 'round_id': round_id, 'coverage': coverage}
        if trial:
            recap = _trial_recap(db, snapshot, recap_id)
        else:
            cues = load_issued_cues(db, round_id)
            recap = ClosedRecap(recap_id, round_id, [cue.wire() for cue in cues],
                                asdict(count_cue_types(cues)))
        save_recap(db, recap)
        return recap.wire()
