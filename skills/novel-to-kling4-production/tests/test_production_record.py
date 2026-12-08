"""Behavioral record tests use synthetic local video, never provider calls."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/production_record.py"
spec = importlib.util.spec_from_file_location("record", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ProductionRecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="cinematic-record-")
        cls.root = Path(cls.temp.name)
        (cls.root / "source.txt").write_text("Original events A then B.", encoding="utf-8")
        (cls.root / "actor.bin").write_bytes(b"synthetic identity fixture")
        (cls.root / "receipt.json").write_text('{"fixture":true}', encoding="utf-8")
        for name, color in (("a", "blue"), ("b", "red")):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            f"color=c={color}:s=1280x720:r=24:d=0.5", "-c:v", "libx264",
                            "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(cls.root / (name + ".mp4"))],
                           capture_output=True, check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(cls.root / (name + ".mp4")),
                            "-frames:v", "1", str(cls.root / (name + ".png"))], capture_output=True, check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        actor = {"id": "C001-V1", "kind": "character", "file": "actor.bin",
                 "sha256": sha(self.root / "actor.bin"), "status": "verified"}
        self.r = {"version": 1, "source_kind": "comic", "expected_source_order": ["P1", "P2"],
                  "sources": [{"id": x, "evidence": "source.txt"} for x in ("P1", "P2")],
                  "additions": [], "assets": [actor], "shots": [], "tasks": [],
                  "sequence": ["S1", "S2"], "cuts": [{"from": "S1", "to": "S2", "join": "action", "reason": "continues gaze"}],
                  "reviews": []}
        for n, name in enumerate(("a", "b"), 1):
            task = {"id": "T" + str(n), "status": "downloaded", "provider": "synthetic-test",
                    "requested_resolution": "720P", "supported_resolutions": ["720P", "1080P"],
                    "references": [{"asset_ids": [actor["id"]], "file": actor["file"],
                                    "sha256": actor["sha256"], "uploaded": True, "receipt": "receipt.json"}],
                    "output": {"file": name + ".mp4", "sha256": sha(self.root / (name + ".mp4")),
                               "native_resolution": "720P", "width": 1280, "height": 720}}
            shot = {"id": "S" + str(n), "source_ids": ["P" + str(n)], "purpose": "distinct source event",
                    "scene_version": "L001-V1", "visible_characters": [actor["id"]],
                    "entry_state": {"action": "head rising"}, "exit_state": {"action": "looking up"},
                    "depends_on": [], "take": {"task_id": task["id"], "file": task["output"]["file"],
                    "sha256": task["output"]["sha256"], "in_frame": 0, "out_frame": 11,
                    "duration": 0.5,
                    "exit_frame_file": name + ".png", "exit_frame_sha256": sha(self.root / (name + ".png"))}}
            self.r["tasks"].append(task)
            self.r["shots"].append(shot)
        self.bind()
        self.r["output"] = {"file": "a.mp4", "sha256": sha(self.root / "a.mp4"), "width": 1280, "height": 720}
        # Test-only synthetic review, not a statement about production footage.
        self.r["reviews"] = [{"id": "R-all", "target": "sequence", "kind": "fullspeed", "result": "pass",
                              "shot_ids": ["S1", "S2"], "layers": sorted(mod.LAYERS),
                              "fingerprints": self.fingerprints(), "evidence": "synthetic test reviewer record",
                              "sequence_fingerprint": mod.sequence_fingerprint(self.r)}]

    def fingerprints(self):
        assets = {a["id"]: a for a in self.r["assets"]}
        return {s["id"]: mod.shot_fingerprint(s, assets) for s in self.r["shots"]}

    def bind(self):
        self.r["shots"][1]["depends_on"] = [{"shot_id": "S1", "fingerprint": self.fingerprints()["S1"]}]

    def check(self, phase="plan", files=False, media=False):
        return mod.validate(self.r, phase, self.root, files, media)

    def codes(self, **kwargs):
        return {e["code"] for e in self.check(**kwargs)["errors"]}

    def test_valid_plan_and_verified_inputs(self):
        self.assertTrue(self.check()["ok"])
        self.assertTrue(self.check("ready", True)["ok"])

    def test_asset_direct_ready_without_generated_shot_or_camera_images(self):
        # Synthetic identity + scene input; no KF, aerial or per-Shot picture.
        scene = {"id": "L001-V1", "kind": "scene", "file": "a.png",
                 "sha256": sha(self.root / "a.png"), "status": "verified"}
        self.r["assets"].append(scene)
        for task in self.r["tasks"]:
            task["references"].append({"asset_ids": [scene["id"]], "file": scene["file"],
                                       "sha256": scene["sha256"], "uploaded": True,
                                       "receipt": "receipt.json"})
        self.assertEqual({a["kind"] for a in self.r["assets"]}, {"character", "scene"})
        self.assertTrue(self.check("ready", True)["ok"])
        self.assertFalse(self.check("delivery", True, True)["ok"])

    def test_no_storyboards_does_not_relax_identity_or_upload_proof(self):
        baseline = copy.deepcopy(self.r)
        cases = (("no_identity", "actor_reference_missing"),
                 ("wrong_identity_hash", "reference_identity_hash"),
                 ("not_uploaded", "upload_evidence"),
                 ("no_receipt", "upload_evidence"))
        for mutation, expected in cases:
            with self.subTest(mutation=mutation):
                self.r = copy.deepcopy(baseline)
                ref = self.r["tasks"][0]["references"][0]
                if mutation == "no_identity": self.r["tasks"][0]["references"] = []
                if mutation == "wrong_identity_hash": ref["sha256"] = "0" * 64
                if mutation == "not_uploaded": ref["uploaded"] = False
                if mutation == "no_receipt": ref["receipt"] = ""
                self.assertIn(expected, self.codes(phase="ready", files=True))

    def test_selected_control_image_must_be_verified_and_match_real_input(self):
        control = {"id": "KF-S1", "kind": "control", "file": "b.png",
                   "sha256": sha(self.root / "b.png"), "status": "verified"}
        self.r["assets"].append(control)
        ref = {"asset_ids": [control["id"]], "file": control["file"],
               "sha256": control["sha256"], "uploaded": True, "receipt": "receipt.json"}
        self.r["tasks"][0]["references"].append(ref)
        self.assertTrue(self.check("ready", True)["ok"])
        baseline = copy.deepcopy(self.r)
        for mutation, expected in (("pending", "asset_not_ready"),
                                   ("missing", "missing_file"),
                                   ("bad_hash", "hash_mismatch"),
                                   ("wrong_input", "reference_identity_hash")):
            with self.subTest(mutation=mutation):
                self.r = copy.deepcopy(baseline)
                image = self.r["assets"][-1]
                if mutation == "pending": image["status"] = "pending"
                if mutation == "missing": image["file"] = "absent-control.png"
                if mutation == "bad_hash": image["sha256"] = "0" * 64
                if mutation == "wrong_input": self.r["tasks"][0]["references"][-1]["sha256"] = "0" * 64
                self.assertIn(expected, self.codes(phase="ready", files=True))

    def test_pending_optional_image_is_not_silently_ignored(self):
        # Unchosen candidates must stay outside assets; registered files remain strict.
        self.assertTrue(self.check("ready", True)["ok"])
        self.r["assets"].append({"id": "OPTIONAL-KF", "kind": "control",
                                 "file": "not-created.png", "status": "pending"})
        codes = self.codes(phase="ready", files=True)
        self.assertIn("asset_not_ready", codes)
        self.assertIn("missing_file", codes)

    def test_actual_exit_evidence_still_required_without_generated_first_frames(self):
        baseline = copy.deepcopy(self.r)
        for mutation, expected in (("no_hash", "exit_frame_evidence"),
                                   ("no_file", "missing_file"),
                                   ("wrong_hash", "hash_mismatch")):
            with self.subTest(mutation=mutation):
                self.r = copy.deepcopy(baseline)
                take = self.r["shots"][0]["take"]
                if mutation == "no_hash": take.pop("exit_frame_sha256")
                if mutation == "no_file": take.pop("exit_frame_file")
                if mutation == "wrong_hash": take["exit_frame_sha256"] = "0" * 64
                self.r["reviews"] = []
                self.bind()
                self.assertIn(expected, self.codes(phase="ready", files=True))

    def test_one_clip_multiple_stages_without_storyboard_images_checks_actual_frames(self):
        self.r["tasks"] = self.r["tasks"][:1]
        first = self.r["shots"][0]["take"]
        second = copy.deepcopy(first)
        first.update(out_frame=5, duration=0.25)
        second.update(in_frame=6, duration=0.25)
        self.r["shots"][1]["take"] = second
        self.r["reviews"] = []
        self.bind()
        self.assertTrue(self.check("ready", True, True)["ok"])
        second["in_frame"] = 5
        self.assertIn("repeated_action_interval", self.codes(phase="ready", files=True, media=True))
        second["in_frame"] = 6
        second["duration"] = 0.5
        self.assertIn("take_duration", self.codes(phase="ready", files=True, media=True))

    def test_template_is_plan_only(self):
        template = json.loads((ROOT / "assets/production-plan.template.json").read_text(encoding="utf-8"))
        result = mod.validate(template)
        self.assertTrue(result["ok"])
        self.assertEqual(result["warnings"][0]["code"], "planned_only")
        self.assertFalse(mod.validate(template, "delivery")["ok"])

    def test_missing_or_reordered_panel_is_rejected(self):
        self.r["shots"][1]["source_ids"] = []
        self.assertIn("source_coverage_order", self.codes())
        self.r["shots"][1]["source_ids"] = ["P2"]
        self.r["sequence"].reverse()
        self.assertIn("source_coverage_order", self.codes())

    def test_one_indistinct_phase_cannot_claim_two_panels(self):
        self.r["shots"][0]["source_ids"] = ["P1", "P2"]
        self.assertIn("indistinct_panels", self.codes())

    def test_bridge_cannot_replace_original_panel(self):
        self.r["shots"][0]["addition_id"] = "B1"
        self.assertIn("addition_covers_source", self.codes())

    def test_same_mother_video_can_cover_distinct_ordered_phases(self):
        self.r["tasks"] = self.r["tasks"][:1]
        take = copy.deepcopy(self.r["shots"][0]["take"])
        self.r["shots"][0]["take"]["out_frame"] = 5
        take["in_frame"] = 6
        self.r["shots"][1]["take"] = take
        self.r["reviews"] = []
        self.bind()
        self.assertTrue(self.check()["ok"])
        self.r["shots"][1]["take"]["in_frame"] = 5
        self.assertIn("repeated_action_interval", self.codes())

    def test_outpoint_scene_state_and_identity_changes_invalidate_dependents(self):
        for field in ("outpoint", "scene", "state", "identity"):
            baseline = copy.deepcopy(self.r)
            if field == "outpoint": self.r["shots"][0]["take"]["out_frame"] = 10
            if field == "scene": self.r["shots"][0]["scene_version"] = "L001-V2"
            if field == "state": self.r["shots"][0]["exit_state"]["weather"] = "heavy"
            if field == "identity": self.r["assets"][0]["sha256"] = "f" * 64
            updated, invalid = mod.invalidate(self.r)
            self.assertEqual(invalid, ["S2"], field)
            self.assertEqual(updated["reviews"][0]["result"], "stale")
            self.assertIn("stale_dependency", self.codes())
            self.r = baseline

    def test_invalidation_propagates_and_preserves_unrelated_review(self):
        s3 = copy.deepcopy(self.r["shots"][1]); s3["id"] = "S3"
        s3["depends_on"] = [{"shot_id": "S2", "fingerprint": self.fingerprints()["S2"]}]
        independent = copy.deepcopy(s3); independent["id"] = "S4"; independent["depends_on"] = []
        self.r["shots"].extend([s3, independent])
        self.r["reviews"].append({"id": "R-independent", "target": "shot", "shot_ids": ["S4"],
                                 "fingerprints": {"S4": self.fingerprints()["S4"]}, "result": "pass"})
        self.r["shots"][0]["exit_state"]["hand"] = "raised"
        updated, bad = mod.invalidate(self.r)
        self.assertEqual(bad, ["S2", "S3"])
        self.assertEqual(updated["reviews"][1]["result"], "pass")

    def test_actor_assets_are_required_before_submission(self):
        self.r["tasks"][0]["references"] = []
        self.assertIn("actor_reference_missing", self.codes(phase="ready"))
        self.assertIn("actor_not_uploaded", self.codes(phase="ready"))

    def test_dry_run_is_not_upload_evidence(self):
        self.r["tasks"][0]["references"][0]["uploaded"] = False
        self.assertIn("upload_evidence", self.codes(phase="ready"))

    def test_failed_and_unknown_tasks_are_not_adopted(self):
        self.r["tasks"][0]["status"] = "unknown"
        result = self.check()
        self.assertIn("task_not_successful", {e["code"] for e in result["errors"]})
        self.assertIn("do_not_resubmit", {e["code"] for e in result["warnings"]})
        self.r["tasks"][0]["status"] = "failed"
        self.assertIn("task_not_successful", self.codes())

    def test_resolution_cannot_silently_change_or_be_mislabeled(self):
        self.r["tasks"][0]["requested_resolution"] = "768P"
        self.assertIn("unsupported_resolution", self.codes(phase="ready"))
        self.assertIn("native_resolution", self.codes())
        self.r["tasks"][0]["requested_resolution"] = "720P"
        self.r["tasks"][0]["output"]["height"] = 512
        self.assertIn("native_dimensions", self.codes())

    def test_successful_download_and_frame_review_do_not_accept_whole_film(self):
        self.r["reviews"][0]["kind"] = "frame"
        self.assertIn("full_picture_acceptance", self.codes(phase="delivery", files=True, media=True))
        self.r["reviews"][0]["kind"] = "user"
        self.r["reviews"][0]["shot_ids"] = ["S1"]
        self.assertIn("full_picture_acceptance", self.codes(phase="delivery", files=True, media=True))

    def test_hash_media_and_frame_bounds_are_checked(self):
        self.r["shots"][0]["take"]["out_frame"] = 100
        self.assertIn("take_out_of_bounds", self.codes(phase="ready", files=True, media=True))
        self.r["assets"][0]["sha256"] = "0" * 64
        self.assertIn("hash_mismatch", self.codes(phase="ready", files=True))

    def test_duplicate_provider_result_is_rejected(self):
        self.r["tasks"][1]["output"] = copy.deepcopy(self.r["tasks"][0]["output"])
        self.assertIn("duplicate_provider_output", self.codes())

    def test_composite_must_cover_actual_selected_duration(self):
        self.assertIn("composite_duration", self.codes(phase="delivery", files=True, media=True))
        self.r["shots"][0]["take"]["duration"] = 9
        self.assertIn("take_duration", self.codes(phase="delivery", files=True, media=True))

    def test_invalid_records_fail_with_structured_error(self):
        self.r["shots"] = None
        self.assertIn("invalid_record", self.codes())


if __name__ == "__main__":
    unittest.main()
