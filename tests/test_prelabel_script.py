"""Kiểm logic ghép track và xuất XML của scripts/make_prelabel.py (không cần detector)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.make_prelabel import (LANE_ATTRIBUTES, LANE_LABEL, MIN_POLYLINE_POINTS,  # noqa: E402
                                   MIN_TRACK_FRAMES, TARGETS, build_tracks, make_video,
                                   to_xml, validate)
from svmlab.cvat_video import load  # noqa: E402


def _det(frame: int, label: str, box: list[float], conf: float = 0.5) -> dict:
    return {"frame": frame, "detections": [{"label": label, "conf": conf, "box": box}]}


def _merge(*frames: dict) -> list[dict]:
    return sorted(frames, key=lambda f: f["frame"])


class PrelabelTrackingTest(unittest.TestCase):
    def test_single_object_becomes_one_track(self):
        frames = _merge(*[_det(f, "traffic_sign", [100 + f, 200, 160 + f, 260]) for f in range(10)])
        states = build_tracks(frames)
        self.assertEqual(len(states), 1)
        self.assertEqual(len(states[0].dets), 10)

    def test_short_track_is_dropped(self):
        frames = _merge(_det(0, "traffic_sign", [10, 10, 60, 60]), _det(1, "traffic_sign", [11, 11, 61, 61]))
        cache = self._write_cache(frames)
        video = make_video(Path("clip_x.mp4"), cache)
        self.assertEqual(len(video.tracks), 0)

    def test_video_validates_against_taxonomy(self):
        frames = _merge(*[_det(f, "traffic_light", [300 + f, 100, 340 + f, 180]) for f in range(6)])
        cache = self._write_cache(frames)
        video = make_video(Path("clip_x.mp4"), cache)
        validate(video)
        self.assertEqual(video.tracks[0].label, "traffic_light")
        for shape in video.tracks[0].shapes.values():
            self.assertEqual(shape.attributes, TARGETS["traffic_light"])
            self.assertEqual(shape.kind, "rectangle")

    def test_xml_roundtrip_keeps_track_and_attributes(self):
        frames = _merge(*[_det(f, "traffic_sign", [100 + f, 200, 160 + f, 260]) for f in range(8)])
        cache = self._write_cache(frames)
        video = make_video(Path("clip_x.mp4"), cache)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clip_x_auto.xml"
            path.write_text(to_xml(video, Path("clip_x.mp4")), encoding="utf-8")
            reloaded = load(path)
        self.assertEqual(len(reloaded.tracks), 1)
        self.assertEqual(reloaded.tracks[0].label, "traffic_sign")
        self.assertEqual(len(reloaded.tracks[0].shapes), 8)
        for shape in reloaded.tracks[0].shapes.values():
            self.assertEqual(shape.attributes["group"], "other")

    def test_no_forbidden_label_ever_written(self):
        frames = _merge(*[_det(f, "car", [10, 10, 100, 100]) for f in range(6)])
        cache = self._write_cache(frames)
        video = make_video(Path("clip_x.mp4"), cache)
        self.assertEqual(len(video.tracks), 0)

    def test_every_track_at_least_min_frames(self):
        frames = _merge(
            *[_det(f, "traffic_sign", [100 + f, 200, 160 + f, 260]) for f in range(6)],
            *[_det(f, "traffic_light", [500, 100, 540, 180]) for f in range(2)],
        )
        cache = self._write_cache(frames)
        video = make_video(Path("clip_x.mp4"), cache)
        for t in video.tracks:
            self.assertGreaterEqual(len(t.shapes), MIN_TRACK_FRAMES)

    def _write_cache(self, frames: list[dict]) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "clip_x_detections.json"
        path.write_text(json.dumps({"clip": "clip_x", "n_frames": 50, "frames": frames}), encoding="utf-8")
        return path


class PrelabelLaneTest(unittest.TestCase):
    """Lớp `lane`: polyline trong <track>, 4 thuộc tính theo cvat/labels.json."""

    def _lane_cache(self, n_frames: int = 10, offset: float = 0.0) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "clip_x_lanes.json"
        shapes = {}
        for f in range(n_frames):
            x = 300.0 + f + offset
            shapes[str(f)] = [(x, 100.0 + 40 * i) for i in range(8)]
        path.write_text(json.dumps({
            "clip": "clip_x", "n_frames": 50,
            "lanes": [{"slope": 0.0, "frames": list(range(n_frames)), "shapes": shapes}],
        }), encoding="utf-8")
        return path

    def _det_cache(self) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "clip_x_detections.json"
        frames = [_det(f, "traffic_sign", [100 + f, 200, 160 + f, 260]) for f in range(8)]
        path.write_text(json.dumps({"clip": "clip_x", "n_frames": 50,
                                    "frames": _merge(*frames)}), encoding="utf-8")
        return path

    def test_lane_track_is_polyline_with_four_attributes(self):
        video = make_video(Path("clip_x.mp4"), self._det_cache(), self._lane_cache())
        lanes = [t for t in video.tracks if t.label == LANE_LABEL]
        self.assertEqual(len(lanes), 1)
        for shape in lanes[0].shapes.values():
            self.assertEqual(shape.kind, "polyline")
            self.assertEqual(shape.attributes, LANE_ATTRIBUTES)
            self.assertEqual(shape.attributes["position"], "other")
            self.assertEqual(shape.attributes["style"], "solid")
            self.assertEqual(shape.attributes["color"], "white")
            self.assertEqual(shape.attributes["kind"], "single")

    def test_lane_and_bbox_tracks_coexist(self):
        video = make_video(Path("clip_x.mp4"), self._det_cache(), self._lane_cache())
        labels = {t.label for t in video.tracks}
        self.assertEqual(labels, {"traffic_sign", LANE_LABEL})

    def test_lane_track_shorter_than_min_frames_is_dropped(self):
        video = make_video(Path("clip_x.mp4"), self._det_cache(), self._lane_cache(n_frames=2))
        self.assertEqual([t.label for t in video.tracks if t.label == LANE_LABEL], [])

    def test_lane_polyline_written_as_polyline_element(self):
        video = make_video(Path("clip_x.mp4"), self._det_cache(), self._lane_cache())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "clip_x_auto.xml"
            path.write_text(to_xml(video, Path("clip_x.mp4")), encoding="utf-8")
            root = ET.parse(path).getroot()
            lane_el = next(t for t in root.findall("track") if t.get("label") == LANE_LABEL)
            kinds = {child.tag for child in lane_el}
            self.assertEqual(kinds, {"polyline"})
            for child in lane_el:
                self.assertIsNotNone(child.get("points"))
                self.assertIn(";", child.get("points"))
                names = {a.get("name") for a in child.findall("attribute")}
                self.assertEqual(names, set(LANE_ATTRIBUTES))
            reloaded = load(path)
        self.assertEqual(len([t for t in reloaded.tracks if t.label == LANE_LABEL]), 1)

    def test_lane_point_count_within_bounds(self):
        video = make_video(Path("clip_x.mp4"), self._det_cache(), self._lane_cache())
        for t in video.tracks:
            if t.label != LANE_LABEL:
                continue
            for shape in t.shapes.values():
                self.assertGreaterEqual(len(shape.points), MIN_POLYLINE_POINTS)
                self.assertLessEqual(len(shape.points), 8)

    def test_validate_accepts_lane_video(self):
        video = make_video(Path("clip_x.mp4"), self._det_cache(), self._lane_cache())
        validate(video)


if __name__ == "__main__":
    unittest.main()
