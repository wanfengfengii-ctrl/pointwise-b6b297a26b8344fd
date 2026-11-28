from lesson.rounds import get_round
from protocol import ApiError, identifier


def require_enrolled_station(db, round_id, station_id):
    identifier(station_id)
    snapshot = get_round(db, round_id)
    for role, enrolled in snapshot.stations.items():
        if station_id == enrolled:
            return snapshot, role
    raise ApiError(409, 'station_mismatch')
