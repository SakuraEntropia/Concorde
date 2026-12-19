"""Background recovery checkpoints, independent of the user-selected project path."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import projects
from version_manager import normalized


def directory():
    return projects.recent_path().parent / "Recovery"


def recoveries():
    try:
        return sorted(
            directory().glob("*.concorde"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return []


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    projects.save(path, data)


class SnapshotStore:
    def __init__(self, folder=None):
        self.folder = folder
        self.pool = ThreadPoolExecutor(1)
        self.path = None
        self.job = None
        self.token = None

    def checkpoint(self, state, graph, token):
        if self.job and not self.job.done():
            return
        if self.token == token and self.job and self.job.exception() is None:
            return
        if self.path is None:
            prefix = datetime.now().strftime("%Y%m%d-%H%M%S")
            self.path = Path(self.folder or directory()) / (
                prefix + "-" + uuid4().hex + ".concorde"
            )
        self.token = token
        # The graph publishes immutable objects. Freeze the mutable working copy
        # before handing the save to the background thread.
        data = dict(deepcopy(normalized(state)), history=graph.payload())
        self.job = self.pool.submit(write, self.path, data)

    def retire(self):
        # Queue removal behind any outstanding write to this owned session file.
        if self.path:
            self.pool.submit(self.path.unlink, missing_ok=True)
        self.path = self.token = self.job = None

    def close(self):
        self.pool.shutdown(wait=True)
