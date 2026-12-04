#!/usr/bin/env python3
"""Chạy `session verify --submission` mà không cần session code gốc.

Repo chỉ lưu `session_tag` (hash 8 hex) và `seed`, không lưu session code — đúng
thiết kế của `svmlab.session`. Script này dựng lại bảng phân clip từ chính
`submission/session.md` (file đã commit) rồi gọi `verify_submission`, nên vẫn
kiểm đúng bộ hồ sơ mà không cần đoán session code.

Cách dùng:
    python scripts/verify_submission.py
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from svmlab import session  # noqa: E402


def parse_session_md(path: Path) -> dict:
    """�ọc submission/session.md thành dict assignment."""
    text = path.read_text(encoding="utf-8")
    team = re.search(r"- Nhóm: (\S+)", text).group(1)
    solo = "Hình thức: cá nhân" in text
    tag = re.search(r"Phiên: ([0-9a-f]+)", text).group(1)
    seed = int(re.search(r"seed (\d+)", text).group(1))
    pool_sha = re.search(r"SHA-256 danh sách clip: `([0-9a-f]+)`", text).group(1)
    pool_size = int(re.search(r"pool (\d+) clip", text).group(1))

    rows: dict[str, list[str]] = {"overlap": [], "private": [], "stretch": []}
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2 or not cells[1].startswith("clip_"):
            continue
        role, clip = cells[0], cells[1]
        if role.startswith("Overlap"):
            rows["overlap"].append(clip)
        elif role.startswith("Riêng"):
            rows["private"].append(clip)
        elif role.startswith("Stretch"):
            rows["stretch"].append(clip)
    return {
        "team": team, "solo": solo, "session_tag": tag, "seed": seed,
        "pool_sha256": pool_sha, "pool_size": pool_size,
        "overlap": rows["overlap"][0],
        "private": sorted(rows["private"]),
        "stretch": sorted(rows["stretch"]),
        "required_private": session.N_PRIVATE_SOLO if solo else session.N_PRIVATE,
    }


def main(argv: list[str] | None = None) -> int:
    root = Path(argv[0]) if argv else Path("submission")
    pool_path = Path("data/pool.txt")
    if not pool_path.exists():
        print("[LỖI] không thấy data/pool.txt (danh sách clip Coach cấp)", file=sys.stderr)
        return 2
    pool = session.load_pool(str(pool_path))
    a = parse_session_md(root / "session.md")
    print(f"Nhóm {a['team']} · phiên {a['session_tag']} · pool {a['pool_size']} clip")
    print(f"Overlap: {a['overlap']} · Riêng: {', '.join(a['private'])} · "
          f"Stretch: {', '.join(a['stretch'])}")
    print(f"Fingerprint pool khớp session.md: "
          f"{a['pool_sha256'] == hashlib.sha256(chr(10).join(pool).encode('utf-8')).hexdigest()}")
    report, code = session.verify_submission(a, root, None, pool)
    print(report)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
