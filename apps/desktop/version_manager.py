"""Project-local, content-addressed notation history. No audio or executable objects."""

import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from uuid import uuid4

import projects
from change_summary import bars
from projects import require
from score_diff import ScoreDiff
from session import ROLES

HISTORY = "concorde.history/1"
PARTS = (*ROLES, "form", "rack", "settings")
MAX_VERSIONS = 4096


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def unpack(refs, objects):
    values = {name: objects[ref] for name, ref in refs.items()}
    score = dict(values["form"])
    score.update({r: values[r] for r in ROLES})
    return dict(values["settings"], score=score, rack=values["rack"])


def validate_graph(data):
    """Require topological insertion order, bounded expansion and valid content hashes."""
    require(
        isinstance(data, dict) and set(data) == {"schema", "head", "nodes", "objects"}
    )
    require(data["schema"] == HISTORY)
    nodes, objects = data["nodes"], data["objects"]
    require(
        isinstance(nodes, list)
        and 0 < len(nodes) <= MAX_VERSIONS
        and isinstance(objects, dict)
    )
    sizes = {}
    for key, value in objects.items():
        raw = encode(value)
        require(key == hashlib.sha256(raw).hexdigest())
        sizes[key] = len(raw)
    seen = set()
    used = set()
    total = 0
    checked = set()
    racks = set()
    for i, node in enumerate(nodes):
        require(
            isinstance(node, dict)
            and set(node)
            == {
                "id",
                "parent",
                "name",
                "created",
                "prompt",
                "summary",
                "params",
                "favorite",
                "memo",
                "refs",
            }
        )
        for field, limit in (
            ("id", 64),
            ("name", 96),
            ("created", 48),
            ("prompt", 1024),
            ("summary", 2048),
            ("memo", 4096),
        ):
            require(
                isinstance(node[field], str)
                and len(node[field]) <= limit
                and "\x00" not in node[field]
            )
        require(
            node["name"].strip()
            and len(node["id"]) == 32
            and all(ch in "0123456789abcdef" for ch in node["id"])
            and node["id"] not in seen
        )
        require(datetime.fromisoformat(node["created"]).tzinfo is not None)
        require(
            node["parent"] is None
            if i == 0
            else isinstance(node["parent"], str) and node["parent"] in seen
        )
        require(type(node["favorite"]) is bool and isinstance(node["params"], dict))
        refs = node["refs"]
        require(isinstance(refs, dict) and set(refs) == set(PARTS))
        require(all(isinstance(key, str) and key in objects for key in refs.values()))
        used.update(refs.values())
        seen.add(node["id"])
        fingerprint = tuple(refs[k] for k in PARTS)
        if fingerprint in checked:
            continue
        checked.add(fingerprint)
        total += sum(sizes[refs[k]] for k in PARTS if k != "rack")
        require(total <= 512 * 1024 * 1024)
        form = objects[refs["form"]]
        settings = objects[refs["settings"]]
        require(
            isinstance(form, dict)
            and set(form) == {"lengthQN", "genre", "sections", "locks", "harmony"}
        )
        require(
            isinstance(settings, dict)
            and set(settings)
            == {"schema", "control", "bpm", "modern", "loop", "mute", "trackLocks"}
        )
        snapshot = unpack(refs, objects)
        if refs["rack"] in racks:
            snapshot["rack"] = {}
        projects.validate(snapshot)
        racks.add(refs["rack"])
    require(
        used == set(objects) and isinstance(data["head"], str) and data["head"] in seen
    )


def changes(before, after):
    if not before:
        return "初始乐谱"
    diff = ScoreDiff(before["score"], after["score"])
    parts = []
    if diff.roles:
        parts.append(f"{bars(diff.bounds)} · {len(diff.roles)} 轨变化")
    for k, label in (
        ("bpm", "速度"),
        ("rack", "插件"),
        ("mute", "静音"),
        ("trackLocks", "锁轨"),
        ("loop", "循环"),
    ):
        if before.get(k) != after.get(k):
            parts.append(label + "变化")
    for k, label in (
        ("locks", "音符锁"),
        ("harmony", "和声计划"),
        ("lengthQN", "时长"),
        ("sections", "段落"),
    ):
        if before["score"][k] != after["score"][k]:
            parts.append(label + "变化")
    return "，".join(parts) or "保留当前创作状态"


def normalized(data):
    return {
        **{
            k: data[k]
            for k in ("schema", "score", "bpm", "control", "modern", "loop", "mute")
        },
        "rack": data.get("rack", {}),
        "trackLocks": data.get("trackLocks", []),
    }


class VersionGraph:
    """Snapshots never expose references to a mutable working score."""

    def __init__(self):
        self.nodes = {}
        self.objects = {}
        self.head = None
        self.revision = 0

    def capture(self, data, name, prompt="", params=None, *, favorite=False, memo=""):
        if len(self.nodes) >= MAX_VERSIONS:
            raise ValueError("历史已满，请先清理不需要的分支末尾版本。")
        data = normalized(data)
        projects.validate(data)
        score = data["score"]
        parts = {r: score[r] for r in ROLES}
        parts["form"] = {k: v for k, v in score.items() if k not in ROLES}
        parts["settings"] = {
            k: v for k, v in data.items() if k not in ("score", "rack")
        }
        parts["rack"] = data["rack"]
        refs = {}
        for key, value in parts.items():
            ref = refs[key] = digest(value)
            if ref not in self.objects:
                self.objects[ref] = deepcopy(value)
        uid = uuid4().hex
        self.nodes[uid] = dict(
            id=uid,
            parent=self.head,
            name=name.strip()[:96] or "未命名版本",
            created=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            prompt=prompt[:1024],
            summary=changes(self.state(self.head) if self.head else None, data),
            params=deepcopy(params or {}),
            favorite=favorite,
            memo=memo[:4096],
            refs=refs,
        )
        self.head = uid
        self.revision += 1
        return uid

    def state(self, uid):
        return deepcopy(unpack(self.nodes[uid]["refs"], self.objects))

    def ensure(self, data, name="保存的编辑"):
        if normalized(data) != unpack(self.nodes[self.head]["refs"], self.objects):
            self.capture(data, name)
        return self.head

    def checkout(self, uid):
        result = self.state(uid)
        self.head = uid
        self.revision += 1
        return result

    def edit(self, uid, **updates):
        for k, v in updates.items():
            if k == "favorite":
                require(type(v) is bool)
            else:
                require(k in ("name", "memo") and isinstance(v, str) and "\0" not in v)
                require(
                    len(v) <= (96 if k == "name" else 4096)
                    and (k == "memo" or v.strip())
                )
        self.nodes[uid] = {**self.nodes[uid], **updates}
        self.revision += 1

    def remove_leaf(self, uid):
        if uid == self.head or any(n["parent"] == uid for n in self.nodes.values()):
            raise ValueError("只能删除非当前、没有后续作品的版本。")
        self.nodes.pop(uid)
        used = {ref for n in self.nodes.values() for ref in n["refs"].values()}
        self.objects = {k: v for k, v in self.objects.items() if k in used}
        self.revision += 1

    def payload(self):
        # Nodes and objects are replaced, never mutated after publication.
        return dict(
            schema=HISTORY,
            head=self.head,
            nodes=list(self.nodes.values()),
            objects=self.objects.copy(),
        )

    def document(self, data):
        return {**normalized(data), "history": deepcopy(self.payload())}

    def excerpt(self, uid, role, span):
        """Portable source attribution and relative beats for a future motif library."""
        require(role in ROLES)
        a, b = span
        notes = self.state(uid)["score"][role]
        return dict(
            version=uid,
            role=role,
            span=[a, b],
            memo=self.nodes[uid]["memo"],
            notes=[
                [ident, t - a, *rest]
                for ident, t, *rest in notes
                if a <= t and t + rest[0] <= b
            ],
        )

    @classmethod
    def open(cls, data, name="原始作品"):
        graph = cls()
        if "history" in data:
            source = data["history"]
            validate_graph(source)
            graph.nodes = {n["id"]: deepcopy(n) for n in source["nodes"]}
            graph.objects = deepcopy(source["objects"])
            graph.head = source["head"]
        else:
            graph.capture(data, name)
        return graph
