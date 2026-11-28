import json

from cues.eligibility import RoundFacts, decide_next_cue
from intake.ambiguous import load_ambiguous
from intake.endings import get_ending, is_station_complete
from intake.evidence import BeatEvidence, confirmed_presses, missing_beats
from lesson.rounds import AMBIGUOUS_BEAT
from lesson.seating import ROLES
from protocol import encode


SCHEMA = '''
CREATE TABLE IF NOT EXISTS trial_cues (
    round_id TEXT NOT NULL REFERENCES rounds(round_id),
    sequence INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('single','pair')),
    roles TEXT NOT NULL,
    PRIMARY KEY (round_id, sequence)
);
'''


def is_trial(snapshot):
    return snapshot.mode == AMBIGUOUS_BEAT


class TrialFacts:
    """Round facts overlaid with one placement of an ambiguous declaration."""

    def __init__(self, base, declaration, chosen):
        self.base = base
        self.declaration = declaration
        self.chosen = chosen
        if declaration is None:
            self.station = None
            self.candidates = ()
            self.event_id = None
        else:
            self.station = declaration['station_id']
            self.candidates = tuple(declaration['beats'])
            self.event_id = declaration['request_id']

    def presses(self):
        presses = self.base.presses()
        if self.declaration is not None:
            presses = presses + [BeatEvidence(self.station, self.chosen, 'press', self.event_id)]
        return presses

    def evidence(self, station_id, beat):
        if station_id == self.station and beat in self.candidates:
            if beat == self.chosen:
                return BeatEvidence(station_id, beat, 'press', self.event_id)
            return BeatEvidence(station_id, beat, 'empty')
        return self.base.evidence(station_id, beat)

    def missing(self, station_id, first, last):
        gaps = self.base.missing(station_id, first, last)
        if station_id != self.station:
            return gaps
        return _uncovered(gaps, self.candidates)


def _uncovered(gaps, candidates):
    result = []
    for first, last in gaps:
        current = first
        for beat in sorted(candidates):
            if current <= beat <= last:
                if current < beat:
                    result.append([current, beat - 1])
                current = beat + 1
        if current <= last:
            result.append([current, last])
    return result


def trial_views(db, snapshot):
    """One view per possible placement; a single view once resolved or undeclared."""
    base = RoundFacts(db, snapshot)
    package = load_ambiguous(db, snapshot.round_id)
    if package is None:
        return [TrialFacts(base, None, None)]
    declaration = package['declaration']
    resolution = package['resolution']
    if resolution is not None:
        return [TrialFacts(base, declaration, resolution['beat'])]
    return [TrialFacts(base, declaration, beat) for beat in declaration['beats']]


def scenario_drafts(view, snapshot):
    used = set()
    drafts = []
    while True:
        draft = decide_next_cue(view, snapshot, used)
        if draft is None:
            return drafts
        drafts.append(draft)
        used.update(member.key for member in draft.members)


def _draft_key(draft):
    return draft.kind, tuple(member.role for member in draft.members)


def common_prefix(sequences):
    prefix = []
    for group in zip(*sequences):
        if len({_draft_key(draft) for draft in group}) != 1:
            break
        prefix.append(group[0])
    return prefix


def _issued_count(db, round_id):
    return db.execute('SELECT COUNT(*) FROM trial_cues WHERE round_id = ?', (round_id,)).fetchone()[0]


def issue_trial_cues(db, snapshot):
    issued = _issued_count(db, snapshot.round_id)
    prefix = common_prefix([scenario_drafts(view, snapshot) for view in trial_views(db, snapshot)])
    for sequence in range(issued + 1, len(prefix) + 1):
        draft = prefix[sequence - 1]
        roles = encode([member.role for member in draft.members])
        db.execute('INSERT INTO trial_cues VALUES (?, ?, ?, ?)',
                   (snapshot.round_id, sequence, draft.kind, roles))
    return max(issued, len(prefix)) + 1


def load_trial_cues(db, round_id, from_sequence=1):
    rows = db.execute('''
        SELECT sequence, kind, roles FROM trial_cues WHERE round_id = ? AND sequence >= ? ORDER BY sequence
    ''', (round_id, min(from_sequence, 2**63 - 1)))
    return [{'sequence': sequence, 'kind': kind, 'roles': json.loads(roles)}
            for sequence, kind, roles in rows]


def check_trial_coverage(db, snapshot):
    package = load_ambiguous(db, snapshot.round_id)
    declaration = None if package is None else package['declaration']
    resolution = None if package is None else package['resolution']
    unsettled = {}
    for role in ROLES:
        station = snapshot.stations[role]
        ending = get_ending(db, snapshot.round_id, station)
        missing = None if ending is None else missing_beats(db, snapshot, station,
                                                            snapshot.start_beat, ending)
        if missing and declaration is not None and station == declaration['station_id']:
            missing = _uncovered(missing, declaration['beats'])
        if not is_station_complete(ending, missing):
            unsettled[role] = {'station_id': station, 'terminal_beat': ending, 'missing': missing}
    unissued = []
    unexpected = []
    complete = not unsettled and resolution is not None
    if resolution is not None:
        view = TrialFacts(RoundFacts(db, snapshot), declaration, resolution['beat'])
        drafts = scenario_drafts(view, snapshot)
        issued = _issued_count(db, snapshot.round_id)
        used = {member.key for draft in drafts[:issued] for member in draft.members}
        expected = {(fact.station_id, fact.event_id)
                    for fact in confirmed_presses(db, snapshot.round_id)}
        expected.add((declaration['station_id'], declaration['request_id']))
        unissued = [list(key) for key in sorted(expected - used)]
        unexpected = [list(key) for key in sorted(used - expected)]
        complete = complete and not unissued and not unexpected
    return {'complete': complete, 'stations': unsettled, 'unissued': unissued,
            'unexpected': unexpected, 'resolved': resolution is not None}
