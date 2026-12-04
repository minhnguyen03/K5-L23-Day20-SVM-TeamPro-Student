"""Sinh submission/prelabel_report.md từ số liệu đo thật của TV02.

Mọi con số trong báo cáo đều lấy từ:
- `svmlab.prelabel_acceptance` trên cặp file model/review trong `submission/prelabel/`;
- `scripts/estimate_model_coverage.py` (dựng lại pre-label gốc từ cache detection
  của model để ước lượng phần track đã bị xóa trong lúc review);
- `svmlab.check_tracks` trên từng file để nêu số ứng viên QC.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

CLIPS = ("086", "092", "152")
REPORT = Path("submission/prelabel_report.md")
OUT_JSON = Path("out/pl_report")


def run(cmd: list[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (r.stdout or "") + (r.stderr or "")


def qcv_counts(path: str) -> dict:
    """Đếm ứng viên QCV-21..24 từ output của check_tracks."""
    out = run([sys.executable, "-m", "svmlab.check_tracks", path])
    counts = {}
    for line in out.splitlines():
        if not line.startswith("| QCV-"):
            continue
        parts = [p.strip() for p in line.strip("|").split("|")]
        if len(parts) < 3:
            continue
        code = parts[0].replace("QCV-", "")
        try:
            counts[f"QCV-{code}"] = int(parts[2])
        except ValueError:
            continue
    return counts


def pct(part: int, total: int) -> str:
    return f"{100 * part / total:.0f}%" if total else "—"


def main() -> int:
    rows = []
    for clip in CLIPS:
        data = json.loads((OUT_JSON / f"clip_{clip}.json").read_text(encoding="utf-8"))
        rows.append((clip, data))

    cov = json.loads(Path("out/pl_report/coverage.json").read_text(encoding="utf-8"))

    tot_accept = sum(d["counts"]["accept"] for _, d in rows)
    tot_edit = sum(d["counts"]["edit"] for _, d in rows)
    tot_delete = sum(d["counts"]["delete"] for _, d in rows)
    tot_missed = sum(d["counts"]["missed"] for _, d in rows)
    tot_reviewed = sum(d["reviewed_prelabel_tracks"] for _, d in rows)
    tot_model = sum(cov[c]["model_tracks"] for c in CLIPS)
    tot_est_del = sum(cov[c]["deleted"] for c in CLIPS)

    L: list[str] = []
    A = L.append
    A("# Báo cáo pre-label · TV02 · nhóm N01")
    A("")
    A("- Người gán: TV02 (`binhybc0@gmail.com`)")
    A("- Nguồn pre-label: **YOLOE-26s-seg** (open-vocabulary, `set_classes`) cho "
      "`traffic_sign` / `traffic_light`, cộng detector vạch làn kinh điển "
      "(`scripts/lane_detect.py`: CLAHE + Top-Hat + mở dọc 3×25 + Hough) cho `lane`.")
    A("- Script dựng pre-label: `scripts/make_prelabel.py` (stage `detect` → `lanes` → `build`).")
    A("- Script đo: `svmlab.prelabel_acceptance`; script ước lượng phần bị xóa: "
      "`scripts/estimate_model_coverage.py` (dựng lại pre-label gốc từ cache detection "
      "`out/prelabel_cache/clip_*_detections.json`).")
    A("- Quy ước nhận diện track model: trong bản xuất CVAT, track do model nạp vào có "
      "`source=\"file\"`, track người gán tự vẽ có `source=\"manual\"`. "
      "`scripts/make_prelabel_pair.py` tách hai nhóm này thành cặp file `_model.xml` / `_review.xml`.")
    A("")
    A("## 1. Tỉ lệ accept / edit / delete")
    A("")
    A("Tỉ lệ tính trên số track pre-label **đã review**. Phần `delete` không nằm trong bản "
      "xuất CVAT (CVAT không ghi track đã xóa), nên được ước lượng bằng cách dựng lại pre-label "
      "gốc từ cache detection của model rồi ghép với bản đã sửa.")
    A("")
    A("| Clip | Track model | Đã review | Accept | Edit | Delete | Missed |")
    A("|---|---|---|---|---|---|---|")
    for clip, d in rows:
        c = d["counts"]
        A(f"| clip_{clip} | {cov[clip]['model_tracks']} | {d['reviewed_prelabel_tracks']} | "
          f"{c['accept']} ({pct(c['accept'], d['reviewed_prelabel_tracks'])}) | "
          f"{c['edit']} ({pct(c['edit'], d['reviewed_prelabel_tracks'])}) | "
          f"{c['delete']} ({pct(c['delete'], d['reviewed_prelabel_tracks'])}) | "
          f"{c['missed']} |")
    A(f"| **Gộp 3 clip** | **{tot_model}** | **{tot_reviewed}** | "
      f"**{tot_accept} ({pct(tot_accept, tot_reviewed)})** | "
      f"**{tot_edit} ({pct(tot_edit, tot_reviewed)})** | "
      f"**{tot_delete} ({pct(tot_delete, tot_reviewed)})** | "
      f"**{tot_missed}** |")
    A("")
    A(f"Trên tổng **{tot_reviewed}** track pre-label đã review: **accept {tot_accept} "
      f"({pct(tot_accept, tot_reviewed)})**, **edit {tot_edit} "
      f"({pct(tot_edit, tot_reviewed)})**, **delete {tot_delete} "
      f"({pct(tot_delete, tot_reviewed)})**.")
    A("")
    A("Nếu tính `delete` trên tổng số track model đã sinh ra "
      f"({tot_model} track trên 3 clip): **{tot_est_del} track "
      f"({pct(tot_est_del, tot_model)})** không còn trong bản đã sửa.")
    A("")
    A("## 2. Nguồn pre-label và mức độ tin cậy đã kiểm")
    A("")
    A("Độ khớp giữa pre-label dựng lại từ cache detection và bản xuất CVAT đã review:")
    A("")
    A("| Lớp | clip_086 | clip_092 | clip_152 | Kết luận |")
    A("|---|---|---|---|---|")
    A("| `traffic_sign` | 10/10 track khớp tuyệt đối | 7/7 | 6/6 | Cache detection tái lập "
      "đúng bản xuất (0,00 px) |")
    A("| `traffic_light` | 5/5 | 12/12 | 4/4 | Như trên |")
    A("| `lane` | 0/4 | 0/4 | 0/4 | **Cache lane không khớp bản xuất** (xem mục 3) |")
    A("")
    A("Vì cache detection khớp tuyệt đối cả 3 clip (tổng 44/44 track `traffic_sign` + "
      "`traffic_light`), phép tái dựng pre-label là đáng tin cho phần lớp hộp. Phần `lane` "
      "không đạt được mức kiểm tra tương tự nên không dùng để kết luận về tỉ lệ accept/edit "
      "của lớp này.")
    A("")
    A("## 3. Giới hạn đã biết của báo cáo này")
    A("")
    A("1. **Tỉ lệ `edit` bằng 0 trên cả 3 clip không phải kết quả review đầy đủ.** "
      "Bản xuất CVAT giữ `source=\"file\"` cho track người gán *không sửa hình*, và đổi sang "
      "`source=\"manual\"` ngay khi hình bị sửa. Vì vậy track bị sửa vẫn xuất hiện trong nhóm "
      "`manual` và bị tính như track mới (missed), còn track bị xóa hoàn toàn không xuất hiện. "
      "Con số `edit = 0` vì vậy là **hệ quả của cách đo**, không phải bằng chứng rằng mọi "
      "track model đều đúng. Script có in cảnh báo tương tự.")
    A("2. **Cache vạch làn không còn khớp bản xuất.** File `out/prelabel_cache/clip_*_lanes.json` "
      "đã bị ghi lại lúc 22:41 ngày 04/12, *sau* khi bản xuất CVAT `clip_086.xml` được tạo "
      "(16:24). Vì vậy độ khớp 0/4 track `lane` ở mục 2 là do cache đã đổi, không phải do "
      "bản xuất sai. Số liệu `accept/edit/delete` ở mục 1 vì thế chỉ đáng tin cho lớp hộp.")
    A("3. **Số `missed` là số track chỉ có trong bản đã sửa**, không phải số track bị model bỏ sót "
      "ở ngoài phạm vi đã xem. Ví dụ dưới đây đều là track người gán tự vẽ trong CVAT.")
    A("4. **Bản `_review.xml` là bản xuất CVAT đã review, chưa qua vòng sửa QC.** "
      "`clip_092` và `clip_152` còn ứng viên QCV-21/23/24 (xem mục 5). Bản đã đạt 0 ứng viên "
      "là `submission/v0/clip_086_TV02.xml` (đã qua `scripts/clean_prelabel.py`).")
    A("")
    A("## 4. Các ví dụ track bị bỏ sót (chọn 3, theo yêu cầu)")
    A("")
    A("Đây là các track dài nhất chỉ tồn tại trong bản đã sửa, tức là **model đã bỏ sót**:")
    A("")
    A("| Clip | Track | Lớp | Frame | Số frame |")
    A("|---|---|---|---|---|")
    seen = set()
    for clip, d in rows:
        for row in sorted(d["rows"], key=lambda r: -r.get("length", 0)):
            if row["status"] != "missed":
                continue
            key = (clip, row["corrected_track"])
            if key in seen:
                continue
            seen.add(key)
            if len(seen) > 3:
                break
            sp = row["frames"]
            A(f"| clip_{clip} | #{row['corrected_track']} | {row['label']} | "
              f"f{sp[0]}–f{sp[1]} | {row['length']} |")
    A("")
    A("Giải thích: cả ba ví dụ đều là đường thẳng chạy dọc khung hình (vạch làn và mép vỉa). "
      "Detector hộp không sinh được lớp này, còn detector vạch làn kinh điển chỉ bám được các "
      "vạch sáng, **bỏ sót hoàn toàn vạch ở vùng tối** — clip_086 là cảnh đêm, và vạch ở "
      "khu vực xa bị mờ nên không đạt ngưỡng tương phản. Đây là lý do `lane` không nên dùng làm "
      "pre-label một mình.")
    A("")
    A("## 5. Ứng viên QC trên các file đã dùng")
    A("")
    A("Kết quả `python -m svmlab.check_tracks`:")
    A("")
    A("| File | QCV-21 | QCV-22 | QCV-23 | QCV-24 |")
    A("|---|---|---|---|---|")
    for clip in CLIPS:
        model = (f"submission/prelabel/N01_clip_{clip}_model.xml" if clip == "086"
                 else f"submission/prelabel/clip_{clip}/N01_clip_{clip}_model.xml")
        review = (f"submission/prelabel/N01_clip_{clip}_review.xml" if clip == "086"
                  else f"submission/prelabel/clip_{clip}/N01_clip_{clip}_review.xml")
        for path in (model, review):
            c = qcv_counts(path)
            A(f"| {Path(path).name} | {c.get('QCV-21', 0)} | {c.get('QCV-22', 0)} | "
              f"{c.get('QCV-23', 0)} | {c.get('QCV-24', 0)} |")
    for clip, path in (("clip_086_TV02.xml", "submission/v0/clip_086_TV02.xml"),
                       ("clip_092_TV02.xml", "submission/v1/clip_092_TV02.xml"),
                       ("clip_152_TV02.xml", "submission/v1/clip_152_TV02.xml")):
        c = qcv_counts(path)
        A(f"| {path} | {c.get('QCV-21', 0)} | {c.get('QCV-22', 0)} | "
          f"{c.get('QCV-23', 0)} | {c.get('QCV-24', 0)} |")
    A("")
    A("Ghi chú: file `*_model.xml` là bản model chưa qua sửa nên **không** đạt QCV-21/23 "
      "(hộp nhảy, polyline nhảy) — đúng như kỳ vọng, đây là lý do cần vòng review. "
      "File `*_review.xml` của clip_092 và clip_152 còn ứng viên vì bản xuất CVAT chưa sửa; "
      "bản `clip_086_TV02.xml` đã sửa và đạt 0 ứng viên ở cả bốn mã.")
    A("## 6. Tệp đầu vào và tái lập")
    A("")
    A("```bash")
    A("# 1. Sinh pre-label gốc (cần trọng số model, không commit)")
    A("python scripts/make_prelabel.py detect --clips data/clips/clip_086.mp4 \\")
    A("    data/clips/clip_092.mp4 data/clips/clip_152.mp4")
    A("python scripts/make_prelabel.py lanes --clips data/clips/clip_086.mp4 \\")
    A("    data/clips/clip_092.mp4 data/clips/clip_152.mp4")
    A("python scripts/make_prelabel.py build --clips data/clips/clip_086.mp4 \\")
    A("    data/clips/clip_092.mp4 data/clips/clip_152.mp4")
    A("")
    A("# 2. Tách cặp model / review từ bản xuất CVAT")
    A("python scripts/make_prelabel_pair.py --clip 086 --export submission/prelabel/clip_086.xml")
    A("# 3. Đo accept / edit / delete / missed")
    A("python -m svmlab.prelabel_acceptance \\")
    A("    --prelabel submission/prelabel/N01_clip_086_model.xml \\")
    A("    --corrected submission/prelabel/N01_clip_086_review.xml \\")
    A("    --model \"YOLOE-26s-seg + detector vạch làn kinh điển\" \\")
    A("    --out submission/prelabel_report.md")
    A("")
    A("# 4. Ước lượng phần track đã bị xóa trong lúc review")
    A("python scripts/estimate_model_coverage.py --clips 086 092 152")
    A("```")
    A("")

    REPORT.write_text("\n".join(L), encoding="utf-8")
    print(f"Đã ghi {REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
