"""Record one desktop generation and replay its local pipeline without a provider."""

import argparse
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import threading
from datetime import datetime, timezone
from time import perf_counter

from assistant_engine import compose
import deepseek
import edit_contract as ec
import intent as musical
import local_midi
import mixing
import music_keywords as keywords
import projects
import score_agent
import semantic_intent
from session import RequestIssue, ROLES
from song_form import AUTO, GENRES

SCHEMA = "concorde.run/2"
LEGACY = "concorde.run/1"


class ReplayError(ValueError):
    """The recording cannot reproduce the accepted edit."""


def _json(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def _digest(value):
    return sha256(_json(value)).hexdigest()


class _Recorder:
    """Capture the JSON boundary only. Never serialize the client or HTTP headers."""

    def __init__(self, client):
        self.model = client.model
        self._client = client
        self.calls = []

    def call(self, payload, *, optional=False, **runtime):
        request = deepcopy(payload)
        try:
            response = self._client.call(payload, **runtime)
        except (RequestIssue, OSError):
            if not optional:
                raise
            # A failed optional review must also be reproducible offline.
            response = {}
        self.calls.append(dict(request=request, response=deepcopy(response)))
        return response


class _Playback:
    def __init__(self, model, calls):
        self.model = model
        self.calls = calls
        self.index = 0

    def call(self, payload, *, optional=False, **runtime):
        step = self.index + 1
        if self.index == len(self.calls):
            raise ReplayError(f"缺少第 {step} 轮模型响应。")
        item = self.calls[self.index]
        if _json(payload) != _json(item["request"]):
            raise ReplayError(f"第 {step} 轮请求与记录不一致，请检查输入和程序版本。")
        self.index += 1
        return deepcopy(item["response"])


def _partial(doc, control, block, suggest):
    # A model suggestion on a populated score edits just the selected material.
    # On a blank score the same action proposes a whole cue.
    return bool(control) or block is not None or (suggest and any(doc[r] for r in ROLES))


def _contract(inputs, intent):
    if intent is None or _partial(inputs["doc"], inputs["control"], inputs["block"],
                                  inputs.get("suggest", False)):
        return None
    contract = intent.contract()
    return replace(contract, origins=tuple(map(tuple, inputs.get("origins", ()))),
                   preferences=contract.preferences + tuple(map(tuple, inputs.get("references", ()))))


def _execute(client, inputs, cancel, progress):
    # Use the same generation, review and mix paths for both record and replay.
    doc = inputs["doc"]
    args = (
        doc, inputs["request"], inputs["role"], tuple(inputs["span"]), inputs["modern"]
    )
    control, genre, block = inputs["control"], inputs["genre"], inputs["block"]
    legacy = "intent" not in inputs
    intent = None if legacy else musical.Intent.from_packet(inputs["intent"])
    contract = _contract(inputs, intent)
    scene = None
    if "cue_phrases" in inputs and (inputs["cue_phrases"] is not True
                                    or "music_ir" not in inputs or client is None):
        raise RequestIssue("卡点乐句模式只适用于本地 7B 卡点配乐。")
    if "music_ir" in inputs:
        from music_ir import MusicIR
        ir = MusicIR.from_packet(inputs["music_ir"])
        scene = ir.compile()
        if (control or block is not None or inputs.get("suggest") or scene.checked() != intent
                or tuple(inputs["span"]) != (0, doc["lengthQN"])
                or inputs["bpm"] != ir.bpm or ir.track_constraints["locked_notes"] != doc["locks"]
                or (client is not None and (inputs.get("engine") != local_midi.ENGINE
                                            or not local_midi.is_v3(client.model)))):
            raise RequestIssue("卡点记录、生成引擎与已确认的音乐意图不一致")
    if client is None:
        edit = compose(
            *args, bool(control), control=control, genre=genre, intent=intent, legacy=legacy,
            contract=contract,
        )
    elif inputs.get("engine") == local_midi.ENGINE:
        import midi_composer

        edit = midi_composer.generate(client, inputs, intent, cancel, progress, contract=contract, scene=scene)
    else:
        edit = deepseek.generate(
            client,
            *args,
            control,
            genre,
            inputs["bpm"],
            cancel,
            block=None if block is None else set(block),
            history=inputs["history"],
            progress=progress,
            instruments=inputs["instruments"],
            agent=inputs.get("agent"),
            intent=intent,
            legacy=legacy,
            contract=contract,
        )
    if scene is not None:
        if client is None:
            from music_render import apply_windows
            apply_windows(doc, edit.score, scene, inputs["modern"])
        _project(inputs, edit.score)
    if not _partial(doc, control, block, inputs.get("suggest", False)):
        edit.score["mix"] = mixing.plan(edit.score, getattr(edit, "plan", {}).get("mix"))
    elif "mix" in doc:
        edit.score["mix"] = deepcopy(doc["mix"])
    if getattr(edit, "contract", None):
        try:
            edit.checks = edit.contract.verify(doc, edit.score, bpm=inputs["bpm"])
        except ec.TrackIssue as exc:
            raise exc.user_issue() from exc
    return edit


def _result(edit, run):
    return dict(
        scoreSha256=_digest(edit.score),
        # Also detect changes that need not alter notes, e.g. BPM or the final review.
        traceSha256=_digest([run["model"], run["input"], run["calls"]]),
        plan=getattr(edit, "plan", None),
        role=edit.role,
    )


def _same_source(doc, intent, previous, music_ir=None):
    """Keep an unchanged offline draft from becoming its own new seed motif."""
    if (
        not previous or previous["schema"] != SCHEMA
        or previous["kept"] or previous["input"]["control"]
        or previous["result"]["scoreSha256"] != _digest(doc)
    ):
        return False
    if music_ir is not None:
        # A rule/7B comparison must start with the same motif. A new scene or
        # new protection request must use the current project instead.
        prior = previous["input"].get("music_ir")
        if prior is None or prior["raw_text"] != music_ir.raw_text:
            return False
    elif previous["model"] is not None:
        return False
    # A new arrangement or a protection request should start from the current
    # score. Repeating the same arrangement with knob edits is a comparison.
    before = previous["input"]["intent"]
    adjustable = {*musical.RANGES, *musical.SWITCHES, "tension"}
    return all(
        before.get(k) == v for k, v in intent.packet().items() if k not in adjustable
    )


def record(
    client,
    doc,
    request,
    role,
    span,
    modern,
    control,
    genre,
    bpm,
    cancel=None,
    block=None,
    history=(),
    progress=None,
    *,
    intent=None,
    previous=None,
    critic=False,
    suggest=False,
    music_ir=None,
    seed=None,
    cue_phrases=False,
):
    """Return an Edit and a detached run. None selects the rule-only composer."""
    local = getattr(client, "local_midi", False) is True
    if music_ir is not None:
        if client is not None and (not local or not local_midi.is_v3(client.model)):
            raise RequestIssue("卡点配乐仅支持纯规则或本地 7B。")
        started = perf_counter()
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if suggest and not local:
        raise RequestIssue("请先选择本地 Concorde MIDI 模型。")
    if client is None and block is not None:
        raise RequestIssue("局部改写需要连接 AI")
    recorder = _Recorder(client) if client is not None else None
    cloud = recorder is not None and not local
    instruments = deepseek.instrument_catalog(control, block) if cloud else {}
    partial = _partial(doc, control, block, suggest)
    if partial and intent is not None:
        raise RequestIssue("单独调节音乐意图只适用于整曲创作。")
    prompt = request
    generation = None
    references = []
    if isinstance(intent, semantic_intent.Document):
        prompt = intent.raw
        generation = intent.compile()
        intent, request = generation.intent, generation.request
        genre = AUTO if intent.genre == musical.FREE else intent.genre
    else:
        if intent is None and not partial:
            # Only direct generation uses the original text. Never recover rejected
            # descriptions from a semantic draft or a frozen intent file.
            for hit in keywords.scan(prompt):
                if keywords.BY_ID[hit.id].support == keywords.REFERENCE:
                    label = ("不要" if hit.negated else "") + hit.text
                    references.append((hit.id, label, 1, None))
        intent = intent or musical.parse(prompt, AUTO if partial else genre, partial=partial)
        if cloud and not partial:
            request = musical.cloud_request(prompt)
    if (not partial and (not recorder or music_ir is not None)
            and _same_source(doc, intent, previous, music_ir)):
        doc = previous["input"]["doc"]
        span = (0, doc["lengthQN"])
    if intent.bpm is not None and not partial:
        bpm = intent.bpm
    inputs = dict(
        doc=deepcopy(doc),
        # Freeze the actual provider instruction too. Replay must not depend on
        # changes to the alias dictionary or on parsing the user's prompt again.
        request=request,
        prompt=prompt,
        intent=intent.packet(),
        role=role,
        span=list(span),
        modern=modern,
        control=control,
        genre=genre,
        bpm=bpm,
        block=None if block is None else sorted(block),
        history=deepcopy(history) if cloud else [],
        instruments={str(i): name for i, name in instruments.items()},
    )
    if music_ir is not None:
        inputs["music_ir"] = music_ir.packet()
    if cue_phrases:
        inputs["cue_phrases"] = True
    if local:
        inputs.update(engine=local_midi.ENGINE, suggest=bool(suggest))
    elif cloud:
        inputs["agent"] = score_agent.brief(doc, request, genre, role, span, block, critic)
    if generation:
        inputs.update(origins=generation.origins, references=generation.references)
    elif references:
        inputs["references"] = references
    edit = _execute(recorder, inputs, cancel or threading.Event(), progress)
    if music_ir is not None:
        inputs["generation"] = dict(
            engine="concorde.midi.lora/7b" if local else "concorde.rules/1",
            model=recorder.model if local else None,
            sha256=local_midi.checksum(recorder.model) if local else None,
            runtime=recorder.calls[0]["response"].get("runtime") if local else None,
            scope="upper-at-cues" if cue_phrases else "song",
            started_utc=timestamp, elapsed_seconds=round(perf_counter() - started, 4),
            seed=seed, jobs=sum(len(c["request"]["jobs"]) for c in recorder.calls) if local else 0,
        )
    run = dict(
        schema=SCHEMA,
        model=recorder.model if recorder else None,
        input=inputs,
        calls=recorder.calls if recorder else [],
        kept=[],
    )
    run["result"] = deepcopy(_result(edit, run))
    return edit, run


def accepted(run, proposal, candidate):
    """Remember the user's per-track A/B choices, not a second copy of the score."""
    inputs = run["input"]
    if "intent" in inputs:
        contract = _contract(inputs, musical.Intent.from_packet(inputs["intent"]))
        if contract:
            plan = run["result"].get("plan") or {}
            extra = plan.get("constraints")
            if extra:
                contract = contract.merge(dict(extra, forbidden=list(extra["forbidden"])))
            contract.verify(inputs["doc"], candidate, bpm=inputs["bpm"])
        elif inputs["doc"]["locks"] != candidate["locks"]:
            raise ec.TrackIssue("选区锁定记录发生变化，请恢复原轨。")
        # Exact pitch edits may change a velocity-locked note's pitch. The
        # project validator compares each locked field against its stored value.
        _project(inputs, candidate)
    kept = [r for r in ROLES if proposal[r] != candidate[r]]
    if not kept:
        return run
    result = dict(run["result"], scoreSha256=_digest(candidate))
    return dict(run, kept=kept, result=result)


def _project(inputs, score):
    # A run is portable musical data. Never restore native plugin paths or states.
    return projects.validate(
        dict(
            schema=projects.SCHEMA,
            score=score,
            control=inputs["control"],
            modern=inputs["modern"],
            bpm=inputs["bpm"],
            mute=[False] * len(ROLES),
            loop=False,
        )
    )


def _check(run):
    if not isinstance(run, dict) or run.get("schema") not in (SCHEMA, LEGACY):
        raise ReplayError("无法识别生成记录版本。")
    data = run["input"]
    if ("intent" in data) != (run["schema"] == SCHEMA):
        raise ReplayError("音乐意图与生成记录版本不一致。")
    _project(data, data["doc"])
    local = data.get("engine") == local_midi.ENGINE
    if local:
        if (not (run["model"] == local_midi.MODEL or local_midi.is_v3(run["model"])) or run["schema"] != SCHEMA
                or type(data.get("suggest")) is not bool or "agent" in data):
            raise ReplayError("本地 MIDI 模型记录不兼容。")
    elif "engine" in data or "suggest" in data:
        raise ReplayError("无法识别生成引擎。")
    if "generation" in data or (local and "music_ir" in data):
        meta = data.get("generation", {})
        if (not isinstance(meta, dict) or "music_ir" not in data or meta.get("model") != run["model"]
                or meta.get("engine") != ("concorde.midi.lora/7b" if local else "concorde.rules/1")
                or meta.get("sha256") != (local_midi.checksum(run["model"]) if local else None)
                or meta.get("scope", "song") != ("upper-at-cues" if data.get("cue_phrases") else "song")
                or any(c["response"].get("runtime") != meta.get("runtime") for c in run["calls"])
                or meta.get("jobs") != sum(len(c["request"]["jobs"]) for c in run["calls"])
                or run["kept"]):
            raise ReplayError("卡点引擎标识或推理记录不一致。")
    max_calls = 64 if local else (5 if data.get("agent", {}).get("critic") is True else 4)
    a, b = data["span"]
    block = data["block"]
    if block is not None and not (
        isinstance(block, list) and all(isinstance(i, str) for i in block)
        and block == sorted(set(block))
    ):
        raise ReplayError("生成记录的选区无效。")
    if not (
        data["role"] in ROLES
        and data["genre"] in GENRES
        and isinstance(data["request"], str)
        and isinstance(data["history"], (list, tuple))
        and type(a) in (int, float) and type(b) in (int, float)
        and 0 <= a < b <= data["doc"]["lengthQN"]
        and isinstance(data["instruments"], dict)
        and isinstance(run["kept"], list)
        and set(run["kept"]) <= set(ROLES)
        and isinstance(run["calls"], list)
        and len(run["calls"]) <= max_calls
    ):
        raise ReplayError("生成记录的输入或轮次无效。")
    if run["model"] is None:
        if run["calls"] or block is not None:
            raise ReplayError("本地编配记录不应含模型调用或选区代码。")
    elif not isinstance(run["model"], str):
        raise ReplayError("生成记录的模型标识无效。")


def replay(run):
    """Recompute the Edit. There is no online fallback, even for a missing turn."""
    try:
        _check(run)
        inputs = run["input"]
        client = None if run["model"] is None else _Playback(run["model"], run["calls"])
        edit = _execute(client, inputs, threading.Event(), None)
        if client and client.index != len(client.calls):
            raise ReplayError("生成记录含多余的模型响应。")
        for role in run["kept"]:
            edit.score[role] = deepcopy(inputs["doc"][role])
            if role == "keys":
                edit.score["harmony"] = inputs["doc"]["harmony"].copy()
        if getattr(edit, "contract", None):
            edit.checks = edit.contract.verify(inputs["doc"], edit.score, bpm=inputs["bpm"])
        _project(inputs, edit.score)
        if _json(_result(edit, run)) != _json(run["result"]):
            raise ReplayError("回放乐谱、创作计划或调用记录与录制结果不一致。")
        return edit
    except ReplayError:
        raise
    except (RequestIssue, ec.TrackIssue) as exc:
        raise ReplayError(f"离线回放未完成。{exc}") from exc
    except (
        ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError, RecursionError
    ) as exc:
        raise ReplayError("生成记录损坏或不兼容。") from exc


def save(path, run):
    projects.atomic(path, run)


def read(path):
    with Path(path).open("rb") as f:
        raw = f.read(projects.LIMIT + 1)
    if len(raw) > projects.LIMIT:
        raise ReplayError("生成记录过大。")
    try:
        return json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ReplayError("生成记录不是有效的 JSON。") from exc


def replay_project(path):
    run = read(path)
    edit = replay(run)
    project = _project(run["input"], edit.score)
    if "music_ir" in run["input"]:
        project["music_ir"] = deepcopy(run["input"]["music_ir"])
    return project


def main():
    parser = argparse.ArgumentParser(description="Concorde 离线生成记录与回放")
    commands = parser.add_subparsers(dest="action", required=True)
    inspect = commands.add_parser("intent", help="仅解析音乐意图并打印 JSON")
    capture = commands.add_parser("record", help="用本地编配器录制整曲")
    inspect.add_argument("prompt")
    inspect.add_argument("--semantic", action="store_true", help="输出带来源与决定的 intent/2")
    inspect.add_argument("--suggest", action="append", default=[], help="添加一条待选模拟建议")
    inspect.add_argument("-o", "--output", type=Path, help="保存可编辑的意图 JSON")
    source = capture.add_mutually_exclusive_group(required=True)
    source.add_argument("prompt", nargs="?")
    source.add_argument("--intent-file", type=Path, help="直接使用已保存的意图 JSON")
    for command in (inspect, capture):
        command.add_argument(
            "--set", action="append", default=[], metavar="参数=值",
            help="覆盖单个音乐参数，可重复使用。例如 --set density=30 --set pedal=true",
        )
    capture.add_argument("-o", "--output", type=Path, required=True)
    play = commands.add_parser("replay", help="断网重跑并核对乐谱，可输出新工程")
    play.add_argument("run", type=Path)
    play.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()
    try:
        if args.output and args.output.exists():
            parser.error("输出文件已存在，请另选新文件。")
        if args.action in ("intent", "record"):
            changes = {}
            for item in args.set:
                name, sep, value = item.partition("=")
                if not sep or not value or name in changes:
                    parser.error("请用 --set 参数=值，每个参数只设置一次。")
                changes[name] = value
            if args.action == "intent" and args.semantic:
                intent = semantic_intent.analyze(args.prompt, suggestions=args.suggest)
            elif args.action == "intent" and args.suggest:
                parser.error("--suggest 需与 --semantic 一起使用。")
            elif args.action == "record" and args.intent_file:
                packet = read(args.intent_file)
                if isinstance(packet, dict) and packet.get("schema") == semantic_intent.SCHEMA:
                    intent = semantic_intent.Document.from_packet(packet)
                else:
                    intent = musical.Intent.from_packet(packet)
            else:
                intent = musical.parse(args.prompt)
            intent = intent.with_values(changes)
            if args.action == "intent":
                data = json.dumps(intent.packet(), ensure_ascii=False, indent=2)
                if args.output:
                    with args.output.open("x", encoding="utf-8") as f:
                        print(data, file=f)
                else:
                    print(data)
                return
        if args.action == "record":
            from arrangement import project

            doc = project()
            edit, run = record(
                None, doc, args.prompt or "按结构化音乐意图创作。", "upper",
                (0, doc["lengthQN"]), True, 0, AUTO, 108,
                intent=intent,
            )
            save(args.output, run)
            score = edit.score
        else:
            data = replay_project(args.run)
            if args.output:
                projects.save(args.output, data)
            score = data["score"]
        print(f"{args.action} OK  score SHA-256 {_digest(score)}")
    except (OSError, RequestIssue, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
