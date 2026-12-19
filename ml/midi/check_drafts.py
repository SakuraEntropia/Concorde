"""Repeat desktop import checks on uncorrected first drafts without a GPU."""
import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

import preview


def verify(folder):
    data = json.loads((folder/"comparison.json").read_text(encoding="utf8"))
    result = {}
    for run in ("base","lora"):
        checks = []
        with tempfile.TemporaryDirectory(dir=folder) as td:
            for i,r in enumerate(data[run]["raw"]):
                try:
                    rec = preview.export_midi(r["prompt"],r["output"],Path(td)/f"draft-{i}.mid")
                    checks.append(dict(id=r["id"],desktop=rec["desktop"],
                                       verdict=rec["review"]["verdict"],error=rec.get("reason")))
                except ValueError as ex:
                    checks.append(dict(id=r["id"],desktop=False,verdict="reject",error=str(ex)))
        result[run] = checks
        print(run,Counter((v["desktop"],v["verdict"]) for v in checks))
    (folder/"roundtrip.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder",type=Path)
    verify(parser.parse_args().folder)
