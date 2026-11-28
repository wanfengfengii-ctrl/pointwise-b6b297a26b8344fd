import argparse
from http.client import HTTPConnection
import json

from check_project import main as run_regression
from pedal.http import build_station_handler
from protocol import ApiError, encode, post
from tests import STATIONS, classroom, serve, trace


COMMON = [
    {"sequence": 1, "kind": "pair", "roles": ["A", "B"]},
    {"sequence": 2, "kind": "single", "roles": ["B"]},
]
MEMBERS = {
    11: [[1, "pair", [["a10", 10], ["x", 11]]], [2, "single", [["b12", 12]]]],
    13: [[1, "pair", [["a10", 10], ["b12", 12]]], [2, "single", [["x", 13]]]],
}
B = {"round_id": "R", "station_id": STATIONS["B"]}
REGISTER = {"action": "register", "request_id": "x", "beats": [11, 13]}


def conflict(call):
    try:
        call()
    except ApiError as error:
        assert error.status == 409, (error.status, error.code)
    else:
        raise AssertionError("Expected HTTP 409")


def discard_resolution(port, request):
    connection = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        connection.request("POST", "/ambiguous", encode({**B, **request}),
                           {"Content-Type": "application/json"})
        with connection.getresponse() as response:
            assert response.status == 200, response.status
    finally:
        connection.close()


def baseline():
    for actual in (None, 11, 13):
        with classroom() as room:
            room.start()
            room.press("A", 10)
            stamps = [(12, "b12")]
            if actual is not None:
                stamps.append((actual, "x"))
            for beat, event_id in sorted(stamps):
                room.act("B", "press", beat, event_id)
            room.end("A", 13)
            room.end("B", 13)
            room.send("A", [10, 11, 12, 13], ending=True)
            room.send("B", [10, 12] if actual is None else [10, 11, 12, 13], ending=True)
            result = room.read()
            recap = room.finish()
            if actual is None:
                assert result["cues"] == [] and recap["state"] == "waiting", (result, recap)
            else:
                assert trace(result) == MEMBERS[actual], result
                assert recap["state"] == "closed" and trace(recap) == MEMBERS[actual], recap
            print(json.dumps({"v1_actual": actual, "trace": trace(result), "recap": recap["state"]}))


def trial(actual, *, reverse=False, with_b12=True):
    with classroom(process_coach=True) as room:
        room.setup()
        for role in STATIONS:
            room.ready(role)
        snapshot = room.coach("/start", program_id="P", round_id="R", start_beat=10,
                              mode="ambiguous_beat")
        assert snapshot["mode"] == "ambiguous_beat", snapshot
        for role in STATIONS:
            room.station(role, "/attach", **snapshot)
        room.press("A", 10)
        room.end("A", 13)
        room.send("A", [10, 11, 12, 13], ending=True)

        selection = {"beats": [10, 12], "include_terminal": True, "include_ambiguous": True}
        resolve = {"action": "resolve", "event_id": "x", "beat": actual, "request_id": "resolved"}
        room.servers.close()
        handler = build_station_handler(room.folder / "beta.sqlite", B["station_id"], room.coach_port)
        with serve(handler) as port:
            def station(path, **body):
                return post(port, path, {**B, **body})

            declaration = station("/ambiguous", **REGISTER)
            assert declaration == {**B, **REGISTER}, declaration
            conflict(lambda: station("/ambiguous", **resolve))
            conflict(lambda: station("/beat", action="press", beat=11, request_id="extra"))
            if with_b12:
                station("/beat", action="press", beat=12, request_id="b12")
            conflict(lambda: station("/beat", action="terminal", beat=12, request_id="short"))
            passed = station("/beat", action="advance", beat=13, request_id="passed")
            station("/beat", action="terminal", beat=13, request_id="ended")
            conflict(lambda: station("/collect", beats=[11]))
            first = station("/collect", beats=[10], include_ambiguous=True)
            old = station("/collect", **selection)
            assert old["ambiguous"] == declaration, old
            if reverse:
                discard_resolution(port, resolve)

        room.reopen()
        before = None
        if not reverse:
            room.coach("/deliver", **first)
            if with_b12:
                contradicted = {"beat": 11, "kind": "empty", "receipt": passed}
                conflict(lambda: room.coach("/deliver", **{**old, "facts": old["facts"] + [contradicted]}))
                assert room.read()["cues"] == [], "Rejected delivery made b12 visible"
            room.coach("/deliver", **old)
            before = room.read()
            assert before["cues"] == (COMMON if with_b12 else []), before
            assert before["state"] == "waiting" and room.finish()["state"] == "waiting", before
            discard_resolution(room.ports["B"], resolve)
            room.reopen()
            assert room.read() == before, "Reopen changed issued cues before resolution arrived"

        received = room.station("B", "/collect", **B, **selection)
        resolution = received["ambiguous"]
        assert resolution == {**B, **resolve, "declaration": declaration}, resolution
        assert room.station("B", "/ambiguous", **B, **resolve) == resolution
        conflict(lambda: room.station("B", "/ambiguous", **B, **{**resolve, "beat": 24 - actual}))
        assert room.station("B", "/submit", **B, **selection) == received
        room.coach("/deliver", **old)
        after = room.read()
        if with_b12:
            wanted = COMMON
            actual_trace = MEMBERS[actual]
        else:
            wanted = [{"sequence": 1, "kind": "single", "roles": ["A"]}, COMMON[1]]
            actual_trace = [[1, "single", [["a10", 10]]], [2, "single", [["x", 13]]]]
        assert after["cues"] == wanted and after["next_sequence"] == 3, after
        assert after["state"] == "complete" and room.read(2)["cues"] == wanted[1:], after
        recap = room.finish()
        assert recap["state"] == "closed" and trace(recap) == actual_trace, recap
        assert recap["resolution"] == resolution, recap
        room.reopen()
        assert room.finish(action="get") == recap
        assert room.read() == after
        return {"resolved_beat": actual, "resolution_arrived_first": reverse,
                "before": before, "after": after, "recap": recap}


def main():
    parser = argparse.ArgumentParser(description="青禾课堂待定拍位对照")
    parser.add_argument("mode", choices=("baseline", "verify", "demo"))
    mode = parser.parse_args().mode
    if mode == "baseline":
        baseline()
        return 0
    if mode == "verify":
        status = run_regression()
        if status:
            return status
    for actual in (11, 13):
        print(json.dumps(trial(actual), ensure_ascii=False))
    if mode == "verify":
        print(json.dumps(trial(13, reverse=True), ensure_ascii=False))
        print(json.dumps(trial(13, with_b12=False), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
