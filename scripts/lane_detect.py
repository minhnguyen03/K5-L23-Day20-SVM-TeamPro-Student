"""Dò vạch làn (lớp `lane`) cho video đường, bằng xử lý ảnh kinh điển.

Bài toán: vạch làn là vạch sáng mảnh chạy gần đứng trong ảnh. Ba clip của bài
đều quay ban đêm, nhiễu mạn, camera hơi rung, nên phát hiện trực tiếp từng
frame rất nhiễu. Cách làm ở đây:

1. **Bộ lọc ridge**: median + CLAHE để cân bằng tương phản, top-hat để giữ
   cấu trúc sáng mảnh, rồi opening với kernel cao theo phương đứng để chỉ giữ
   đúng cấu trúc kéo dài dọc (vạch làn) và xoá nhiễu lấm tấm.
2. **Trích đoạn thẳng**: HoughLinesP trên ảnh nhị phân hoá, chỉ giữ đoạn có
   góc gần đứng (|ang| >= 55° so với phương ngang).
3. **Bộ đếm Hough trong không gian (a, b)**: mỗi vạch vật lý là một đường
   thẳng `x = a*y + b`; mọi đoạn trích được bỏ phiếu cho các ô (a, b) mà
   đường đó đi qua. Ô nhiều phiếu nhất là vạch thật. Cách này không bị hiện
   tượng "đoạn dài chiếm chỗ trước" như clustering theo thứ tự chèn.
4. **Neo vào bằng chứng**: dò (a, b) trên toàn clip (điểm ridge trung vị cao
   nhất) để chốt vị trí vạch, rồi tinh chỉnh nhỏ theo từng frame.
5. **Làm mượt + lấy mẫu**: trung bình động trên chuỗi offset, mỗi vạch thành
   5–8 điểm neo cách đều theo y.

Đầu ra: `LaneTrack` — một vạch theo thời gian, mỗi frame một polyline.

Ghi chú phụ thuộc: module này cần `opencv-python` + `numpy`. Nó nằm trong
`scripts/` (không phải `svmlab/`) vì `svmlab/` chỉ dùng thư viện chuẩn.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from svmlab.geometry import polyline_deviation  # noqa: E402

# --------------------------------------------------------------------------------------
# Ngưỡng bộ lọc ridge
# --------------------------------------------------------------------------------------
MEDIAN_KERNEL = 5             # khử nhiễu muối tiêu
CLAHE_CLIP = 3.0              # cân bằng tương phản cục bộ
CLAHE_TILE = 8
TOPHAT_KERNEL = 15            # giữ cấu trúc sáng mảnh (vạch làn)
TOPHAT_BLUR_SIGMA = 1.2
VERTICAL_OPEN = (3, 25)       # opening với kernel cao theo phương đứng: giữ đúng
                               # cấu trúc kéo dài dọc (vạch làn), loại nhiễu lấm tấm
RIDGE_PCTL = 99.0             # ngưỡng nhị phân hoá: 99% phân vị của đáp ứng
RIDGE_PCTL_FRAC = 0.45        # nhân ngưỡng này với p99
RIDGE_MIN = 8.0

# --------------------------------------------------------------------------------------
# Ngưỡng trích đoạn thẳng
# --------------------------------------------------------------------------------------
HOUGH_THRESHOLD = 50
HOUGH_MIN_LEN = 70
HOUGH_MAX_GAP = 14
MIN_ANGLE_DEG = 55.0          # đoạn gần đứng hơn ngưỡng này bị loại
MIN_DY = 50.0                 # đoạn phải kéo dài tối thiểu theo y

# --------------------------------------------------------------------------------------
# Ngưỡng gom cục bộ (toàn clip) — xem HOUGH_* ở phần "Bước 3" bên dưới
# --------------------------------------------------------------------------------------
MIN_SEGMENTS = 6              # số đoạn tối thiểu để coi là vạch thật
MIN_FRAMES = 5                # số frame tối thiểu có bằng chứng
MIN_SPAN_PX = 150.0           # chiều dài dọc tối thiểu của vạch

# --------------------------------------------------------------------------------------
# Ngưỡng tinh chỉnh + làm mượt
# --------------------------------------------------------------------------------------
REFINE_RANGE_PX = 40.0       # dải dò quanh vị trí dự đoán
REFINE_STEP = 2.0             # bước dò
REFINE_MAX_JUMP = 5.0         # giới hạn dịch chuyển so với frame trước (QCV-23: <= 10 px)
SMOOTH_WINDOW = 7             # cửa sổ làm mượt theo thời gian
LINE_SEARCH_STEP = 2.0        # bước dò (a, b) khi neo vào bằng chứng toàn clip
LINE_SEARCH_SLOPE = 0.08      # bán kính dò hệ số góc
LINE_SEARCH_DIST = 16.0       # bán kính dò điểm chặn

# --------------------------------------------------------------------------------------
# Ngưỡng lấy mẫu
# --------------------------------------------------------------------------------------
SAMPLE_MIN_POINTS = 5
SAMPLE_MAX_POINTS = 8
MIN_LANE_SEPARATION = 26.0    # hai vạch phải cách nhau tối thiểu (tránh QCV-21)
EDGE_MARGIN = 12.0            # giữ vạch cách mép ảnh


@dataclass
class LaneTrack:
    """Một vạch làn theo thời gian: `shapes[frame]` là polyline (danh sách (x, y))."""
    slope: float
    frames: list[int] = field(default_factory=list)
    shapes: dict[int, list[tuple[float, float]]] = field(default_factory=dict)

    @property
    def n_frames(self) -> int:
        return len(self.shapes)


# --------------------------------------------------------------------------------------
# Bước 1–2: ridge + trích đoạn
# --------------------------------------------------------------------------------------

def _gray(img) -> np.ndarray:
    import cv2

    arr = np.asarray(img)
    if arr.ndim == 2:
        return arr
    return cv2.cvtColor(arr, cv2.COLOR_BGR2GRAY)


def ridge_map(img) -> np.ndarray:
    """Đáp ứng ridge của cấu trúc sáng kéo dài dọc (vạch làn).

    Các bước:
    1. median + CLAHE để khử nhiễu và cân bằng tương phản cục bộ;
    2. top-hat để giữ cấu trúc sáng mảnh hơn nền;
    3. opening với kernel cao theo phương đứng — chỉ những cấu trúc kéo dài
       dọc mới sống sót, còn nhiễu lấm tấm bị xoá. Bước này làm đáp ứng tại
       vạch thật tăng mạnh so với nền (đo được ~190 so với ~65 khi chỉ dùng
       top-hat trên clip_086), nên vạch nổi rõ trên ảnh nhiễu ban đêm.
    """
    import cv2

    gray = _gray(img)
    gray = cv2.medianBlur(gray, MEDIAN_KERNEL)
    clahe = cv2.createCLAHE(clipLimit=CLAHE_CLIP, tileGridSize=(CLAHE_TILE, CLAHE_TILE))
    gray = clahe.apply(gray)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (TOPHAT_KERNEL, TOPHAT_KERNEL))
    tophat = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, kernel)
    vkernel = cv2.getStructuringElement(cv2.MORPH_RECT, VERTICAL_OPEN)
    opened = cv2.morphologyEx(tophat, cv2.MORPH_OPEN, vkernel)
    return cv2.GaussianBlur(opened, (0, 0), TOPHAT_BLUR_SIGMA).astype(np.float32)


def _segments(ridge: np.ndarray) -> list[tuple[float, float, float, float]]:
    """Các đoạn thẳng gần đứng, dạng (a, b, y0, y1) cho đường x = a*y + b."""
    import cv2

    threshold = max(RIDGE_MIN, float(np.percentile(ridge, RIDGE_PCTL)) * RIDGE_PCTL_FRAC)
    binary = (ridge > threshold).astype(np.uint8)
    binary = cv2.morphologyEx(
        binary, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 9)))
    lines = cv2.HoughLinesP(binary * 255, 1, np.pi / 180, threshold=HOUGH_THRESHOLD,
                            minLineLength=HOUGH_MIN_LEN, maxLineGap=HOUGH_MAX_GAP)
    if lines is None:
        return []
    out: list[tuple[float, float, float, float]] = []
    for x1, y1, x2, y2 in lines[:, 0]:
        x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
        dx, dy = x2 - x1, y2 - y1
        if abs(dx) < 1e-6 or abs(dy) < MIN_DY:
            continue
        angle = np.degrees(np.arctan2(dy, dx))
        if angle > 90:
            angle -= 180
        if angle < -90:
            angle += 180
        if abs(angle) < MIN_ANGLE_DEG:
            continue
        if y2 < y1:
            x1, y1, x2, y2 = x2, y2, x1, y1
        a = (x2 - x1) / (y2 - y1)
        b = x1 - a * y1
        out.append((a, b, y1, y2))
    return out


# --------------------------------------------------------------------------------------
# Bước 3: gom cục bộ trên toàn clip (bộ đếm Hough trong không gian (a, b))
# --------------------------------------------------------------------------------------

# Mỗi vạch vật lý là một đường thẳng x = a*y + b. Thay vì gom đoạn bằng
# clustering, ta bỏ mọi đoạn vào một bộ đếm Hough trên lưới (a, b): mỗi đoạn
# "bỏ phiếu" cho các ô chứa đường của nó. Ô có nhiều phiếu nhất là vạch thật.
# Cách này không bị hiện tượng "đoạn dài chiếm chỗ trước" như clustering theo
# thứ tự chèn, nên vị trí vạch không bị trôi.
HOUGH_A_MIN = -0.60
HOUGH_A_MAX = 0.60
HOUGH_A_STEP = 0.01         # bước lưới hệ số góc
HOUGH_B_STEP = 4.0          # bước lưới điểm chặn (px)
HOUGH_VOTE_SPAN = 2         # mỗi đoạn bỏ phiếu cho ô (a, b) và lân cận
HOUGH_MIN_VOTES = 25        # số phiếu tối thiểu để coi là vạch thật
HOUGH_MIN_SPAN = 120.0      # chiều dài dọc tối thiểu của vạch (px)
HOUGH_TOP_K = 40            # số ứng viên giữ lại để tinh chỉnh
HOUGH_DIST_PX = 14.0        # khoảng cách giữa hai ứng viên được coi là cùng vạch


def _line_distance(a1: float, b1: float, a2: float, b2: float, y: float) -> float:
    """Khoảng cách vuông góc giữa hai đường x = a*y + b tại hàng y."""
    return abs((a1 - a2) * y + (b1 - b2)) / np.sqrt(1.0 + a1 * a1)


@dataclass
class _Hypothesis:
    a: float
    b: float
    votes: int = 0
    segments: list[tuple[int, float, float, float, float]] = field(default_factory=list)
    frames: set[int] = field(default_factory=set)

    @property
    def y0(self) -> float:
        return min(s[3] for s in self.segments)

    @property
    def y1(self) -> float:
        return max(s[4] for s in self.segments)

    def refit(self) -> None:
        """Fit lại đường qua tất cả các đoạn (theo trọng số chiều dài)."""
        if not self.segments:
            return
        w = np.array([s[4] - s[3] for s in self.segments], dtype=float)
        a = np.array([s[1] for s in self.segments], dtype=float)
        b = np.array([s[2] for s in self.segments], dtype=float)
        self.a = float((a * w).sum() / w.sum())
        self.b = float((b * w).sum() / w.sum())


def _hough_hypotheses(all_segments: list[tuple[int, float, float, float, float]],
                      width: int) -> list[_Hypothesis]:
    """Bỏ phiếu Hough trong không gian (a, b) để tìm các vạch thật.

    Mỗi đoạn thẳng (a, b, y0, y1) ứng với một họ đường x = a*y + b. Với mỗi
    hàng y trong đoạn, đoạn đó chiếm một dải ngang; ta bỏ phiếu cho các ô
    (a, b) mà đường đi qua dải ngang đó. Ô có tổng phiếu lớn nhất ứng với vạch
    được hỗ trợ bởi nhiều đoạn nhất — tức là vạch hiện rõ nhất trong clip.
    """
    if not all_segments:
        return []

    # Lưới (a, b). b chạy theo độ rộng ảnh (đường x = a*y + b với y ∈ [0, H)).
    a_bins = np.arange(HOUGH_A_MIN, HOUGH_A_MAX + 1e-9, HOUGH_A_STEP)
    # Với mỗi a, b = x - a*y nằm trong [0 - a*H, W - a*H]; dùng lưới b cố định
    # phủ toàn bộ ảnh cho mọi a để chỉ số đơn giản.
    height = max(s[4] for s in all_segments)
    b_lo = -abs(HOUGH_A_MAX) * height - 40.0
    b_hi = width + abs(HOUGH_A_MAX) * height + 40.0
    b_bins = np.arange(b_lo, b_hi + 1e-9, HOUGH_B_STEP)
    n_a, n_b = len(a_bins), len(b_bins)
    acc = np.zeros((n_a, n_b), dtype=np.int32)

    for _fi, a, b, y0, y1 in all_segments:
        # chỉ dùng các hàng trong đoạn
        ai = int(round((a - HOUGH_A_MIN) / HOUGH_A_STEP))
        if not (0 <= ai < n_a):
            continue
        # dải ngang mà đoạn chiếm ở mỗi hàng: |x - (a*y+b)| <= half_width
        half = 3.0
        ys = np.arange(y0, y1 + 1e-9, 4.0)
        for y in ys:
            center = a * y + b
            bi0 = int((center - half - b_lo) / HOUGH_B_STEP)
            bi1 = int((center + half - b_lo) / HOUGH_B_STEP)
            bi0 = max(0, bi0)
            bi1 = min(n_b - 1, bi1)
            if bi1 >= bi0:
                acc[ai, bi0:bi1 + 1] += 1
                # lan sang các ô a lân cận (vạch hơi nghiêng)
                for da in range(-HOUGH_VOTE_SPAN, HOUGH_VOTE_SPAN + 1):
                    aj = ai + da
                    if 0 <= aj < n_a:
                        acc[aj, bi0:bi1 + 1] += 1

    # Lấy các đỉnh cục bộ: mỗi ứng viên là một ô có phiếu cao.
    flat = acc.ravel()
    order = np.argsort(flat)[::-1]
    hyps: list[_Hypothesis] = []
    taken: list[tuple[float, float]] = []
    for idx in order:
        votes = int(flat[idx])
        if votes < HOUGH_MIN_VOTES or len(hyps) >= HOUGH_TOP_K:
            break
        ai, bi = divmod(int(idx), n_b)
        a = float(a_bins[ai])
        b = float(b_bins[bi])
        # bỏ ứng viên quá gần ứng viên đã chọn
        if any(_line_distance(a, b, a2, b2, height / 2) < HOUGH_DIST_PX
               and abs(a - a2) < 0.05
               for a2, b2 in taken):
            continue
        taken.append((a, b))
        # gom các đoạn nằm gần ứng viên để biết vạch chạy dọc đoạn nào
        segs = [s for s in all_segments
                if abs(s[1] - a) < 0.05
                and _line_distance(a, b, s[1], s[2], (s[3] + s[4]) / 2) < HOUGH_DIST_PX]
        if not segs:
            continue
        hyp = _Hypothesis(a, b, votes, segs, {s[0] for s in segs})
        hyp.refit()
        hyps.append(hyp)
    return hyps


# --------------------------------------------------------------------------------------
# Bước 4: neo vào bằng chứng + tinh chỉnh theo từng frame
# --------------------------------------------------------------------------------------

class _RidgeSampler:
    """Lấy mẫu đáp ứng ridge dọc theo một họ đường thẳng song song.

    Các họ đường dùng chung hệ số góc `a` và chỉ khác điểm chặn `b`, nên có
    thể dựng sẵn mảng chỉ số `x` cho mọi `b` trong dải cần dò và dùng lại cho
    mọi frame — việc này giúp phần dò (a, b) chạy nhanh.

    Điểm của một họ đường là trung bình trên các hàng của **đỉnh ridge trong
    dải hẹp ±`half_band` px quanh đường**. Vạch làn là cấu trúc sáng mảnh nên
    đỉnh trong dải hẹp phải mạnh ở hầu hết các hàng; nếu chỉ lấy giá trị tại
    đúng đường thì một vài hàng nhiễu có thể kéo điểm số lên.
    """

    def __init__(self, ridges: list[np.ndarray], a: float, y_lo: float, y_hi: float,
                 b_center: float, b_radius: float, b_step: float = LINE_SEARCH_STEP,
                 half_band: int = 3):
        self.ridges = ridges
        self.a = a
        self.b_center = b_center
        self.b_step = b_step
        self.half_band = half_band
        self.b_offsets = np.arange(-b_radius, b_radius + 1e-9, b_step)
        self.ys = np.arange(y_lo, y_hi + 1e-9, 3.0)
        self.h, self.w = ridges[0].shape
        # xs[j, i] = toạ độ x của họ đường j tại hàng ys[i]
        self.xs = (self.a * self.ys[None, :] + (b_center + self.b_offsets)[:, None])
        self.xi = np.rint(self.xs).astype(np.int64)
        self.valid = (self.xi >= half_band) & (self.xi < self.w - half_band)
        self.yi = np.clip(np.rint(self.ys).astype(np.int64), 0, self.h - 1)
        # dải lấy đỉnh: half_band+1 cột quanh mỗi họ đường
        self.band = np.arange(-half_band, half_band + 1)

    def scores(self, ridge: np.ndarray) -> np.ndarray:
        """Điểm ridge cho mọi họ đường (mảng 1D theo `b_offsets`)."""
        # cols[j, i, k] = cột thứ k trong dải quanh họ đường j tại hàng ys[i]
        cols = np.clip(self.xi[:, :, None] + self.band[None, None, :], 0, self.w - 1)
        vals = ridge[self.yi[None, :, None], cols]          # (n_family, n_y, n_band)
        peak = vals.max(axis=2)                            # đỉnh trong dải hẹp
        out = peak.mean(axis=1)
        out[~self.valid.all(axis=1)] = 0.0
        return out


def _refine_line(ridges: list[np.ndarray], hyp: _Hypothesis, y_lo: float, y_hi: float
                 ) -> tuple[float, float]:
    """Neo đường vào bằng chứng thật trên toàn clip.

    Dò từng frame riêng lẻ dễ trôi khỏi vạch thật khi ảnh nhiễu. Dò một lần
    trên toàn bộ clip rồi mới tinh chỉnh nhỏ theo từng frame — nhờ vậy polyline
    bám đúng vạch.

    Điểm của một họ đường được tổng hợp bằng **trung vị** trên các frame thay
    vì trung bình: một vài frame nhiễu (đèn xe, vệt sáng) không được phép
    kéo cả vạch đi lệch.
    """
    best = (hyp.a, hyp.b)
    best_score = -1.0
    for d_a in np.arange(-LINE_SEARCH_SLOPE, LINE_SEARCH_SLOPE + 1e-9, 0.02):
        sampler = _RidgeSampler(ridges, hyp.a + float(d_a), y_lo, y_hi,
                                hyp.b, LINE_SEARCH_DIST)
        stack = np.stack([sampler.scores(ridge) for ridge in ridges])
        med = np.median(stack, axis=0)
        idx = int(np.argmax(med))
        score = float(med[idx])
        if score > best_score:
            best_score = score
            best = (hyp.a + float(d_a), float(sampler.b_center + sampler.b_offsets[idx]))
    return best


def _refine_offsets(ridges: list[np.ndarray], a: float, b: float,
                    y_lo: float, y_hi: float) -> dict[int, float]:
    """Tìm offset (theo b) tốt nhất cho từng frame.

    Offset được dò trong dải hẹp quanh vị trí do bằng chứng toàn clip xác định
    (`REFINE_RANGE_PX`), và giữa hai frame liền kề không dịch quá
    `REFINE_MAX_JUMP`. Nhờ vậy polyline không trôi khỏi vạch thật mà vẫn đáp
    ứng QCV-23.
    """
    sampler = _RidgeSampler(ridges, a, y_lo, y_hi, b, REFINE_RANGE_PX, REFINE_STEP)
    offsets: dict[int, float] = {}
    prev = 0.0
    for fi, ridge in enumerate(ridges):
        scores = sampler.scores(ridge)
        idx = int(np.argmax(scores))
        best_off = float(sampler.b_offsets[idx])
        # ràng buộc liên tục: không dịch quá xa so với frame trước
        if fi > 0:
            best_off = max(best_off, prev - REFINE_MAX_JUMP)
            best_off = min(best_off, prev + REFINE_MAX_JUMP)
        offsets[fi] = best_off
        prev = best_off
    return offsets


def _smooth_offsets(offsets: dict[int, float], window: int = SMOOTH_WINDOW) -> dict[int, float]:
    """Trung bình động có trọng số đầu/cuối trên chuỗi frame liên tục."""
    frames = sorted(offsets)
    half = window // 2
    out: dict[int, float] = {}
    for i, f in enumerate(frames):
        lo, hi = max(0, i - half), min(len(frames), i + half + 1)
        vals = [offsets[frames[j]] for j in range(lo, hi)]
        out[f] = float(sum(vals) / len(vals))
    return out


# --------------------------------------------------------------------------------------
# Bước 5: lấy mẫu thành polyline
# --------------------------------------------------------------------------------------

def _sample(a: float, b: float, y_lo: float, y_hi: float,
            n_points: int, width: int, height: int) -> list[tuple[float, float]]:
    """Lấy n_points điểm neo cách đều theo y, chỉ giữ phần nằm trong ảnh."""
    ys = np.linspace(y_lo, y_hi, n_points)
    xs = a * ys + b
    pts = []
    for x, y in zip(xs, ys):
        if not (EDGE_MARGIN <= x <= width - EDGE_MARGIN):
            continue
        if not (0 <= y <= height - 1):
            continue
        pts.append((round(float(x), 2), round(float(y), 2)))
    return pts


def _y_range_for(a: float, b: float, hyp: _Hypothesis, width: int, height: int
                 ) -> tuple[float, float] | None:
    """Khoảng y mà đường vạch còn nằm trong ảnh."""
    y_lo = max(0.0, hyp.y0)
    y_hi = min(float(height - 1), hyp.y1)
    if y_hi - y_lo < MIN_SPAN_PX:
        return None
    # cắt bớt phần vượt mép ảnh
    for _ in range(24):
        x_lo = a * y_lo + b
        x_hi = a * y_hi + b
        if x_lo < EDGE_MARGIN and x_hi < EDGE_MARGIN:
            y_lo += 10
            continue
        if x_lo > width - EDGE_MARGIN and x_hi > width - EDGE_MARGIN:
            y_hi -= 10
            continue
        break
    if y_hi - y_lo < MIN_SPAN_PX:
        return None
    return y_lo, y_hi


def _too_close(tracks: list[LaneTrack], candidate: dict[int, list[tuple[float, float]]]) -> bool:
    """Kiểm vạch mới có quá gần một vạch đã có (theo độ lệch polyline)."""
    for track in tracks:
        shared = sorted(set(track.shapes) & set(candidate))
        if len(shared) < 3:
            continue
        worst = min(polyline_deviation(track.shapes[f], candidate[f]) for f in shared)
        if worst <= 3.0:
            return True
    return False


def detect_lanes(frames: list, max_lanes: int = 4) -> list[LaneTrack]:
    """Phát hiện vạch làn trong một clip.

    Args:
        frames: danh sách frame (ảnh OpenCV BGR hoặc ảnh xám).
        max_lanes: số vạch tối đa trả về (mỗi vạch một track).

    Returns:
        Danh sách `LaneTrack`, mỗi vạch có polyline ở từng frame.
    """
    if not frames:
        return []

    ridges = [ridge_map(f) for f in frames]
    height, width = ridges[0].shape

    all_segments: list[tuple[int, float, float, float, float]] = []
    for fi, ridge in enumerate(ridges):
        for a, b, y0, y1 in _segments(ridge):
            all_segments.append((fi, a, b, y0, y1))
    if not all_segments:
        return []

    hyps = _hough_hypotheses(all_segments, width)
    strong = [h for h in hyps
              if len(h.segments) >= MIN_SEGMENTS and len(h.frames) >= MIN_FRAMES
              and (h.y1 - h.y0) >= MIN_SPAN_PX]
    strong.sort(key=lambda h: (-h.votes, -len(h.frames)))

    tracks: list[LaneTrack] = []
    for hyp in strong:
        yr = _y_range_for(hyp.a, hyp.b, hyp, width, height)
        if yr is None:
            continue
        y_lo, y_hi = yr
        # (1) neo đường vào bằng chứng thật trên toàn clip
        a, b = _refine_line(ridges, hyp, y_lo, y_hi)
        # (2) tinh chỉnh nhỏ theo từng frame, ràng buộc liên tục (QCV-23)
        offsets = _refine_offsets(ridges, a, b, y_lo, y_hi)
        offsets = _smooth_offsets(offsets)

        n_points = SAMPLE_MAX_POINTS
        shape_by_frame: dict[int, list[tuple[float, float]]] = {}
        for fi in range(len(ridges)):
            bb = b + offsets.get(fi, 0.0)
            pts = _sample(a, bb, y_lo, y_hi, n_points, width, height)
            if len(pts) >= SAMPLE_MIN_POINTS:
                shape_by_frame[fi] = pts
        if len(shape_by_frame) < MIN_FRAMES:
            continue

        # hai vạch phải tách xa nhau ở mọi frame chung (tránh QCV-21 trùng ID)
        if _too_close(tracks, shape_by_frame):
            continue
        tracks.append(LaneTrack(a, sorted(shape_by_frame), shape_by_frame))
        if len(tracks) >= max_lanes:
            break
    return tracks
