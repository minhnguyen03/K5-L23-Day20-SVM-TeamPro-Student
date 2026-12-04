#!/usr/bin/env python3
"""Làm sạch một bản xuất CVAT for video 1.1 theo các lỗi `svmlab.check_tracks` báo.

Ba nhóm sửa:

1. **QCV-21 (track trùng chỗ)** — với mỗi cặp track cùng lớp bị báo trùng, giữ
   track chính và xoá track phụ đè lên. Trước khi xoá, script tự kiểm tra hai
   track có thật sự là cùng một vạch hay không (độ lệch polyline trên các
   frame chung ≤ `SAME_PLACE_PX`, đúng ngưỡng mà `check_tracks` dùng). Nếu hai
   vạch tách biệt rõ ràng thì giữ cả hai.
2. **QCV-21 (hộp nhảy)** — cắt track tại frame cuối còn ổn định: xoá các shape
   từ frame kế tiếp trở đi và đặt một shape `outside="1"` ở frame đó để CVAT
   biết track kết thúc (đúng quy ước export của CVAT).
3. **QCV-23 (polyline nhảy)** — làm mượt bằng **nội suy tuyến tính qua các
   frame có điểm nhảy bất thường**: các frame trong vùng nhảy được thay bằng
   vị trí nằm trên đường thẳng nối frame trước và frame sau vùng đó. Lặp lại
   cho tới khi độ lệch giữa hai frame liền kề ≤ `SMOOTH_LIMIT_PX`.

Sau khi ghi file, script chạy lại `svmlab.check_tracks` và in bảng số ứng viên
còn lại; thoát mã khác 0 nếu còn ứng viên nào.

Cách dùng:
    python3 scripts/clean_prelabel.py \
        --in submission/prelabel/clip_086.xml \
        --out submission/prelabel/clip_086_cleaned.xml
"""
from __future__ import annotations

import argparse
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from svmlab import check_tracks  # noqa: E402
from svmlab.cvat_video import load  # noqa: E402
from svmlab.geometry import polyline_deviation  # noqa: E402

# --------------------------------------------------------------------------------------
# Cấu hình sửa cho clip_086
# --------------------------------------------------------------------------------------

# Track lane chính; các track lane phủ đè lên nó sẽ bị xoá.
LANE_MAIN = 13
LANE_OVERLAID = [14, 15, 19, 21, 22, 23]

# Cặp track trùng: (giữ lại, xoá). Chỉ xoá nếu hai vạch thật sự trùng nhau.
LANE_DUPLICATE_PAIRS = [(5, 10), (7, 24)]

# Track hộp bị nhảy: id → frame cuối còn giữ (các frame sau bị cắt).
BOX_TRUNCATE = {17: 35, 18: 47}

# Ngưỡng giống `check_tracks`: hai polyline ở cùng chỗ nếu lệch ≤ 3 px.
SAME_PLACE_PX = 3.0
# Số frame trùng chỗ tối thiểu để coi là cùng một vạch (`check_tracks` dùng 3).
MIN_SAME_FRAMES = 3
# Ngưỡng làm mượt: giữ độ lệch giữa hai frame liền kề dưới ngưỡng này.
# `check_tracks` báo QCV-23 khi lệch > 10 px; đặt mục tiêu 8 px để có dư.
SMOOTH_LIMIT_PX = 8.0
# Số vòng lặp tối đa của bước làm mượt.
SMOOTH_MAX_ITER = 30


# --------------------------------------------------------------------------------------
# Tiện ích đọc/ghi shape
# --------------------------------------------------------------------------------------

def _points(el: ET.Element) -> list[tuple[float, float]]:
    """Đọc `points="x,y;x,y;..."` thành danh sách (x, y)."""
    out = []
    for pair in (el.get("points") or "").split(";"):
        pair = pair.strip()
        if pair:
            x, y = pair.split(",")
            out.append((float(x), float(y)))
    return out


def _set_points(el: ET.Element, pts: list[tuple[float, float]]) -> None:
    el.set("points", ";".join(f"{x:.2f},{y:.2f}" for x, y in pts))


def _live_shapes(track: ET.Element) -> list[ET.Element]:
    """Các shape có mặt (outside="0") của một track, theo thứ tự frame."""
    shapes = [el for el in track if el.get("outside") != "1"]
    return sorted(shapes, key=lambda el: int(el.get("frame")))


def _track_id(track: ET.Element) -> int:
    return int(track.get("id"))


# --------------------------------------------------------------------------------------
# Bước 1: xoá track trùng
# --------------------------------------------------------------------------------------

def _same_place_count(a: ET.Element, b: ET.Element) -> tuple[int, int, float]:
    """(số frame trùng chỗ, tổng số frame chung, độ lệch lớn nhất trên frame trùng).

    Dùng đúng tiêu chí của `svmlab.check_tracks`: hai polyline ở cùng chỗ khi
    độ lệch ≤ `SAME_PLACE_PX` với ngưỡng chồng mặc định (0,5).
    """
    sa = {int(el.get("frame")): _points(el) for el in _live_shapes(a)}
    sb = {int(el.get("frame")): _points(el) for el in _live_shapes(b)}
    shared = sorted(set(sa) & set(sb))
    if not shared:
        return 0, 0, float("inf")
    devs = []
    for f in shared:
        d = polyline_deviation(sa[f], sb[f])
        if math.isfinite(d) and d <= SAME_PLACE_PX:
            devs.append(d)
    worst = max(devs) if devs else float("inf")
    return len(devs), len(shared), worst


def delete_duplicate_tracks(root: ET.Element, log: list[str]) -> set[int]:
    """Xoá các track lane trùng chỗ theo cấu hình. Trả về tập id đã xoá."""
    tracks = {_track_id(t): t for t in root.findall("track")}
    to_drop: set[int] = set()

    def drop(track_id: int, reason: str) -> None:
        if track_id in to_drop:
            return
        to_drop.add(track_id)
        log.append(f"xoá track #{track_id}: {reason}")

    # (a) các track phủ đè lên track chính
    for tid in LANE_OVERLAID:
        if tid not in tracks:
            continue
        same, shared, worst = _same_place_count(tracks[LANE_MAIN], tracks[tid])
        if same >= MIN_SAME_FRAMES:
            drop(tid, f"trùng chỗ với track chính #{LANE_MAIN} "
                      f"({same}/{shared} frame trùng, lệch tối đa {worst:.2f} px "
                      f"≤ {SAME_PLACE_PX} px)")
        else:
            log.append(f"GIỮ track #{tid}: chỉ {same}/{shared} frame trùng chỗ với "
                       f"#{LANE_MAIN} (< {MIN_SAME_FRAMES}) → hai vạch tách biệt rõ ràng")

    # (b) các cặp trùng đã biết
    for keep, drop_id in LANE_DUPLICATE_PAIRS:
        if drop_id not in tracks or keep not in tracks:
            continue
        same, shared, worst = _same_place_count(tracks[keep], tracks[drop_id])
        if same >= MIN_SAME_FRAMES:
            drop(drop_id, f"trùng chỗ với track #{keep} "
                          f"({same}/{shared} frame trùng, lệch tối đa {worst:.2f} px "
                          f"≤ {SAME_PLACE_PX} px)")
        else:
            log.append(f"GIỮ track #{drop_id}: chỉ {same}/{shared} frame trùng chỗ với "
                       f"#{keep} (< {MIN_SAME_FRAMES}) → hai vạch tách biệt rõ ràng")

    for track in list(root.findall("track")):
        if _track_id(track) in to_drop:
            root.remove(track)
    return to_drop


# --------------------------------------------------------------------------------------
# Bước 2: cắt track hộp bị nhảy
# --------------------------------------------------------------------------------------

def truncate_tracks(root: ET.Element, limits: dict[int, int], log: list[str]) -> None:
    """Cắt mỗi track tại frame cuối trong `limits`, đặt shape outside="1" ở frame kế tiếp."""
    for track in root.findall("track"):
        tid = _track_id(track)
        if tid not in limits:
            continue
        last = limits[tid]
        shapes = _live_shapes(track)
        if not shapes:
            continue
        keep = [el for el in shapes if int(el.get("frame")) <= last]
        if not keep:
            log.append(f"track #{tid}: không còn shape nào ≤ f{last}, giữ nguyên")
            continue
        removed = [el for el in shapes if int(el.get("frame")) > last]
        for el in removed:
            track.remove(el)
        # shape kết thúc: outside="1" ở frame ngay sau frame cuối, dùng lại
        # hình học của frame cuối (đúng quy ước export của CVAT).
        final = keep[-1]
        terminator = ET.Element(final.tag, dict(final.attrib))
        terminator.set("frame", str(last + 1))
        terminator.set("outside", "1")
        terminator.set("keyframe", "1")
        terminator.set("occluded", "0")
        for child in final:
            terminator.append(child)
        track.append(terminator)
        log.append(f"track #{tid}: cắt sau f{last}, xoá {len(removed)} shape, "
                   f"thêm shape outside=\"1\" ở f{last + 1}")


# --------------------------------------------------------------------------------------
# Bước 3: làm mượt polyline bằng nội suy tuyến tính qua điểm nhảy
# --------------------------------------------------------------------------------------

def _deviation(a: ET.Element, b: ET.Element) -> float:
    return polyline_deviation(_points(a), _points(b), min_overlap=0.3)


def _lerp(a: list[tuple[float, float]], b: list[tuple[float, float]],
          t: float) -> list[tuple[float, float]]:
    """Nội suy tuyến tính giữa hai danh sách điểm cùng số lượng."""
    return [(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
            for (x0, y0), (x1, y1) in zip(a, b)]


def smooth_polyline_track(track: ET.Element, limit: float = SMOOTH_LIMIT_PX,
                          max_iter: int = SMOOTH_MAX_ITER) -> list[str]:
    """Nội suy tuyến tính qua các frame có điểm nhảy bất thường.

    Mỗi lần lặp:
      - đo độ lệch giữa hai frame liền kề;
      - gom các cặp "xấu" (lệch > `limit` hoặc không đo được) thành từng đoạn
        liên tiếp;
      - với mỗi đoạn, các frame bên trong được thay bằng vị trí nằm trên đường
        thẳng nối frame liền kề ngoài đoạn (frame trước và frame sau).

    Lặp lại cho tới khi không còn cặp xấu nào.
    """
    notes: list[str] = []
    tid = _track_id(track)
    for _ in range(max_iter):
        shapes = _live_shapes(track)
        if len(shapes) < 2:
            return notes
        counts = {len(_points(el)) for el in shapes}
        if len(counts) != 1:
            notes.append(f"track #{tid}: số điểm neo khác nhau giữa các frame {sorted(counts)} "
                         f"→ bỏ qua bước làm mượt")
            return notes

        devs = [_deviation(shapes[i], shapes[i + 1]) for i in range(len(shapes) - 1)]
        bad = [i for i, d in enumerate(devs) if not math.isfinite(d) or d > limit]
        if not bad:
            return notes

        # gom các chỉ số "xấu" liên tiếp thành từng đoạn
        groups: list[tuple[int, int]] = []
        start = bad[0]
        prev = bad[0]
        for i in bad[1:]:
            if i == prev + 1:
                prev = i
                continue
            groups.append((start, prev))
            start = prev = i
        groups.append((start, prev))

        for first, last in groups:
            # các frame trong vùng nhảy: first .. last+1 (theo chỉ số)
            lo = first - 1          # frame làm chuẩn bên trái
            hi = last + 2           # frame làm chuẩn bên phải
            if lo < 0 or hi >= len(shapes):
                notes.append(f"track #{tid}: vùng nhảy f{shapes[first].get('frame')}–"
                             f"{shapes[last + 1].get('frame')} nằm sát đầu/cuối track, "
                             f"không có đủ hai mốc để nội suy")
                continue
            left, right = shapes[lo], shapes[hi]
            f_left = int(left.get("frame"))
            f_right = int(right.get("frame"))
            if f_right == f_left:
                continue
            p_left = _points(left)
            p_right = _points(right)
            touched = []
            for k in range(first, last + 2):
                el = shapes[k]
                f = int(el.get("frame"))
                t = (f - f_left) / (f_right - f_left)
                _set_points(el, _lerp(p_left, p_right, t))
                touched.append(f)
            notes.append(f"track #{tid}: nội suy tuyến tính các frame {touched} "
                         f"qua đoạn [{f_left}, {f_right}]")
    notes.append(f"track #{tid}: vẫn còn cặp frame lệch > {limit} px sau "
                 f"{max_iter} vòng lặp")
    return notes


def smooth_lane_tracks(root: ET.Element, log: list[str]) -> None:
    for track in root.findall("track"):
        if track.get("label") != "lane":
            continue
        log.extend(smooth_polyline_track(track))


# --------------------------------------------------------------------------------------
# Chạy
# --------------------------------------------------------------------------------------

def clean(src: Path, dst: Path) -> list[str]:
    log: list[str] = []
    tree = ET.parse(src)
    root = tree.getroot()

    dropped = delete_duplicate_tracks(root, log)
    truncate_tracks(root, BOX_TRUNCATE, log)
    smooth_lane_tracks(root, log)

    dst.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(root, space="  ")
    dst.write_text('<?xml version="1.0" encoding="utf-8"?>\n'
                   + ET.tostring(root, encoding="unicode") + "\n", encoding="utf-8")
    log.append(f"đã ghi {dst}")
    return log


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Làm sạch XML pre-label theo lỗi check_tracks báo.")
    ap.add_argument("--in", dest="src", type=Path, required=True)
    ap.add_argument("--out", dest="dst", type=Path, required=True)
    args = ap.parse_args(argv)

    if not args.src.exists():
        print(f"[LỖI] không thấy {args.src}", file=sys.stderr)
        return 2

    print(f"=== Sửa {args.src}")
    for line in clean(args.src, args.dst):
        print(f"  - {line}")

    video = load(args.dst)
    findings = check_tracks.run_checks(video)
    counts = {code: sum(f.code == code for f in findings) for code in check_tracks.SEVERITY}
    print(f"\n=== Kiểm lại {args.dst.name}")
    print(f"  {len(video.tracks)} track, {video.track_frames()} track-frame")
    for code, sev in check_tracks.SEVERITY.items():
        print(f"  {code} ({sev}): {counts[code]}")
    for f in findings:
        print(f"  ! {f.code} track #{f.track} f{f.frame}: {f.detail}")
    total = sum(counts.values())
    print(f"\n  Tổng ứng viên: {total}")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
