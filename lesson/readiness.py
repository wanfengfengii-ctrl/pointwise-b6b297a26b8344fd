from dataclasses import asdict

from lesson.program import load_program, save_program
from lesson.seating import ROLES, load_seating, register_station, require_role
from protocol import ApiError, arguments, identifier, transaction


def confirm_ready(db, program_id, role, station_id):
    load_program(db, program_id)
    require_role(role)
    identifier(station_id)
    updated = db.execute('''
        UPDATE seating SET ready = 1 WHERE program_id = ? AND role = ? AND station_id = ?
    ''', (program_id, role, station_id))
    if updated.rowcount != 1:
        raise ApiError(409, 'station_mismatch')


def get_readiness(db, program_id):
    program = load_program(db, program_id)
    bindings = load_seating(db, program_id)
    return {
        'program': asdict(program),
        'stations': {role: asdict(bindings[role]) if role in bindings else None for role in ROLES},
    }


def prepare(db, body):
    arguments(body, ('action', 'program_id'), ('title', 'role', 'station_id'))
    action = body['action']
    program_id = body['program_id']
    with transaction(db, write=action != 'status'):
        if action == 'save':
            arguments(body, ('action', 'program_id', 'title'))
            save_program(db, program_id, body['title'])
        elif action in ('bind', 'ready'):
            arguments(body, ('action', 'program_id', 'role', 'station_id'))
            operation = register_station if action == 'bind' else confirm_ready
            operation(db, program_id, body['role'], body['station_id'])
        elif action == 'status':
            arguments(body, ('action', 'program_id'))
        else:
            raise ApiError(400, 'invalid_action')
        return get_readiness(db, program_id)
