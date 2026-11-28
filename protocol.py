from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sqlite3


class ApiError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


def identifier(value):
    if not isinstance(value, str) or not value.strip():
        raise ApiError(400, 'invalid_identifier')
    return value


def integer(value):
    if type(value) is not int:
        raise ApiError(400, 'invalid_integer')
    return value


def arguments(value, required, optional=()):
    if not isinstance(value, dict):
        raise ApiError(400, 'expected_object')
    keys = set(value)
    if not set(required) <= keys <= set(required) | set(optional):
        raise ApiError(400, 'invalid_fields')
    return value


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False)


def ensure_column(db, table, column, definition):
    rows = db.execute(f'PRAGMA table_info({table})').fetchall()
    if rows and all(row[1] != column for row in rows):
        db.execute(f'ALTER TABLE {table} ADD COLUMN {definition}')


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        db.execute('PRAGMA foreign_keys = ON')
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db, write=True):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def build_handler(dispatch):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if size <= 0:
                    raise ValueError('missing body')
                body = json.loads(self.rfile.read(size))
            except (ValueError, UnicodeError, RecursionError):
                self.respond(400, {'error': 'invalid_json'})
                return
            try:
                result = dispatch(self.path, body)
            except ApiError as exc:
                self.respond(exc.status, {'error': exc.code})
                return
            self.respond(200, result)

        def respond(self, status, value):
            body = encode(value).encode('ascii')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    return Handler


def run_http(port, handler):
    with ThreadingHTTPServer(('127.0.0.1', port), handler) as server:
        print(encode({'port': server.server_port}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return


def post(port, path, value):
    client = HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        client.request('POST', path, encode(value), {'Content-Type': 'application/json'})
        response = client.getresponse()
        result = json.loads(response.read())
        if response.status != 200:
            raise ApiError(response.status, result['error'])
        return result
    finally:
        client.close()
