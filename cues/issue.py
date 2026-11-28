from cues.eligibility import decide_next_cue
from cues.ledger import append_cue, next_sequence, used_press_keys


def issue_available_cues(db, snapshot):
    """Advance inside the caller's coach write transaction."""
    used = used_press_keys(db, snapshot.round_id)
    sequence = next_sequence(db, snapshot.round_id)
    while True:
        draft = decide_next_cue(db, snapshot, used)
        if draft is None:
            return sequence
        cue = append_cue(db, snapshot.round_id, sequence, draft)
        used.update(member.key for member in cue.members)
        sequence += 1
