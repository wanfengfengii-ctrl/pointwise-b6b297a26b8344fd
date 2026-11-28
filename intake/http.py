import argparse

from cues import ledger, trial
from cues.readback import read
from intake import ambiguous, endings, evidence, overlaps
from lesson import program, rounds, seating
from lesson.readiness import prepare
from protocol import ApiError, arguments, build_handler, connect, ensure_column, run_http
from recap import archive
from recap.close import finish


def initialize_coach_store(path):
    schemas = (program.SCHEMA, seating.SCHEMA, rounds.SCHEMA, evidence.SCHEMA,
               overlaps.SCHEMA, endings.SCHEMA, ledger.SCHEMA, trial.SCHEMA,
               ambiguous.SCHEMA, archive.SCHEMA)
    with connect(path) as db:
        db.executescript(''.join(schemas))
        ensure_column(db, 'rounds', 'mode', 'mode TEXT')
        ensure_column(db, 'recaps', 'resolution', 'resolution TEXT')


def build_coach_handler(path):
    def dispatch(route, body):
        with connect(path) as db:
            if route == '/prepare':
                return prepare(db, body)
            if route == '/start':
                return rounds.start(db, **arguments(body, ('program_id', 'round_id', 'start_beat'),
                                                    ('mode',)))
            if route == '/deliver':
                return evidence.deliver(db, **arguments(body, ('round_id', 'station_id', 'facts'),
                                                        ('ending', 'ambiguous')))
            if route == '/read':
                return read(db, **arguments(body, ('round_id',), ('from_sequence',)))
            if route == '/finish':
                return finish(db, **arguments(body, ('round_id', 'recap_id'), ('action',)))
            raise ApiError(404, 'route_unknown')

    return build_handler(dispatch)


def main():
    parser = argparse.ArgumentParser(description='Run the classroom cue service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', required=True, type=int)
    config = parser.parse_args()
    initialize_coach_store(config.db)
    run_http(config.port, build_coach_handler(config.db))


if __name__ == '__main__':
    main()
