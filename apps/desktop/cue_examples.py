"""The old desktop demo switches now open disposable Tide Line sessions."""

from copy import deepcopy

import cloud_panel
import onboarding
import semantic_intent
from candidate_manager import CandidateManager
from compatibility_checker import check
from session import RequestIssue, ROLES
from version_manager import VersionGraph

MODES = ("--history-demo", "--multi-demo", "--ab-demo")
BRIEF = "破浪段，让弦乐逐步展开，保留主旋律"


def launch(desk, args):
    # An example never accesses the vault, even if --connect was also passed.
    mode = next((flag for flag in MODES if flag in args), None)
    if mode:
        desk.root.after_idle(lambda: open_demo(desk, mode))
    elif "--connect" in args:
        desk.root.after(250, lambda: cloud_panel.autoconnect(desk, True))
    else:
        desk.root.after(240, lambda: onboarding.first_run(desk))


def open_demo(desk, mode):
    if not desk.open_example():
        return
    cloud_panel.select_engine(desk, None, "《潮线》· 离线示例", offline=True)
    part = next(s for s in desk.doc["sections"] if s["name"] == "破浪")
    desk.span = (part["startQN"], part["endQN"])
    desk.role = ROLES.index("drums")
    desk.control = 40 if mode == "--ab-demo" else 20
    desk.saved = desk.snapshot()
    if mode == "--ab-demo":
        desk.prompt("生成电影配乐编配")
    elif mode == "--multi-demo":
        desk.entry.insert("1.0", BRIEF)
        desk.composer.analyze()
        desk.request_candidates(3, span=desk.span)
    else:
        desk.busy = True
        desk.status = "《潮线》· 正在准备配乐分支…"
        desk.draw()
        job = desk.future = desk.pool.submit(history, deepcopy(desk.saved), desk.span)

        def done():
            if desk.closed or desk.future is not job:
                return
            if not job.done():
                desk.root.after(35, done)
                return
            desk.future = None
            desk.busy = False
            if job.exception():
                desk.status = "未能准备历史示例，请检查 Node.js。已保留原版《潮线》。"
                desk.draw()
                return
            data, favorite = job.result()
            span = desk.span
            desk.load_project(None, data)
            desk.span = span
            desk.genre = "配乐"
            desk.title = "潮线 · 配乐分支"
            desk.status = "第 9–12 小节 · 对比破浪段的三个配器方向"
            desk.draw()
            desk.show_history()
            desk.history_window.tree.selection_set(favorite)

        done()


def history(original, span):
    """Construct sibling arrangements and a checked mix without changing the source."""
    graph = VersionGraph.open(original)
    root = graph.head
    generation = semantic_intent.analyze(BRIEF).compile()
    group = CandidateManager(original["score"], generation.request, "drums", span,
                             original["modern"], original["control"], original["bpm"],
                             3, generation=generation)
    if len(group.versions) != 4:
        raise RequestIssue("需要三个不同的候选配器。")
    for key in "BCD":
        graph.checkout(root)
        take = group.versions[key]
        state = dict(original, score=take.score)
        uid = graph.capture(state, "破浪 · " + take.name, favorite=key == "C")
        if key == "B":
            graph.capture(dict(state, bpm=72), "放慢至 72 BPM")
        if key == "C":
            favorite = uid
    for role, key in zip(ROLES, "ACCBDB", strict=True):
        mix = group.mix.choose(group.versions[key], role)
    mix.validation = check(original["score"], mix.score, mix.intent)
    score = group.approved(mix, original["score"], original["bpm"], original["modern"])
    graph.checkout(root)
    state = dict(original, score=score)
    graph.capture(state, "破浪 · 组合配器")
    return graph.document(state), favorite
