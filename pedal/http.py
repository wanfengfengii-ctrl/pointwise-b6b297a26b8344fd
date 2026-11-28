import argparse

from lesson.seating import ROLES, require_role
from pedal import ambiguous, clock, presses, receipts, session
from pedal.delivery import collect_delivery_facts, submit_delivery
from protocol import ApiError, arguments, build_handler, connect, identifier, run_http, transaction


def initialize_station_store(path, station_id, role):
    identifier(station_id)
    require_role(role)
    with connect(path) as db:
        db.executescript(session.SCHEMA + presses.SCHEMA + clock.SCHEMA + receipts.SCHEMA + ambiguous.SCHEMA)
        with transaction(db):
            db.execute('INSERT OR IGNORE INTO station_identity VALUES (1, ?, ?)', (station_id, role))
            if session.require_station(db, station_id) != role:
                raise ApiError(409, 'station_mismatch')


def build_station_handler(path, station_id, coach_port):
    identity = ('round_id', 'station_id')

    def dispatch(route, body):
        with connect(path) as db:
            if route == '/attach':
                return session.attach_round(db, body, station_id)
            if route == '/beat':
                return receipts.beat(db, **arguments(body, identity + ('action', 'beat', 'request_id')))
            if route == '/ambiguous':
                return ambiguous.ambiguous(db, **arguments(body, identity + ('action', 'request_id'),
                                                           ('beats', 'event_id', 'beat')))
            if route == '/position':
                return clock.get_position(db, **arguments(body, identity))
            if route == '/receipt':
                return receipts.get_receipt(db, **arguments(body, identity + ('request_id',)))
            if route in ('/collect', '/submit'):
                selection = arguments(body, identity + ('beats',),
                                      ('include_terminal', 'notice_beats', 'include_ambiguous'))
                if route == '/collect':
                    return collect_delivery_facts(db, **selection)
                return submit_delivery(db, coach_port, **selection)
            raise ApiError(404, 'route_unknown')

    return build_handler(dispatch)


def main():
    parser = argparse.ArgumentParser(description='Run one classroom pedal station')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--coach-port', required=True, type=int)
    parser.add_argument('--role', required=True, choices=ROLES)
    parser.add_argument('--station', required=True)
    config = parser.parse_args()
    initialize_station_store(config.db, config.station, config.role)
    run_http(config.port, build_station_handler(config.db, config.station, config.coach_port))


if __name__ == '__main__':
    main()
