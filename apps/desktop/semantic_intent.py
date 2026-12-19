"""Editable whole-song requirements. Only the compiled projection leaves the editor."""

from dataclasses import dataclass, field, replace
from hashlib import sha256
import json
import re

import intent
import music_keywords as kw
from score_checks import cue_key
from session import RequestIssue

SCHEMA = "concorde.intent/2"
DEFAULT = intent.Intent().packet()
SOURCES = ("explicit", "inferred", "local", "ai", "unresolved", "manual", "legacy")
PENDING = ("inferred", "local", "ai", "unresolved")


@dataclass(frozen=True)
class Value:
    concept: str
    text: str
    scope: str = "whole"
    support: str = kw.REFERENCE
    controls: intent.Intent = intent.Intent()

    @property
    def parameters(self):
        return {k: v for k, v in self.controls.packet().items() if v != DEFAULT.get(k)}

    def packet(self):
        return dict(concept=self.concept, text=self.text, scope=self.scope,
                    support=self.support, parameters=self.parameters)

    @classmethod
    def read(cls, data):
        concept, text, scope = data["concept"], data["text"], data["scope"]
        params = data["parameters"]
        if (not all(isinstance(s, str) and s.strip() for s in (concept, text, scope))
                or data["support"] not in (kw.DIRECT, kw.REFERENCE, kw.UNSUPPORTED)
                or not isinstance(params, dict) or "schema" in params):
            raise RequestIssue("无效的语义要求。")
        value = cls(concept, text, scope, data["support"], intent.Intent.from_packet(DEFAULT | params))
        if (data != value.packet() or value.support == kw.DIRECT and not params
                or value.support == kw.UNSUPPORTED and params):
            raise RequestIssue("语义参数或支持等级无效。")
        return value


@dataclass(frozen=True)
class Decision:
    status: str
    locked: bool = False
    edit: Value | None = None


@dataclass(frozen=True)
class Item:
    source: str
    evidence: str
    original: Value
    decision: Decision
    reason: str = ""  # Display only, never part of identity or generation.

    @property
    def value(self):
        return self.decision.edit or self.original

    @property
    def ref(self):
        # Neither position, the current choice nor the user's replacement is identity.
        data = self.original.packet()
        if data["support"] == kw.DIRECT:
            del data["text"]  # equivalent spellings have the same executable meaning
        key = json.dumps([self.source, data], ensure_ascii=False, sort_keys=True)
        return sha256(key.encode()).hexdigest()[:24]

    def packet(self):
        d = self.decision
        return dict(ref=self.ref, source=self.source, evidence=self.evidence,
                    **({"reason": self.reason} if self.reason else {}),
                    original=self.original.packet(),
                    decision=dict(status=d.status, locked=d.locked,
                                  edit=d.edit.packet() if d.edit else None))

    @classmethod
    def read(cls, data):
        d = data["decision"]
        if (data["source"] not in SOURCES or not isinstance(data["evidence"], str)
                or not isinstance(data.get("reason", ""), str)
                or d["status"] not in ("accepted", "pending", "rejected")
                or type(d["locked"]) is not bool):
            raise RequestIssue("无效的来源或用户决定。")
        edit = Value.read(d["edit"]) if d["edit"] is not None else None
        item = cls(data["source"], data["evidence"], Value.read(data["original"]),
                   Decision(d["status"], d["locked"], edit), data.get("reason", ""))
        if item.packet() != data:
            raise RequestIssue("语义引用或字段不一致。")
        return item


def _item(source, evidence, value):
    return Item(source, evidence, value, Decision("pending" if source in PENDING else "accepted"))


@dataclass(frozen=True)
class Generation:
    intent: intent.Intent
    request: str
    origins: tuple = field(default=(), compare=False)
    references: tuple = field(default=(), compare=False)


@dataclass(frozen=True)
class Document:
    raw: str
    items: tuple[Item, ...]

    def packet(self):
        return dict(schema=SCHEMA, raw=self.raw, items=[i.packet() for i in self.items])

    @classmethod
    def from_packet(cls, packet):
        """Read either version without re-parsing prose or writing to the input file."""
        try:
            if packet["schema"] == intent.SCHEMA:
                old = intent.Intent.from_packet(packet)
                return cls("", tuple(_item("legacy", "", v) for v in _controls(old)))
            if (packet["schema"] != SCHEMA or set(packet) != {"schema", "raw", "items"}
                    or not isinstance(packet["raw"], str) or not isinstance(packet["items"], list)):
                raise RequestIssue("无法识别语义意图版本或字段。")
            items = tuple(Item.read(row) for row in packet["items"])
            if len({i.ref for i in items}) != len(items):
                raise RequestIssue("语义引用重复。")
            return cls(packet["raw"], items)
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            raise RequestIssue("语义意图格式错误。") from exc

    def decide(self, ref, action, text=None):
        item = next((i for i in self.items if i.ref == ref), None)
        if item is None:
            raise RequestIssue("找不到该语义要求。")
        d = item.decision
        if d.locked and action != "unlock":
            raise RequestIssue("请先解锁该项。")
        if action in ("lock", "unlock"):
            d = replace(d, locked=action == "lock")
        elif action in ("accept", "reject"):
            d = replace(d, status="accepted" if action == "accept" else "rejected")
        elif action == "restore":
            d = _item(item.source, item.evidence, item.original).decision
        elif action == "edit":
            values = list(_values(text))
            # A technique such as 变奏 can imply a genre. Editing it must not
            # also adopt that inferred genre or replace a confirmed style.
            if any(v.controls.techniques for v in values):
                values = [v for v in values if v.concept != "genre" or v.controls.genre == kw.FREE]
            if len(values) != 1:
                raise RequestIssue("一次只能修改一项要求。")
            d = Decision("accepted", edit=values[0])
        else:
            raise RequestIssue("未知的用户决定。")
        return replace(self, items=tuple(replace(i, decision=d) if i is item else i for i in self.items))

    def add(self, text, *, source="manual"):
        """Accept local additions or untrusted mock suggestions, never model decisions."""
        if source not in ("manual", "ai"):
            raise RequestIssue("只能添加手动要求或 AI 建议。")
        items = {i.ref: i for i in self.items}
        for value in _values(text):
            item = _item(source, text, value)
            items.setdefault(item.ref, item)
        return replace(self, items=tuple(items.values()))

    def with_values(self, changes):
        """Apply the same scalar editor as intent/1, retaining the original item."""
        doc = self
        for field, raw in changes.items():
            controls = intent.Intent().with_values({field: raw})
            targets = [i for i in doc.items if i.decision.status == "accepted"
                       and field in i.value.parameters]
            if len(targets) > 1 or any(len(i.value.parameters) > 1 for i in targets):
                raise RequestIssue(f"请先处理 {field} 的多项要求或段落表。")
            value = Value(field, f"{field}={raw}", support=kw.DIRECT, controls=controls)
            if targets:
                item, = targets
                if item.decision.locked:
                    raise RequestIssue("请先解锁该项。")
                d = Decision("accepted", edit=value) if value.parameters else Decision("rejected")
                doc = replace(doc, items=tuple(replace(i, decision=d) if i is item else i
                                               for i in doc.items))
            elif value.parameters:
                new = _item("manual", value.text, value)
                if any(i.ref == new.ref for i in doc.items):
                    doc = doc.decide(new.ref, "restore")
                else:
                    doc = replace(doc, items=(*doc.items, new))
        return doc

    def compile(self):
        """Build intent/1 and a separate instruction from accepted content only."""
        active = [i for i in self.items if i.decision.status == "accepted"]
        # An edited inference is a user choice. Unedited inferences yield to it.
        def inferred(item):
            return (item.source == "inferred" and item.decision.edit is None
                    and not item.decision.locked)

        values = {}
        lists = {k: set() for k in ("cues", "techniques", "forbidden", "tensionWindows")}
        descriptions = []
        origins, references, labels = {}, [], {}
        concepts, negatives = set(), set()
        modes = {"harmony.major", "harmony.minor"}
        strong = set()
        for item in sorted(active, key=inferred):
            value = item.value
            params = value.parameters
            if inferred(item) and (strong.intersection(params) or value.concept in negatives
                                   or value.concept in modes and concepts & modes):
                continue
            if not inferred(item):
                strong.update(params)
            word = kw.BY_ID.get(value.concept)
            source = "manual" if item.decision.edit else item.source
            negative = not params and re.match(kw.NEGATION, value.text)
            if "tensionWindows" in params:
                # Conflict checks need both scopes and the final song length.
                word = None
            if (value.concept in (concepts if negative else negatives)
                    or not negative and word and concepts.intersection(word.conflicts)
                    or not negative and value.concept in modes and (concepts & modes) - {value.concept}):
                conflicts = set(word.conflicts if word else ()) | {value.concept}
                if value.concept in modes:
                    conflicts.update(modes)
                other = next((v for k, v in labels.items() if k in conflicts), "其他要求")
                raise RequestIssue(f"「{value.text}」与「{other}」冲突，请修改或拒绝其中一项。")
            labels[value.concept] = value.text
            (negatives if negative else concepts).add(value.concept)
            for key in params:
                current = getattr(value.controls, key)
                if key == "cues":
                    origins.update((cue_key(cue), source) for cue in current)
                elif key == "forbidden":
                    origins.update(("forbidden:" + role, source) for role in current)
                elif key == "techniques":
                    origins.update(("techniques:" + name, source) for name in current)
                elif key == "tensionWindows":
                    origins.update(("curve:" + scope, source) for scope, _ in current)
                else:
                    origins[key] = source
                if key in lists:
                    lists[key].update(current)
                elif key in values and values[key] != current:
                    raise RequestIssue(f"{key}「{values[key]}」与「{current}」冲突，请修改或拒绝其中一项。")
                else:
                    values[key] = current
            if value.support != kw.DIRECT:
                key = "reference:" + item.ref
                origins[key] = source
                references.append((key, value.text, 1, None))
                if value.support == kw.REFERENCE:
                    descriptions.append(value.text)
        values.update({k: tuple(sorted(v)) for k, v in lists.items()})
        controls = intent.Intent(**values)
        controls = replace(controls, cues=intent.canonical_cues(controls.cues))
        controls.contract().preflight()
        request = "，".join(dict.fromkeys(descriptions)) or "按结构化音乐意图创作。"
        return Generation(controls, request, tuple(origins.items()), tuple(references))


def _controls(parsed, hits=(), actions=(), evidence=""):
    """Split a validated intent/1 into independently editable contributions."""
    # Keep derived bans attached to the request that created them.
    if parsed.singleLine and "drums" in parsed.forbidden:
        yield Value("constraint.single", evidence or "全曲单声部", support=kw.DIRECT,
                    controls=intent.Intent(singleLine=True, forbidden=("drums",)))
        parsed = replace(parsed, singleLine=False,
                         forbidden=tuple(r for r in parsed.forbidden if r != "drums"))
    if any(h.id == "constraint.only_drums" for h in hits) and parsed.forbidden:
        yield Value("constraint.only_drums", evidence, support=kw.DIRECT,
                    controls=intent.Intent(forbidden=parsed.forbidden))
        parsed = replace(parsed, forbidden=())
    for field, value in parsed.packet().items():
        if value == DEFAULT.get(field):
            continue
        if field == "bars" and parsed.sections:
            continue  # a section table owns its total
        if field in ("cues", "forbidden"):
            for row in getattr(parsed, field):
                role, op, at = row if field == "cues" else (row, "forbid", "")
                concept = next((a.concept for a in actions
                                if (a.role, a.action, a.scope) == (role, op, at)), field)
                scope = f"{op}:{at}" if at != "" else op if op == "onlyLast" else "whole"
                yield Value(concept, evidence or f"{role} {op} {at}".strip(), scope, kw.DIRECT,
                            intent.Intent(**{field: (row,)}))
            continue
        if field == "tensionWindows":
            for scope, curve in parsed.tensionWindows:
                yield Value(kw.lookup(curve)[0].id, scope + curve, scope, kw.DIRECT,
                            intent.Intent(tensionWindows=((scope, curve),)))
            continue
        if field == "techniques":
            for token in value:
                concept = next((k.id for k in kw.lookup(token) if k.mapping == (field, token)), field)
                yield Value(concept, evidence or token, support=kw.DIRECT,
                            controls=intent.Intent(techniques=(token,)))
            continue
        params = {field: getattr(parsed, field)}
        if field == "sections":
            params["bars"] = parsed.bars
        concept = next((h.id for h in hits if not h.negated
                        and kw.BY_ID[h.id].mapping[:1] == (field,)), field)
        if field == "genre" and concept != field:
            # An explicit style wins over genre_for's implicit technique hints.
            params[field] = kw.BY_ID[concept].mapping[1]
        if field in kw.SWITCHES:
            concept = kw.bindings(field)[0].id
        yield Value(concept, evidence or f"{field}={value}", support=kw.DIRECT,
                    controls=intent.Intent(**params))


# Retain only the local qualifiers that belong to a reference. In particular a
# rejected neighbour must never reappear via a copy of its entire clause.
QUALIFIER = re.compile(r"(最后|结尾|尾声|开头|后面)?(?:变得|有点|稍微|很)?$")
OPENING = re.compile(r"(?:钢琴(?:声)?开头|开头(?:用)?钢琴(?:声)?)")
LATER = re.compile(r"(?:后面|随后|之后)?(?:慢慢|逐渐|渐渐)(?:加入|引入|进入)弦乐(?:组|队)?")
SPLIT = re.compile(r"([，,、;；。!！?？\n]+|(?<!\d)\.|\.(?!\d))")


def _clause(text):
    analysis = intent.analyze(text)
    if analysis.intent.sections:
        yield from _controls(analysis.intent, evidence=text)
        return
    normalized = kw.spelling(text)
    original = text if len(text) == len(normalized) else normalized
    for hit in analysis.hits:
        word = kw.BY_ID[hit.id]
        before = normalized[:hit.start]
        field = word.mapping[0] if word.mapping else None
        if hit.negated and field not in ("cues", *kw.SWITCHES):
            negative = re.search(kw.NEGATION + r"\s*$", before)
            phrase = original[negative.start():hit.end] if negative else "不要" + hit.text
            support = kw.UNSUPPORTED if word.support == kw.UNSUPPORTED else kw.REFERENCE
            yield Value(hit.id, phrase, support=support)
        elif not word.mapping:
            qualifier = QUALIFIER.search(before)
            scope = {"开头": "opening", "后面": "later"}.get(qualifier[1],
                     "ending" if qualifier[1] else "whole")
            yield Value(hit.id, original[qualifier.start():hit.end], scope, word.support)
        elif field == "cues" and not hit.negated:
            role = word.mapping[1]
            if any(a.concept == hit.id for a in analysis.actions) or role in analysis.intent.forbidden:
                continue
            opening = OPENING.search(normalized) if hit.id == "instrument.piano" else None
            later = LATER.search(normalized) if hit.id == "instrument.strings" else None
            if opening:
                yield Value(hit.id, opening[0], "opening", kw.DIRECT,
                            intent.Intent(cues=((role, "enter", 1),)))
            elif later:
                # Existence is enforceable. The timing and fade remain creative guidance.
                yield Value(hit.id, later[0], "later", kw.REFERENCE,
                            intent.Intent(cues=((role, "required", ""),)))
            else:
                yield Value(hit.id, original[hit.start:hit.end])
    yield from _controls(analysis.intent, analysis.hits, analysis.actions, text)


def _joined(left, right):
    """A comma may separate a subject from its window or a prefix from its extension."""
    left = intent.normalize(left, structured=True)
    right = intent.normalize(right, structured=True)
    if re.fullmatch(intent.CURVE_SCOPE, left) and right.startswith(kw.CURVES):
        return True
    if re.fullmatch(r"(?:从第?|在第?|前|第)\d+小节(?:开始|起)?", left):
        return True
    if re.match(r"(?:从|在)?第?\d+小节(?:首次)?(?:进入|加入|退出)", right):
        return any(re.fullmatch(alias, left) for alias in kw.ALIASES.values())
    if re.match(r"(?:续写|再写|接着写|延长)\d+小节", right):
        return bool(intent.parse(left).preserveFirstBars)
    return False


def _values(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 1000:
        raise RequestIssue("请输入 1 到 1000 字的音乐要求。")
    # Preserve subject + window pairs joined by a comma in the original grammar.
    clauses = []
    boundary = ""
    for part in SPLIT.split(text):
        part = part.strip()
        if not part:
            continue
        if SPLIT.fullmatch(part):
            boundary = part
            continue
        if clauses and boundary in ("，", ",", "、") and _joined(clauses[-1], part):
            clauses[-1] += boundary + part
        else:
            clauses.append(part)
    if not clauses:
        raise RequestIssue("请输入音乐要求。")
    for clause in clauses:
        # intent/1 chooses the first curve/style and negative switch by default.
        # Preserve both sides of an explicit disagreement for the editor.
        if "→" in clause or "->" in clause:
            yield from _clause(clause)
            continue
        seen = set()
        start = 0
        for h in kw.scan(clause):
            mapping = kw.BY_ID[h.id].mapping
            if not mapping or mapping[0] not in ("genre", "tension", *kw.SWITCHES, *kw.RANGES):
                continue
            field = mapping[0]
            if field in seen and field != "bars":
                prefix = kw.spelling(clause)[:h.start]
                neg = re.search(kw.NEGATION + r"\s*$", prefix)
                cut = neg.start() if neg else h.start
                if field == "tension":
                    span = re.search(intent.CURVE_SCOPE + r"(?:逐步|逐渐)?$", prefix)
                    if span:
                        cut = span.start()
                if field == "bpm" and h.text == "bpm" and re.search(r"\d\s*$", prefix):
                    continue
                yield from _clause(clause[start:cut])
                start = cut
                seen.clear()
            seen.add(field)
        parts = list(_clause(clause[start:]))
        if parts:
            yield from parts
        else:
            yield Value("unknown", clause)


def analyze(raw, *, previous=None, suggestions=()):
    """Reconcile stable references. Omitted AI suggestions survive an unchanged prompt."""
    items = {}
    for value in _values(raw):
        source = "unresolved" if value.concept == "unknown" else "explicit"
        if value.concept == "genre" and value.controls.genre != kw.FREE:
            source = "inferred"  # e.g. classical from 赋格 without an explicit style
        item = _item(source, value.text, value)
        items.setdefault(item.ref, item)
    lonely = next((i for i in items.values() if i.original.concept == "mood.lonely"
                   and not re.match(kw.NEGATION, i.evidence)), None)
    if lonely:
        for label in ("抒情", "小调", "慢板"):
            value, = _values(label)
            if any(i.original.concept == value.concept for i in items.values()):
                continue
            item = _item("inferred", lonely.evidence, value)
            items[item.ref] = item
    if previous:
        for old in previous.items:
            if old.source == "manual" or old.source == "ai" and previous.raw == raw:
                items[old.ref] = old
    doc = Document(raw, tuple(items.values()))
    for suggestion in suggestions:
        doc = doc.add(suggestion, source="ai")
    if previous:
        decisions = {i.ref: i.decision for i in previous.items}
        doc = replace(doc, items=tuple(replace(i, decision=decisions.get(i.ref, i.decision))
                                       for i in doc.items))
    return doc
