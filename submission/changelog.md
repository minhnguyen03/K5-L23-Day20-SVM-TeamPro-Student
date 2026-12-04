# Changelog · Guideline Nhóm N01 · Road v2.0

## [v1.0] - 2026-12-04 (Chuẩn bị cho Round 2)
### Added
- Bổ sung quy tắc xử lý đoạn bị che khuất cắt ngang trên cùng frame cho `lane` và `road_curb` (tách đoạn `polyline` không vẽ đè lên vật che và gom chung `group_id` bằng công cụ Group trên CVAT).
- Bổ sung tiêu chí ưu tiên thuộc tính `tinh_trang` của `crosswalk` khi vừa bị mờ vừa bị che khuất (ngưỡng che khuất `>= 30%` ưu tiên `occluded`).
- Bổ sung tiêu chí phân biệt `curb` (mép vỉa hè ngoài) và `median` (dải phân cách cứng/cây xanh giữa đường).

### Changed
- Làm rõ quy tắc `[R-N01-AMB02]` về ranh giới vẽ `polyline` khi bị xe máy/ô tô chắn ngang.
- Làm rõ điều kiện tái kích hoạt track (`outside`) với tạo `track_id` mới trong `[R-N01-TRK03]` và `[R-N01-TRK04]`.

### References
- Tổng hợp từ `edge_cases.csv` (EC-01 đến EC-05) sau khi hoàn tất gán nhãn Round 1 (`XML v0`).
- Đề xuất phê duyệt thông qua `cr_form.csv` (CR-01 đến CR-04).

---

## [v0.0] - 2026-12-04 (Baseline Round 1)
### Added
- Khởi tạo bản guideline đầu tiên (`guideline_v0.pdf`) cho bộ dữ liệu Road v2.0 (5 fps, ~50 frame/clip), chỉ gán phần tử đường, không gán xe và người.
- Chốt 5 lớp cốt lõi: `lane`, `road_curb`, `traffic_light`, `traffic_sign`, `crosswalk` kèm thuộc tính bắt buộc tương ứng.
- Ban hành 5 quy tắc video cốt lõi (`[R-N01-TRK01]`, `[R-N01-AMB02]`, `[R-N01-TRK03]`, `[R-N01-TRK04]`, `[R-N01-LIGHT05]`).