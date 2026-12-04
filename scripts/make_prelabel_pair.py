#!/usr/bin/env python3
"""Tách file pre-label gốc (model) và file đã review cho từng clip.

Bối cảnh
--------
Trong bản xuất CVAT, track mà Coach/model nạp vào có `source="file"`, còn track
annotator tự vẽ trong CVAT có `source="manual"`. Vì vậy:

- **bản gốc (model)** = các track `source="file"` trong bản xuất CVAT;
- **bản đã review** = toàn bộ bản xuất CVAT sau khi review (gồm track `file`
  còn nguyên và track `manual` mà annotator bổ sung).

Script chỉ lọc lại, không bịa thêm track nào.

Cách dùng:
    python scripts/make_prelabel_pair.py --clip 086 \
        --export submission/prelabel/clip_086.xml \
        --team N01 --annotator tv02 \
        --out-dir submission/prelabel
"""
from __future__ import annotations

import argparse
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from svmlab.cvat_video import load, scrub_export  # noqa: E402

MODEL_SOURCE = "file"


def _write(root: ET.Element, path: Path) -> None:
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    path.parent.mkdir(parents=True, exist_ok=True)
    tree.write(path, encoding="utf-8", xml_declaration=True)


def extract_model_xml(export: Path, out: Path) -> dict:
    """Giữ lại metadata và chỉ các track `source="file"`."""
    tree = ET.parse(export)
    root = tree.getroot()
    kept, dropped = [], []
    for track in list(root.findall("track")):
        if track.get("source") == MODEL_SOURCE:
            kept.append(track.get("id"))
        else:
            dropped.append(track.get("id"))
            root.remove(track)
    _write(root, out)
    return {"model_tracks": kept, "other_tracks": dropped}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Tách bản pre-label gốc (model) và bản đã review.")
    ap.add_argument("--clip", required=True, help="mã clip, vd 086")
    ap.add_argument("--export", required=True, type=Path, help="bản xuất CVAT đã review")
    ap.add_argument("--team", default="N01")
    ap.add_argument("--annotator", default="tv02")
    ap.add_argument("--out-dir", type=Path, default=Path("submission/prelabel"))
    ap.add_argument("--subdir", help="đặt cặp file trong thư mục con thay vì thư mục gốc")
    args = ap.parse_args(argv)

    export = args.export
    if not export.exists():
        print(f"[LỖI] không thấy {export}", file=sys.stderr)
        return 2
    out_dir = args.out_dir / args.subdir if args.subdir else args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    base = f"{args.team}_clip_{args.clip}"

    model_path = out_dir / f"{base}_model.xml"
    review_path = out_dir / f"{base}_review.xml"

    stats = extract_model_xml(export, model_path)
    shutil.copyfile(export, review_path)
    # Bản nộp không được mang tài khoản cá nhân (owner/email) hay đường dẫn nguồn.
    scrub_export(model_path)
    scrub_export(review_path)

    model = load(model_path)
    review = load(review_path)
    print(f"[{args.clip}] model  -> {model_path} ({len(model.tracks)} track, "
          f"{model.track_frames()} track-frame)")
    print(f"[{args.clip}] review -> {review_path} ({len(review.tracks)} track, "
          f"{review.track_frames()} track-frame)")
    print(f"[{args.clip}] track nguồn model: {', '.join(stats['model_tracks'])}")
    print(f"[{args.clip}] track do người gán thêm: {', '.join(stats['other_tracks'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
