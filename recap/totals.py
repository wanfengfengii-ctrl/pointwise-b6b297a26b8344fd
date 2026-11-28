from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class CueTotals:
    single: int
    pair: int


def count_cue_types(cues):
    counts = Counter(cue.kind for cue in cues)
    return CueTotals(single=counts['single'], pair=counts['pair'])
