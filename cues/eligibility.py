from cues.pairing import CueMember, make_cue_draft, partner_beats, press_order_key
from intake.evidence import confirmed_presses, get_beat_evidence, missing_beats
from lesson.seating import ROLES


def decide_next_cue(db, snapshot, used):
    roles = {station: role for role, station in snapshot.stations.items()}
    candidates = (
        CueMember(fact.station_id, roles[fact.station_id], fact.beat, fact.event_id)
        for fact in confirmed_presses(db, snapshot.round_id)
        if (fact.station_id, fact.event_id) not in used
    )
    first = min(candidates, key=press_order_key, default=None)
    if first is None:
        return None
    for role in ROLES:
        station = snapshot.stations[role]
        last_earlier = first.beat if role < first.role else first.beat - 1
        if missing_beats(db, snapshot, station, snapshot.start_beat, last_earlier):
            return None
    other_role = 'B' if first.role == 'A' else 'A'
    other_station = snapshot.stations[other_role]
    for beat in partner_beats(first):
        fact = get_beat_evidence(db, snapshot, other_station, beat)
        if fact.kind in ('unknown', 'pending_press'):
            return None
        if fact.kind == 'press' and (other_station, fact.event_id) not in used:
            return make_cue_draft(first, CueMember(other_station, other_role, beat, fact.event_id))
    return make_cue_draft(first)
