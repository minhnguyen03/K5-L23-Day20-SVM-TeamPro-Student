# Guideline v0 · Nhóm N01 · Road v2.0 · Ngày 04/12/2026

> Tối đa một trang. Xuất PDF khi nộp (`guideline_v0.pdf`). Chỉ gán phần tử đường, không gán xe, người.
> Thuộc tính bắt buộc ghi đúng tên trong `cvat/labels.json` (CVAT → Project → Labels → Raw).

## 1. Lớp cốt lõi (4 lớp) và lý do

Dùng cùng 4 lớp này cho cả hai vòng, trên mọi clip phải nộp.
Đếm trên 7 clip bắt buộc của nhóm (overlap `clip_086` + riêng `clip_004`, `clip_084`, `clip_092`, `clip_152`, `clip_157`, `clip_224`):

| Lớp | Kiểu CVAT | Thuộc tính bắt buộc | Vì sao chọn (có số liệu) |
|---|---|---|---|
| `lane` | polyline | `position` (L1/R1/L2/R2/other) · `style` (solid/dashed) · `color` (white/yellow/other) · `kind` (single/double) | `clip_086` (clip overlap của nhóm) có `main_elements=lane`; đây là lớp duy nhất có mặt trong clip overlap nên không thể bỏ. Có ở 1/7 clip bắt buộc. |
| `road_curb` | polyline | *(không có thuộc tính)* | `main_elements` ở 3/7 clip bắt buộc (`clip_004`, `clip_152`, `clip_224`) — nhiều nhất trong nhóm. Ranh giới lòng đường ổn định, dễ đối chiếu. |
| `traffic_light` | rectangle | `color` (red/yellow/green/off/unknown) *(mutable)* · `type` (vehicle/pedestrian/beacon) | `main_elements` ở 2/7 clip bắt buộc (`clip_084`, `clip_092`) + stretch `clip_158`. Là lớp có **thuộc tính đổi theo thời gian**, tận dụng được đo kappa và α. |
| `traffic_sign` | rectangle | `group` (prohibitory/mandatory/warning/information/supplementary/other) | `main_elements` ở 3/7 clip bắt buộc (`clip_084`, `clip_092`, `clip_157`); tần suất cao nhất cả pool (11/30 clip). |

**Lớp đã loại và lý do:** `crosswalk` có `main_elements` ở **0/7 clip bắt buộc** (chỉ `clip_233` trong pool có, và `clip_233` không được phân cho nhóm) → không có nhãn để nộp. `road_arrow` (2/30 pool), `stop_line`, `drivable`, `road_text` không có trong `main_elements` của clip nào nhóm được phân.

## 2. Ngưỡng đo dùng chung (trích từ `svmlab/`, áp cho mọi lớp)

| Việc | Ngưỡng trong script |
|---|---|
| Ghép box/polygon giữa 2 người | IoU ≥ 0,5 (Hungarian) |
| Ghép polyline | độ lệch trung bình ≤ 20 px; **≤ 5 px mới tính là đạt** (quy ước Day 11) |
| Chiều dài track tối thiểu | 3 frame (ngắn hơn → QCV-24) |
| Box nhỏ giữa ảnh | ≥ 0,5 % diện tích khung hình = 4.608 px² (1280×720) mới bị QCV-24 soi |
| Polyline/polygon nhảy giữa 2 frame liền kề | > 10 px → QCV-23 (mức *nhẹ*) |
| Flicker (chỉ `traffic_light.color`) | đoạn đổi < 3 frame coi là nhấp nháy; nhấp nháy 1 frame = 2 lần đổi |
| Kappa | ≥ 0,8 tốt · < 0,6 phải sửa quy tắc |
| Krippendorff α | ≥ 0,800 tin dùng · 0,667–0,800 chỉ thăm dò · < 0,667 không dùng |

## 3. Năm quy tắc quan trọng nhất cho video

Khuôn: `[R-<NHÓM>-<số>] Khi <kịch bản>, thì <lớp | thuộc tính | hình học> phải <hành vi>, đạt <tiêu chí đo được>.`
Kèm: ví dụ dương (clip, frame) · ví dụ âm (clip, frame) · nguồn (Road v2.0 §…) · phiên bản v0.

1. **ID ổn định.** `[R-TRK-01]` Khi một thực thể thuộc lớp cốt lõi xuất hiện liên tục qua các khung hình, thì `track_id` của `<lớp | thuộc tính | hình học>` phải giữ nguyên một ID duy nhất, đạt **0 ứng viên QCV-21** trên `clip_086` (`check_tracks`) và **ID switch = 0/100 track-frame** (`iaa_video`). · Ví dụ dương: `clip_086` giữ một ID cho vạch `lane` từ lúc xuất hiện đến lúc khuất · Ví dụ âm: vạch `lane` chỉ rung lắc nhẹ mà vẫn đổi ID mới · Nguồn: Road v2.0 §Track · Phiên bản v0.
2. **Khi bị che.** `[R-TRK-02]` Khi thực thể bị xe máy, ô tô hoặc vật thể che khuất tạm thời nhưng vẫn còn trong khung hình, thì `<lớp | thuộc tính | hình học>` phải giữ nguyên track và đánh dấu `occluded`, đạt **số frame track bị gián đoạn = 0** (không có QCV-24 loại "track vắng rồi quay lại mà không đánh occluded") và **shape không vẽ lấn lên vùng bị che**. · Ví dụ dương: giữ track `traffic_sign` khi xe máy lướt qua trước mặt, shape bám theo phần viền còn nhìn thấy · Ví dụ âm: kéo khung bao trùm cả nóc xe che khuất · Nguồn: Road v2.0 §Occlusion · Phiên bản v0.
3. **Khi nào kết thúc một track.** `[R-TRK-03]` Khi thực thể rời khỏi khung hình, bị che hoàn toàn quá lâu không còn dấu hiệu nhận diện, hoặc đổi sang thực thể khác, thì `<lớp | thuộc tính | hình học>` phải dừng track tại khung hình cuối cùng còn nhìn thấy hợp lệ, đạt **0 ứng viên QCV-24** (hộp xuất hiện/biến mất giữa ảnh) và **frame kết thúc lệch ≤ 1 frame** so với frame thực sự còn nhìn thấy. · Ví dụ dương: dừng track `traffic_light` ngay khi khung hình trượt qua cột đèn · Ví dụ âm: kéo track `traffic_light` sang đoạn đường mới đã không còn đèn · Nguồn: Road v2.0 §TrackEnd · Phiên bản v0.
4. **Khi nào bắt đầu track mới.** `[R-TRK-04]` Khi một thực thể mới lọt vào khung hình, hoặc xuất hiện trở lại sau khi đã ngắt track rõ ràng, thì `<lớp | thuộc tính | hình học>` phải khởi tạo một `track_id` mới tách biệt, đạt **0 ứng viên QCV-21** loại "track cũ dừng ở fX, track khác cùng lớp bắt đầu ngay cạnh ở fX+1" và **100 % không gộp hai thực thể khác nhau vào cùng một ID**. · Ví dụ dương: tạo ID mới cho biển `traffic_sign` tiếp theo xuất hiện ở xa · Ví dụ âm: gộp cột biển báo mới vào ID của cột biển báo cũ đã đi qua · Nguồn: Road v2.0 §TrackStart · Phiên bản v0.
5. **Thuộc tính đổi theo thời gian.** `[R-LIGHT-01]` Khi tín hiệu đèn giao thông chuyển màu theo thời gian, thì `color` của `traffic_light | rectangle` phải được cập nhật đúng tại frame chuyển trạng thái, đạt **flicker = 0** (`iaa_video`, đoạn đổi < 3 frame bị tính là nhấp nháy), **kappa(`traffic_light.color`) ≥ 0,8** và **frame đổi màu lệch ≤ 1 frame** so với frame đèn thật sự đổi. · Ví dụ dương: đổi `color` từ `green` sang `yellow` đúng frame đèn chuyển vàng · Ví dụ âm: giữ `green` đến hết clip dù đèn đã chuyển vàng, hoặc nháy `red→green→red` trong 2 frame · Nguồn: Road v2.0 §Attributes · Phiên bản v0.

## 4. Ghi chú vẽ cụ thể cho 4 lớp cốt lõi

- `lane` — polyline. Vạch đứt (`style=dashed`) vẫn là **một** polyline liên tục, không tách thành nhiều track. Vạch đôi (`kind=double`) vẽ **hai** polyline riêng, mỗi vạch một track ID. `position`: đếm từ hướng xe đang đi — `L1` = vạch ngoài cùng bên trái, `R1` = vạch ngoài cùng bên phải, `L2`/`R2` = vạch kế bên trong, `other` = không xác định được. `color`: `white` hoặc `yellow`, không phân biệt được thì `other`.
- `road_curb` — polyline, không có thuộc tính. Vẽ theo mép lòng đường; bị xe đè lên thì đánh `occluded` và giữ track.
- `traffic_light` — rectangle, khung **đúng đèn** (không gồm cột). `color` đọc không rõ thì `unknown`, tuyệt đối không đoán. Đổi màu bằng cách thêm keyframe mới ở frame chuyển màu, các frame trước giữ nguyên.
- `traffic_sign` — rectangle, khung **cả tấm biển** (không gồm cột). `group` theo quy chuẩn VN: cấm/đề cấm → `prohibitory`; bắt buộc → `mandatory`; cảnh báo → `warning`; chỉ dẫn → `information`; biển phụ → `supplementary`; không phân định được → `other`.

## 5. Ca chưa rõ (để ngỏ, ghi vào `edge_cases.csv`)

- Ánh sáng ban đêm và đèn pha trong `clip_086` làm nhòe ranh giới `lane` (night, 3/7 clip bắt buộc của nhóm là ban đêm) và lóa mặt `traffic_sign`.
- Vạch `lane` mờ hoặc đứt đoạn dài ở giao lộ lớn: `style` để `dashed` hay `other`?
- Biển phụ gắn chung trụ với biển chính, hoặc biển nghiêng góc hẹp: `group` nào?
- `lane.position` ở vạch ngoài cùng khi đường một chiều không có vạch đối diện.
- Bó vỉa `road_curb` thấp hoặc trùng màu nền nhựa đường vào buổi tối / trời âm u.
