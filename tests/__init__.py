from contextlib import ExitStack, contextmanager
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from queue import Queue
import subprocess
import sys
import tempfile
from threading import Thread

from intake.http import build_coach_handler, initialize_coach_store
from pedal.http import build_station_handler, initialize_station_store
from protocol import post


STATIONS = {'A': 'alpha', 'B': 'beta'}
EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'


@contextmanager
def serve(handler):
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def serve_coach_process(path):
    argv = [sys.executable, '-B', '-m', 'intake.http', '--db', str(path), '--port', '0']
    with subprocess.Popen(argv, stdout=subprocess.PIPE, text=True) as process:
        started = Queue()
        reader = Thread(target=lambda: started.put(process.stdout.readline()), daemon=True)
        reader.start()
        try:
            line = started.get(timeout=10)
            if not line:
                raise RuntimeError('Coach exited before reporting its listening port')
            yield json.loads(line)['port']
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            reader.join(timeout=5)


class Classroom:
    def __init__(self, folder, process_coach):
        self.folder = folder
        self.process_coach = process_coach
        self.servers = ExitStack()

    def reopen(self):
        self.servers.close()
        coach_path = self.folder / 'coach.sqlite'
        if self.process_coach:
            self.coach_port = self.servers.enter_context(serve_coach_process(coach_path))
        else:
            initialize_coach_store(coach_path)
            handler = build_coach_handler(coach_path)
            self.coach_port = self.servers.enter_context(serve(handler))
        self.ports = {}
        for role, station in STATIONS.items():
            path = self.folder / (station + '.sqlite')
            initialize_station_store(path, station, role)
            handler = build_station_handler(path, station, self.coach_port)
            self.ports[role] = self.servers.enter_context(serve(handler))

    def coach(self, path, **data):
        return post(self.coach_port, path, data)

    def station(self, role, path, **data):
        return post(self.ports[role], path, data)

    def prepare(self, action, **data):
        return self.coach('/prepare', action=action, program_id='P', **data)

    def ready(self, role):
        return self.prepare('ready', role=role, station_id=STATIONS[role])

    def setup(self):
        self.prepare('save', title='双人节奏练习')
        for role, station in STATIONS.items():
            self.prepare('bind', role=role, station_id=station)

    def start(self, start_beat=10):
        self.setup()
        for role in STATIONS:
            self.ready(role)
        snapshot = self.coach('/start', program_id='P', round_id='R', start_beat=start_beat)
        for role in STATIONS:
            self.station(role, '/attach', **snapshot)
        return snapshot

    def act(self, role, action, beat, request_id):
        return self.station(role, '/beat', round_id='R', station_id=STATIONS[role],
                            action=action, beat=beat, request_id=request_id)

    def press(self, role, beat):
        return self.act(role, 'press', beat, f'{role.lower()}{beat}')

    def advance(self, role, beat):
        return self.act(role, 'advance', beat, f'{role}.pass.{beat}')

    def stage(self, role, beat):
        self.press(role, beat)
        self.advance(role, beat)

    def end(self, role, beat):
        return self.act(role, 'terminal', beat, f'{role}.end.{beat}')

    def select(self, role, path, beats=(), ending=False, notices=()):
        return self.station(role, path, round_id='R', station_id=STATIONS[role], beats=list(beats),
                            include_terminal=ending, notice_beats=list(notices))

    def send(self, role, beats=(), ending=False, notices=()):
        return self.select(role, '/submit', beats, ending, notices)

    def read(self, from_sequence=1):
        return self.coach('/read', round_id='R', from_sequence=from_sequence)

    def finish(self, action='sign', recap='C', round_id='R'):
        return self.coach('/finish', round_id=round_id, recap_id=recap, action=action)


@contextmanager
def classroom(process_coach=False):
    with tempfile.TemporaryDirectory(prefix='classroom-') as folder:
        room = Classroom(Path(folder), process_coach)
        try:
            room.reopen()
            yield room
        finally:
            room.servers.close()


def trace(result):
    return [[cue['sequence'], cue['kind'], [[part['event_id'], part['beat']] for part in cue['members']]]
            for cue in result['cues']]


def load_example(name):
    return json.loads((EXAMPLES / name).read_text(encoding='utf-8'))


def replay(case):
    with classroom() as room:
        room.start(case['start_beat'])
        for role, actions in case['stations'].items():
            for action in actions:
                room.act(role, *action)
        reads = []
        for phase in case['deliveries_before_reads']:
            for role, beats, ending in phase:
                room.send(role, beats, ending)
            reads.append(room.read())
        return reads, room.finish()


def stage_pair_and_single(room):
    room.start()
    room.stage('A', 10)
    room.stage('A', 11)
    room.stage('B', 10)
    room.advance('B', 11)
    for role in STATIONS:
        room.end(role, 11)
    return {role: room.send(role, [10, 11], ending=True) for role in STATIONS}
