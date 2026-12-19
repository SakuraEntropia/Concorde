"""Local, opt-in keyword feedback. No prompts, project IDs or model inputs."""

from collections import Counter
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys

import projects
import suggestions

LIMIT = 200
MIN_VOTES = 3
SCHEMA = "concorde.keyword-preferences/1"
# A bare ID cannot distinguish, for example, slow and fast tempo.
WORDS = {key: word.zh for key, word in suggestions.CATALOG.items()
         if "number" not in word.mapping}


def local_path():
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "Concorde" / "keyword-preferences.json"
    return projects.recent_path().with_name("keyword-preferences.json")


def valid(event):
    return (isinstance(event, (list, tuple)) and len(event) in (2, 3)
            and all(isinstance(k, str) and k in WORDS for k in event[1:])
            and ((len(event) == 2 and event[0] in ("accept", "reject"))
                 or (len(event) == 3 and event[0] == "prefer" and event[1] != event[2])))


@dataclass(frozen=True)
class Profile:
    enabled: bool = False
    events: tuple = ()
    unreadable: bool = False


class Store:
    def __init__(self, path=None):
        self.path = local_path() if path is None else Path(path)

    def read(self):
        try:
            with self.path.open("rb") as f:
                data = json.loads(f.read(65537))
                if f.tell() > 65536:
                    raise ValueError
            if (isinstance(data, dict) and set(data) == {"schema", "enabled", "events"}
                    and data["schema"] == SCHEMA and type(data["enabled"]) is bool
                    and isinstance(data["events"], list) and len(data["events"]) <= LIMIT
                    and all(valid(e) for e in data["events"])):
                return Profile(data["enabled"], tuple(map(tuple, data["events"])))
        except FileNotFoundError:
            return Profile()
        except (OSError, ValueError, RecursionError):
            pass
        return Profile(unreadable=True)

    def _save(self, enabled, events):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        projects.atomic(self.path, dict(schema=SCHEMA, enabled=enabled, events=events))

    def set_enabled(self, enabled):
        profile = self.read()
        if type(enabled) is not bool or profile.unreadable:
            raise ValueError("无法更改本地偏好设置。")
        self._save(enabled, profile.events)

    def record(self, *event):
        profile = self.read()
        if not profile.enabled or not valid(event):
            return False
        self._save(True, (profile.events + (event,))[-LIMIT:])
        return True

    def reset(self):
        self._save(self.read().enabled, ())

    def delete(self):
        self.path.unlink(missing_ok=True)


def eligible(item):
    return (item.source in ("local", "inferred") and item.value.concept in WORDS
            and item.decision.status == "pending" and not item.decision.locked
            and item.decision.edit is None and item.value.scope == "whole")


def rank(doc, profile):
    """Presentation only. Move at most one favorite and one disfavored keyword."""
    base = suggestions.pending(doc)
    if not profile.enabled or len(profile.events) < MIN_VOTES:
        return base, {}
    positive, negative = Counter(), Counter()
    for action, key, *other in profile.events:
        if action == "reject":
            negative[key] += 1
        else:
            positive[key] += 1
            if other:
                negative[other[0]] += 1

    scores = {}
    for item in base:
        key = item.value.concept
        if eligible(item) and positive[key] + negative[key] >= MIN_VOTES:
            net = positive[key] - negative[key]
            if abs(net) >= 2:
                scores[item.ref] = net
    # A manual edit can invalidate previously offered suggestions. In this case
    # preserve the original groups until the draft is analyzed again.
    if not scores or not all(suggestions.compatible(doc, i) for i in base):
        return base, {}
    high = max(scores, key=scores.get)
    low = min(scores, key=scores.get)
    moves = {}
    if scores[high] > 0:
        moves[high] = -1
    if scores[low] < 0:
        moves[low] = 1
    reasons = {}
    for item in base:
        if item.ref in moves:
            k = item.value.concept
            direction = "优先" if moves[item.ref] < 0 else "后移"
            reasons[item.ref] = (direction, f"本地偏好 · 支持 {positive[k]} / 反对 {negative[k]}")
    return tuple(sorted(base, key=lambda i: moves.get(i.ref, 0))), reasons
