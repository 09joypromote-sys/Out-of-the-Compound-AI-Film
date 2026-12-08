"""Actual source panel bindings and state gates; synthetic pixels, no providers."""
import copy
import json
import tempfile
import unittest
from board_fixture import board, make_comic_fixture, make_fixture, review_row, png


class ComicSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="comic-source-case-")
        self.addCleanup(self.temp.cleanup)
        self.store = make_comic_fixture(self.temp.name)

    def revision(self):
        return self.store.load()["revision"]

    def row(self):
        return self.store.load()["rows"][0]

    def update(self, **change):
        return self.store.update({"rows":[{"id":"R001",**change}]},self.revision())

    def errors(self):
        data = self.store.load()
        return " ".join(self.store.row_errors(data,data["rows"][0]))

    def test_ordered_two_panels_need_no_text_summary_and_use_no_model_slots(self):
        data = self.store.load(); row = data["rows"][0]
        self.assertEqual(self.store.plan_errors(data),[])
        self.assertEqual(self.store.row_errors(data,row),[])
        self.assertEqual(row["story"],"")
        self.assertEqual([p["source_id"] for p in row["source_panels"]],["E01","E02"])
        context = self.store.inputs(data,row)
        self.assertEqual(context["columns_1_to_12"]["story"]["format"],"comic")
        self.assertEqual(len(context["columns_1_to_12"]["story"]["panels"]),2)
        self.assertEqual(len(row["assets"]),2)
        self.assertEqual(len(board.read_json(self.store.safe("production-record.json"))["tasks"][0]["references"]),2)
        self.store.browser_lock("R001",self.revision())
        self.assertTrue(self.store.view()["rows"][0]["locked"])
        self.assertEqual(self.store.load()["batches"],[])

    def test_each_caption_stage_order_and_image_change_invalidates_linkage(self):
        original = self.store.load(); original_fp = self.store.input_fingerprint(original,original["rows"][0])
        for field in ("source_id","page","panel","stage"):
            data = copy.deepcopy(original); data["rows"][0]["source_panels"][0][field] += "变更"
            self.assertNotEqual(original_fp,self.store.input_fingerprint(data,data["rows"][0]),field)
        data = copy.deepcopy(original); data["rows"][0]["source_panels"].reverse()
        self.assertNotEqual(original_fp,self.store.input_fingerprint(data,data["rows"][0]))
        self.assertIn("乱序"," ".join(self.store.row_errors(data,data["rows"][0])))
        self.store.browser_lock("R001",self.revision())
        panel = self.row()["source_panels"][0]
        media = self.store.media(self.store.load(),panel["asset_id"])
        self.store.safe(media["file"]).write_bytes(png(1,2,3))
        self.assertFalse(self.store.view()["rows"][0]["locked"])
        self.assertIn("哈希变化",self.errors())

    def test_missing_image_or_unverified_original_cannot_lock(self):
        panel = self.row()["source_panels"][0]
        data = self.store.load(); media = self.store.media(data,panel["asset_id"]); media["verified"] = False
        self.store.save(data)
        self.assertIn("尚未核验",self.errors())
        with self.assertRaises(board.BoardError):
            self.store.browser_lock("R001",self.revision())
        self.store.safe(media["file"]).unlink()
        self.assertIn("第一列漫画来源待准备",self.errors())

    def test_comic_summary_without_panels_and_wrong_labels_cannot_lock(self):
        self.update(story="不能只用此摘要代替原格",source_panels=[])
        self.assertIn("缺实际漫画格",self.errors())
        self.update(story_format="text")
        self.assertIn("漫画原格须使用",self.errors())
        self.update(story_format="addition")
        self.assertIn("不能替代原格",self.errors())

    def test_mapped_sources_must_match_actual_panel_order_and_full_scope(self):
        self.update(source_panels=list(reversed(self.row()["source_panels"])))
        self.assertIn("乱序",self.errors())
        self.update(source_panels=self.row()["source_panels"][:1])
        self.assertIn("遗漏",self.errors())
        data = self.store.load(); data["rows"][0]["mapping"]["shot_ids"] = ["SH01"]
        self.assertTrue(self.store.plan_errors(data))

    def test_prompt_review_requires_actual_source_views_not_only_generation_assets(self):
        row = self.row()
        review = {"row_id":"R001","inputs":self.store.input_fingerprint(self.store.load(),row),
            "prompt":board.digest(row["prompt"]),"evidence_file":"evidence.txt",
            "inspected_assets":[x["asset_id"] for x in row["assets"]],
            "coverage":[{"column":i,"treatment":"prompt","note":"明确离线测试"} for i in range(1,13)]}
        with self.assertRaisesRegex(board.BoardError,"原漫画格"):
            self.store.review_prompt(review,self.revision())
        review["inspected_source_panels"] = [p["asset_id"] for p in row["source_panels"]]
        self.store.review_prompt(review,self.revision())

    def test_source_upload_is_image_only_and_never_joins_generation_assets(self):
        count = len(self.row()["assets"])
        with self.assertRaisesRegex(board.BoardError,"只接收"):
            self.store.import_source_panel(b"fake","video.mp4",self.revision(),"R001")
        self.store.import_source_panel(png(11,22,33),"new.png",self.revision(),"R001","E99","11","1","")
        self.assertEqual(len(self.row()["assets"]),count)
        self.assertIn("来源映射",self.errors())
        self.assertIn("尚未核验",self.errors())

    def test_locked_source_is_immutable_and_old_text_tables_remain_readable(self):
        self.store.browser_lock("R001",self.revision())
        with self.assertRaisesRegex(board.BoardError,"先解锁"):
            self.store.import_source_panel(png(11,22,33),"new.png",self.revision(),"R001")
        with tempfile.TemporaryDirectory(prefix="legacy-text-") as project:
            text = make_fixture(project)
            data = text.load()
            for row in data["rows"]:
                row.pop("story_format",None); row.pop("source_panels",None)
            text.save(data)
            review_row(text,"R001")
            self.assertIsInstance(text.inputs(text.load(),text.load()["rows"][0])["columns_1_to_12"]["story"],str)
            self.assertEqual(text.row_errors(text.load(),text.load()["rows"][0]),[])

    def test_source_only_panel_images_do_not_consume_reference_quota(self):
        model = self.store.load()["project"]["model"]; model["reference_limits"] = {"image":2}
        self.store.update({"project":{"model":model}},self.revision())
        review_row(self.store,"R001")
        self.assertEqual(self.errors(),"")

    def test_same_panel_multiple_tasks_reuses_image_and_requires_stage(self):
        data = self.store.load(); ledger = board.read_json(self.store.safe("production-record.json"))
        ledger["shots"][2].update(source_ids=["E02"]); ledger["shots"][2].pop("addition_id")
        ledger["additions"] = []
        panel = dict(data["rows"][0]["source_panels"][1]); panel["stage"] = ""
        data["rows"][1].update(story_format="comic",source_panels=[panel],dependencies=[],
                              story="同一原格的第二任务阶段")
        data["rows"][0]["source_panels"][1]["stage"] = ""
        self.store.save(data)
        self.store.safe("production-record.json").write_text(json.dumps(ledger),encoding="utf-8")
        review_row(self.store,"R001"); review_row(self.store,"R002")
        self.assertIn("须注明本行",self.errors())
        data = self.store.load()
        data["rows"][0]["source_panels"][1]["stage"] = "原格接近阶段"
        data["rows"][1]["source_panels"][0]["stage"] = "原格回应阶段"
        self.store.save(data); review_row(self.store,"R001"); review_row(self.store,"R002")
        self.assertEqual(self.store.plan_errors(self.store.load()),[])
        self.assertEqual(self.errors(),"")
        self.assertEqual(self.store.row_errors(self.store.load(),self.store.load()["rows"][1]),[])

    def test_addition_without_source_images_is_explicit_not_original(self):
        row = self.store.load()["rows"][1]
        self.assertEqual(row["story_format"],"addition")
        self.assertEqual(row["source_panels"],[])
        self.assertIn("影视化补全",row["story"])
        row["dependencies"] = []
        self.store.update({"rows":[{"id":"R002","dependencies":[]}]},self.revision())
        review_row(self.store,"R002")
        data = self.store.load()
        self.assertEqual(self.store.row_errors(data,data["rows"][1]),[])

    def test_bad_panel_structure_cannot_hide_sources_or_invent_model_slot(self):
        for patch in ({"story_format":"text"},
                      {"source_panels":[{"asset_id":"x","page":10}]},
                      {"source_panels":[{"asset_id":"x","slot":"@图片  8"}]}):
            with self.subTest(patch=patch), self.assertRaises(board.BoardError):
                self.update(**patch)


if __name__ == "__main__":
    unittest.main()
