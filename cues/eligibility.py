from cues.pairing import CueMember, make_cue_draft, partner_beats, press_order_key
from intake.evidence import confirmed_presses, get_beat_evidence, missing_beats
from lesson.seating import ROLES


class RoundFacts:
    """Fact access for one round, as received and verified by the coach."""

    def __init__(self, db, snapshot):
        self.db = db
        self.snapshot = snapshot

    def presses(self):
        return confirmed_presses(self.db, self.snapshot.round_id)

    def evidence(self, station_id, beat):
        return get_beat_evidence(self.db, self.snapshot, station_id, beat)

    def missing(self, station_id, first, last):
        return missing_beats(self.db, self.snapshot, station_id, first, last)


def decide_next_cue(facts, snapshot, used):
    roles = {station: role for role, station in snapshot.stations.items()}
    candidates = (
        CueMember(fact.station_id, roles[fact.station_id], fact.beat, fact.event_id)
        for fact in facts.presses()
        if (fact.station_id, fact.event_id) not in used
    )
    first = min(candidates, key=press_order_key, default=None)
    if first is None:
        return None
    for role in ROLES:
        station = snapshot.stations[role]
        last_earlier = first.beat if role < first.role else first.beat - 1
        if facts.missing(station, snapshot.start_beat, last_earlier):
            return None
    other_role = 'B' if first.role == 'A' else 'A'
    other_station = snapshot.stations[other_role]
    for beat in partner_beats(first):
        fact = facts.evidence(other_station, beat)
        if fact.kind in ('unknown', 'pending_press'):
            return None
        if fact.kind == 'press' and (other_station, fact.event_id) not in used:
            return make_cue_draft(first, CueMember(other_station, other_role, beat, fact.event_id))
    return make_cue_draft(first)
