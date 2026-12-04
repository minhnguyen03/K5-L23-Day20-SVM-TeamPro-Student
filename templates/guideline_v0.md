# Guideline v0 · Nhóm N01 · Road v2.0 · Ngày 04/12/2026

> Tối đa một trang. Xuất PDF khi nộp (guideline_v0.pdf). Chỉ gán phần tử đường, không gán xe, người.

## 1. Lớp cốt lõi (4–5 lớp) và lý do

Dùng các lớp đã chọn cho cả hai vòng trên những clip phải nộp.

| Lớp | Kiểu | Thuộc tính bắt buộc | Vì sao chọn (theo clip của nhóm) |
|---|---|---|---|
| `lane` | polyline | loai_vach (`solid`, `dashed`, `double`, `unknown`) | Xuất hiện dày đặc ở `clip_086` (đường đô thị ban đêm) và các tuyến phố chính |
| `road_curb` | polyline | loai_bo (`curb`, `median`, `unknown`) | Phân định ranh giới lòng đường rõ ràng ở `clip_004`, `clip_092`, `clip_152`, `clip_224` |
| `traffic_light` | bbox | trang_thai (`red`, `yellow`, `green`, `off`, `unknown`) | Xuất hiện nhiều tại nút giao trong `clip_084` và các đoạn đường đô thị |
| `traffic_sign` | bbox | nhom_bien (`cam`, `hieu_lenh`, `chi_dan`, `unknown`) | Có tần suất cao ở `clip_084`, `clip_092`, `clip_157` và đường nội đô |
| `crosswalk` | bbox / polygon | tinh_trang (`clear`, `faded`, `occluded`, `unknown`) | Có mặt tại ngã tư/điểm sang đường, dễ đối chiếu ranh giới mặt đường |

## 2. Năm quy tắc quan trọng nhất cho video

Khuôn: `[R-<NHÓM>-<số>] Khi <kịch bản>, thì <lớp | thuộc tính | hình học> phải <hành vi>, đạt <tiêu chí đo được>.`
Kèm: ví dụ dương (frame …) · ví dụ âm (frame …) · nguồn (Road v2.0 §…) · phiên bản v0.

Nhóm Rule ID gợi ý: LANE, AREA, LIGHT, SIGN, MARK, TRK, AMB.

1. ID ổn định: `[R-N01-TRK01]` Khi đối tượng thuộc lớp cốt lõi xuất hiện liên tục qua các khung hình, thì `track_id` của `<lớp | thuộc tính | hình học>` phải giữ nguyên một ID duy nhất, đạt `100%` đồng nhất `track_id` trên cùng một thực thể xuyên suốt chuỗi frame liền mạch. · Ví dụ dương: `clip_086` giữ cùng ID trên vạch `lane` từ lúc xuất hiện đến lúc khuất · Ví dụ âm: đổi ID mới khi vạch chỉ hơi rung lắc nhẹ · Nguồn: Road v2.0 §Track · Phiên bản v0.
2. Khi bị che: `[R-N01-AMB02]` Khi đối tượng bị xe máy, ô tô hoặc vật thể che khuất tạm thời, thì `<lớp | thuộc tính | hình học>` phải duy trì track và không vẽ đè lên phương tiện/người che, đạt phần che khuất không lấn sang bbox/polyline của vật che (`IoU` với vật che `<= 0.05` hoặc đúng ranh giới nhìn thấy). · Ví dụ dương: giữ track `traffic_sign` khi xe máy lướt qua trước mặt · Ví dụ âm: kéo khung bao trùm cả nóc xe che khuất · Nguồn: Road v2.0 §Occlusion · Phiên bản v0.
3. Khi nào kết thúc một track: `[R-N01-TRK03]` Khi đối tượng rời khỏi khung hình, bị che khuất hoàn toàn quá lâu không còn dấu hiệu nhận diện hoặc đổi sang thực thể khác, thì `<lớp | thuộc tính | hình học>` phải dừng track tại khung hình cuối cùng còn nhìn thấy hợp lệ, đạt sai lệch frame kết thúc `<= 2` frame. · Ví dụ dương: dừng track `traffic_light` ngay khi khung hình trượt qua cột đèn · Ví dụ âm: tiếp tục kéo track sang đoạn đường mới không còn đèn · Nguồn: Road v2.0 §TrackEnd · Phiên bản v0.
4. Khi nào bắt đầu track mới: `[R-N01-TRK04]` Khi một thực thể mới lọt vào khung hình hoặc xuất hiện trở lại sau khi đã ngắt track rõ ràng, thì `<lớp | thuộc tính | hình học>` phải khởi tạo một `track_id` mới tách biệt, đạt `100%` không gộp hai thực thể khác nhau vào cùng một ID. · Ví dụ dương: tạo ID mới cho biển `traffic_sign` tiếp theo xuất hiện ở xa · Ví dụ âm: gộp cột biển báo mới vào ID của cột biển cũ đã đi qua · Nguồn: Road v2.0 §TrackStart · Phiên bản v0.
5. Thuộc tính đổi theo thời gian: `[R-N01-LIGHT05]` Khi tín hiệu đèn giao thông chuyển màu hoặc điều kiện hiển thị thay đổi theo thời gian, thì `trang_thai` của `traffic_light | bbox` phải được cập nhật đúng tại frame chuyển trạng thái, đạt sai lệch frame đổi thuộc tính `<= 2` frame. · Ví dụ dương: đổi `trang_thai` từ `green` sang `yellow` đúng frame đèn chuyển vàng · Ví dụ âm: giữ nguyên `green` đến hết clip dù đèn đã tắt/đỏ · Nguồn: Road v2.0 §Attributes · Phiên bản v0.

## 3. Ca chưa rõ (để ngỏ, ghi vào edge_cases.csv)

- Ánh sáng ban đêm và đèn pha chiếu mạnh trong `clip_086` làm nhòe ranh giới `lane` hoặc lóa mặt `traffic_sign` (cần đối chiếu thực tế trên CVAT).
- Vạch kẻ đường `lane` bị mờ hoặc đứt đoạn dài ở giao lộ lớn, khó phân biệt `dashed` hay `unknown`.
- Biển báo phụ gắn chung trụ với biển chính hoặc biển nằm nghiêng góc hẹp khó xác định `nhom_bien`.
- Bó vỉa `road_curb` thấp hoặc trùng màu nền nhựa đường vào buổi tối/trời âm u.