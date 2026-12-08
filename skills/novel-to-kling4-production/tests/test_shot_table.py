"""Behavioral and HTTP regressions; every provider task in these tests is fake."""
import copy
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from board_fixture import board, make_fixture, make_video, review_row, png


class BoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media_temp = tempfile.TemporaryDirectory(prefix="board-video-")
        cls.video = Path(cls.media_temp.name) / "mock.mp4"
        make_video(cls.video)

    @classmethod
    def tearDownClass(cls):
        cls.media_temp.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="board-case-")
        self.addCleanup(self.temp.cleanup)
        self.store = make_fixture(self.temp.name)

    def revision(self):
        return self.store.load()["revision"]

    def row(self, identifier="R001"):
        return self.store.row(self.store.load(), identifier)

    def update(self, change):
        self.store.update({"rows":[dict(id="R001", **change)]}, self.revision())

    def lock(self, identifier="R001", unlock=False):
        self.store.browser_lock(identifier, self.revision(), unlock)

    def batch(self):
        return self.store.prepare_batch(["R001"], "请生成当前批次R001", "evidence.txt", self.revision())

    def submitted_result(self):
        self.lock()
        batch = self.batch()
        self.store.claim(batch["id"], "R001", self.revision())
        self.store.record_result({"batch_id": batch["id"], "row_id":"R001",
            "provider_task_id":"OFFLINE_FAKE_TASK", "status":"downloaded", "file":str(self.video)}, self.revision())
        return batch, self.row()["results"][0]

    def test_fifteen_columns_and_empty_template_do_not_approve(self):
        self.assertEqual(len(board.COLUMNS), 15)
        template = board.read_json(board.HERE.parent / "assets/shot-table.template.json")
        self.assertEqual(template["rows"], [])
        self.assertEqual(template["batches"], [])

    def test_current_row_ready_while_future_tail_and_global_ready_fail(self):
        data = self.store.load()
        self.assertEqual(self.store.plan_errors(data), [])
        self.assertEqual(self.store.row_errors(data, self.row()), [])
        self.assertTrue(self.store.row_errors(data, self.row("R002")))
        record = board.read_json(self.store.safe("production-record.json"))
        self.assertFalse(board.records.validate(record, "ready", self.store.root, True)["ok"])
        self.lock()
        self.assertTrue(self.store.view()["rows"][0]["locked"])
        self.assertFalse(self.store.view()["rows"][1]["locked"])

    def test_inputs_include_all_twelve_columns_and_each_change_expires_review(self):
        original = self.store.load()
        fingerprint = self.store.input_fingerprint(original, self.row())
        for key in board.DESIGN_KEYS[:12]:
            with self.subTest(column=key):
                data = copy.deepcopy(original)
                row = data["rows"][0]
                if key == "duration":
                    row[key]["seconds"] = 9
                elif key == "assets":
                    row[key][0]["slot"] = "@图片  changed"
                else:
                    row[key] += "变更"
                self.assertNotEqual(self.store.input_fingerprint(data, row), fingerprint)
                self.assertIn("提示词尚未", " ".join(self.store.row_errors(data, row)))
        self.assertEqual(set(self.store.inputs(original, original["rows"][0])["columns_1_to_12"]), set(board.DESIGN_KEYS[:12]))

    def test_prompt_edit_also_expires_review(self):
        self.update({"prompt":"新提示词"})
        self.assertIn("提示词尚未", " ".join(self.store.row_errors(self.store.load(), self.row())))
        with self.assertRaises(board.BoardError):
            self.lock()

    def test_review_requires_twelve_specific_entries_and_actual_assets(self):
        review = review_row(self.store, "R001")
        review["coverage"].pop()
        with self.assertRaisesRegex(board.BoardError, "1—12"):
            self.store.review_prompt(review, self.revision())
        review = review_row(self.store, "R001")
        review["inspected_assets"] = []
        with self.assertRaisesRegex(board.BoardError, "素材"):
            self.store.review_prompt(review, self.revision())

    def test_lock_is_persistent_but_not_generation_permission(self):
        self.lock()
        self.assertTrue(board.Store(self.store.root).view()["rows"][0]["locked"])
        self.assertEqual(self.store.load()["batches"], [])
        with self.assertRaisesRegex(board.BoardError, "指令"):
            self.store.prepare_batch(["R001"], "", "evidence.txt", self.revision())

    def test_locked_row_requires_unlock_and_stale_revision_never_overwrites(self):
        self.lock()
        with self.assertRaisesRegex(board.BoardError, "解锁"):
            self.update({"story":"改写"})
        self.lock(unlock=True)
        prior = self.revision()
        self.update({"story":"改写"})
        with self.assertRaisesRegex(board.BoardError, "修订冲突"):
            self.store.update({"rows":[{"id":"R001","story":"丢失更新"}]}, prior)
        self.assertEqual(self.row()["story"], "改写")

    def test_model_or_evidence_change_invalidates_lock(self):
        self.lock()
        model = copy.deepcopy(self.store.load()["project"]["model"])
        model["parameters"]["seed"] = 123
        self.store.update({"project":{"model":model}}, self.revision())
        self.assertFalse(self.store.view()["rows"][0]["locked"])
        self.store.safe("evidence.txt").write_text("核验记录已修改", encoding="utf-8")
        self.assertFalse(self.store.view()["rows"][0]["locked"])

    def test_asset_missing_hash_or_review_change_blocks(self):
        media = self.store.load()["media"][0]
        path = self.store.safe(media["file"])
        path.write_bytes(png(0,0,0))
        with self.assertRaises(board.BoardError):
            self.lock()
        path.unlink()
        self.assertIn("哈希", " ".join(self.store.row_errors(self.store.load(), self.row())))

    def test_identity_and_upload_proof_remain_required(self):
        self.update({"assets":[self.row()["assets"][1]]})
        review_row(self.store, "R001")
        self.assertIn("身份", " ".join(self.store.row_errors(self.store.load(), self.row())))
        record = board.read_json(self.store.safe("production-record.json"))
        record["tasks"][0]["status"] = "submitted"
        self.store.safe("production-record.json").write_text(json.dumps(record), encoding="utf-8")
        self.assertIn("上传", " ".join(self.store.row_errors(self.store.load(), self.row())))

    def test_shot_cannot_be_mapped_to_another_rows_task(self):
        self.update({"mapping":{"task_id":"T002","shot_ids":["SH01"]}})
        self.assertIn("不属于本行生成任务"," ".join(self.store.row_errors(self.store.load(),self.row())))

    def test_thirty_boundary_lower_model_limit_and_non_numeric_values(self):
        original = self.store.load()
        for value, valid in [(30,True),(30.001,False),(0,False),(-1,False),(True,False),(None,False)]:
            with self.subTest(value=value):
                data = copy.deepcopy(original)
                row = data["rows"][0]
                row["duration"] = {"seconds":value,"stages":[{"start":0,"end":value}]}
                errors = " ".join(self.store.row_errors(data, row))
                self.assertEqual("任务时长必须" not in errors, valid)
        data = copy.deepcopy(original); data["project"]["model"]["max_duration"] = 6
        self.assertIn("模型上限", " ".join(self.store.row_errors(data,data["rows"][0])))

    def test_overlapping_or_overlong_stages_and_discrete_duration_fail(self):
        self.update({"duration":{"seconds":8,"stages":[{"start":0,"end":5},{"start":4,"end":8}]}})
        self.assertIn("重叠", " ".join(self.store.row_errors(self.store.load(), self.row())))
        model = self.store.load()["project"]["model"]
        model["allowed_durations"] = [5,10,15]
        self.store.update({"project":{"model":model}}, self.revision())
        self.assertIn("允许值", " ".join(self.store.row_errors(self.store.load(), self.row())))

    def test_future_tail_cannot_be_locked_or_submitted_in_same_batch(self):
        with self.assertRaises(board.BoardError):
            self.lock("R002")
        self.lock()
        with self.assertRaises(board.BoardError):
            self.store.prepare_batch(["R001","R002"],"生成两条","evidence.txt",self.revision())

    def test_claim_once_unknown_resume_and_old_instruction_not_reused(self):
        self.lock(); batch = self.batch()
        self.store.claim(batch["id"],"R001",self.revision())
        with self.assertRaisesRegex(board.BoardError,"许可已消费"):
            self.store.claim(batch["id"],"R001",self.revision())
        self.store.record_result({"batch_id":batch["id"],"row_id":"R001","provider_task_id":"FAKE_UNKNOWN","status":"unknown"},self.revision())
        with self.assertRaises(board.BoardError):
            self.batch()
        self.store.record_result({"batch_id":batch["id"],"row_id":"R001","provider_task_id":"FAKE_UNKNOWN","status":"running"},self.revision())
        self.assertEqual(self.store.load()["batches"][0]["rows"][0]["state"],"running")

    def test_old_snapshot_cannot_submit_after_input_changes(self):
        self.lock(); batch = self.batch()
        self.lock(unlock=True)
        self.update({"light":"不同光线"})
        review_row(self.store,"R001"); self.lock()
        with self.assertRaisesRegex(board.BoardError,"快照"):
            self.store.claim(batch["id"],"R001",self.revision())

    def test_download_is_not_adoption_and_does_not_unlock_row(self):
        _, result = self.submitted_result()
        self.assertEqual(result["status"],"downloaded_unreviewed")
        self.assertIsNone(self.row()["adoption"])
        self.assertTrue(self.store.view()["rows"][0]["locked"])
        self.assertFalse(self.store.view()["rows"][1]["locked"])

    def test_adopt_extracts_actual_selected_frame_then_next_row_waits_new_instruction(self):
        _, result = self.submitted_result()
        adopted = self.store.adopt("R001",result["id"],0,20,"evidence.txt",self.revision())
        self.assertLess(adopted["duration"], result["measured"]["duration"])
        self.assertTrue(self.store.safe(self.store.media(self.store.load(),adopted["exit_asset_id"])["file"]).is_file())
        data = self.store.load()
        tail = self.store.media(data,adopted["exit_asset_id"]); tail["global_id"] = "P-FUTURE"
        row = data["rows"][1]
        row["dependencies"] = [{"row_id":"R001","adoption_fingerprint":adopted["fingerprint"]}]
        row["assets"].append({"asset_id":tail["id"],"role":"exit_frame","slot":"First frame","selected":True})
        row["prompt_review"] = {}
        self.store.save(data)
        ledger = board.read_json(self.store.safe("production-record.json"))
        ledger["assets"][-1].update(file=tail["file"],sha256=tail["sha256"],status="verified")
        ledger["tasks"][1]["references"].append({"asset_ids":["P-FUTURE"],"file":tail["file"],"sha256":tail["sha256"],"uploaded":False,"receipt":""})
        self.store.safe("production-record.json").write_text(json.dumps(ledger),encoding="utf-8")
        review_row(self.store,"R002"); self.lock("R002")
        with self.assertRaisesRegex(board.BoardError,"指令"):
            self.store.prepare_batch(["R002"],"","evidence.txt",self.revision())
        self.lock(unlock=True); self.update({"action":"改变前条动作"})
        self.assertFalse(self.store.view()["rows"][1]["locked"])

    def test_result_keeps_original_snapshot_after_edit_and_cannot_adopt_new_version(self):
        _, result = self.submitted_result()
        self.lock(unlock=True); self.update({"story":"另一故事"})
        review_row(self.store,"R001"); self.lock()
        self.assertNotEqual(result["fingerprint"],self.store.fingerprint(self.store.load(),self.row()))
        with self.assertRaisesRegex(board.BoardError,"旧版本"):
            self.store.adopt("R001",result["id"],0,20,"evidence.txt",self.revision())

    def test_pilot_only_selected_mode_group_and_no_formal_lock_needed(self):
        with self.assertRaises(board.BoardError):
            self.store.grant_pilot("P001","R001","evidence.txt",self.revision())
        self.store.update({"project":{"scene_mode":"pilot_video"}},self.revision())
        ready = self.row()["readiness"]; ready.pop("scene_evidence"); ready.pop("staging_evidence")
        self.update({"readiness":ready})
        review_row(self.store,"R001")
        self.store.grant_pilot("P001","R001","evidence.txt",self.revision())
        batch = self.store.prepare_batch(["R001"],"","",self.revision(),"P001")
        self.assertEqual(batch["kind"],"pilot")
        self.assertIsNone(self.row()["lock"])
        with self.assertRaises(board.BoardError):
            self.store.prepare_batch(["R002"],"","",self.revision(),"P001")
        with self.assertRaises(board.BoardError):
            self.store.grant_pilot("P002","R002","evidence.txt",self.revision())

    def test_empty_guide_records_block_pilot(self):
        model = self.store.load()["project"]["model"]
        model["official_docs"] = []
        self.store.update({"project":{"model":model}},self.revision())
        errors = " ".join(self.store.row_errors(self.store.load(), self.row(), pilot=True))
        self.assertIn("官方",errors)

    def test_unsubmitted_pilot_can_refresh_same_grant_but_claimed_cannot_retry(self):
        self.store.update({"project":{"scene_mode":"pilot_video"}},self.revision())
        review_row(self.store,"R001")
        self.store.grant_pilot("P001","R001","evidence.txt",self.revision())
        old = self.store.prepare_batch(["R001"],"","",self.revision(),"P001")
        self.update({"prompt":"修改后完整先导提示词"})
        review_row(self.store,"R001")
        self.store.grant_pilot("P001","R001","evidence.txt",self.revision())
        self.assertEqual(self.store.load()["batches"][0]["rows"][0]["state"],"cancelled_unsubmitted")
        with self.assertRaises(board.BoardError):
            self.store.claim(old["id"],"R001",self.revision())
        new = self.store.prepare_batch(["R001"],"","",self.revision(),"P001")
        self.store.claim(new["id"],"R001",self.revision())
        with self.assertRaisesRegex(board.BoardError,"提交意图"):
            self.store.grant_pilot("P001","R001","evidence.txt",self.revision())

    def test_pilot_formal_reuse_requires_new_locked_snapshot_without_create(self):
        self.store.update({"project":{"scene_mode":"pilot_video"}}, self.revision())
        review_row(self.store, "R001")
        self.store.grant_pilot("P001", "R001", "evidence.txt", self.revision())
        pilot = self.store.prepare_batch(["R001"], "", "", self.revision(), "P001")
        self.store.claim(pilot["id"], "R001", self.revision())
        self.store.record_result({"batch_id":pilot["id"], "row_id":"R001",
            "provider_task_id":"FAKE_PILOT_REUSE", "status":"downloaded",
            "file":str(self.video)}, self.revision())
        result = self.row()["results"][0]
        self.update({"picture":"场景已确认，保留试拍中的同一桌子"})
        review_row(self.store, "R001")
        with self.assertRaises(board.BoardError):
            self.store.adopt("R001",result["id"],0,20,"evidence.txt",self.revision())
        self.lock()
        self.store.safe("reuse-instruction.txt").write_text("离线测试新的正式复用指令",encoding="utf-8")
        batch = self.store.prepare_batch(["R001"],"请正式复用当前先导",
            "reuse-instruction.txt",self.revision())
        self.store.adopt("R001",result["id"],0,20,"evidence.txt",self.revision(),batch["id"])
        self.assertEqual(self.store.load()["batches"][-1]["rows"][0]["state"],"reused_without_submission")
        with self.assertRaises(board.BoardError):
            self.store.claim(batch["id"],"R001",self.revision())

    def test_malformed_model_fields_and_secret_aliases_fail_before_save(self):
        initial = self.revision()
        for model in ({"official_docs":["wrong"]}, {"reference_limits":[]},
                      {"allowed_durations":"15"}, {"apiKey":"fixture-not-a-secret"}):
            with self.subTest(model=model), self.assertRaises(board.BoardError):
                self.store.update({"project":{"model":model}},self.revision())
        self.assertEqual(self.revision(),initial)

    def test_simultaneous_writes_have_one_winner_without_lost_update(self):
        revision = self.revision()
        barrier = threading.Barrier(2)
        outcomes = []
        def worker(value):
            barrier.wait()
            try:
                self.store.update({"rows":[{"id":"R001","light":value}]},revision)
                outcomes.append("saved")
            except board.BoardError as exc:
                outcomes.append(exc.status)
        threads = [threading.Thread(target=worker,args=(value,)) for value in ("左窗","右窗")]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertCountEqual(outcomes,["saved",409])
        self.assertIn(self.row()["light"],("左窗","右窗"))

    def test_protected_fields_cycles_secrets_and_outside_paths_rejected(self):
        for patch in [{"rows":[{"id":"R001","lock":{"fingerprint":"fake"}}]},
                      {"rows":[{"id":"R001","dependencies":[{"row_id":"R002"}]}]},
                      {"project":{"model":{"api_key":"not-a-real-key"}}}]:
            with self.subTest(patch=patch), self.assertRaises(board.BoardError):
                self.store.update(patch,self.revision())
        with self.assertRaises(board.BoardError):
            self.store.safe("../outside.txt")
        with self.assertRaises(board.BoardError):
            self.store.safe(str(Path(self.temp.name).parent / "outside.txt"))


class BoardHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="board-http-")
        self.store = make_fixture(self.temp.name)
        self.server = board.make_server(self.store)
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.addCleanup(self.cleanup)
        status, payload, _ = self.request("GET","/api/table")
        self.token = json.loads(payload)["token"]

    def cleanup(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        connection.request(method,path,body=body,headers=headers or {})
        response = connection.getresponse()
        result = response.status,response.read(),dict(response.getheaders())
        connection.close()
        return result

    def post(self,path,value,**extra):
        headers = {"Content-Type":"application/json","X-Board-Token":self.token,**extra}
        return self.request("POST",path,json.dumps(value).encode(),headers)

    def test_page_assets_and_range_reads_are_real(self):
        for path in ("/","/app.js","/style.css"):
            self.assertEqual(self.request("GET",path)[0],200)
        item = self.store.load()["media"][0]
        status,payload,headers = self.request("GET","/media/"+item["id"],headers={"Range":"bytes=0-7"})
        self.assertEqual(status,206); self.assertEqual(payload,b"\x89PNG\r\n\x1a\n")
        self.assertIn("Content-Range",headers)
        self.assertEqual(self.request("GET","/media/"+item["id"],headers={"Range":"bytes=9999-"})[0],416)

    def test_cross_origin_wrong_host_no_token_and_no_generation_endpoint(self):
        data = {"revision":self.store.load()["revision"],"patch":{"rows":[{"id":"R003"}]}}
        self.assertEqual(self.request("POST","/api/update",json.dumps(data))[0],403)
        self.assertEqual(self.post("/api/update",data,Origin="https://evil.test")[0],403)
        self.assertEqual(self.request("GET","/api/table",headers={"Host":"evil.test"})[0],403)
        self.assertEqual(self.post("/api/generate",data)[0],404)
        self.assertEqual(self.store.load()["batches"],[])

    def test_browser_lock_refresh_and_upload_stays_unverified(self):
        revision = self.store.load()["revision"]
        self.assertEqual(self.post("/api/lock",{"row_id":"R001","revision":revision})[0],200)
        payload = json.loads(self.request("GET","/api/table")[1])
        self.assertTrue(payload["table"]["rows"][0]["locked"])
        self.assertEqual(self.post("/api/lock",{"row_id":"R001","revision":payload["table"]["revision"],"unlock":True})[0],200)
        revision = self.store.load()["revision"]
        status,payload,_ = self.request("POST","/api/upload?name=test.png&row_id=R001&revision="+str(revision),
            png(1,2,3),{"X-Board-Token":self.token})
        self.assertEqual(status,200)
        self.assertFalse(json.loads(payload)["media"]["verified"])
        self.assertFalse(self.store.view()["rows"][0]["locked"])

    def test_path_traversal_and_media_registry_escape_rejected(self):
        self.assertNotEqual(self.request("GET","/media/../../source.txt")[0],200)
        data = self.store.load(); data["media"][0]["file"]="../outside.txt"; self.store.save(data)
        self.assertEqual(self.request("GET","/media/"+data["media"][0]["id"])[0],403)


if __name__ == "__main__":
    unittest.main()
