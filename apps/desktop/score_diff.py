"""Compare immutable event snapshots in quarter-note units, independent of Tk."""

from collections import defaultdict, deque
from dataclasses import dataclass

from session import ROLES

FIELDS = ("pitch", "start", "duration", "velocity")
INDEX = (3, 1, 2, 4)


@dataclass(frozen=True)
class Change:
    role: str
    old: tuple | None
    new: tuple | None

    @property
    def kind(self):
        if self.old is None:
            return "added"
        if self.new is None:
            return "removed"
        return "modified"

    @property
    def fields(self):
        if not self.old or not self.new:
            return ()
        return tuple(f for f, i in zip(FIELDS, INDEX) if self.old[i] != self.new[i])

    @property
    def notes(self):
        return tuple(n for n in (self.old, self.new) if n is not None)

    @property
    def start(self):
        return min(n[1] for n in self.notes)


def track_changes(role, old, new):
    # Stable IDs let a note move in all four dimensions at once. Regeneration
    # can change IDs, so cancel identical unmatched events as a multiset.
    a, b = ({n[0]: tuple(n) for n in notes} for notes in (old, new))
    remaining = defaultdict(deque)
    for ident, note in a.items():
        if ident in b:
            change = Change(role, note, b[ident])
            if change.fields:
                yield change
        else:
            remaining[note[1:]].append(note)
    for ident, note in b.items():
        if ident not in a:
            matches = remaining.get(note[1:])
            if matches:
                matches.popleft()
            else:
                yield Change(role, None, note)
    for group in remaining.values():
        for note in group:
            yield Change(role, note, None)


def merge_ranges(ranges, length, padding=0):
    """Clip and merge half-open intervals. Preserve real gaps between edits."""
    result = []
    for start, end in sorted(ranges):
        a, b = max(0, start - padding), min(length, end + padding)
        if b <= a:
            continue
        if result and a <= result[-1][1]:
            result[-1] = (result[-1][0], max(b, result[-1][1]))
        else:
            result.append((a, b))
    return tuple(result)


class ScoreDiff:
    def __init__(self, original, draft):
        self.length = max(original["lengthQN"], draft["lengthQN"])
        self.by_role = {}
        self.marks = {}
        self.ghosts = {}
        targets = {}
        spans = []
        for r in ROLES:
            changes = sorted(
                track_changes(r, original[r], draft[r]), key=lambda c: c.start
            )
            self.by_role[r] = changes
            for before in (False, True):
                marks, ghosts = {}, []
                for c in changes:
                    active, other = (c.old, c.new) if before else (c.new, c.old)
                    if active:
                        marks[active[0]] = c.kind
                    if other and (not active or other[1:4] != active[1:4]):
                        ghosts.append((other, c.kind))
                self.marks[r, before] = marks
                self.ghosts[r, before] = ghosts
            for c in changes:
                for n in reversed(c.notes):
                    # Chord tones at one onset share a navigation stop per track.
                    targets.setdefault((n[1], ROLES.index(r)), n[3])
                    spans.append((n[1], n[1] + n[2]))
        self.targets = [(t, i, targets[t, i]) for t, i in sorted(targets)]
        self.ranges = merge_ranges(spans, self.length)
        self.roles = {r for r in ROLES if self.by_role[r]}

    @property
    def bounds(self):
        return (self.ranges[0][0], self.ranges[-1][1]) if self.ranges else None

    def target(self, head, track, step):
        if not self.targets:
            return None
        if step > 0:
            return next(
                (p for p in self.targets if p[:2] > (head, track)), self.targets[0]
            )
        return next(
            (p for p in reversed(self.targets) if p[:2] < (head, track)),
            self.targets[-1],
        )
