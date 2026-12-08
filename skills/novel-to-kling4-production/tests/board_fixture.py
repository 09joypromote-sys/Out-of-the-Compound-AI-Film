"""Offline synthetic board fixtures. No platform credentials or API requests."""
import argparse
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import zlib

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("shot_board", ROOT / "scripts/shot_table.py")
board = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(board)


def png(red, green, blue):
    def chunk(kind, value):
        return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(bytes([0, red, green, blue]))) + chunk(b"IEND", b""))


def offline_prompt(row):
    """Synthetic semantic case, not a production model/template compiler."""
    stages = "；".join(str(s["start"]) + "—" + str(s["end"]) + "秒：" + s["description"]
                       for s in row["duration"]["stages"])
    return (
        "离线软件测试文本；非官方模板，非可提交的实际影视提示词，不生成视频。\n"
        "实际选用@图片  1绑定C001-V1测试identity，PNG仅1×1不透明RGB(65,100,165)；"
        "@图片  2绑定L001-V1测试scene，PNG仅1×1不透明RGB(190,160,80)。"
        "它们均无人物、服装、桌子、窗户、透视或光源，只检验引用绑定，不能锁定真实身份或空间。"
        "以下表演、桌旁与窗光均是文字方案，未获得这些图片的视觉支持。候选视频/音色未选用，不引用、不继承动作、音轨或声线；S1只是内部说话人记录。\n"
        "故事：" + row["story"] + "\n导演时间预算：" + str(row["duration"]["seconds"]) + "秒；" + stages +
        "。各阶段里的声音、动作与摄影机响应并行规划，不承诺模型精确切点。\n"
        "景别：" + row["framing"] + "；末镜的侧脸是朝向而非景别，保持文字指定的末镜景别。\n"
        "画面：" + row["picture"] + "全程保持同一桌旁；画外听者全程不入镜。无实测坐标／已确认站位声明。\n"
        "摄影机：" + row["camera"] + "；固定只指开场建立；下移跟随实际手部动作，归位后再抬眼。\n"
        "人物动作：" + row["action"] + "。涉及放文件时须桌面承托成立后才松手；不提前出现结果，不重复开场。\n"
        "微表情：" + row["expression"] + "，保持轻微，随抬眼与回应自然发生，不夸张。\n"
        "文字光线与质感方案：" + row["light"] + "；两镜保持同一世界光源，不声称从色块观察得到。\n"
        "声景：" + row["sound"] + "；纸张轻响对应文件触桌，袖口摩擦对应松手和回收，轻微呼吸对应抬眼及台词间隙；不同时预响。没有已生成或已听审音轨声明。\n"
        "语言及后期用途：" + row["dialogue"] + "\n"
        "S1只说上述逐字台词，不截字、不改归属；旁白无。画面生成文字无，后期字幕逐字采用已列文案，由后期加入。\n"
        "资产说明：" + row["asset_info"] + "\n"
        "这只是字段综合与真实文件绑定的离线案例，不证明人物、空间、动作、口型、声音或成片通过。"
    )


def make_fixture(project, test_only=False):
    store = board.Store(project)
    store.init("离线测试镜头表（不是实际影视作品）")
    store.safe("evidence.txt").write_text("离线模拟证据：测试断言与人工验收分开，不是真实人物／场景／生成授权。\n", encoding="utf-8")
    store.safe("source.txt").write_text("测试：人物把文件放在桌上。随后抬头回应。\n", encoding="utf-8")
    portrait = store.import_asset(png(65, 100, 165), "synthetic-character.png", store.load()["revision"], global_id="C001-V1")
    scene = store.import_asset(png(190, 160, 80), "synthetic-scene.png", store.load()["revision"], global_id="L001-V1")
    for item in (portrait, scene):
        store.verify_asset(item["id"], "evidence.txt", store.load()["revision"])
    data = store.load()
    data["project"].update(test_only=test_only, scene_mode="user_scene", scene_mode_evidence="evidence.txt",
        model={"id": "OFFLINE_TEST_ONLY", "provider": "offline-fixture", "mode": "reference",
               "max_duration": 30, "parameters": {"resolution": "720P"},
               "selection_evidence": "evidence.txt", "capability_evidence": "evidence.txt",
               "official_docs": [{"url": "https://example.test/mock-official-guide", "checked_at": "2026-10-06", "kind": "guide", "mock": True}]})
    rows = []
    for index in (1, 2):
        row = board.empty_row("R00" + str(index))
        row.update(story="测试人物把文件放在桌上。" if index == 1 else "测试人物抬头回应。",
            duration={"seconds": 8, "stages": [{"start": 0, "end": 3, "description": "放文件／抬头"},
                                               {"start": 3, "end": 8, "description": "说完整台词并看向画外听者"}]},
            framing="固定中近景→手部特写→中近景", picture="测试人物在同一张桌旁，画外听者不入镜。",
            camera="固定建立→动作时下移跟手→回到人物侧脸", action="放下文件→手松开→抬眼",
            expression="眉头轻皱后恢复平静", light="白天左侧窗光，真实生活化材质",
            sound="纸张轻响→袖口摩擦→轻微呼吸", dialogue="S1：文件在这里。\n旁白：无。\n后期字幕：文件在这里。",
            asset_info="C001-V1与L001-V1仅为程序门禁模拟ID；两张实际PNG都是1×1色块，不是人物或场景实图，不能约束身份、桌窗布局或窗光。",
            assets=[{"asset_id": portrait["id"], "role": "identity", "slot": "@图片  1", "selected": True},
                    {"asset_id": scene["id"], "role": "scene", "slot": "@图片  2", "selected": True}],
            prompt="",
            visible_characters=["C001-V1"], mapping={"task_id": "T00" + str(index), "shot_ids": ["SH0" + str(index)]},
            space_group="G001", entry_state="人物已在桌旁", exit_state="手已松开文件，看向画外听者",
            readiness={k: "evidence.txt" for k in ("timing_evidence","content_evidence","scene_evidence","staging_evidence")})
        if index == 1:
            row["duration"]["stages"][0]["description"] = "文件触桌→承托成立→松手→抬眼；固定中近景→下移跟手部特写→回侧脸中近景"
        else:
            row["action"] = "抬眼→看向画外听者→回应"
            row["framing"] = "固定中近景→侧脸近景"
            row["camera"] = "固定建立→保持视线→切侧脸近景"
            row["sound"] = "衣袖轻微摩擦→轻微呼吸；无新的文件触桌纸声"
            row["duration"]["stages"][0]["description"] = "承接前条抬眼状态继续看向画外听者，不再放文件或重新抬头"
        row["prompt"] = offline_prompt(row)
        rows.append(row)
    rows[1]["dependencies"] = [{"row_id": "R001", "adoption_fingerprint": "pending"}]
    data["rows"] = rows
    store.save(data)
    assets = [{"id": m["global_id"], "kind": "character" if m["global_id"].startswith("C") else "scene",
               "file": m["file"], "sha256": m["sha256"], "status": "verified"} for m in (portrait, scene)]
    assets.append({"id": "P-FUTURE", "kind": "control", "file": "future.png", "sha256": "", "status": "pending"})
    references = [{"asset_ids": [a["id"]], "file": a["file"], "sha256": a["sha256"], "uploaded": False, "receipt": ""}
                  for a in assets[:2]]
    record = {"version": 1, "source_kind": "novel", "expected_source_order": ["E01","E02"],
        "sources": [{"id": "E0"+str(i), "evidence": "source.txt", "facts": rows[i-1]["story"]} for i in (1,2)],
        "additions": [], "assets": assets,
        "shots": [{"id": "SH0"+str(i), "source_ids": ["E0"+str(i)], "purpose": "测试阶段",
                   "scene_version": "L001-V1", "visible_characters": ["C001-V1"],
                   "entry_state": {"action": "桌旁"}, "exit_state": {"action": "放下文件抬眼"},
                   "task_id": "T00"+str(i), "depends_on": []} for i in (1,2)],
        "sequence": ["SH01","SH02"], "cuts": [{"from":"SH01","to":"SH02","join":"action","reason":"继承行动"}],
        "tasks": [{"id":"T00"+str(i), "provider":"offline-fixture", "status":"prepared",
                   "requested_resolution":"720P", "supported_resolutions":["720P"], "references": references} for i in (1,2)],
        "reviews": []}
    store.safe("production-record.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    review_row(store, "R001")
    review_row(store, "R002")
    return store


def review_row(store, identifier):
    data = store.load()
    row = store.row(data, identifier)
    review = {"row_id": identifier, "inputs": store.input_fingerprint(data, row), "prompt": board.digest(row["prompt"]),
              "evidence_file": "evidence.txt", "inspected_assets": [x["asset_id"] for x in row["assets"] if x.get("selected", True)],
              "inspected_source_panels": list({p["asset_id"] for p in row.get("source_panels", [])}),
              "coverage": [{"column": i, "treatment": "post" if i == 10 else "prompt",
                            "note": "离线模拟核验第"+str(i)+"列；真实生产须实际检查具体落点。"} for i in range(1,13)]}
    store.review_prompt(review, data["revision"])
    return review


def make_comic_fixture(project, test_only=True):
    """Synthetic source panels; not an actual manga or identity/space review."""
    store = make_fixture(project,test_only)
    data = store.load()
    record = board.read_json(store.safe("production-record.json"))
    record["source_kind"] = "comic"
    record["shots"][1]["task_id"] = "T001"
    added = dict(record["shots"][1],id="SH03",task_id="T002",source_ids=[],addition_id="A001")
    record["shots"].append(added); record["sequence"].append("SH03")
    record["cuts"].append({"from":"SH02","to":"SH03","join":"action","reason":"测试新增反应"})
    record["additions"] = [{"id":"A001","source_ids":["E02"],"category":"reaction",
        "trigger":"测试原格完成","value":"测试反应","entry_state":"桌旁","exit_state":"回应",
        "connection":"接原格","impact":"仅离线模拟，无剧情变更声明"}]
    data["rows"][0].update(story="",story_format="comic",source_panels=[],
        mapping={"task_id":"T001","shot_ids":["SH01","SH02"]})
    data["rows"][1].update(story="影视化补全：离线测试反应，无原漫画格。",
        story_format="addition",source_panels=[],mapping={"task_id":"T002","shot_ids":["SH03"]})
    store.save(data)
    store.safe("production-record.json").write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding="utf-8")
    for index,color in enumerate(((20,30,40),(80,90,100)),start=1):
        item = store.import_source_panel(png(*color),"offline-panel-"+str(index)+".png",
            store.load()["revision"],"R001","E0"+str(index),"10",str(index),"本行完整原格阶段")
        store.verify_asset(item["id"],"evidence.txt",store.load()["revision"])
    # These fields identify synthetic sources; no real characters/content inferred.
    store.update({"rows":[{"id":"R001","prompt":"离线来源关联测试，非官方模型提示词：按页10格1→格2读取实际测试图片；两图都是1×1色块，只检验有序绑定，不证明漫画内容、人物或场景。无额外模型引用。"}]},store.load()["revision"])
    review_row(store,"R001"); review_row(store,"R002")
    return store


def make_video(path, duration=2):
    subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=size=320x180:rate=24",
                    "-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t",str(duration),
                    "-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-shortest",str(path)],
                   check=True, capture_output=True, timeout=30)


def add_playback_examples(store):
    video_path = store.safe("synthetic-playback.mp4")
    make_video(video_path)
    audio_path = store.safe("synthetic-playback.wav")
    subprocess.run(["ffmpeg","-v","error","-i",str(video_path),"-vn",str(audio_path)],
                   check=True,capture_output=True,timeout=30)
    video = store.import_asset(video_path.read_bytes(), video_path.name, store.load()["revision"])
    audio = store.import_asset(audio_path.read_bytes(), audio_path.name, store.load()["revision"])
    data = store.load()
    row = data["rows"][0]
    row["assets"].extend([{"asset_id":video["id"],"role":"reference","slot":"","selected":False},
                          {"asset_id":audio["id"],"role":"voice","slot":"","selected":False}])
    row["prompt_review"] = {}
    store.save(data)
    review_row(store,"R001")
    data = store.load(); row = data["rows"][0]
    row["results"].append({"id":"OFFLINE_PLAYBACK_SAMPLE","kind":"pilot",
        "provider_task_id":"NONE_OFFLINE_SAMPLE_NOT_GENERATED","asset_id":video["id"],
        "fingerprint":store.fingerprint(data,row),"status":"offline_playback_sample",
        "measured":board.probe_video(video_path),"at":board.now()})
    store.save(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", type=Path, required=True)
    args = parser.parse_args()
    demo = make_fixture(args.demo, test_only=True)
    add_playback_examples(demo)
    print(json.dumps({"project": str(demo.root), "note": "纯离线模拟示例，不含真实生成任务；R001可锁，R002待真实尾帧。"}, ensure_ascii=False))
