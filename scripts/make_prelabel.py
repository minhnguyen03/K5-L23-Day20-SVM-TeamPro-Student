#!/usr/bin/env python3
"""Sinh pre-label tự động (CVAT for video 1.1) cho clip Road v2.0.

Ba lớp được gán:
- `traffic_sign` (thuộc tính `group="other"`) — hình chữ nhật;
- `traffic_light` (thuộc tính `color="unknown"`, `type="vehicle"`) — hình chữ nhật;
- `lane` (polyline, 4 thuộc tính `position`/`style`/`color`/`kind`) — vạch làn.

Không gán lớp nào trong `svmlab.taxonomy.FORBIDDEN_LABELS` (xe cộ, người đi bộ, …).

Giai đoạn 1 — `detect`: chạy detector hộp và lưu kết quả thô vào cache JSON.
Giai đoạn 2 — `lanes`: dò vạch làn bằng xử lý ảnh kinh điển, lưu polyline theo
    từng clip vào cache JSON riêng.
Giai đoạn 3 — `build`: ghép track, làm mượt, lọc track < 3 frame và xuất XML
    (gộp chung cả 3 lớp vào một file).

Cách dùng:
    python3 scripts/make_prelabel.py detect --clips data/clips/clip_086.mp4 ...
    python3 scripts/make_prelabel.py lanes  --clips data/clips/clip_086.mp4 ...
    python3 scripts/make_prelabel.py build  --clips data/clips/clip_086.mp4 ...

Ghi chú phụ thuộc: giai đoạn `detect` cần `ultralytics` + `opencv-python` + `torch`.
Giai đoạn `lanes` cần `opencv-python` + `numpy`. Giai đoạn `build` chỉ dùng thư viện
chuẩn và `svmlab` (nên chạy lại được ở máy khác).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from svmlab import taxonomy  # noqa: E402
from svmlab.cvat_video import Shape, Track, Video  # noqa: E402

# --------------------------------------------------------------------------------------
# Cấu hình lớp được gán. Giá trị thuộc tính phải nằm trong cvat/labels.json.
# --------------------------------------------------------------------------------------

TARGETS: dict[str, dict[str, str]] = {
    "traffic_sign": {"group": "other"},
    "traffic_light": {"color": "unknown", "type": "vehicle"},
}

# Lớp vạch làn: hình dạng polyline, 4 thuộc tính bắt buộc theo cvat/labels.json.
LANE_LABEL = "lane"
LANE_ATTRIBUTES: dict[str, str] = {
    "position": "other",
    "style": "solid",
    "color": "white",
    "kind": "single",
}
# Lớp vạch làn không đi qua detector hộp nên không nằm trong TARGETS.

# Ngưỡng detector.
CONF_START = 0.05     # ngưỡng tin để mở track mới
CONF_KEEP = 0.04      # ngưỡng để nối tiếp track đang chạy
CONF_MODEL = 0.03     # ngưỡng lọc thô của detector
IOU_NMS = 0.55        # gộp trùng giữa hai detector
IMGSZ = 1920          # biển/đèn xa rất nhỏ; nâng độ phân giải nội suy giúp bắt được

# Lọc thời gian: một track chỉ được giữ nếu có mặt đủ nhiều frame liên tiếp.
# Detector yếu trên clip ban đêm nên bỏ ngưỡng conf cao; điều kiện ">= 3 frame liên tục"
# và sự nhất quán theo thời gian loại phần lớn nhiễu.
MIN_FRAMES_PER_TRACK = 3   # số frame tối thiểu để một "hạt" detection trở thành track

# Ngưỡng tracker.
MIN_TRACK_FRAMES = 3  # QCV-24: track ngắn hơn 3 frame là nhãn rác
MIN_POLYLINE_POINTS = 5      # số điểm neo tối thiểu của một polyline vạch làn
MAX_POLYLINE_POINTS = 8      # số điểm neo tối đa (dễ kéo sửa trên CVAT)
MAX_COAST = 2         # số frame được phép "mất dấu" rồi nối lại
MAX_FILL_GAP = 2      # số frame vắng tối đa được nội suy cho thành track liên tục
GATE_MIN = 35.0       # cửa khoảng cách tối thiểu để ghép detection với track
GATE_FACTOR = 1.05    # cửa khoảng cách theo kích thước vật thể
SMOOTH_WINDOW = 3     # cửa sổ làm mượt tọa độ

# Ngưỡng phát hiện track bị "nhảy" (giống tiêu chí QCV-21 cho hộp).
JUMP_IOU = 0.15
JUMP_SHIFT_FACTOR = 1.0

# Ngưỡng gộp hai track cùng là một vật thể bị cắt đoạn.
MERGE_GAP = 2         # số frame lớn nhất cho phép giữa hai đoạn của cùng vật thể
MERGE_IOU = 0.32      # IoU giữa hộp cuối đoạn trước và hộp đầu đoạn sau
MERGE_CENTER_PX = 32.0  # khoảng cách tâm tối đa để coi là cùng vật thể
MERGE_SIZE_RATIO = 1.4  # tỉ lệ kích thước tối đa giữa hai đoạn của cùng vật thể

# Ngưỡng loại detection lệch khỏi quỹ đạo của track.
OUTLIER_TOL_PX = 30.0       # sai số tối đa so với quỹ đạo (px)
OUTLIER_TOL_FACTOR = 1.2    # sai số tối đa tính theo kích thước vật thể

# Ngưỡng loại điểm nhảy đơn lẻ (detector bám nhầm ở một frame).
DESPIKE_TOL_PX = 12.0


# --------------------------------------------------------------------------------------
# Giai đoạn 1: detector
# --------------------------------------------------------------------------------------

def _load_detectors() -> list[tuple[str, object, dict[str, str]]]:
    """Trả về [(tên model, model, ánh xạ nhãn model → nhãn Road v2.0)]."""
    os.environ.setdefault("YOLO_VERBOSE", "False")
    from ultralytics import YOLO

    detectors: list[tuple[str, object, dict[str, str]]] = []

    # YOLOE mở-vocabulary: bắt được cả biển không thuộc COCO (biển cảnh báo VN, biển phụ).
    path = Path("yoloe-26s-seg.pt")
    if path.exists():
        model = YOLO(str(path))
        model.set_classes(list(TARGETS))
        # set_classes() đặt lớp theo thứ tự danh sách truyền vào → class 0, 1, …
        mapping = {i: name for i, name in enumerate(TARGETS)}
        detectors.append(("yoloe-26s-seg", model, mapping))

    # YOLO11 COCO: điểm tham chiếu cho đèn giao thông và biển dừng.
    path = Path("yolo11n.pt")
    if path.exists():
        model = YOLO(str(path))
        names = model.names if isinstance(model.names, dict) else dict(enumerate(model.names))
        mapping = {}
        for idx, name in names.items():
            if name == "traffic light":
                mapping[int(idx)] = "traffic_light"
            elif name == "stop sign":
                mapping[int(idx)] = "traffic_sign"
        detectors.append(("yolo11n", model, mapping))
    return detectors


def _nms(dets: list[dict], thr: float = IOU_NMS) -> list[dict]:
    """Gộp hộp trùng nhau theo IoU, giữ hộp có confidence cao nhất."""
    kept: list[dict] = []
    for det in sorted(dets, key=lambda d: -d["conf"]):
        x1, y1, x2, y2 = det["box"]
        area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
        drop = False
        for other in kept:
            if other["label"] != det["label"]:
                continue
            a1, b1, a2, b2 = other["box"]
            ix = max(0.0, min(x2, a2) - max(x1, a1))
            iy = max(0.0, min(y2, b2) - max(y1, b1))
            inter = ix * iy
            oarea = max(0.0, a2 - a1) * max(0.0, b2 - b1)
            union = area + oarea - inter
            if union > 0 and inter / union >= thr:
                drop = True
                break
        if not drop:
            kept.append(det)
    return kept


def detect_clip(clip: Path, detectors) -> dict:
    import cv2

    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        raise RuntimeError(f"không mở được video {clip}")
    frames: list[dict] = []
    index = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        raw: list[dict] = []
        for _name, model, mapping in detectors:
            result = model.predict(frame, conf=CONF_MODEL, imgsz=IMGSZ, verbose=False)[0]
            for box in result.boxes:
                cls = int(box.cls)
                label = mapping.get(cls)
                if label is None:
                    continue
                conf = float(box.conf)
                if conf < CONF_MODEL:
                    continue
                x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
                raw.append({"label": label, "conf": round(conf, 4),
                            "box": [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)]})
        frames.append({"frame": index, "detections": _nms(raw)})
        index += 1
    cap.release()
    return {"clip": clip.stem, "n_frames": index, "frames": frames}


def stage_detect(clips: list[Path], cache_dir: Path) -> None:
    detectors = _load_detectors()
    if not detectors:
        raise SystemExit("[LỖI] không tìm thấy file trọng số (.pt) cho detector.")
    cache_dir.mkdir(parents=True, exist_ok=True)
    for clip in clips:
        cache = cache_dir / f"{clip.stem}_detections.json"
        if cache.exists():
            print(f"[bỏ qua] {cache} đã có")
            continue
        print(f"[detect] {clip} ...", flush=True)
        data = detect_clip(clip, detectors)
        cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        n = sum(len(f["detections"]) for f in data["frames"])
        print(f"[detect] {clip.name}: {data['n_frames']} frame, {n} detection → {cache}", flush=True)


# --------------------------------------------------------------------------------------
# Giai đoạn 2: dò vạch làn
# --------------------------------------------------------------------------------------

def stage_lanes(clips: list[Path], cache_dir: Path, max_lanes: int) -> None:
    """Dò vạch làn bằng xử lý ảnh kinh điển, lưu polyline từng frame vào cache JSON."""
    from scripts.lane_detect import detect_lanes

    cache_dir.mkdir(parents=True, exist_ok=True)
    for clip in clips:
        cache = cache_dir / f"{clip.stem}_lanes.json"
        if cache.exists():
            print(f"[bỏ qua] {cache} đã có")
            continue
        print(f"[lanes] {clip} ...", flush=True)
        frames = _read_frames(clip)
        tracks = detect_lanes(frames, max_lanes=max_lanes)
        data = {
            "clip": clip.stem,
            "n_frames": len(frames),
            "lanes": [
                {
                    "slope": round(tr.slope, 6),
                    "frames": tr.frames,
                    "shapes": {str(f): tr.shapes[f] for f in tr.frames},
                }
                for tr in tracks
            ],
        }
        cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        n_pts = [len(v) for tr in tracks for v in tr.shapes.values()]
        print(f"[lanes] {clip.name}: {len(tracks)} vạch, "
              f"{len(frames)} frame, điểm neo {min(n_pts) if n_pts else 0}–{max(n_pts) if n_pts else 0}"
              f" → {cache}", flush=True)


def _read_frames(clip: Path) -> list:
    """Đọc toàn bộ frame của clip thành ảnh xám (OpenCV BGR → gray)."""
    import cv2

    cap = cv2.VideoCapture(str(clip))
    if not cap.isOpened():
        raise RuntimeError(f"không mở được video {clip}")
    frames = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    return frames


# --------------------------------------------------------------------------------------
# Giai đoạn 3: ghép track
# --------------------------------------------------------------------------------------

@dataclass
class TrackState:
    id: int
    label: str
    dets: dict[int, dict] = field(default_factory=dict)
    last_frame: int = -1

    @property
    def last_box(self) -> tuple[float, float, float, float]:
        box = self.dets[self.last_frame]["box"]
        return tuple(box)

    def predicted_box(self, frame: int) -> tuple[float, float, float, float]:
        """Vị trí dự đoán ở `frame` bằng vận tốc ước lượng từ 2 frame gần nhất."""
        box = self.last_box
        frames = sorted(self.dets)
        if len(frames) < 2:
            return box
        f1, f0 = frames[-1], frames[-2]
        dt = f1 - f0
        if dt <= 0:
            return box
        b0 = self.dets[f0]["box"]
        v = [(box[k] - b0[k]) / dt for k in range(4)]
        step = frame - f1
        return tuple(box[k] + v[k] * step for k in range(4))


def _iou(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    ub = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = ua + ub - inter
    return inter / union if union > 0 else 0.0


def _dist(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    ax, ay = (a[0] + a[2]) / 2, (a[1] + a[3]) / 2
    bx, by = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5


def _hungarian(cost: list[list[float]]) -> list[tuple[int, int]]:
    from svmlab.hungarian import solve
    return solve(cost)


def build_tracks(per_frame: list[dict]) -> list[TrackState]:
    """Ghép detection thành track bằng Hungarian theo từng frame, có cho phép mất dấu ngắn."""
    tracks: list[TrackState] = []
    next_id = 1
    for frame_data in per_frame:
        f = frame_data["frame"]
        dets = frame_data["detections"]
        # Giữ các track vừa mất dấu trong MAX_COAST frame để có thể nối lại.
        tracks = [t for t in tracks if f - t.last_frame <= MAX_COAST]
        for label in TARGETS:
            d_idx = [i for i, d in enumerate(dets) if d["label"] == label]
            if not d_idx:
                continue
            t_idx = [i for i, t in enumerate(tracks) if t.label == label]
            used_d: set[int] = set()
            if t_idx:
                cost = []
                for ti in t_idx:
                    track = tracks[ti]
                    # Vị trí dự đoán: dùng vận tốc để vật thể đang chạy nhanh
                    # (biển gần xe, đèn giao thông) không bị đổi ID.
                    tbox = track.predicted_box(f)
                    prev = track.last_box
                    row = []
                    for di in d_idx:
                        dbox = tuple(dets[di]["box"])
                        size = max(prev[2] - prev[0], prev[3] - prev[1],
                                   dbox[2] - dbox[0], dbox[3] - dbox[1])
                        gate = max(GATE_MIN, GATE_FACTOR * size) + (f - track.last_frame) * 20.0
                        iou = _iou(prev, dbox)
                        iou_pred = _iou(tbox, dbox)
                        dist = min(_dist(prev, dbox), _dist(tbox, dbox))
                        if max(iou, iou_pred) >= 0.2:
                            row.append(1.0 - max(iou, iou_pred))
                        elif dist <= gate:
                            row.append(2.0 + dist / max(gate, 1.0))
                        else:
                            row.append(1e6)
                    cost.append(row)
                for ti, di in _hungarian(cost):
                    if cost[ti][di] >= 1e6:
                        continue
                    used_d.add(di)
                    track = tracks[t_idx[ti]]
                    det = dets[d_idx[di]]
                    if det["conf"] < CONF_KEEP:
                        continue  # nối nhưng không ghi, giữ độ tin cậy cho bước lọc
                    track.dets[f] = det
                    track.last_frame = f
            # Detection không khớp track nào và đủ tin cậy → mở track mới.
            for di in d_idx:
                if di in used_d:
                    continue
                det = dets[di]
                if det["conf"] < CONF_START:
                    continue
                tracks.append(TrackState(next_id, label, {f: det}, f))
                next_id += 1
    return tracks


def _segments(frames: list[int]) -> list[list[int]]:
    """Chia danh sách frame thành các đoạn liên tục, tách tại chỗ vắng quá MAX_FILL_GAP.

    Mỗi đoạn trả về là một dải frame liên tục (không có lỗ hổng), kể cả các frame
    chưa có detection — để bước nội suy có thể lấp đầy.
    """
    if not frames:
        return []
    segments: list[list[int]] = []
    start = prev = frames[0]
    for f in frames[1:]:
        if f - prev - 1 > MAX_FILL_GAP:
            segments.append(list(range(start, prev + 1)))
            start = f
        prev = f
    segments.append(list(range(start, prev + 1)))
    return segments


def _interpolate(track: TrackState, segment: list[int]) -> dict[int, tuple[float, float, float, float]]:
    """Nội suy tuyến tính cho frame bị vắng trong đoạn (chỉ khi có detection ở cả hai bên)."""
    known = [f for f in segment if f in track.dets]
    boxes: dict[int, tuple[float, float, float, float]] = {}
    for f in known:
        boxes[f] = tuple(track.dets[f]["box"])
    for f in segment:
        if f in boxes:
            continue
        before = max((k for k in known if k < f), default=None)
        after = min((k for k in known if k > f), default=None)
        if before is None or after is None:
            continue
        t = (f - before) / (after - before)
        b0 = boxes[before]
        b1 = boxes[after]
        boxes[f] = tuple(b0[k] + (b1[k] - b0[k]) * t for k in range(4))
    return boxes


def _despike(boxes: dict[int, tuple[float, float, float, float]], frames: list[int]
             ) -> dict[int, tuple[float, float, float, float]]:
    """Loại điểm nhảy đơn lẻ bằng cách so với trung bình hai frame kề.

    Detector đôi khi bám nhầm vật thể ở đúng một frame, tạo ra hộp lệch hẳn so
    với hai frame kề. Với mỗi frame giữa, ta so vị trí tâm của nó với trung bình
    tâm hai frame liền; nếu lệch quá nhiều thì thay bằng trung bình đó. Lọc lặp
    hai lần cho các điểm nhảy chồng lên nhau.
    """
    out = {f: tuple(boxes[f]) for f in frames}
    for _ in range(2):
        for i in range(1, len(frames) - 1):
            a, b, c = out[frames[i - 1]], out[frames[i]], out[frames[i + 1]]
            ca = ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2)
            cb = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            cc = ((c[0] + c[2]) / 2, (c[1] + c[3]) / 2)
            expected = ((ca[0] + cc[0]) / 2, (ca[1] + cc[1]) / 2)
            if math.dist(cb, expected) <= DESPIKE_TOL_PX:
                continue
            # Giữ nguyên kích thước hộp, chỉ dịch tâm về vị trí kỳ vọng.
            w, h = b[2] - b[0], b[3] - b[1]
            out[frames[i]] = (expected[0] - w / 2, expected[1] - h / 2,
                              expected[0] + w / 2, expected[1] + h / 2)
    return out


def _smooth(boxes: dict[int, tuple[float, float, float, float]], frames: list[int]
            ) -> dict[int, tuple[float, float, float, float]]:
    """Làm mượt cạnh hộp bằng trung bình động có trọng số đầu/cuối."""
    out: dict[int, tuple[float, float, float, float]] = {}
    half = SMOOTH_WINDOW // 2
    for i, f in enumerate(frames):
        lo, hi = max(0, i - half), min(len(frames), i + half + 1)
        window = [boxes[frames[j]] for j in range(lo, hi)]
        out[f] = tuple(sum(w[k] for w in window) / len(window) for k in range(4))
    return out


def _split_on_jump(frames: list[int], boxes: dict[int, tuple[float, float, float, float]]) -> list[list[int]]:
    """Tách đoạn khi hộp nhảy quá xa (tiêu chí QCV-21 cho rectangle)."""
    segments: list[list[int]] = []
    current = [frames[0]]
    for f0, f1 in zip(frames, frames[1:]):
        a, b = boxes[f0], boxes[f1]
        size = max(a[2] - a[0], a[3] - a[1])
        shift = _dist(a, b)
        if _iou(a, b) < JUMP_IOU and shift > JUMP_SHIFT_FACTOR * size:
            segments.append(current)
            current = [f1]
        else:
            current.append(f1)
    segments.append(current)
    return segments


def _reject_outliers(state: TrackState) -> TrackState:
    """Bỏ detection lệch khỏi quỹ đạo của track.

    Quỹ đạo được ước lượng bằng nội suy tuyến tính giữa hai detection kề nhau
    (nếu có). Một detection lệch quá xa so với quỹ đạo nghĩa là detector đã bám
    nhầm vật thể khác → loại bỏ, tránh hộp to bất thường và cảnh báo QCV-24.
    """
    frames = sorted(state.dets)
    if len(frames) < MIN_FRAMES_PER_TRACK:
        return state
    keep: dict[int, dict] = {}
    for i, f in enumerate(frames):
        det = state.dets[f]
        box = det["box"]
        size = max(box[2] - box[0], box[3] - box[1])
        tol = max(OUTLIER_TOL_PX, OUTLIER_TOL_FACTOR * size)
        before = state.dets[frames[i - 1]]["box"] if i > 0 else None
        after = state.dets[frames[i + 1]]["box"] if i + 1 < len(frames) else None
        if before is not None and after is not None:
            # Quỹ đạo = đường thẳng nối detection trước và sau.
            span = frames[i + 1] - frames[i - 1]
            t = (f - frames[i - 1]) / span if span else 0.0
            expected = tuple(before[k] + (after[k] - before[k]) * t for k in range(4))
            if _dist(tuple(box), expected) > tol:
                continue
        keep[f] = det
    if len(keep) < MIN_FRAMES_PER_TRACK:
        return state
    state.dets = keep
    return state


def _merge_fragments(states: list[TrackState]) -> list[TrackState]:
    """Gộp các track cùng lớp thực chất là một vật thể nhưng bị detector cắt đoạn.

    Hai track được gộp khi chúng cùng lớp, khoảng cách thời gian không quá
    `MERGE_GAP` frame, và vị trí cuối/đầu trùng nhau trong không gian
    (IoU ≥ `MERGE_IOU` hoặc tâm cách nhau < `MERGE_CENTER_PX`).
    """
    states = sorted(states, key=lambda s: min(s.dets))
    merged: list[TrackState] = []
    for state in states:
        if not state.dets:
            continue
        placed = False
        for other in merged:
            if other.label != state.label:
                continue
            of = sorted(other.dets)
            sf = sorted(state.dets)
            if sf[0] - of[-1] > MERGE_GAP or sf[0] <= of[-1]:
                continue
            a = tuple(other.dets[of[-1]]["box"])
            b = tuple(state.dets[sf[0]]["box"])
            # Hai hộp phải cùng kích thước (tỉ lệ cạnh) — vật thể khác nhau thì
            # kích thước khác nhau rõ rệt, tránh gộp nhầm hai biển khác nhau.
            sa = max(a[2] - a[0], a[3] - a[1])
            sb = max(b[2] - b[0], b[3] - b[1])
            if sa <= 0 or sb <= 0:
                continue
            if max(sa, sb) / min(sa, sb) > MERGE_SIZE_RATIO:
                continue
            close = _iou(a, b) >= MERGE_IOU or _dist(a, b) <= MERGE_CENTER_PX
            if not close:
                continue
            # Chỉ gộp nếu không trùng frame.
            if set(other.dets) & set(state.dets):
                continue
            other.dets.update(state.dets)
            other.last_frame = max(other.last_frame, state.last_frame)
            placed = True
            break
        if not placed:
            merged.append(state)
    return merged


def _load_lane_tracks(cache: Path, min_frames: int = MIN_TRACK_FRAMES
                      ) -> list[tuple[list[int], dict[int, list[tuple[float, float]]]]]:
    """Đọc cache vạch làn, lọc track ngắn hơn `min_frames` (QCV-24)."""
    if not cache.exists():
        return []
    data = json.loads(cache.read_text(encoding="utf-8"))
    out = []
    for lane in data.get("lanes", []):
        frames = sorted(int(f) for f in lane["frames"])
        shapes = {int(f): [tuple(p) for p in pts] for f, pts in lane["shapes"].items()}
        # track phải liên tục và đủ dài
        if len(frames) < min_frames:
            continue
        if frames != list(range(frames[0], frames[-1] + 1)):
            continue
        if any(len(shapes[f]) < MIN_POLYLINE_POINTS for f in frames):
            continue
        out.append((frames, shapes))
    return out


def make_video(clip: Path, cache: Path, lane_cache: Path | None = None) -> Video:
    data = json.loads(cache.read_text(encoding="utf-8"))
    per_frame = data["frames"]
    states = build_tracks(per_frame)
    # Loại nhiễu trước, rồi gộp các đoạn bị cắt của cùng một vật thể.
    states = [_reject_outliers(s) for s in states]
    states = _merge_fragments(states)

    video = Video(clip.stem, 1280, 720, data["n_frames"])
    next_id = 1
    for state in states:
        frames = sorted(state.dets)
        for segment in _segments(frames):
            # Đoạn phải có ít nhất MIN_FRAMES_PER_TRACK frame có detection thật,
            # nếu không thì đó là nhiễu rời rạc, không phải một vật thể.
            real = sum(1 for f in segment if f in state.dets)
            if real < MIN_FRAMES_PER_TRACK:
                continue
            boxes = _interpolate(state, segment)
            segment = [f for f in segment if f in boxes]
            if len(segment) < MIN_TRACK_FRAMES:
                continue
            boxes = _despike(boxes, segment)
            boxes = _smooth(boxes, segment)
            for sub in _split_on_jump(segment, boxes):
                if len(sub) < MIN_TRACK_FRAMES:
                    continue
                track = Track(next_id, state.label)
                for f in sub:
                    x1, y1, x2, y2 = boxes[f]
                    track.shapes[f] = Shape("rectangle", [(x1, y1), (x2, y2)], dict(TARGETS[state.label]))
                video.tracks.append(track)
                next_id += 1

    # Vạch làn: polyline, 4 thuộc tính cố định theo cvat/labels.json.
    for frames, shapes in _load_lane_tracks(lane_cache) if lane_cache else []:
        track = Track(next_id, LANE_LABEL)
        for f in frames:
            track.shapes[f] = Shape("polyline", list(shapes[f]), dict(LANE_ATTRIBUTES))
        video.tracks.append(track)
        next_id += 1
    return video


# --------------------------------------------------------------------------------------
# Xuất XML
# --------------------------------------------------------------------------------------

def to_xml(video: Video, clip: Path) -> str:
    """Ghi XML CVAT for video 1.1 (mỗi frame có mặt là một keyframe), source="auto" cho pre-label."""
    root = ET.Element("annotations")
    ET.SubElement(root, "version").text = "1.1"
    task = ET.SubElement(ET.SubElement(root, "meta"), "task")
    ET.SubElement(task, "name").text = video.name
    ET.SubElement(task, "size").text = str(video.n_frames)
    ET.SubElement(task, "mode").text = "interpolation"
    size = ET.SubElement(task, "original_size")
    ET.SubElement(size, "width").text = str(video.width)
    ET.SubElement(size, "height").text = str(video.height)
    ET.SubElement(task, "source").text = clip.name

    for t in video.tracks:
        tr = ET.SubElement(root, "track", id=str(t.id), label=t.label, source="auto")
        frames = t.frames
        for k, f in enumerate(frames):
            _shape_el(tr, t.shapes[f], f, outside=False)
            nxt = frames[k + 1] if k + 1 < len(frames) else None
            if (nxt is None or nxt > f + 1) and f + 1 < video.n_frames:
                _shape_el(tr, t.shapes[f], f + 1, outside=True)
    ET.indent(root)
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _shape_el(parent, s: Shape, frame: int, outside: bool) -> None:
    common = {"frame": str(frame), "outside": "1" if outside else "0", "occluded": "0",
              "keyframe": "1", "z_order": "0"}
    if s.kind == "rectangle":
        (x1, y1), (x2, y2) = s.points[0], s.points[1]
        el = ET.SubElement(parent, "box", **common,
                           xtl=f"{x1:.2f}", ytl=f"{y1:.2f}", xbr=f"{x2:.2f}", ybr=f"{y2:.2f}")
    elif s.kind == "polyline":
        # CVAT for video 1.1: <polyline points="x1,y1;x2,y2;..."/>
        pts = ";".join(f"{x:.2f},{y:.2f}" for x, y in s.points)
        el = ET.SubElement(parent, "polyline", **common, points=pts)
    else:
        raise SystemExit(f"[LỖI] kiểu hình không hỗ trợ: {s.kind}")
    for k, v in s.attributes.items():
        ET.SubElement(el, "attribute", name=k).text = v


def validate(video: Video) -> None:
    """Chắc chắn nhãn và thuộc tính nằm trong cvat/labels.json, không có lớp cấm."""
    forbidden = {t.label for t in video.tracks} & taxonomy.FORBIDDEN_LABELS
    if forbidden:
        raise SystemExit(f"[LỖI] có lớp cấm trong output: {sorted(forbidden)}")
    for t in video.tracks:
        spec = taxonomy.LABELS.get(t.label)
        if spec is None:
            raise SystemExit(f"[LỖI] lớp ngoài Road v2.0: {t.label}")
        if t.label == LANE_LABEL:
            # Vạch làn bắt buộc là polyline (không dùng polygon/box).
            if spec["type"] != "polyline":
                raise SystemExit(f"[LỖI] {t.label} phải là polyline theo labels.json")
            allowed = set(spec["attributes"])
            if allowed != set(LANE_ATTRIBUTES):
                raise SystemExit(f"[LỖI] thuộc tính {t.label} trong labels.json {sorted(allowed)} "
                                 f"không khớp {sorted(LANE_ATTRIBUTES)}")
        else:
            if spec["type"] != "rectangle":
                raise SystemExit(f"[LỖI] {t.label} phải là rectangle")
            allowed = set(spec["attributes"])
        for s in t.shapes.values():
            if s.kind != spec["type"]:
                raise SystemExit(f"[LỖI] {t.label}: kiểu hình {s.kind} != {spec['type']}")
            if set(s.attributes) != allowed:
                raise SystemExit(f"[LỖI] thuộc tính của {t.label} không khớp labels.json: {s.attributes}")
            for name, value in s.attributes.items():
                values = spec["attributes"][name][0]
                if value not in values:
                    raise SystemExit(f"[LỖI] {t.label}.{name}={value!r} không có trong {values}")
        if len(t.shapes) < MIN_TRACK_FRAMES:
            raise SystemExit(f"[LỖI] track #{t.id} chỉ {len(t.shapes)} frame (< {MIN_TRACK_FRAMES})")
        if t.label == LANE_LABEL:
            for f, s in t.shapes.items():
                if not (MIN_POLYLINE_POINTS <= len(s.points) <= MAX_POLYLINE_POINTS):
                    raise SystemExit(f"[LỖI] track #{t.id} f{f}: polyline có {len(s.points)} điểm neo "
                                     f"(cần {MIN_POLYLINE_POINTS}–{MAX_POLYLINE_POINTS})")


def stage_build(clips: list[Path], cache_dir: Path, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for clip in clips:
        cache = cache_dir / f"{clip.stem}_detections.json"
        if not cache.exists():
            raise SystemExit(f"[LỖI] chưa có cache detection cho {clip.name}. Chạy stage detect trước.")
        lane_cache = cache_dir / f"{clip.stem}_lanes.json"
        video = make_video(clip, cache, lane_cache)
        validate(video)
        out = out_dir / f"{clip.stem}_auto.xml"
        out.write_text(to_xml(video, clip), encoding="utf-8")
        counts: dict[str, int] = {}
        for t in video.tracks:
            counts[t.label] = counts.get(t.label, 0) + 1
        print(f"[build] {out}: {len(video.tracks)} track {counts}, {video.track_frames()} track-frame")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Sinh pre-label CVAT for video 1.1 cho traffic_sign / traffic_light / lane.")
    ap.add_argument("stage", choices=["detect", "lanes", "build"])
    ap.add_argument("--clips", nargs="+", required=True, type=Path)
    ap.add_argument("--cache-dir", type=Path, default=Path("out/prelabel_cache"))
    ap.add_argument("--out-dir", type=Path, default=Path("submission/prelabel"))
    ap.add_argument("--max-lanes", type=int, default=4,
                    help="số vạch làn tối đa mỗi clip (giai đoạn lanes)")
    args = ap.parse_args(argv)

    clips = [c for c in args.clips]
    for c in clips:
        if not c.exists():
            raise SystemExit(f"[LỖI] không thấy clip {c}")
    if args.stage == "detect":
        stage_detect(clips, args.cache_dir)
    elif args.stage == "lanes":
        stage_lanes(clips, args.cache_dir, args.max_lanes)
    else:
        stage_build(clips, args.cache_dir, args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
