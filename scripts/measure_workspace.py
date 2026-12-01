"""Reproducible local 10,000-title workspace timing; no network or production data."""
import json
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.core.private_store import PrivateStore
from src.core.workspace import build_workspace
from src.core.palette import workspace_entries
from src.core.backup import create_backup, read_backup
from src.config import ConfigManager


def main():
    with tempfile.TemporaryDirectory(prefix="anipresence-measure-") as temporary:
        path = Path(temporary); store = PrivateStore(path / "private.sqlite3", "Benchmark")
        library = [{"anilist_id": i+1, "title": f"Title {i+1}", "status": "CURRENT", "progress": i % 10,
                    "episodes": 24, "duration": 24, "genres": ["Action", "Fantasy"]} for i in range(10000)]
        times = []
        for _ in range(3):
            start = time.perf_counter(); snapshot = build_workspace(store, library)
            times.append((time.perf_counter()-start)*1000)
        tracemalloc.start()
        build_workspace(store, library)
        _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
        start = time.perf_counter(); workspace_entries(store, library)
        palette = (time.perf_counter()-start)*1000
        cfg = ConfigManager(path / "config.json")
        cfg.set(anilist_accounts=["Benchmark"], anilist_username="Benchmark")
        target = path / "measure.anipresence"
        start = time.perf_counter(); create_backup(cfg, path, target); read_backup(target)
        backup = (time.perf_counter()-start)*1000
        print(json.dumps({"titles": len(library), "queue_entries": len(snapshot["queue"]),
                          "workspace_median_ms": round(statistics.median(times), 2),
                          "workspace_peak_traced_mb": round(peak/1024/1024, 2),
                          "palette_workspace_ms": round(palette, 2),
                          "empty_backup_roundtrip_ms": round(backup, 2)}, indent=2))


if __name__ == "__main__":
    main()
