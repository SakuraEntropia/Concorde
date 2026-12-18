import json
import threading
import unittest
from unittest.mock import patch
from copy import deepcopy
from arrangement import demo, project
import deepseek as ds
from session import RequestIssue
import music_harness as mh

DRAFT = dict(
    genre="配乐",
    sections=[["回声", 4, 57]],
    bars=[
        "C 59 U=71:2,69:4 P=48,52,55,60",
        "G7 72 U=67:4,71:4",
        "Am 67 U=69:8",
        "C 55 U=72:4",
    ],
)


class Stub:
    model = ds.MODELS[0]

    def __init__(self, first):
        self.first = first
        self.calls = []

    def call(self, payload):
        self.calls.append(payload)
        if len(self.calls) == 1:
            return dict(
                texture="texture",
                key=None,
                motif="回声",
                form="对答",
                voices="拨奏",
                ending="延迟",
                check="呼吸",
            )
        if len(self.calls) == 2:
            return self.first
        text = payload["messages"][-1]["content"]
        if '{"questions":' not in text:
            return self.first
        q = json.loads(text[text.index('{"questions":') :])["questions"]
        return dict(
            accept=True,
            decisions={
                k: dict(intentional=True, value="保留悬念", action="keep") for k in q
            },
        )


def run(c, doc=None, span=(0, 16), ids=None, cancel=None):
    return ds.generate(
        c,
        doc or project(),
        "配乐，无鼓",
        "upper",
        span,
        True,
        100 if ids else 0,
        "配乐",
        108,
        cancel or threading.Event(),
        ids,
    )


class Tests(unittest.TestCase):
    def test_api(self):
        with patch("deepseek.http.client.HTTPSConnection") as conn:
            c = ds.Client("dummy-value-unit-test")
            r = conn.return_value.getresponse.return_value
            r.status = 200
            r.read.return_value = b'{"data":[{"id":"deepseek-flash"}]}'
            self.assertTrue(c.call())
            self.assertEqual(conn.call_args.args[0], "api.deepseek.com")
            self.assertNotIn(c.key, repr(c))
            r.read.return_value = json.dumps(
                dict(
                    choices=[
                        dict(
                            finish_reason="stop",
                            message=dict(content=json.dumps(DRAFT)),
                        )
                    ]
                )
            ).encode()
            self.assertEqual(c.call({"model": c.model}), DRAFT)
            self.assertEqual(
                conn.return_value.request.call_args.args[1], "/chat/completions"
            )
            for status in [301, 401, 402, 429, 503]:
                r.status = status
                with self.assertRaises(RequestIssue) as caught:
                    c.call()
                self.assertNotIn(c.key, str(caught.exception))

    def test_loop(self):
        c = Stub(DRAFT)
        self.assertEqual(run(c).score, ds.decode(DRAFT))
        self.assertEqual(len(c.calls), 3)
        self.assertIn("W75", c.calls[0]["messages"][1]["content"])
        self.assertIn("intentional", c.calls[2]["messages"][-1]["content"])
        self.assertNotIn("POP909", c.calls[0]["messages"][1]["content"])

    def test_optional_counterpoint(self):
        d = ds.decode(dict(DRAFT, bars=["N 70 U=67:2,69:2 L=60:2,62:2"] * 4))
        for text, texture, on in [
            ("摇滚，五度加厚", "chords", False),
            ("不要复调", "independent", False),
            ("电影，不加对位", "texture", False),
            ("严格对位", "independent", True),
            ("古典钢琴", "solo", False),
            ("电子舞曲", "groove", False),
        ]:
            report = mh.review_score(d, True, dict(texture=texture, key=None), text)
            self.assertEqual("counterpoint" in report["features"], on, text)
            self.assertEqual(
                any(x["rule"] == "counterpoint.parallel" for x in report["llm"]["fix"]),
                on,
                text,
            )
            self.assertNotIn("harmony", report["features"])

    def test_no_assumed_key_or_lead(self):
        class Groove(Stub):
            def call(self, payload):
                res = super().call(payload)
                if len(self.calls) == 1:
                    res.update(
                        texture="percussion",
                        motif="弱位重音",
                        check="撤去重音后是否留白",
                    )
                return res

        c = Groove(dict(DRAFT, genre="电子", bars=["N 82 D=36,0,42,38"] * 4))
        draft = ds.generate(
            c,
            project(),
            "只要鼓，电子",
            "drums",
            (0, 16),
            True,
            0,
            "电子",
            112,
            threading.Event(),
        )
        self.assertTrue(draft.score["drums"])
        self.assertFalse(draft.score["upper"] or draft.score["lower"])
        data = c.calls[-1]["messages"][-1]["content"]
        review = json.loads(data[data.index('{"questions":') :])
        self.assertEqual(review["observations"]["drums"]["offbeatAttacks"], 4)
        self.assertNotIn("counterpoint", review["modules"])
        self.assertNotIn("harmony", review["modules"])
        self.assertEqual(review["focus"], "撤去重音后是否留白")
        self.assertEqual(len(c.calls), 3)
        tracks = ds.decode(
            dict(
                DRAFT,
                bars=[
                    c + " 55 K=51+58:8" for c in ("Eb:maj7", "Ab:min9", "F#:sus4", "N")
                ],
            )
        )
        ds.validate(tracks)
        self.assertEqual(tracks["harmony"][0], "Eb:maj7")
        self.assertIsNone(
            mh.review_score(tracks, True, dict(texture="chords", key=None), "铺底")[
                "features"
            ]["harmony"]["key"]
        )

    def test_block(self):
        d = demo()
        before = deepcopy(d)
        n = d["upper"][1]
        c = Stub(dict(events=[[n[1], n[2], 68, 55]]))
        x = run(c, d, (n[1], n[1] + n[2]), {n[0]}).score
        self.assertEqual(d, before)
        self.assertEqual(x["upper"][1][3:5], [68, 55])
        for k in d:
            if k != "upper":
                self.assertEqual(x[k], d[k])
        self.assertEqual(x["upper"][2:], d["upper"][2:])
        self.assertEqual(x["upper"][0], d["upper"][0])
        self.assertNotIn("整曲绝对", c.calls[0]["messages"][0]["content"])

    def test_reject(self):
        d = demo()
        n = d["upper"][1]
        for event in [[0, 1, 67, 45], [1, 4, 70, 60], [1, 1, 180, 65]]:
            with self.assertRaises(RequestIssue):
                run(Stub(dict(events=[event])), d, (1, 2), {n[0]})
        d["locks"] = [dict(id=n[0], field="pitch", value=n[3])]
        with self.assertRaises(RequestIssue):
            run(Stub(dict(events=[[1, 1, 68, 70]])), d, (1, 2), {n[0]})
        with self.assertRaises(RequestIssue):
            run(Stub(DRAFT), d)

    def test_bound(self):
        c = Stub({})
        with self.assertRaises(RequestIssue):
            run(c)
        self.assertEqual(len(c.calls), 4)
        cancel = threading.Event()
        cancel.set()
        c = Stub(DRAFT)
        with self.assertRaises(RequestIssue):
            run(c, cancel=cancel)
        self.assertEqual(c.calls, [])

    def test_review(self):
        for dsrows in [
            {},
            {"Q1": dict(intentional=False, value="test", action="keep")},
        ]:
            with self.assertRaises(ValueError):
                mh.decisions({"decisions": dsrows}, {"Q1": {}})
        self.assertEqual(
            mh.observations(demo(), "电子", "", False)["scoreEvidence"], []
        )
