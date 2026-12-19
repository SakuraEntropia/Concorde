"""Model-independent scene requests. Only explicit generation starts the worker."""
from copy import deepcopy
from dataclasses import dataclass
from threading import Event
from time import perf_counter
from typing import Protocol

import harness_replay
import local_midi
from intent import Intent
from music_ir import MusicIR, require
from music_render import measurements
from session import RequestIssue, ROLES, review


def protected_regions(intent):
    regions = []
    if intent.keepLead:
        regions.append(["upper", 0, intent.bars * 4])
    if intent.preserveFirstBars:
        regions.append(["all", 0, intent.preserveFirstBars * 4])
    return regions


@dataclass(frozen=True)
class GenerationRequest:
    project: dict
    intent: Intent
    music_ir: MusicIR
    bpm: int
    time_markers: list
    track_constraints: dict
    protected_regions: list
    seed: int | None = None
    modern: bool = True

    @classmethod
    def from_ir(cls, project, ir, seed=None, modern=True):
        ir = MusicIR.from_packet(ir.packet())
        intent = ir.compile().checked()
        return cls(deepcopy(project), intent, ir, ir.bpm, deepcopy(ir.time_markers),
                   deepcopy(ir.track_constraints), protected_regions(intent), seed, modern)


@dataclass
class GenerationResult:
    score: dict
    engine_id: str
    model_version: str | None
    applied_constraints: dict
    unexecuted: list
    validation: dict
    elapsed_seconds: float
    edit: object
    run: dict


class GenerationEngine(Protocol):
    def generate(self, request: GenerationRequest, previous=None, *, cancel=None,
                 progress=None) -> GenerationResult: ...


class _SceneEngine:
    cue_phrases = False

    def _client(self):
        raise NotImplementedError

    def generate(self, request, previous=None, *, cancel=None, progress=None):
        start = perf_counter()
        cancel = cancel or Event()
        require(isinstance(request, GenerationRequest), "缺少已确认的卡点请求。")
        require(not cancel.is_set(), "已取消生成。")
        ir, doc = request.music_ir, request.project
        plan = ir.compile()
        intent = request.intent
        require(request.bpm == ir.bpm and intent == plan.checked()
                and request.protected_regions == protected_regions(intent)
                and request.time_markers == ir.time_markers and request.track_constraints == ir.track_constraints,
                "生成请求与 Music IR 不匹配")
        require(ir.track_constraints["locked_notes"] == doc["locks"], "工程锁已改变，请重新分析")
        client = self._client()
        if progress is not None:
            progress.put("本地 7B · 正在准备乐谱和模型…" if client else "正在编配并检查卡点…")
        edit, run = harness_replay.record(
            client, doc, ir.raw_text if len(ir.raw_text) <= 512 else "按已确认的 Music IR 编配",
            "lower", (0, doc["lengthQN"]), request.modern, 0, intent.genre, ir.bpm,
            intent=intent, previous=previous, music_ir=ir, cancel=cancel, progress=progress,
            seed=request.seed, cue_phrases=self.cue_phrases)
        require(not cancel.is_set(), "已取消生成。")
        performed = measurements(edit.score, plan)
        applied = dict(intent=intent.packet(), intent_cards=plan.applied, events=performed,
                       first_notes={r: edit.score[r][0][1] if edit.score[r] else None for r in ROLES})
        done = set(plan.applied) | {e["id"] for e in performed}
        skipped = [k for k in ir.accepted_suggestions if k not in done]
        verdict = review(edit.score, request.modern)["verdict"]
        require(verdict in ("pass", "advisory"), "生成结果未通过乐谱检查。")
        return GenerationResult(edit.score, self.engine_id, run["model"], applied, skipped,
                                dict(project=True, contract=True, review=True, verdict=verdict,
                                     warnings=plan.warnings, generation=run["input"]["generation"]),
                                perf_counter() - start, edit, run)


class RuleEngine(_SceneEngine):
    engine_id = "concorde.rules/1"

    def _client(self):
        return None


class ConcordeMidiEngine(_SceneEngine):
    engine_id = "concorde.midi.lora/7b"

    def __init__(self, adapter_name=None, *, client=None, cue_phrases=False):
        self.adapter_name = adapter_name
        self.cue_phrases = cue_phrases
        self.client = client
        self.owned = client is None

    def _client(self):
        if self.client is None:
            self.client = local_midi.Client("v3", adapter_name=self.adapter_name)
        if not self.client.ready():
            raise RequestIssue(self.client.setup_hint())
        return self.client

    def close(self):
        if self.client is not None and self.owned:
            self.client.close()
