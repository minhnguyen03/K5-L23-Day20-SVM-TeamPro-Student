# Báo cáo đồng thuận (IAA)

- File: N01_clip_086_tv02.xml, N01_clip_086_tv03.xml
- Frame dùng: tất cả 50
- Ghép box/polygon khi IoU ≥ 0,50; polyline khi lệch ≤ 20 px

## tv02 ↔ tv03

| Lớp | Kiểu | TP | FP | FN | Precision | Recall | F1 | Lệch TB (px) | ≤ 5 px |
|---|---|---|---|---|---|---|---|---|---|
| lane | polyline | 90 | 16 | 363 | 0,85 | 0,20 | 0,32 | 4,3 | 0,71 |
| road_curb | polyline | 50 | 3 | 50 | 0,94 | 0,50 | 0,65 | 3,5 | 0,80 |
| traffic_light | rectangle | 0 | 0 | 11 | 0,00 | 0,00 | 0,00 | — | — |
| traffic_sign | rectangle | 38 | 41 | 40 | 0,48 | 0,49 | 0,48 | — | — |

F1 gộp (micro): **0,40**

| Thuộc tính | Số cặp | Kappa | Đọc |
|---|---|---|---|
| traffic_light.color | 0 | — | không xác định (không có cặp hoặc mọi cặp cùng một giá trị) |
| lane.style | 90 | 0,00 | cần sửa quy tắc (< 0,6) |
| lane.color | 90 | 0,00 | cần sửa quy tắc (< 0,6) |
| traffic_sign.group | 38 | 0,36 | cần sửa quy tắc (< 0,6) |

ID switch: **14** trên 178 track-frame đã khớp → **7,87 / 100 track-frame**

## Krippendorff α (nominal, gộp mọi annotator)

| Thuộc tính | Số đơn vị | Số annotator | % thô | α | CI 95% (bootstrap, seed 20) | Đọc |
|---|---|---|---|---|---|---|
| traffic_light.color | 0 | 2 | — | — | — | không xác định (thiếu dữ liệu hoặc mọi người cùng một giá trị) |
| lane.style | 90 | 2 | 44,4% | -0,377 | [-0,479; -0,288] | không dùng (< 0,667) |
| lane.color | 90 | 2 | 55,6% | -0,279 | [-0,366; -0,201] | không dùng (< 0,667) |
| traffic_sign.group | 38 | 2 | 55,3% | 0,257 | [0,096; 0,370] | không dùng (< 0,667) |

α có thể thấp dù % thô cao khi một giá trị áp đảo (vd. phần lớn đèn đỏ).
CI bootstrap lấy mẫu lại theo track-frame trong clip này. Các frame liền nhau có thể phụ thuộc nhau.

## Flicker (thuộc tính đổi giữa frame liền kề mà không phải đổi thật)

| Annotator | Flicker | Track-frame | Track có flicker |
|---|---|---|---|
| tv02 | 0 | 642 | — |
| tv03 | 0 | 238 | — |

Đổi thật được ước lượng bằng cách bỏ đoạn ngắn hơn `--min-run` frame; nếu có file `--real-changes`, dùng file đó.

## Phân tích bất đồng
Vòng v0 của overlap clip `clip_086` hiện có **2/3 bản độc lập** trong repo (`tv02` của
TV02 và `tv03` của TV03). Bản `tv01` chưa được commit, nên mọi chỉ số dưới đây đo trên
**2 annotator** chứ không phải 3. Sau khi có bản thứ ba, chạy lại lệnh dưới đây để thay
toàn bộ báo cáo.

### Ba ca bất đồng đã xác định

**Ca 1 · clip_086, f39–f49 · `traffic_light` — một bên có, một bên không**

- TV02 gán 1 track `traffic_light` (`#2`, f39–f49, `color=unknown`, `type=vehicle`).
- TV03 không gán track `traffic_light` nào (0 track).
- Hệ quả: `traffic_light.color` có **0 cặp** nên kappa và α đều *không xác định*;
  recall của lớp này là 0,00 nên F1 = 0,00.

**Ca 2 · clip_086, f27–f49 · `traffic_sign.group` — `other` vs `information`**

- Track `#0` của TV02 (khớp `#5` của TV03 ở 17 frame) mang `group="other"`,
  trong khi TV03 đặt `group="information"`.
- Kappa `traffic_sign.group` = **0,36** (< 0,6 → cần sửa quy tắc) dù 38 cặp khớp hình.

**Ca 3 · clip_086, f0–f49 · `lane.style` và `lane.position` — `solid/L1` vs `dashed/R1`**

- Cùng một vạch làn được vẽ giống nhau về hình (độ lệch 0,3–3,8 px ở các cặp
  `#6/#2`, `#12/#2`, `#16/#2`, `#20/#2`, `#21/#2`, `#22/#2`) nhưng hai bên gán thuộc tính
  đối lập nhau: TV02 đặt `style="solid"`, `position="L1"`; TV03 đặt `style="dashed"`,
  `position="R1"`.
- Vì vạch làn chạy dọc giữa khung hình, không có mốc bên trái/bên phải rõ ràng, và
  clip_086 là cảnh đêm nên vạch mờ, dẫn tới kappa `lane.style` = **0,00** và
  `lane.color` = **0,00** trên 90 cặp.

### Nhận định về chỉ số

- F1 gộp (micro) = **0,40**. Recall thấp ở `lane` (0,20) và `traffic_light` (0,00) cho
  thấy vấn đề chính không phải hình học sai mà là **một bên không gán vật thể mà bên kia
  đã gán** — đúng loại bất đồng loại B (quy tắc mơ hồ) theo phân loại triage.
- ID switch = **14 / 178 track-frame khớp = 7,87 / 100 track-frame**: tỉ lệ này cao vì
  TV02 tách 4 vạch làn gần nhau thành các track riêng (`#5`, `#6`, `#7`, `#8` đều chạy
  f0–f49) trong khi TV03 gộp chúng thành 3 track. Hai bên đếm cùng một vạch vật lý
  nhưng khác cách tách ID.
- α cho cả 4 thuộc tính đều **< 0,667 (không dùng)**; riêng `lane.style` có α =
  **−0,377** với CI 95% [−0,479; −0,288]. Giá trị âm nghĩa là hai bên không chỉ bất
  đồng mà còn *đảo chiều* lựa chọn — đúng với Ca 3.
- Flicker = **0** ở cả hai bên (tv02: 0/642 track-frame; tv03: 0/238 track-frame).
  Không có bằng chứng nhấp nháy thuộc tính, nên các điểm thấp không đến từ flicker.

### Đề xuất

Cả ba ca đều thuộc **loại B** (quy tắc mơ hồ), không phải loại C (khung hình quá khó):

1. Bổ sung quy tắc xác định `lane.position` theo hướng xe chạy và đường phân cách
   giữa làn, kèm mốc đo được (ví dụ: số pixel cách mép vỉa ở đáy khung).
2. Bổ sung tiêu chí chọn `traffic_sign.group`: dùng hình dạng và màu của biển để gán
   `information` / `warning` / `prohibitory`, chỉ dùng `other` khi không xác định được.
3. Quy định rõ có gán `traffic_light` khi đèn ở xa và nhỏ, kèm tiêu chí kích thước tối
   thiểu để hai bên cùng quyết định.

Ba đề xuất này cần đi qua form CR trước khi áp dụng (xem `submission/cr_form.csv`).

### Cách tái lập

```bash
python -m svmlab.cvat_video scrub submission/cvat_export
python -m svmlab.iaa_video submission/cvat_export/v0/N01_clip_086_tv02.xml \
    submission/cvat_export/v0/N01_clip_086_tv03.xml --out submission/iaa_report.md
```

Khi có bản thứ ba (TV01) và bản v1, dùng lệnh hai vòng trong `SUBMISSION.md` mục 3.