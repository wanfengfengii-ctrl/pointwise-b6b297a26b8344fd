from dataclasses import dataclass

from protocol import ApiError, identifier


SCHEMA = '''
CREATE TABLE IF NOT EXISTS programs (
    program_id TEXT PRIMARY KEY,
    title TEXT NOT NULL
);
'''


@dataclass(frozen=True)
class TrainingProgram:
    program_id: str
    title: str


def save_program(db, program_id, title):
    program = TrainingProgram(identifier(program_id), identifier(title))
    db.execute('''
        INSERT INTO programs VALUES (?, ?)
        ON CONFLICT(program_id) DO UPDATE SET title = excluded.title
    ''', (program.program_id, program.title))
    return program


def load_program(db, program_id):
    identifier(program_id)
    row = db.execute('SELECT program_id, title FROM programs WHERE program_id = ?',
                     (program_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'program_unknown')
    return TrainingProgram(*row)
