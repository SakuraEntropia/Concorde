"""Offline benchmark for 500 saved variations of First Light. No audio rendering."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import projects
from arrangement import demo
from version_manager import VersionGraph, encode


def run(count=500):
    data = dict(
        schema=projects.SCHEMA,
        score=demo(),
        bpm=108,
        control=20,
        modern=True,
        loop=False,
        mute=[False] * 6,
        rack={},
    )
    start = perf_counter()
    graph = VersionGraph.open(data)
    root = graph.head
    naive = len(encode(data))
    for i in range(count - 1):
        if i % 25 == 0:
            graph.checkout(root)
        item = deepcopy(data)
        item["score"]["drums"][i % len(item["score"]["drums"])][4] = 15 + i // 65
        graph.capture(
            item, f"鼓组变化 {i + 1}", "改变一处鼓点的力度", params={"role": "drums"}
        )
        naive += len(encode(item))
    created = perf_counter()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "history.concorde"
        projects.save(path, graph.document(item))
        saved = perf_counter()
        state = projects.read(path)
        graph2 = VersionGraph.open(state)
        opened = perf_counter()
        assert len(graph2.nodes) == count
        assert graph2.state(root)["score"] == data["score"]
        assert graph2.state(graph2.head)["score"] == item["score"]
        for k in graph2.nodes:
            graph2.state(k)
        restored = perf_counter()
        print(
            f"nodes={count} objects={len(graph.objects)} size={path.stat().st_size} raw_full_states={naive}"
        )
        print(
            f"capture={created - start:.3f}s save={saved - created:.3f}s read+open={opened - saved:.3f}s restore_mean={(restored - opened) * 1000 / count:.3f}ms"
        )


if __name__ == "__main__":
    run()
