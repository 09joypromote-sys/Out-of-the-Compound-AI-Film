"""Offline scene/action metadata and approval compatibility regressions."""
import copy
import json
import tempfile
import unittest

from board_fixture import board, make_fixture, review_row


def group(scene="SC01", name="客厅·白天", actions=None):
    return {"scene_id": scene, "scene_name": name,
            "actions": actions if actions is not None else [{"id": "A01", "name": "聊天"}]}


class SceneGroupingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="scene-grouping-")
        self.addCleanup(temp.cleanup)
        self.store = make_fixture(temp.name)

    def update(self, rows):
        self.store.update({"rows": rows}, self.store.load()["revision"])

    def test_optional_metadata_roundtrips_multiple_actions_and_split_action(self):
        data = self.store.load()
        spaces = [r["space_group"] for r in data["rows"]]
        first = group(actions=[{"id": "A01", "name": "聊天"}, {"id": "A02", "name": "离场"}])
        second = group(actions=[{"id": "A02", "name": "离场"}])
        self.update([{"id": "R001", "grouping": first}, {"id": "R002", "grouping": second}])
        data = self.store.load()
        self.assertEqual([r["grouping"] for r in data["rows"]], [first, second])
        self.assertEqual([r["space_group"] for r in data["rows"]], spaces)
        self.assertEqual([r["id"] for r in data["rows"]], ["R001", "R002"])
        self.assertEqual(len(self.store.view()["columns"]), 15)
        self.assertEqual(len(data["rows"]), 2)

    def test_same_space_can_have_different_time_scenes(self):
        self.update([{"id": "R001", "grouping": group()},
                     {"id": "R002", "grouping": group("SC02", "客厅·夜晚")}])
        rows = self.store.load()["rows"]
        self.assertEqual(rows[0]["space_group"], rows[1]["space_group"])
        self.assertNotEqual(rows[0]["grouping"]["scene_id"], rows[1]["grouping"]["scene_id"])

    def test_absent_grouping_is_not_injected_into_legacy_or_parent_inputs(self):
        data = self.store.load()
        self.assertTrue(all("grouping" not in r for r in data["rows"]))
        for row in data["rows"]:
            inputs = self.store.inputs(data, row)
            self.assertNotIn("grouping", inputs)
            for parent in inputs["inherited"]:
                self.assertNotIn("grouping", parent["parent_design"])
        self.update([{"id": "R001", "story": "旧表编辑正常"}])
        self.assertTrue(all("grouping" not in r for r in self.store.load()["rows"]))

    def test_grouping_invalidates_own_and_dependent_reviews_not_unrelated_row(self):
        data = self.store.load()
        extra = copy.deepcopy(data["rows"][0])
        extra.update(id="R003", dependencies=[])
        data["rows"].append(extra)
        self.store.save(data)
        before = {r["id"]: self.store.input_fingerprint(data, r) for r in data["rows"]}
        self.update([{"id": "R001", "grouping": group()}])
        data = self.store.load()
        after = {r["id"]: self.store.input_fingerprint(data, r) for r in data["rows"]}
        self.assertNotEqual(before["R001"], after["R001"])
        self.assertNotEqual(before["R002"], after["R002"])
        self.assertEqual(before["R003"], after["R003"])
        self.assertEqual(data["rows"][0]["prompt_review"], {})
        self.assertIn("提示词尚未", " ".join(self.store.row_errors(data, data["rows"][1])))
        self.assertEqual(self.store.inputs(data, data["rows"][1])["inherited"][0]["parent_design"]["grouping"], group())

    def test_each_grouping_semantic_change_expires_approval(self):
        self.update([{"id": "R001", "grouping": group()}])
        review_row(self.store, "R001")
        self.store.browser_lock("R001", self.store.load()["revision"])
        original = self.store.load()
        self.assertTrue(self.store.valid_lock(original, original["rows"][0]))
        changes = [group("SC02"), group(name="客厅·夜晚"),
                   group(actions=[{"id": "A02", "name": "聊天"}]),
                   group(actions=[{"id": "A01", "name": "起立离场"}]),
                   group(actions=[{"id": "A01", "name": "聊天"}, {"id": "A02", "name": "离场"}])]
        for value in changes:
            with self.subTest(grouping=value):
                data = copy.deepcopy(original)
                data["rows"][0]["grouping"] = value
                self.assertFalse(self.store.valid_lock(data, data["rows"][0]))
                self.assertNotEqual(self.store.input_fingerprint(data, data["rows"][1]),
                                    self.store.input_fingerprint(original, original["rows"][1]))
        with self.assertRaisesRegex(board.BoardError, "解锁"):
            self.update([{"id": "R001", "grouping": group(name="办公室")}])

    def test_grouped_row_still_uses_existing_lock_and_batch_gate(self):
        self.update([{"id": "R001", "grouping": group()}])
        with self.assertRaises(board.BoardError):
            self.store.browser_lock("R001", self.store.load()["revision"])
        review_row(self.store, "R001")
        self.store.browser_lock("R001", self.store.load()["revision"])
        batch = self.store.prepare_batch(["R001"], "生成R001", "evidence.txt", self.store.load()["revision"])
        self.assertEqual([r["row_id"] for r in batch["rows"]], ["R001"])
        self.store.claim(batch["id"], "R001", self.store.load()["revision"])
        with self.assertRaises(board.BoardError):
            self.store.claim(batch["id"], "R001", self.store.load()["revision"])
        self.assertFalse(self.store.view()["rows"][1]["locked"])

    def test_malformed_or_smuggled_metadata_is_rejected_atomically(self):
        invalid = [None, [], "客厅", {}, group(scene=" "), group(name=""), group(actions=[]),
                   group(actions="聊天"), group(actions=[None]),
                   group(actions=[{"id": "", "name": "聊天"}]),
                   group(actions=[{"id": "A01", "name": False}]),
                   group(actions=[{"id": "A01", "name": "聊天", "lock": {}}]),
                   group(actions=[{"id": "A01", "name": "聊天"}]*2),
                   dict(group(), lock={"fingerprint": "fake"})]
        original = self.store.path.read_bytes()
        for value in invalid:
            with self.subTest(grouping=value):
                with self.assertRaises(board.BoardError):
                    self.update([{"id": "R001", "grouping": value}])
                self.assertEqual(self.store.path.read_bytes(), original)

    def test_reordering_actions_changes_fingerprint(self):
        actions = [{"id": "A01", "name": "聊天"}, {"id": "A02", "name": "离场"}]
        self.update([{"id": "R001", "grouping": group(actions=actions)}])
        data = self.store.load()
        before = self.store.input_fingerprint(data, data["rows"][0])
        data["rows"][0]["grouping"]["actions"].reverse()
        self.assertNotEqual(before, self.store.input_fingerprint(data, data["rows"][0]))


if __name__ == "__main__":
    unittest.main()
