"""One disposable comparison session. The project is never a generation target."""

from copy import deepcopy
from dataclasses import dataclass, field, replace
import json
from uuid import uuid4

from arrangement import arrange
from change_summary import summaries
from compatibility_checker import Validation, check, data_error
from score_diff import ScoreDiff, merge_ranges
from session import ROLES, RequestIssue
from variation_generator import Scope, arrange_take, confirmed, grid, interpret, variation


@dataclass(frozen=True)
class TrackSource:
    label: str
    uid: str
    events: tuple

    @classmethod
    def capture(cls, take, role):
        return cls(take.label, take.uid, tuple(map(tuple, take.score[role])))

    def matches(self, take, role):
        if take.params["sources"].get(role) != (self.label, self.uid):
            return False
        edits = take.params["adjusted"].get(role, {})
        return take.score[role] == [
            [key, t, d, edits.get(key, p), v, tie] for key, t, d, p, v, tie in self.events
        ]


@dataclass
class Candidate:
    label: str
    name: str
    base_id: str
    intent: Scope
    score: dict
    params: dict
    validation: Validation
    diff: ScoreDiff
    summary: list
    uid: str = field(default_factory=lambda: uuid4().hex)
    favorite: bool = False
    sources: dict = field(default_factory=dict, repr=False)

    def __post_init__(self):
        self._snapshot = self._content()

    def _content(self):
        return json.dumps([self.uid, self.label, self.score, self.params], sort_keys=True)

    def verify(self):
        if self._content() != self._snapshot:
            raise RequestIssue("方案数据或来源已更改，请重新生成。")
        if self.label == "M" and any(
            r not in self.sources or not self.sources[r].matches(self, r) for r in ROLES
        ):
            raise RequestIssue("组合与所选轨道快照不一致，请重新选轨。")

    def snapshot(self):
        """Standalone data for a future version store, never a live score reference."""
        from dataclasses import asdict

        return dict(
            id=self.uid,
            original=self.base_id,
            label=self.label,
            name=self.name,
            intent=asdict(self.intent),
            confirmedIntent=self.intent.controls.packet(),
            parameters=deepcopy(self.params),
            score=deepcopy(self.score),
            summary=[asdict(item) for item in self.summary],
            validation=asdict(self.validation),
            favorite=self.favorite,
        )


def identity(score):
    # Exclude IDs and velocities so a slight change of dynamics cannot masquerade as a take.
    return tuple(tuple(sorted(tuple(n[1:4]) for n in score[r])) for r in ROLES)


def describe(base, label, name, score, params, validation, sources=None):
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
        sources=sources or {},
    )


def generate(base, label, mode, revision, others, template=None):
    base.verify()
    seed = (mode + 1) * 100000 + revision if template is not None else None
    score = (arrange_take(template, base.intent, mode, revision, seed)
             if template is not None else variation(base.score, base.intent, mode, revision))
    if identity(score) in others:
        raise RequestIssue("选区内没有更多不同的节奏或音高，建议扩大选区。")
    validation = check(base.score, score, base.intent)
    if not validation.ok:
        raise RequestIssue(validation.errors[0])
    names = ("原编配", "短奏留白", "节奏递进") if template is not None else ("力量感", "电影感", "情绪递进")
    name = "精确改写" if base.intent.exact else names[mode]
    return describe(
        base, label, name, score,
        dict(strategy=name, mode=mode, revision=revision, seed=seed), validation
    )


class CombinationEngine:
    """Copy selected tracks, preserving earlier revisions in pending and saved mixes."""

    def __init__(self, base, initial=None):
        self.base = base
        self.history = []
        self.current = self.whole(initial or base)

    def whole(self, source):
        self._compatible(source)
        params = {
            "sources": {r: (source.label, source.uid) for r in ROLES},
            "adjusted": {},
        }
        return describe(
            self.base,
            "M",
            "自由组合",
            deepcopy(source.score),
            params,
            source.validation,
            {r: TrackSource.capture(source, r) for r in ROLES},
        )

    def _compatible(self, source):
        self.base.verify()
        source.verify()
        if source.base_id != self.base.uid or source.intent != self.base.intent:
            raise RequestIssue("来源的原版、速度或选区不一致。")
        if source.uid == self.base.uid:
            return
        error = data_error(self.base.score, source.score, self.base.intent)
        if error:
            raise RequestIssue(error)

    def _push(self, take):
        self.history = (self.history + [self.current])[-24:]
        self.current = take
        return take

    def choose(self, source, role=None):
        self.current.verify()
        if source.label == "M" or role is not None and role not in ROLES:
            raise RequestIssue("请选择原版或候选中的有效轨道。")
        if role is None:
            if grid(source.score) != grid(self.current.score):
                raise RequestIssue("该来源的长度、段落或和声不同，不能整列选用。")
            return self._push(self.whole(source))
        self._compatible(source)
        if source.score[role] and grid(source.score) != grid(self.current.score):
            raise RequestIssue("该轨的长度、段落或和声不兼容，请选用同一编配的轨道。")
        score = deepcopy(self.current.score)
        score[role] = deepcopy(source.score[role])
        params = deepcopy(self.current.params)
        params["sources"][role] = (source.label, source.uid)
        params["adjusted"].pop(role, None)
        sources = {**self.current.sources, role: TrackSource.capture(source, role)}
        return self._draft(score, params, sources)

    def _draft(self, score, params, sources):
        error = data_error(self.base.score, score, self.base.intent)
        if error:
            raise RequestIssue(error)
        return self._push(
            describe(self.base, "M", "自由组合", score, params, Validation(), sources)
        )

    def adjust(self, issue):
        self.current.verify()
        if issue not in self.current.validation.advice or issue.suggested is None:
            raise RequestIssue("这处不能安全调整，请尝试换轨。")
        score = deepcopy(self.current.score)
        event = next(n for n in score[issue.role] if n[0] == issue.event)
        event[3] = issue.suggested
        params = deepcopy(self.current.params)
        params["adjusted"].setdefault(issue.role, {})[issue.event] = issue.suggested
        return self._draft(score, params, self.current.sources.copy())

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
        self, doc, text, focus, span, modern, control, bpm, count, protected=(),
        *, generation=None, operation=""
    ):
        if count not in (1, 2, 3) or (span is not None and not
                                      0 <= span[0] < span[1] <= doc["lengthQN"]):
            raise RequestIssue("请选择有效的时间范围和 1–3 个方案。")
        self.template = None
        self.original_bpm = bpm
        if generation is not None:
            intent = confirmed(generation, span, focus, control, protected, modern, bpm, operation)
        elif span is not None:
            intent = interpret(text, span, focus, control, protected, modern, bpm)
        else:
            raise RequestIssue("整曲生成需要已确认的意图。")
        intent.contract.preflight(doc)
        if intent.whole:
            template, _, _ = arrange(deepcopy(doc), intent.controls, focus,
                                     (0, doc["lengthQN"]), modern, 0, contract=intent.contract)
            for role in ROLES:
                if role not in intent.tracks:
                    template[role] = deepcopy(doc[role])
            self.template = template
            intent = replace(intent, grid=grid(template), span=(0, template["lengthQN"]))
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
                take = generate(self.base, letter, mode, 0, self.identities(), self.template)
            except RequestIssue as err:
                errors.append(str(err))
                continue
            self.versions[letter] = take
        if len(self.versions) == 1:
            raise RequestIssue(errors[0])
        if errors:
            self.notice = f"仅生成 {len(self.versions) - 1} 版 · {errors[0]}"
        self.mix = CombinationEngine(self.base, self.versions["B"] if intent.whole else None)

    def approved(self, take, doc, bpm, modern):
        """Check the actual selection and its exact revision before the one commit."""
        self.base.verify()
        expected = self.mix.current if take.label == "M" else self.versions.get(take.label)
        if (take is not expected or take is self.base or doc != self.base.score
                or take.base_id != self.base.uid or take.intent != self.base.intent
                or bpm != self.original_bpm or modern != self.base.intent.modern):
            raise RequestIssue("工程或候选版本已失效，请重新生成。")
        take.verify()
        if not take.validation.ok:
            raise RequestIssue("请先解决冲突，并等待检查通过。")
        error = data_error(doc, take.score, self.base.intent)
        if error:
            raise RequestIssue(error)
        self.base.intent.contract.verify(doc, take.score, bpm=self.base.intent.bpm)
        return deepcopy(take.score)

    @property
    def ranges(self):
        return merge_ranges(
            (interval for v in (*self.versions.values(), self.mix.current) for interval in v.diff.ranges),
            max(self.base.score["lengthQN"], self.base.intent.span[1]),
        )

    def identities(self):
        return {identity(v.score) for v in self.versions.values()}

    def regenerate(self, letter):
        """Worker operation. Publishing the new version belongs to the Tk thread."""
        if letter not in self.versions or letter == "A":
            raise RequestIssue("请选择已有的候选版本。")
        if self.base.intent.exact:
            raise RequestIssue("精确指令只有一个结果。")
        old = self.versions[letter]
        old.verify()
        return generate(
            self.base,
            letter,
            old.params["mode"],
            old.params["revision"] + 1,
            self.identities(),
            self.template,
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
