"""Benchmark a branching Tide Line project without rendering or loading plugins."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import projects
from version_manager import VersionGraph, encode


def run(count=500):
    data = projects.read(Path(__file__).with_name("assets") / "Tide-Line.concorde")
    start = perf_counter()
    graph = VersionGraph.open(data)
    root = graph.head
    item = data
    naive = len(encode(item))
    for i in range(count - 1):
        if i % 25 == 0:
            graph.checkout(root)
        item = deepcopy(data)
        drums = item["score"]["drums"]
        index = i % len(drums)
        drums[index][4] = 1 + (i // len(drums)) % 127
        graph.capture(item, f"破浪 · 鼓组力度 {i + 1}")
        naive += len(encode(item))
    created = perf_counter()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "history.concorde"
        projects.save(path, graph.document(item))
        saved = perf_counter()
        restored = VersionGraph.open(projects.read(path))
        opened = perf_counter()
        assert len(restored.nodes) == count
        assert restored.state(root) == data
        assert restored.state(restored.head) == item
        for uid in restored.nodes:
            restored.state(uid)
        elapsed = perf_counter() - opened
        print(f"nodes={count} objects={len(graph.objects)} size={path.stat().st_size} raw_full_states={naive}")
        print(f"capture={created - start:.3f}s save={saved - created:.3f}s "
              f"read+open={opened - saved:.3f}s restore_mean={elapsed * 1000 / count:.3f}ms")


if __name__ == "__main__":
    run()
