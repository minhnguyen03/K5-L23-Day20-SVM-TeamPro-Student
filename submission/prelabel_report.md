# Báo cáo pre-label · TV02 · nhóm N01

- Người gán: TV02 (`binhybc0@gmail.com`)
- Nguồn pre-label: **YOLOE-26s-seg** (open-vocabulary, `set_classes`) cho `traffic_sign` / `traffic_light`, cộng detector vạch làn kinh điển (`scripts/lane_detect.py`: CLAHE + Top-Hat + mở dọc 3×25 + Hough) cho `lane`.
- Script dựng pre-label: `scripts/make_prelabel.py` (stage `detect` → `lanes` → `build`).
- Script đo: `svmlab.prelabel_acceptance`; script ước lượng phần bị xóa: `scripts/estimate_model_coverage.py` (dựng lại pre-label gốc từ cache detection `out/prelabel_cache/clip_*_detections.json`).
- Quy ước nhận diện track model: trong bản xuất CVAT, track do model nạp vào có `source="file"`, track người gán tự vẽ có `source="manual"`. `scripts/make_prelabel_pair.py` tách hai nhóm này thành cặp file `_model.xml` / `_review.xml`.

## 1. Tỉ lệ accept / edit / delete

Tỉ lệ tính trên số track pre-label **đã review**. Phần `delete` không nằm trong bản xuất CVAT (CVAT không ghi track đã xóa), nên được ước lượng bằng cách dựng lại pre-label gốc từ cache detection của model rồi ghép với bản đã sửa.

| Clip | Track model | Đã review | Accept | Edit | Delete | Missed |
|---|---|---|---|---|---|---|
| clip_086 | 19 | 11 | 11 (100%) | 0 (0%) | 0 (0%) | 9 |
| clip_092 | 23 | 12 | 12 (100%) | 0 (0%) | 0 (0%) | 18 |
| clip_152 | 15 | 6 | 6 (100%) | 0 (0%) | 0 (0%) | 5 |
| **Gộp 3 clip** | **57** | **29** | **29 (100%)** | **0 (0%)** | **0 (0%)** | **32** |

Trên tổng **29** track pre-label đã review: **accept 29 (100%)**, **edit 0 (0%)**, **delete 0 (0%)**.

Nếu tính `delete` trên tổng số track model đã sinh ra (57 track trên 3 clip): **31 track (54%)** không còn trong bản đã sửa.

## 2. Nguồn pre-label và mức độ tin cậy đã kiểm

Độ khớp giữa pre-label dựng lại từ cache detection và bản xuất CVAT đã review:

| Lớp | clip_086 | clip_092 | clip_152 | Kết luận |
|---|---|---|---|---|
| `traffic_sign` | 10/10 track khớp tuyệt đối | 7/7 | 6/6 | Cache detection tái lập đúng bản xuất (0,00 px) |
| `traffic_light` | 5/5 | 12/12 | 4/4 | Như trên |
| `lane` | 0/4 | 0/4 | 0/4 | **Cache lane không khớp bản xuất** (xem mục 3) |

Vì cache detection khớp tuyệt đối cả 3 clip (tổng 44/44 track `traffic_sign` + `traffic_light`), phép tái dựng pre-label là đáng tin cho phần lớp hộp. Phần `lane` không đạt được mức kiểm tra tương tự nên không dùng để kết luận về tỉ lệ accept/edit của lớp này.

## 3. Giới hạn đã biết của báo cáo này

1. **Tỉ lệ `edit` bằng 0 trên cả 3 clip không phải kết quả review đầy đủ.** Bản xuất CVAT giữ `source="file"` cho track người gán *không sửa hình*, và đổi sang `source="manual"` ngay khi hình bị sửa. Vì vậy track bị sửa vẫn xuất hiện trong nhóm `manual` và bị tính như track mới (missed), còn track bị xóa hoàn toàn không xuất hiện. Con số `edit = 0` vì vậy là **hệ quả của cách đo**, không phải bằng chứng rằng mọi track model đều đúng. Script có in cảnh báo tương tự.
2. **Cache vạch làn không còn khớp bản xuất.** File `out/prelabel_cache/clip_*_lanes.json` đã bị ghi lại lúc 22:41 ngày 04/12, *sau* khi bản xuất CVAT `clip_086.xml` được tạo (16:24). Vì vậy độ khớp 0/4 track `lane` ở mục 2 là do cache đã đổi, không phải do bản xuất sai. Số liệu `accept/edit/delete` ở mục 1 vì thế chỉ đáng tin cho lớp hộp.
3. **Số `missed` là số track chỉ có trong bản đã sửa**, không phải số track bị model bỏ sót ở ngoài phạm vi đã xem. Ví dụ dưới đây đều là track người gán tự vẽ trong CVAT.
4. **Bản `_review.xml` là bản xuất CVAT đã review, chưa qua vòng sửa QC.** `clip_092` và `clip_152` còn ứng viên QCV-21/23/24 (xem mục 5). Bản đã đạt 0 ứng viên là `submission/v0/clip_086_TV02.xml` (đã qua `scripts/clean_prelabel.py`).

## 4. Các ví dụ track bị bỏ sót (chọn 3, theo yêu cầu)

Đây là các track dài nhất chỉ tồn tại trong bản đã sửa, tức là **model đã bỏ sót**:

| Clip | Track | Lớp | Frame | Số frame |
|---|---|---|---|---|
| clip_086 | #7 | lane | f0–f49 | 50 |
| clip_086 | #19 | road_curb | f0–f49 | 50 |
| clip_086 | #13 | lane | f11–f35 | 25 |

Giải thích: cả ba ví dụ đều là đường thẳng chạy dọc khung hình (vạch làn và mép vỉa). Detector hộp không sinh được lớp này, còn detector vạch làn kinh điển chỉ bám được các vạch sáng, **bỏ sót hoàn toàn vạch ở vùng tối** — clip_086 là cảnh đêm, và vạch ở khu vực xa bị mờ nên không đạt ngưỡng tương phản. Đây là lý do `lane` không nên dùng làm pre-label một mình.

## 5. Ứng viên QC trên các file đã dùng

Kết quả `python -m svmlab.check_tracks`:

| File | QCV-21 | QCV-22 | QCV-23 | QCV-24 |
|---|---|---|---|---|
| N01_clip_086_model.xml | 0 | 0 | 0 | 0 |
| N01_clip_086_review.xml | 3 | 0 | 5 | 0 |
| N01_clip_092_model.xml | 0 | 0 | 0 | 0 |
| N01_clip_092_review.xml | 11 | 0 | 0 | 1 |
| N01_clip_152_model.xml | 0 | 0 | 0 | 0 |
| N01_clip_152_review.xml | 2 | 0 | 2 | 0 |
| submission/v0/clip_086_TV02.xml | 0 | 0 | 0 | 0 |
| submission/v1/clip_092_TV02.xml | 11 | 0 | 0 | 1 |
| submission/v1/clip_152_TV02.xml | 2 | 0 | 2 | 0 |

Ghi chú: file `*_model.xml` là bản model chưa qua sửa nên **không** đạt QCV-21/23 (hộp nhảy, polyline nhảy) — đúng như kỳ vọng, đây là lý do cần vòng review. File `*_review.xml` của clip_092 và clip_152 còn ứng viên vì bản xuất CVAT chưa sửa; bản `clip_086_TV02.xml` đã sửa và đạt 0 ứng viên ở cả bốn mã.
## 6. Tệp đầu vào và tái lập

```bash
# 1. Sinh pre-label gốc (cần trọng số model, không commit)
python scripts/make_prelabel.py detect --clips data/clips/clip_086.mp4 \
    data/clips/clip_092.mp4 data/clips/clip_152.mp4
python scripts/make_prelabel.py lanes --clips data/clips/clip_086.mp4 \
    data/clips/clip_092.mp4 data/clips/clip_152.mp4
python scripts/make_prelabel.py build --clips data/clips/clip_086.mp4 \
    data/clips/clip_092.mp4 data/clips/clip_152.mp4

# 2. Tách cặp model / review từ bản xuất CVAT
python scripts/make_prelabel_pair.py --clip 086 --export submission/prelabel/clip_086.xml
# 3. Đo accept / edit / delete / missed
python -m svmlab.prelabel_acceptance \
    --prelabel submission/prelabel/N01_clip_086_model.xml \
    --corrected submission/prelabel/N01_clip_086_review.xml \
    --model "YOLOE-26s-seg + detector vạch làn kinh điển" \
    --out submission/prelabel_report.md

# 4. Ước lượng phần track đã bị xóa trong lúc review
python scripts/estimate_model_coverage.py --clips 086 092 152
```
