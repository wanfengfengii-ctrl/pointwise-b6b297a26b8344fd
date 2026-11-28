from http.client import HTTPException

from pedal.ambiguous import load_declaration, load_resolution
from pedal.clock import read_passed_beats
from pedal.presses import read_presses
from pedal.receipts import get_receipt
from pedal.session import load_session
from protocol import ApiError, integer, post, transaction


def _beat_set(values):
    if not isinstance(values, list):
        raise ApiError(400, 'expected_beats')
    return {integer(value) for value in values}


def collect_delivery_facts(db, round_id, station_id, beats, include_terminal=False,
                           notice_beats=None, include_ambiguous=False):
    selected = _beat_set(beats)
    notices = set() if notice_beats is None else _beat_set(notice_beats)
    if (type(include_terminal) is not bool or type(include_ambiguous) is not bool
            or selected & notices):
        raise ApiError(400, 'invalid_selection')
    with transaction(db, write=False):
        session = load_session(db, round_id, station_id)
        declaration = load_declaration(db, round_id, station_id)
        if declaration is not None:
            candidates = set(declaration['beats'])
            if selected & candidates or notices & candidates:
                raise ApiError(409, 'beat_ambiguous')
        presses = read_presses(db, session)
        passed = read_passed_beats(db, session, selected - presses.keys())
        facts = []
        receipts = {}

        def proof(request_id):
            if request_id not in receipts:
                receipts[request_id] = get_receipt(db, round_id, station_id, request_id)
            return receipts[request_id]

        for beat in sorted(selected):
            if beat in presses:
                facts.append({'beat': beat, 'kind': 'press', 'receipt': proof(presses[beat].request_id)})
            elif beat in passed:
                _, request_id = passed[beat]
                facts.append({'beat': beat, 'kind': 'empty', 'receipt': proof(request_id)})
            else:
                raise ApiError(409, 'beat_unconfirmed')
        for beat in sorted(notices):
            if beat not in presses:
                raise ApiError(409, 'press_unconfirmed')
            facts.append({'beat': beat, 'kind': 'pending_press', 'event_id': presses[beat].request_id})
        ending = None
        if include_terminal:
            if session.terminal_request is None:
                raise ApiError(409, 'terminal_unconfirmed')
            ending = proof(session.terminal_request)
        result = {'round_id': round_id, 'station_id': station_id, 'facts': facts, 'ending': ending}
        if include_ambiguous and declaration is not None:
            resolution = load_resolution(db, round_id, station_id)
            result['ambiguous'] = declaration if resolution is None else resolution
        return result


def submit_delivery(db, coach_port, **selection):
    facts = collect_delivery_facts(db, **selection)
    try:
        return post(coach_port, '/deliver', facts)
    except (OSError, HTTPException) as exc:
        raise ApiError(503, 'coach_unavailable') from exc
