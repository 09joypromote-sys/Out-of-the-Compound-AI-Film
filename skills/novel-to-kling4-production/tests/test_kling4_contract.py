"""Offline boundary/provenance tests. Synthetic assets are not production review evidence."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from board_fixture import board, make_fixture, make_video, png, review_row

c = board.contract


def model(mode="all_reference", variant="standard"):
    return {"mode": mode, "max_duration": 30, "parameters": {"variant": variant, "resolution": "720p"}}


def check(specs, mode="all_reference", seconds=24, override=None):
    items, bindings = {}, []
    for n, spec in enumerate(specs):
        if isinstance(spec, str):
            spec = {"type": spec}
        kind = spec["type"]
        key = str(n)
        mime = {"voice": "audio/wav", "video": "video/mp4", "video_subject": "video/mp4"}.get(kind, "image/png")
        items[key] = {"id": key, "mime": mime, "info": {"width": 320, "height": 180, "bytes": 1024,
                      "duration": spec.get("duration", 5)}}
        binding = {"asset_id": key, "role": "voice" if kind == "voice" else "reference", "slot": "test-slot-"+key,
                   "input_type": kind, "provider_ref": "TEST_NATIVE_"+key}
        if "time" in spec: binding["time"] = spec["time"]
        if "role" in spec: binding["role"] = spec["role"]
        bindings.append(binding)
    return c.validate_inputs(override or model(mode), bindings, items.__getitem__, lambda x: x["info"], seconds)


class KlingContractTests(unittest.TestCase):
    def test_standard_integer_request_boundaries(self):
        for seconds in (3, 16, 30, 8.0):
            self.assertEqual(c.duration_errors(model(), seconds), [])
        for seconds in (2, 31, 4.5, True, None, float("nan"), float("inf")):
            self.assertTrue(c.duration_errors(model(), seconds))
        self.assertTrue(c.duration_errors(dict(model(), max_duration=10), 16))

    def test_zero_reference_and_reference_ceilings(self):
        self.assertEqual(check([]), [])
        self.assertEqual(check(["image"]*10), [])
        self.assertIn("image", " ".join(check(["image"]*11)))
        self.assertEqual(check(["subject"]*7), [])
        self.assertIn("subject", " ".join(check(["subject"]*8)))
        self.assertEqual(check(["voice"]*3), [])
        self.assertIn("voice", " ".join(check(["voice"]*4)))

    def test_total_fifteen_and_shared_video_budget(self):
        self.assertEqual(check(["image"]*10 + ["video"]*5), [])
        self.assertIn("total", " ".join(check(["image"]*10 + ["video"]*5 + ["voice"])))
        self.assertEqual(check([{"type":"video","duration":6}]*5), [])
        self.assertIn("共享", " ".join(check([{"type":"video","duration":7}]*5)))
        self.assertIn("video", " ".join(check(["video"]*5 + ["video_subject"])))
        self.assertIn("video_subject", " ".join(check(["video_subject"]*4)))
        # Three video subjects + four image subjects are seven total, not ten.
        self.assertEqual(check(["video_subject"]*3 + ["subject"]*4), [])

    def test_voice_sources_are_not_music_or_sfx(self):
        self.assertTrue(check([{"type":"voice","role":"music"}]))
        self.assertTrue(check([{"type":"voice","duration":4}]))
        self.assertTrue(check([{"type":"video_subject","duration":9}]))
        self.assertTrue(check([{"type":"video","duration":2}]))

    def test_keyframes_only_and_fractional_nodes(self):
        nodes = [{"type":"keyframe","time":t} for t in (0, 8.5, 24)]
        self.assertEqual(check(nodes, "keyframes"), [])
        for extra in ("image", "voice", "video", "subject"):
            self.assertTrue(check(nodes+[extra], "keyframes"))
        self.assertTrue(check([], "keyframes"))
        self.assertTrue(check([{"type":"keyframe","time":t} for t in (0, 10, 10)], "keyframes"))
        self.assertTrue(check([{"type":"keyframe","time":25}], "keyframes"))
        self.assertTrue(check(nodes, "all_reference"))

    def test_first_keyframe_controls_ratio(self):
        m=model("keyframes"); m["parameters"]["aspect_ratio"]="16:9"
        nodes=[{"type":"keyframe","time":0}]
        self.assertEqual(check(nodes,"keyframes",override=m), [])
        m["parameters"]["aspect_ratio"]="1:1"
        self.assertIn("比例", " ".join(check(nodes,"keyframes",override=m)))

    def test_flash_is_not_standard_and_conflicting_entry_rejected(self):
        m=model(variant="flash")
        self.assertEqual(c.duration_errors(m,20), [])
        self.assertTrue(c.duration_errors(m,21))
        m["parameters"]["resolution"]="1080p"
        self.assertIn("720p", " ".join(check([],override=m)))
        m=model("keyframes","flash")
        self.assertTrue(check([{"type":"keyframe","time":0}],override=m))
        m=model();m["parameters"]["entry"]="keyframes"
        self.assertIn("不一致", " ".join(check([],override=m)))


class KeyframeBoardTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="kling4-case-")
        self.addCleanup(self.temp.cleanup)
        self.store=make_fixture(self.temp.name)

    def keyframe_fixture(self):
        controls=[]
        for n in (1,2):
            item=self.store.import_asset(png(110+n,20,40),f'kf{n}.png',self.store.load()["revision"],global_id=f'KF00{n}')
            self.store.verify_asset(item["id"],"evidence.txt",self.store.load()["revision"])
            controls.append(item)
        data=self.store.load();row=data["rows"][0]
        data["project"]["model"]["mode"]="keyframes"
        proof=[{"character_id":"C001-V1","keyframe_ids":["KF001","KF002"],"review":self.store.evidence("evidence.txt")}]
        row["identity_provenance"]=proof
        row["assets"]=[{"asset_id":item["id"],"role":"keyframe","slot":"@图片 "+str(i+1),
                        "input_type":"keyframe","time":i*8,"selected":True} for i,item in enumerate(controls)]
        record=board.read_json(self.store.safe("production-record.json"))
        for item in controls:
            record["assets"].append({"id":item["global_id"],"kind":"control","file":item["file"],"sha256":item["sha256"],"status":"verified"})
        task=record["tasks"][0]
        task.update(entry="keyframes",identity_provenance=proof,
            references=[{"asset_ids":[item["global_id"]],"file":item["file"],"sha256":item["sha256"],
                         "input_type":"keyframe","time":i*8,"uploaded":False,"receipt":""} for i,item in enumerate(controls)])
        record["shots"][0]["input_contract"]=c.task_context(task)
        self.store.safe("production-record.json").write_text(json.dumps(record),encoding='utf-8')
        self.store.save(data);review_row(self.store,"R001")
        return controls,record

    def isolated_record(self, record):
        r=copy.deepcopy(record)
        for key in ("sources","expected_source_order","shots","sequence","tasks"):r[key]=r[key][:1]
        r["cuts"]=[];r["assets"]=[a for a in r["assets"] if a["status"]=="verified"]
        return r

    def test_keyframes_lock_without_extra_identity_upload_and_ledger_ready(self):
        controls,record=self.keyframe_fixture()
        data=self.store.load();row=data["rows"][0]
        self.assertEqual(self.store.row_errors(data,row), [])
        self.store.browser_lock("R001",data["revision"])
        self.assertTrue(self.store.view()["rows"][0]["locked"])
        r=self.isolated_record(record)
        result=board.records.validate(r,"ready",self.store.root,True)
        self.assertTrue(result["ok"],result["errors"])
        self.assertNotIn("C001-V1",{a for x in r["tasks"][0]["references"] for a in x["asset_ids"]})

    def test_keyframe_receipt_accepts_reuse_but_requires_evidence(self):
        _,record=self.keyframe_fixture();r=self.isolated_record(record)
        r["tasks"][0]["status"]="submitted"
        for ref in r["tasks"][0]["references"]:
            ref.update(binding_status="reused",receipt="evidence.txt")
        self.assertTrue(board.records.validate(r,"ready",self.store.root,True)["ok"])
        r["tasks"][0]["references"][0]["receipt"]=""
        self.assertIn("upload_evidence",{e["code"] for e in board.records.validate(r,"ready",self.store.root,True)["errors"]})

    def test_upload_and_reuse_receipts_do_not_expire_design_approval(self):
        data=self.store.load();row=data["rows"][0]
        self.store.browser_lock("R001",data["revision"])
        original=self.store.fingerprint(data,row)
        record=board.read_json(self.store.safe("production-record.json"))
        record["tasks"][0]["status"]="submitted"
        for ref in record["tasks"][0]["references"]:
            ref.update(binding_status="reused",receipt="evidence.txt")
        self.store.safe("production-record.json").write_text(json.dumps(record),encoding='utf-8')
        data=self.store.load();row=data["rows"][0]
        self.assertEqual(self.store.fingerprint(data,row),original)
        self.assertTrue(self.store.view()["rows"][0]["locked"])
        # Actual source/design changes still expire it.
        record["tasks"][0]["references"][0]["sha256"]="0"*64
        self.store.safe("production-record.json").write_text(json.dumps(record),encoding='utf-8')
        self.assertFalse(self.store.view()["rows"][0]["locked"])

    def test_identity_bytes_review_and_nodes_invalidate_approval(self):
        _,record=self.keyframe_fixture()
        data=self.store.load();self.store.browser_lock("R001",data["revision"])
        source=next(x for x in data["media"] if x.get("global_id")=="C001-V1")
        self.store.safe(source["file"]).write_bytes(png(1,1,1))
        self.assertFalse(self.store.view()["rows"][0]["locked"])
        r=self.isolated_record(record)
        r["tasks"][0]["references"][0]["time"]=.5
        self.assertIn("SH01",board.records.stale_shots(r))
        self.assertFalse(board.records.validate(r,"ready",self.store.root,True)["ok"])

    def test_four_speakers_in_twenty_two_seconds_are_not_blocked(self):
        new=[]
        for n in (2,3,4):
            item=self.store.import_asset(png(30+n,40+n,50+n),f'c{n}.png',self.store.load()["revision"],global_id=f'C00{n}-V1')
            self.store.verify_asset(item["id"],"evidence.txt",self.store.load()["revision"]);new.append(item)
        data=self.store.load();row=data["rows"][0];record=board.read_json(self.store.safe("production-record.json"))
        for n,item in enumerate(new,3):
            aid=item["global_id"]
            row["assets"].append({"asset_id":item["id"],"role":"identity","slot":"@图片 "+str(n),"selected":True})
            row["visible_characters"].append(aid)
            record["assets"].append({"id":aid,"kind":"character","file":item["file"],"sha256":item["sha256"],"status":"verified"})
            # Fixtures share the reference list; this is intentional and covers both planned tasks.
            record["tasks"][0]["references"].append({"asset_ids":[aid],"file":item["file"],"sha256":item["sha256"],"uploaded":False,"receipt":""})
        record["shots"][0]["visible_characters"]=row["visible_characters"][:]
        row["duration"]={"seconds":22,"stages":[{"start":0,"end":22,"description":"四人按序完整对白"}]}
        row["dialogue"]='林岚：“昨晚。”周岩：“明白。”陈叔：“车到了。”许安：“走吧。”'
        self.store.safe("production-record.json").write_text(json.dumps(record),encoding='utf-8');self.store.save(data)
        review_row(self.store,"R001")
        data=self.store.load();self.assertEqual(self.store.row_errors(data,data["rows"][0]), [])

    def test_sixteen_second_result_can_be_adopted_fractionally(self):
        data=self.store.load();data["rows"][0]["duration"]={"seconds":16,"stages":[{"start":0,"end":16}]}
        self.store.save(data);review_row(self.store,"R001")
        video=Path(self.temp.name)/"offline-16s.mp4";make_video(video,16)
        self.store.browser_lock("R001",self.store.load()["revision"])
        batch=self.store.prepare_batch(["R001"],"生成当前批次R001","evidence.txt",self.store.load()["revision"])
        self.store.claim(batch["id"],"R001",self.store.load()["revision"])
        self.store.record_result({"batch_id":batch["id"],"row_id":"R001","provider_task_id":"OFFLINE_16SEC",
                                 "status":"downloaded","file":str(video)},self.store.load()["revision"])
        row=self.store.load()["rows"][0]
        adopted=self.store.adopt("R001",row["results"][0]["id"],1,378,"evidence.txt",self.store.load()["revision"])
        self.assertGreater(adopted["duration"],15)
        self.assertNotEqual(adopted["duration"],int(adopted["duration"]))
