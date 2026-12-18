"""One disposable comparison session. The project is never a generation target."""

from copy import deepcopy
from dataclasses import dataclass, field
from uuid import uuid4

from change_summary import summaries
from compatibility_checker import Validation, check, data_error
from score_diff import ScoreDiff, merge_ranges
from session import ROLES, RequestIssue
from variation_generator import Intent, interpret, variation


@dataclass
class Candidate:
    label: str
    name: str
    base_id: str
    intent: Intent
    score: dict
    params: dict
    validation: Validation
    diff: ScoreDiff
    summary: list
    uid: str = field(default_factory=lambda: uuid4().hex)
    favorite: bool = False

    def snapshot(self):
        """Standalone data for a future version store, never a live score reference."""
        from dataclasses import asdict

        return dict(
            id=self.uid,
            original=self.base_id,
            label=self.label,
            name=self.name,
            intent=asdict(self.intent),
            parameters=deepcopy(self.params),
            score=deepcopy(self.score),
            summary=[asdict(item) for item in self.summary],
            validation=asdict(self.validation),
            favorite=self.favorite,
        )


def identity(score):
    # Exclude IDs and velocities so a slight change of dynamics cannot masquerade as a take.
    return tuple(tuple(sorted(tuple(n[1:4]) for n in score[r])) for r in ROLES)


def describe(base, label, name, score, params, validation):
    diff = ScoreDiff(base.score, score)
    return Candidate(
        label,
        name,
        base.uid,
        base.intent,
        score,
        params,
        validation,
        diff,
        summaries(diff, base.score, score),
    )


def generate(base, label, mode, revision, others):
    score = variation(base.score, base.intent, mode, revision)
    if identity(score) in others:
        raise RequestIssue("选区内没有更多不同的节奏或音高，建议扩大选区。")
    validation = check(base.score, score, base.intent)
    if not validation.ok:
        raise RequestIssue(validation.errors[0])
    name = "精确改写" if base.intent.exact else ("力量感", "电影感", "情绪递进")[mode]
    return describe(
        base, label, name, score, dict(mode=mode, revision=revision), validation
    )


class CombinationEngine:
    """Copy selected tracks, preserving earlier revisions in pending and saved mixes."""

    def __init__(self, base):
        self.base = base
        self.history = []
        self.current = self.whole(base)

    def whole(self, source):
        self._compatible(source)
        params = {
            "sources": {r: (source.label, source.uid) for r in ROLES},
            "adjusted": [],
        }
        return describe(
            self.base,
            "M",
            "自由组合",
            deepcopy(source.score),
            params,
            source.validation,
        )

    def _compatible(self, source):
        if source.base_id != self.base.uid or source.intent != self.base.intent:
            raise RequestIssue("来源的原版、速度或选区不一致。")
        error = data_error(self.base.score, source.score, self.base.intent)
        if error:
            raise RequestIssue(error)

    def _push(self, take):
        self.history = (self.history + [self.current])[-24:]
        self.current = take
        return take

    def choose(self, source, role=None):
        if role is None:
            return self._push(self.whole(source))
        self._compatible(source)
        score = deepcopy(self.current.score)
        score[role] = deepcopy(source.score[role])
        if role == "keys":
            score["harmony"] = deepcopy(source.score["harmony"])
        params = deepcopy(self.current.params)
        params["sources"][role] = (source.label, source.uid)
        if "regions" in params:
            for edit in params["regions"]:
                edit["tracks"] = [r for r in edit["tracks"] if r != role]
            params["regions"] = [m for m in params["regions"] if m["tracks"]]
        params["adjusted"] = [r for r in params["adjusted"] if r != role]
        return self._draft(score, params)

    def _draft(self, score, params):
        error = data_error(self.base.score, score, self.base.intent)
        if error:
            raise RequestIssue(error)
        return self._push(
            describe(self.base, "M", "自由组合", score, params, Validation())
        )

    def adjust(self, issue):
        if issue not in self.current.validation.advice or issue.suggested is None:
            raise RequestIssue("这处不能安全调整，请尝试换轨。")
        score = deepcopy(self.current.score)
        event = next(n for n in score[issue.role] if n[0] == issue.event)
        event[3] = issue.suggested
        params = deepcopy(self.current.params)
        if issue.role not in params["adjusted"]:
            params["adjusted"].append(issue.role)
        return self._draft(score, params)

    def restore(self, take):
        self._compatible(take)
        if take.label == "M":
            return self._push(deepcopy(take))
        return self.choose(take)

    def undo(self):
        if self.history:
            self.current = self.history.pop()
        return self.current


class CandidateManager:
    def __init__(
        self, doc, text, focus, span, modern, control, bpm, count, protected=()
    ):
        if count not in (1, 2, 3) or not 0 <= span[0] < span[1] <= doc["lengthQN"]:
            raise RequestIssue("请选择有效的时间范围和 1–3 个方案。")
        intent = interpret(text, span, focus, control, protected, modern, bpm)
        uid = uuid4().hex
        diff = ScoreDiff(doc, doc)
        self.base = Candidate(
            "A",
            "原版",
            uid,
            intent,
            deepcopy(doc),
            {},
            Validation(),
            diff,
            summaries(diff, doc, doc),
            uid,
        )
        self.versions = {"A": self.base}
        self.saved = {}
        self.notice = ""
        if intent.exact and count > 1:
            self.notice = "精确指令只有一个结果，已生成 B。"
        errors = []
        for mode in range(1 if intent.exact else count):
            letter = "ABCD"[len(self.versions)]
            try:
                take = generate(self.base, letter, mode, 0, self.identities())
            except RequestIssue as err:
                errors.append(str(err))
                continue
            self.versions[letter] = take
        if len(self.versions) == 1:
            raise RequestIssue(errors[0])
        if errors:
            self.notice = f"仅生成 {len(self.versions) - 1} 版 · {errors[0]}"
        self.mix = CombinationEngine(self.base)

    @property
    def ranges(self):
        return merge_ranges(
            (interval for v in self.versions.values() for interval in v.diff.ranges),
            self.base.score["lengthQN"],
        )

    def identities(self):
        return {identity(v.score) for v in self.versions.values()}

    def regenerate(self, letter):
        """Worker operation. Publishing the new version belongs to the Tk thread."""
        if letter == "A" or self.base.intent.exact:
            raise RequestIssue("精确指令只有一个结果。")
        old = self.versions[letter]
        return generate(
            self.base,
            letter,
            old.params["mode"],
            old.params["revision"] + 1,
            self.identities(),
        )

    def bookmark(self, take):
        if take.uid in self.saved:
            del self.saved[take.uid]
            take.favorite = False
        else:
            if len(self.saved) >= 16:
                raise RequestIssue("本轮已收藏 16 版，请先取消一项。")
            take.favorite = True
            self.saved[take.uid] = deepcopy(take)
