#!/usr/bin/env python3
"""Ước lượng độ bao phủ của pre-label model so với bản đã sửa.

Vì sao cần script này
--------------------
Bản xuất CVAT chỉ ghi lại track còn tồn tại, không ghi track đã bị **delete**
trong lúc review. Track còn lại giữ `source="file"` nếu người gán không sửa
hình, và `source="manual"` nếu hình bị sửa.

Do đó:
- **accept / edit**: đo trực tiếp giữa các track `source="file"` còn sống và
  bản đã sửa (dùng `svmlab.prelabel_acceptance`);
- **delete**: không đo được trực tiếp từ bản xuất, phải ước lượng bằng cách
  dựng lại bản pre-label gốc từ cache detection của model rồi ghép với bản đã
  sửa. Track nào của model **không** tìm thấy trong bản đã sửa thì coi là đã
  bị xóa.

Cache detection (`out/prelabel_cache/clip_*_detections.json`) là dữ liệu thật do
model sinh ra, nên phép tái dựng này lặp lại đúng pipeline của
`scripts/make_prelabel.py`.

Cách dùng:
    python scripts/estimate_model_coverage.py --clips 086 092 152
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from svmlab.cvat_video import load  # noqa: E402
from svmlab.geometry import polyline_deviation  # noqa: E402
from scripts.make_prelabel import make_video  # noqa: E402

BOX_LABELS = {"traffic_sign", "traffic_light"}
BOX_MATCH_IOU = 0.1
POLY_MATCH_PX = 3.0


def _iou(a: tuple, b: tuple) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    iy = max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = ix * iy
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _box(track, frame) -> tuple | None:
    s = track.shapes.get(frame)
    if s is None or s.kind != "rectangle":
        return None
    (x1, y1), (x2, y2) = s.points[0], s.points[1]
    return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def _poly(track, frame):
    s = track.shapes.get(frame)
    if s is None or s.kind != "polyline":
        return None
    return s.points


def match(model_track, review_tracks) -> tuple[dict | None, str]:
    """Trả về (track khớp, lý do)."""
    best = None
    for c in review_tracks:
        if c.label != model_track.label:
            continue
        common = sorted(set(model_track.shapes) & set(c.shapes))
        if len(common) < 3:
            continue
        if model_track.label in BOX_LABELS:
            ious = [_iou(_box(model_track, f), _box(c, f)) for f in common]
            hit = sum(i >= BOX_MATCH_IOU for i in ious)
            if hit < 3:
                continue
            score = (hit / len(common), hit)
        else:
            devs = []
            for f in common:
                d = polyline_deviation(_poly(model_track, f), _poly(c, f))
                if d != float("inf"):
                    devs.append(d)
            hit = sum(d <= POLY_MATCH_PX for d in devs)
            if hit < 3:
                continue
            score = (hit / len(common), hit)
        if best is None or score > best[0]:
            best = (score, c)
    if best is None:
        return None, "delete"
    return best[1], "kept"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Ước lượng track model đã bị xóa / sửa.")
    ap.add_argument("--clips", nargs="+", required=True)
    ap.add_argument("--review", default="submission/prelabel/N01_clip_{clip}_review.xml",
                    help="mẫu đường dẫn bản đã sửa; {clip} được thay bằng mã clip")
    ap.add_argument("--cache-dir", type=Path, default=Path("out/prelabel_cache"))
    ap.add_argument("--clip-dir", type=Path, default=Path("data/clips"))
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)

    results = {}
    for clip in args.clips:
        review_path = Path(args.review.format(clip=clip))
        if not review_path.exists():
            print(f"[{clip}] bỏ qua: không thấy {review_path}", file=sys.stderr)
            continue
        cache = args.cache_dir / f"clip_{clip}_detections.json"
        lane_cache = args.cache_dir / f"clip_{clip}_lanes.json"
        if not cache.exists():
            print(f"[{clip}] bỏ qua: không thấy cache {cache}", file=sys.stderr)
            continue
        video = make_video(args.clip_dir / f"clip_{clip}.mp4", cache,
                           lane_cache if lane_cache.exists() else None)
        review = load(review_path)

        kept, deleted, edited = [], [], []
        for m in video.tracks:
            c, status = match(m, review.tracks)
            if c is None:
                deleted.append(m)
            else:
                kept.append((m, c))
                # Sửa hình nếu hộp/polyline lệch nhiều ở frame chung.
                changed = False
                common = set(m.shapes) & set(c.shapes)
                for f in common:
                    if m.label in BOX_LABELS:
                        if _iou(_box(m, f), _box(c, f)) < 0.95:
                            changed = True
                            break
                    else:
                        d = polyline_deviation(_poly(m, f), _poly(c, f))
                        if d != float("inf") and d > 2.0:
                            changed = True
                            break
                if changed:
                    edited.append(m)

        results[clip] = {
            "model_tracks": len(video.tracks),
            "kept": len(kept) - len(edited),
            "edited": len(edited),
            "deleted": len(deleted),
            "review_tracks": len(review.tracks),
        }
        print(f"\n=== clip_{clip}  (model {len(video.tracks)} track, review {len(review.tracks)} track)")
        print(f"    giữ nguyên : {results[clip]['kept']}")
        print(f"    đã sửa hình: {results[clip]['edited']}")
        print(f"    đã xóa     : {results[clip]['deleted']}")
        for m in deleted:
            fr = m.frames
            print(f"      xoá #{m.id} {m.label} f[{fr[0]}..{fr[-1]}] ({len(fr)} frame)")
        for m in edited:
            fr = m.frames
            print(f"      sửa #{m.id} {m.label} f[{fr[0]}..{fr[-1]}] ({len(fr)} frame)")

    if args.out:
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
