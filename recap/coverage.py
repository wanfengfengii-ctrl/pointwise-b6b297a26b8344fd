from cues.ledger import used_press_keys
from intake.endings import get_ending, is_station_complete
from intake.evidence import confirmed_presses, missing_beats
from lesson.seating import ROLES


def check_close_coverage(db, snapshot):
    unsettled = {}
    for role in ROLES:
        station = snapshot.stations[role]
        ending = get_ending(db, snapshot.round_id, station)
        missing = None if ending is None else missing_beats(db, snapshot, station, snapshot.start_beat, ending)
        if not is_station_complete(ending, missing):
            unsettled[role] = {'station_id': station, 'terminal_beat': ending, 'missing': missing}
    expected = {(fact.station_id, fact.event_id) for fact in confirmed_presses(db, snapshot.round_id)}
    used = used_press_keys(db, snapshot.round_id)
    # The ledger's unique member constraint prevents a key from being consumed twice.
    return {'complete': not unsettled and expected == used,
            'stations': unsettled, 'unissued': [list(key) for key in sorted(expected - used)],
            'unexpected': [list(key) for key in sorted(used - expected)]}
