"""Synthetic anime scale benchmark against v3.6.2; never user data."""
import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from src.core.insights import build_insights


def median_ms(work):
    values = []
    for _ in range(3):
        start = time.perf_counter(); work(); values.append((time.perf_counter()-start)*1000)
    return round(statistics.median(values), 2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(); args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="scale-", dir=args.output) as temporary:
        path = Path(temporary)
        today = date.today(); days = {}; titles = []
        for i in range(10000):
            measured = {(today-timedelta(days=(i*10+j)%5000)).isoformat(): 60 for j in range(10)}
            for day, seconds in measured.items(): days[day] = days.get(day, 0)+seconds
            titles.append({"title": f"Synthetic title {i+1}", "media_id": i+1, "seconds": 600,
                           "days": measured, "genres": ["Adventure", "Drama"]})
        anime = {"titles": titles, "days": days}
        start = today-timedelta(days=4999)
        def current(): return build_insights(anime, start, today, all_time=True)
        baseline_source = subprocess.check_output(["git", "show", "v3.6.2:src/core/insights.py"], cwd=ROOT, text=True)
        namespace = {}; exec(compile(baseline_source, "v3.6.2/core/insights.py", "exec"), namespace)
        baseline = lambda: namespace["build_insights"](anime, {}, [], start, today, mode="Anime", all_time=True)
        report = {"fixture": "synthetic; 10000 anime titles, 100000 anime day records, 5000 days; anime-only in both versions",
                  "baseline_v362_aggregation_median_ms": median_ms(baseline),
                  "current_aggregation_median_ms": median_ms(current)}
        tracemalloc.start(); snapshot = current()
        _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
        report["aggregation_peak_traced_mb"] = round(peak/1024/1024, 2)
        from PySide6.QtCore import QEventLoop, QTimer
        from PySide6.QtGui import QFont, QPalette, QColor
        from PySide6.QtWidgets import QApplication, QWidget
        from src.config import ConfigManager
        from src.ui.insights import InsightsDialog
        app = QApplication.instance() or QApplication([])
        from src.fonts import register_fonts
        register_fonts(); app.setFont(QFont("Figtree", 10))
        palette = app.palette(); palette.setColor(QPalette.WindowText, QColor("#f5f3fc")); app.setPalette(palette)
        owner = QWidget(); owner.cfg = ConfigManager(path / "config.json"); owner._applied_theme = "dark"
        owner.controller = SimpleNamespace(_account_generation=0, active_anilist_account="Benchmark",
            watchlog=SimpleNamespace(analytics=lambda: anime))
        owner._open_rewind = lambda _: None
        dialog = InsightsDialog(owner)
        if dialog.task.running:
            loop = QEventLoop(); dialog.task.completed.connect(loop.quit); QTimer.singleShot(10000, loop.quit); loop.exec()
        assert not dialog.task.running
        report["explorer_receive_median_ms"] = median_ms(lambda: dialog.receive(dialog.generation, snapshot))
        report["initial_daily_widgets"] = dialog.days.count()
        report["initial_title_widgets"] = dialog.titles.count()
        dialog.title_search.setText("Synthetic title 9999")
        report["title_filter_median_ms"] = median_ms(dialog.filter_titles)
        dialog.title_search.clear(); dialog.filter_titles()
        dialog.start.setDate(start); dialog.end.setDate(today)
        dialog.period.blockSignals(True); dialog.period.setCurrentText("All time"); dialog.period.blockSignals(False)
        dialog.show(); dialog.resize(1120, 800); app.processEvents()
        dialog.grab().save(str(args.output / "activity-explorer-wide.png"))
        dialog.resize(500, 700); app.processEvents()
        dialog.grab().save(str(args.output / "activity-explorer-compact.png"))
        dialog.close(); dialog.deleteLater(); owner.deleteLater(); app.processEvents()
        (args.output / "performance.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
