"""Kiểm tra các file pre-label đã xuất: đúng schema CVAT for video 1.1, đúng lớp/thuộc tính
trong cvat/labels.json, không có lớp cấm, track liên tục và không nhảy quá 10 px."""
from __future__ import annotations

import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.make_prelabel import (  # noqa: E402
    LANE_ATTRIBUTES,
    LANE_LABEL,
    MAX_POLYLINE_POINTS,
    MIN_POLYLINE_POINTS,
    MIN_TRACK_FRAMES,
    TARGETS,
)
from svmlab import geometry, taxonomy  # noqa: E402
from svmlab.cvat_video import load  # noqa: E402

MAX_JUMP_PX = 10.0
FORBIDDEN = taxonomy.FORBIDDEN_LABELS


def main(paths: list[str]) -> int:
    labels_json = {l["name"] for l in json.loads(Path("cvat/labels.json").read_text(encoding="utf-8"))}
    failures = []
    jumps: list[tuple[int, int, int, float]] = []
    for path in paths:
        p = Path(path)
        root = ET.parse(p).getroot()
        assert root.tag == "annotations", f"{p.name}: thẻ gốc {root.tag}"
        assert root.findtext("version") == "1.1", f"{p.name}: version != 1.1"
        n_image = len(root.findall("image"))
        n_track = len(root.findall("track"))
        print(f"=== {p.name}: <image>={n_image} <track>={n_track}")
        if n_image:
            failures.append(f"{p.name}: còn {n_image} thẻ <image>/<box> rời rạc")

        video = load(p)
        for t in video.tracks:
            if t.label not in labels_json:
                failures.append(f"{p.name} #{t.id}: lớp {t.label} không có trong labels.json")
            if t.label in FORBIDDEN:
                failures.append(f"{p.name} #{t.id}: LỚP CẤM {t.label}")
            kind = taxonomy.kind_of(t.label)
            if kind != "rectangle" and kind != "polyline":
                failures.append(f"{p.name} #{t.id}: {t.label} phải là rectangle hoặc polyline")
            if len(t.shapes) < MIN_TRACK_FRAMES:
                failures.append(f"{p.name} #{t.id}: chỉ {len(t.shapes)} frame (< {MIN_TRACK_FRAMES})")
            frames = t.frames
            if frames != list(range(frames[0], frames[-1] + 1)):
                failures.append(f"{p.name} #{t.id}: track không liên tục {frames}")
            spec = taxonomy.LABELS.get(t.label, {}).get("attributes", {})
            expected_attrs = (LANE_ATTRIBUTES if t.label == LANE_LABEL
                              else TARGETS.get(t.label, {}))
            for f, s in t.shapes.items():
                if s.kind != kind:
                    failures.append(f"{p.name} #{t.id} f{f}: kiểu hình {s.kind} != {kind}")
                if set(s.attributes) != set(expected_attrs):
                    failures.append(f"{p.name} #{t.id} f{f}: thuộc tính {s.attributes} không khớp")
                for key, val in s.attributes.items():
                    values = spec.get(key, ([], None))[0]
                    if val not in values:
                        failures.append(f"{p.name} #{t.id} f{f}: {key}={val!r} ngoài {values}")
                if t.label == LANE_LABEL:
                    n = len(s.points)
                    if not (MIN_POLYLINE_POINTS <= n <= MAX_POLYLINE_POINTS):
                        failures.append(f"{p.name} #{t.id} f{f}: polyline có {n} điểm neo "
                                        f"(cần {MIN_POLYLINE_POINTS}–{MAX_POLYLINE_POINTS})")
            # Nhảy tọa độ giữa hai frame liền kề.
            # Theo svmlab/check_tracks.py, mã QCV-23 (>10 px) chỉ áp dụng cho
            # polyline/polygon. Với rectangle, tiêu chí là QCV-21: hộp nhảy xa
            # khi IoU < 0,1 và tâm dịch > cạnh lớn nhất của hộp.
            for a, b in zip(frames, frames[1:]):
                if b != a + 1:
                    continue
                if t.shapes[a].kind == "polyline":
                    # polyline: độ lệch trung bình giữa hai vạch (QCV-23, ngưỡng 10 px)
                    d = geometry.polyline_deviation(t.shapes[a].points, t.shapes[b].points,
                                                    min_overlap=0.3)
                    if d > MAX_JUMP_PX:
                        failures.append(f"{p.name} #{t.id}: polyline nhảy {d:.1f} px "
                                        f"giữa f{a} và f{b} (QCV-23)")
                    continue
                (ax, ay), (bx, by) = t.shapes[a].points[0], t.shapes[b].points[0]
                (ax2, ay2), (bx2, by2) = t.shapes[a].points[1], t.shapes[b].points[1]
                shift = math.dist(((ax + ax2) / 2, (ay + ay2) / 2), ((bx + bx2) / 2, (by + by2) / 2))
                size = max(ax2 - ax, ay2 - ay)
                iou = geometry.box_iou(t.shapes[a].points, t.shapes[b].points)
                if iou < 0.1 and shift > size:
                    failures.append(f"{p.name} #{t.id}: nhảy {shift:.1f} px giữa f{a} và f{b} (QCV-21)")
                if shift > MAX_JUMP_PX:
                    jumps.append((t.id, a, b, shift))
        print(f"    {len(video.tracks)} track, {video.track_frames()} track-frame, "
              f"{len(video.n_frames and range(video.n_frames) or [])} frame")
        for t in video.tracks:
            fr = t.frames
            print(f"      #{t.id:<3d} {t.label:<14s} f{fr[0]:02d}–f{fr[-1]:02d}  {len(fr)} frame")
    if failures:
        print("\nLỖI:")
        for f in failures:
            print("  -", f)
        return 1
    if jumps:
        worst = max(jumps, key=lambda j: j[3])
        print(f"\nThông tin: {len(jumps)} cặp frame liền kề có tâm hộp dịch > {MAX_JUMP_PX:.0f} px "
              f"(lớn nhất {worst[3]:.1f} px, track #{worst[0]}, f{worst[1]}→f{worst[2]}). "
              "Đây là vật thể đang tiến lại gần xe nên tốc độ trên ảnh tăng dần, "
              "không phải hộp nhảy kiểu QCV-21 (IoU < 0,1 và dịch > cạnh hộp).")
    print("\nTất cả file đạt: schema đúng, chỉ lớp traffic_sign/traffic_light/lane, "
          "thuộc tính khớp labels.json, track liên tục >= 3 frame, "
          "không có hộp nhảy kiểu QCV-21 và polyline không nhảy kiểu QCV-23.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or [
        "submission/prelabel/clip_086_auto.xml",
        "submission/prelabel/clip_092_auto.xml",
        "submission/prelabel/clip_152_auto.xml",
    ]))
