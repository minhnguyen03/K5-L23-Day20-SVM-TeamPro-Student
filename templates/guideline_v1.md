# Guideline v1 · Nhóm N01 · Road v2.0 · Ngày 04/12/2026

> Tối đa một trang. Xuất PDF khi nộp (`guideline_v1.pdf`). Chỉ gán phần tử đường, không gán xe, người. Cập nhật từ v0 theo `cr_form.csv` (CR-01..CR-04).

## 1. Lớp cốt lõi (5 lớp) và quy ước thuộc tính (Round 2)

| Lớp | Kiểu | Thuộc tính bắt buộc | Quy ước gán chuẩn hóa (v1) |
|---|---|---|---|
| `lane` | polyline | loai_vach (`solid`, `dashed`, `double`, `unknown`) | Bám sát vạch sơn phân làn; nếu lóa đèn đêm không rõ nét liền/đứt thì chọn `unknown`. |
| `road_curb` | polyline | loai_bo (`curb`, `median`, `unknown`) | `curb`: bó vỉa sát vỉa hè ngoài; `median`: dải phân cách cứng/cây xanh phân chia luồng xe. |
| `traffic_light` | bbox | trang_thai (`red`, `yellow`, `green`, `off`, `unknown`) | Bao trọn hộp đèn tín hiệu; cập nhật trạng thái ngay tại frame đổi màu. |
| `traffic_sign` | bbox | nhom_bien (`cam`, `hieu_lenh`, `chi_dan`, `unknown`) | Mỗi biển báo độc lập là một bbox riêng; biển nghiêng/chói không đọc được chọn `unknown`. |
| `crosswalk` | bbox / polygon | tinh_trang (`clear`, `faded`, `occluded`, `unknown`) | Ưu tiên `occluded` nếu bị che `>= 30%` diện tích; dưới `30%` xét độ rõ nét (`clear`/`faded`). |

## 2. Năm quy tắc quan trọng nhất cho video (Cập nhật v1)

1. **ID ổn định:** `[R-N01-TRK01]` Khi đối tượng thuộc lớp cốt lõi xuất hiện liên tục qua các khung hình, thì `track_id` của `lớp | thuộc tính | hình học` phải giữ nguyên một ID duy nhất, đạt `100%` đồng nhất `track_id` trên cùng một thực thể xuyên suốt chuỗi frame liền mạch. · *Dương:* `clip_086` giữ cùng ID trên vạch `lane` xuyên suốt · *Âm:* đổi ID mới khi vạch chỉ rung lắc nhẹ · *Nguồn:* Road v2.0 §Track · *v1*.
2. **Khi bị che khuất:** `[R-N01-AMB02]` Khi đối tượng bị xe hoặc vật thể che khuất tạm thời, thì `lớp | thuộc tính | hình học` phải duy trì track và không vẽ đè lên vật che (`IoU <= 0.05`); với `lane` và `road_curb` bị cắt ngang trên cùng frame, phải tách các đoạn `polyline` nhìn thấy và gom chung `group_id` (`Group` trên CVAT), đạt `100%` không vẽ xuyên qua thân xe/người. · *Dương:* tách 2 đoạn `lane` trước/sau xe máy và gộp `group_id` · *Âm:* kéo thẳng `polyline` đè ngang thân xe · *Nguồn:* Road v2.0 §Occlusion · *v1*.
3. **Kết thúc track:** `[R-N01-TRK03]` Khi đối tượng rời khung hình hoặc bị che khuất hoàn toàn không còn dấu hiệu nhận diện, thì `lớp | thuộc tính | hình học` phải bật trạng thái `outside` tại khung hình đầu tiên biến mất, đạt sai lệch frame kết thúc `<= 2` frame. · *Dương:* bật `outside` cho `traffic_sign` ngay khi khung hình đi qua cột biển · *Âm:* kéo giữ khung trống sau khi biển đã ra khỏi ảnh · *Nguồn:* Road v2.0 §TrackEnd · *v1*.
4. **Bắt đầu track mới vs bật lại track cũ:** `[R-N01-TRK04]` Khi một thực thể vật lý mới xuất hiện, thì `lớp | thuộc tính | hình học` phải tạo `track_id` mới; chỉ được tắt `outside` để phục hồi track cũ khi chắc chắn là cùng một thực thể vật lý vừa bị che tạm thời, đạt `100%` không gộp hai thực thể khác nhau vào cùng ID. · *Dương:* tạo ID mới cho cột biển báo tiếp theo ở phía trước · *Âm:* bật lại track biển báo cũ cho biển mới · *Nguồn:* Road v2.0 §TrackStart · *v1*.
5. **Thuộc tính đổi theo thời gian:** `[R-N01-LIGHT05]` Khi tín hiệu đèn giao thông chuyển màu hoặc điều kiện hiển thị thay đổi theo thời gian, thì `trang_thai` của `traffic_light | bbox` (hoặc `loai_vach`, `tinh_trang`) phải được cập nhật đúng tại frame chuyển trạng thái, đạt sai lệch frame đổi thuộc tính `<= 2` frame. · *Dương:* đổi `trang_thai` từ `green` sang `yellow` đúng frame chuyển màu · *Âm:* giữ nguyên `green` đến hết clip · *Nguồn:* Road v2.0 §Attributes · *v1*.

## 3. Ghi chú triển khai Round 2
- Các trường hợp phát sinh ngoài 5 quy tắc trên tiếp tục ghi nhận vào `edge_cases.csv` kèm `clip_id` và `frame_range` để Team Leader (Thành viên 4) kiểm định trước khi chốt `Team Gold`.