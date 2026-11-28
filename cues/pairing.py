from dataclasses import dataclass


@dataclass(frozen=True)
class CueMember:
    station_id: str
    role: str
    beat: int
    event_id: str

    @property
    def key(self):
        return self.station_id, self.event_id


@dataclass(frozen=True)
class CueDraft:
    kind: str
    members: tuple[CueMember, ...]


def press_order_key(member):
    return member.beat, member.role


def partner_beats(member):
    return range(member.beat, member.beat + 3)


def make_cue_draft(first, partner=None):
    if partner is None:
        return CueDraft('single', (first,))
    return CueDraft('pair', (first, partner))
