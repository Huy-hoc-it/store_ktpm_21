"""Create a self-contained Kaggle notebook from an allowlist of measurement sources."""

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
PERF = HERE.parents[1]
SOURCES = [
    "locustfile.py",
    "kaggle_run.py",
    "report.py",
    "phase2/benchmark_load.py",
    "phase2/load_workload.py",
    "phase2/results/Q-20261214T190558Z-ee587e/runner.py",
    "phase2/inventory/benchmark.py",
    "phase2/inventory/support.py",
    "phase2/inventory/audit.py",
    "phase2/reliability/audit.py",
    "phase2/reliability/lab.py",
    "phase2/reliability/metrics.py",
    "phase2/reliability/benchmark.py",
    "phase2/reliability/timeline.py",
    "phase2/reliability/PoolSample.java",
    "phase2/integration/matrix.py",
    "phase2/integration/Meter.java",
    "phase2/integration/run.py",
    "phase2/integration/summarize.py",
    "phase2/integration/mixed_workload.py",
    "phase2/integration/mixed_audit.py",
]


def sources(perf):
    return {name: (perf / name).read_text(encoding="utf8") for name in SOURCES}


def fingerprint(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def build():
    document = json.loads((HERE / "Kaggle-C.ipynb").read_text(encoding="utf8"))
    files = sources(PERF)
    cell = next(cell for cell in document["cells"] if cell["metadata"].get("tags") == ["runner"])
    cell["source"] = [
        "# Frozen measurement sources. No passwords, results or datasets.\n",
        "FILES = " + repr(files) + "\n",
        "TOOLS_SHA = " + repr(fingerprint(files)) + "\n",
    ]
    return document


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    path = parser.parse_args().destination
    if path.resolve() == HERE / "Kaggle-C.ipynb":
        parser.error("Keep the template separate")
    with path.open("x", encoding="utf8") as stream:
        json.dump(build(), stream, ensure_ascii=False, indent=1)
    print(path)
