#!/usr/bin/env python3
"""Quét tham số tracker trên cache detection đã lưu, chấm bằng chính check_tracks.

Dùng để chọn ngưỡng mà không phải chạy lại detector (CPU chậm).
"""
from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import make_prelabel as mp  # noqa: E402
from svmlab import check_tracks  # noqa: E402


def score(clip: str, cache_dir: Path) -> tuple[int, dict, int]:
    cache = cache_dir / f"{clip}_detections.json"
    video = mp.make_video(Path(f"{clip}.mp4"), cache)
    findings = check_tracks.run_checks(video)
    counts = {code: sum(f.code == code for f in findings) for code in check_tracks.SEVERITY}
    counts["tracks"] = len(video.tracks)
    counts["frames"] = video.track_frames()
    return sum(counts[c] for c in check_tracks.SEVERITY), counts, len(video.tracks)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache-dir", type=Path, default=Path("out/prelabel_cache"))
    ap.add_argument("--clips", nargs="+", default=["clip_086", "clip_092", "clip_152"])
    args = ap.parse_args()

    grid = [
        {"GATE_MIN": 60, "GATE_FACTOR": 2.0, "MAX_COAST": 3, "MAX_FILL_GAP": 3,
         "MERGE_GAP": 4, "MERGE_SIZE_RATIO": 1.8, "MERGE_CENTER_PX": 45.0, "MERGE_IOU": 0.25},
        {"GATE_MIN": 40, "GATE_FACTOR": 1.2, "MAX_COAST": 2, "MAX_FILL_GAP": 2,
         "MERGE_GAP": 3, "MERGE_SIZE_RATIO": 1.5, "MERGE_CENTER_PX": 35.0, "MERGE_IOU": 0.3},
        {"GATE_MIN": 30, "GATE_FACTOR": 1.0, "MAX_COAST": 2, "MAX_FILL_GAP": 2,
         "MERGE_GAP": 3, "MERGE_SIZE_RATIO": 1.4, "MERGE_CENTER_PX": 30.0, "MERGE_IOU": 0.3},
        {"GATE_MIN": 25, "GATE_FACTOR": 0.9, "MAX_COAST": 1, "MAX_FILL_GAP": 1,
         "MERGE_GAP": 2, "MERGE_SIZE_RATIO": 1.3, "MERGE_CENTER_PX": 25.0, "MERGE_IOU": 0.35},
        {"GATE_MIN": 28, "GATE_FACTOR": 0.95, "MAX_COAST": 1, "MAX_FILL_GAP": 2,
         "MERGE_GAP": 2, "MERGE_SIZE_RATIO": 1.3, "MERGE_CENTER_PX": 28.0, "MERGE_IOU": 0.35},
        {"GATE_MIN": 32, "GATE_FACTOR": 1.0, "MAX_COAST": 1, "MAX_FILL_GAP": 2,
         "MERGE_GAP": 2, "MERGE_SIZE_RATIO": 1.35, "MERGE_CENTER_PX": 30.0, "MERGE_IOU": 0.32},
        {"GATE_MIN": 35, "GATE_FACTOR": 1.05, "MAX_COAST": 2, "MAX_FILL_GAP": 2,
         "MERGE_GAP": 2, "MERGE_SIZE_RATIO": 1.4, "MERGE_CENTER_PX": 32.0, "MERGE_IOU": 0.32},
        {"GATE_MIN": 38, "GATE_FACTOR": 1.1, "MAX_COAST": 2, "MAX_FILL_GAP": 2,
         "MERGE_GAP": 2, "MERGE_SIZE_RATIO": 1.45, "MERGE_CENTER_PX": 33.0, "MERGE_IOU": 0.31},
    ]
    for params in grid:
        for key, value in params.items():
            setattr(mp, key, value)
        total = 0
        detail = []
        for clip in args.clips:
            _, counts, _ = score(clip, args.cache_dir)
            bad = counts["QCV-21"] + counts["QCV-22"] + counts["QCV-23"] + counts["QCV-24"]
            total += bad
            detail.append(f"{clip}: {bad} (t={counts['tracks']} f={counts['frames']})")
        print(f"{total:3d} | " + " | ".join(detail) + " | " + json.dumps(params))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
