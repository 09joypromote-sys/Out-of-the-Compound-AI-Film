"""Local production board. Standard library only; never calls a model provider.

Fingerprints bind approvals to inputs, not to an assertion of artistic quality.
Semantic/media review evidence must be supplied by an operator who performed it.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

COLUMNS = [
    ("story", "切分故事／原漫画格"), ("duration", "镜头时间"), ("framing", "镜头景别"),
    ("picture", "画面描述"), ("camera", "运镜"), ("action", "人物动作"),
    ("expression", "人物微表情"), ("light", "光线与质感"), ("sound", "音效与声景"),
    ("dialogue", "台词／旁白／后期字幕"), ("asset_info", "资产信息"),
    ("assets", "实际资产"), ("prompt", "视频提示词"), ("lock", "锁定"), ("results", "生成结果"),
]
DESIGN_KEYS = [k for k, _ in COLUMNS[:13]]
ROW_KEYS = set(DESIGN_KEYS + ["id", "mapping", "visible_characters", "space_group",
                            "entry_state", "exit_state", "dependencies", "readiness",
                            "story_format", "source_panels", "identity_provenance", "grouping"])
MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".webp": "image/webp", ".gif": "image/gif", ".mp4": "video/mp4",
               ".webm": "video/webm", ".wav": "audio/wav", ".mp3": "audio/mpeg",
               ".m4a": "audio/mp4", ".ogg": "audio/ogg"}
ACTIVE = {"submitting", "submitted", "unknown", "running"}
HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("board_records", HERE / "production_record.py")
records = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(records)



_contract_spec = importlib.util.spec_from_file_location("kling4_contract", Path(__file__).resolve().parent / "kling4_contract.py")
contract = importlib.util.module_from_spec(_contract_spec)
_contract_spec.loader.exec_module(contract)


class BoardError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def empty_row(identifier):
    row = {key: "" for key in DESIGN_KEYS}
    row.update(id=identifier, duration={"seconds": None, "stages": []}, assets=[],
               story_format="text", source_panels=[],
               visible_characters=[], mapping={"shot_ids": [], "task_id": ""},
               space_group="", entry_state="", exit_state="", dependencies=[],
               readiness={}, identity_provenance=[], prompt_review={}, lock=None, results=[], adoption=None)
    return row


def initial_table(name):
    return {"version": 1, "revision": 0,
            "project": {"name": name, "model": {'requested_model': 'Kling 4.0', 'id': '', 'provider': '', 'mode': 'all_reference', 'max_duration': 30, 'allowed_durations': [3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30], 'parameters': {'entry': 'all_reference', 'variant': 'standard', 'aspect_ratio': '16:9'}}, "scene_mode": "",
                        "scene_mode_evidence": "", "record_file": "production-record.json",
                        "test_only": False},
            "rows": [], "media": [], "pilot_grants": [], "batches": []}


class Store:
    def __init__(self, project):
        self.root = Path(project).resolve()
        self.path = self.root / "shot-table.json"
        self.mutex = threading.RLock()

    def safe(self, relative):
        if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
            raise BoardError("必须使用项目内相对文件路径")
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise BoardError("文件超出项目目录", 403)
        return path

    def evidence(self, relative):
        path = self.safe(relative)
        if not path.is_file() or not path.stat().st_size:
            raise BoardError("验收／授权证据文件缺失或为空: " + relative)
        return {"file": relative, "sha256": file_hash(path)}

    def check_evidence(self, item):
        try:
            return self.evidence(item["file"]) == item
        except (KeyError, OSError, BoardError, TypeError):
            return False

    @contextmanager
    def guard(self):
        with self.mutex:
            self.root.mkdir(parents=True, exist_ok=True)
            with (self.root / ".shot-table.lock").open("a+b") as handle:
                handle.seek(0, 2)
                if handle.tell() == 0:
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    handle.seek(0)
                    if os.name == "nt":
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle, fcntl.LOCK_UN)

    def load(self):
        data = read_json(self.path)
        if data.get("version") != 1 or type(data.get("revision")) is not int:
            raise BoardError("不支持的表格版本／修订号")
        for key in ("rows", "media", "batches", "pilot_grants"):
            if not isinstance(data.get(key), list):
                raise BoardError("缺少列表: " + key)
            ids = [x.get("id") for x in data[key] if isinstance(x, dict)]
            if len(ids) != len(data[key]) or any(not x for x in ids) or len(ids) != len(set(ids)):
                raise BoardError("无效或重复ID: " + key)
        validate_shape(data)
        return data

    def save(self, data):
        data["revision"] += 1
        encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.root,
                                         prefix=".board-", suffix=".tmp", delete=False) as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
            temp = Path(handle.name)
        try:
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)

    def init(self, name):
        with self.guard():
            if self.path.exists():
                raise BoardError("表格已经存在，不覆盖")
            self.save(initial_table(name))

    def row(self, data, identifier):
        for row in data["rows"]:
            if row["id"] == identifier:
                return row
        raise BoardError("未知行: " + str(identifier), 404)

    def media(self, data, identifier):
        for item in data["media"]:
            if item["id"] == identifier:
                return item
        raise BoardError("未知媒体: " + str(identifier), 404)

    def media_state(self, data, binding):
        item = self.media(data, binding["asset_id"])
        path = self.safe(item["file"])
        actual = file_hash(path) if path.is_file() else "missing"
        return {"binding": binding, "file": item["file"], "sha256": item["sha256"],
                "actual_sha256": actual, "mime": item["mime"], "global_id": item.get("global_id", "")}

    def inputs(self, data, row):
        columns = {key: row.get(key) for key in DESIGN_KEYS[:12]}
        if row.get("story_format", "text") != "text" or row.get("source_panels"):
            panels = []
            for panel in row.get("source_panels", []):
                try:
                    panels.append({"panel": panel, "media": self.media_state(data, panel)})
                except (BoardError, KeyError, OSError, TypeError) as exc:
                    panels.append({"panel": panel, "error": str(exc)})
            columns["story"] = {"format": row.get("story_format", "text"),
                                "note": row.get("story", ""), "panels": panels}
        media = []
        for binding in row.get("assets", []):
            try:
                media.append(self.media_state(data, binding))
            except (BoardError, KeyError, OSError, TypeError) as exc:
                media.append({"binding": binding, "error": str(exc)})
        inherited = []
        for dep in row.get("dependencies", []):
            try:
                parent = self.row(data, dep["row_id"])
                adoption = parent.get("adoption")
                actual = self.media_state(data, {"asset_id": adoption["exit_asset_id"]}) if adoption else None
                inherited.append({"dependency": dep, "adoption": adoption, "actual": actual,
                                  "parent_design": {k: parent.get(k) for k in ROW_KEYS
                                                     if k not in {"story_format", "source_panels", "grouping"} or k in parent},
                                  "parent_prompt_review": parent.get("prompt_review")})
            except (BoardError, KeyError, OSError, TypeError) as exc:
                inherited.append({"dependency": dep, "error": str(exc)})
        evidence_states = {}
        paths = list(row.get("readiness", {}).values()) + [
            data["project"].get("scene_mode_evidence", ""),
            data["project"].get("model", {}).get("selection_evidence", ""),
            data["project"].get("model", {}).get("capability_evidence", "")]
        for relative in paths:
            try:
                evidence_states[str(relative)] = self.evidence(relative)
            except (BoardError, OSError):
                evidence_states[str(relative)] = "missing"
        scope = {}
        try:
            ledger = read_json(self.safe(data["project"]["record_file"]))
            scope["shots"] = [{k: v for k, v in s.items() if k not in ("take", "status", "depends_on")}
                              for s in ledger["shots"] if s["id"] in row.get("mapping", {}).get("shot_ids", [])]
            scope["tasks"] = [{k: v for k, v in t.items() if k not in ("status", "output", "references")}
                              for t in ledger["tasks"] if t["id"] == row.get("mapping", {}).get("task_id")]
            scope["references"] = [[{k: v for k, v in ref.items() if k not in ("uploaded", "binding_status", "receipt")}
                                    for ref in t.get("references", [])]
                                   for t in ledger["tasks"] if t["id"] == row.get("mapping", {}).get("task_id")]
            source_ids = {sid for s in scope["shots"] for sid in s.get("source_ids", [])}
            scope["sources"] = []
            for source in ledger["sources"]:
                if source["id"] in source_ids:
                    checked = copy.deepcopy(source)
                    try:
                        checked["actual_evidence"] = self.evidence(source["evidence"])
                    except (OSError, BoardError):
                        checked["actual_evidence"] = "missing"
                    scope["sources"].append(checked)
        except (OSError, BoardError, KeyError, ValueError):
            scope["error"] = "source ledger pending"
        identity_sources = []
        for proof in row.get("identity_provenance", []):
            for item in data["media"]:
                if item.get("global_id") == proof.get("character_id"):
                    try:
                        identity_sources.append(self.media_state(data, {"asset_id": item["id"]}))
                    except (BoardError, OSError, KeyError):
                        identity_sources.append({"id": item["id"], "actual_sha256": "missing"})
            try:
                evidence_states["identity:" + str(proof.get("character_id"))] = self.evidence(proof.get("review", {}).get("file", ""))
            except (BoardError, OSError, TypeError):
                evidence_states["identity:" + str(proof.get("character_id"))] = "missing"
        inputs = {"identity_provenance": row.get("identity_provenance", []), "identity_sources": identity_sources,
                "columns_1_to_12": columns, "actual_assets": media, "evidence": evidence_states, "source_scope": scope,
                "model": data["project"].get("model"), "scene_mode": data["project"].get("scene_mode"),
                "mapping": row.get("mapping"), "visible_characters": row.get("visible_characters"),
                "space_group": row.get("space_group"), "entry_state": row.get("entry_state"),
                "exit_state": row.get("exit_state"), "readiness": row.get("readiness"), "inherited": inherited}
        # Preserve existing approval hashes when loading pre-grouping projects.
        if "grouping" in row:
            inputs["grouping"] = copy.deepcopy(row["grouping"])
        return inputs

    def input_fingerprint(self, data, row):
        return digest(self.inputs(data, row))

    def fingerprint(self, data, row):
        return digest({"inputs": self.inputs(data, row), "prompt": row.get("prompt"),
                       "prompt_review": row.get("prompt_review")})

    def plan_errors(self, data):
        try:
            path = self.safe(data["project"]["record_file"])
            ledger = read_json(path)
            result = records.validate(ledger, phase="plan", base=path.parent, verify_files=True)
            errors = [] if result["ok"] else ["完整来源账本: " + str(x) for x in result["errors"]]
            mapped = [sid for row in data["rows"] for sid in row.get("mapping", {}).get("shot_ids", [])]
            if mapped != ledger.get("sequence"):
                errors.append("表格行与完整镜头阶段顺序不一致／遗漏／重复")
            return errors
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return ["完整来源账本待准备: " + str(exc)]

    def row_errors(self, data, row, pilot=False):
        errors = []
        for key in DESIGN_KEYS[:11]:
            if key == "story" and row.get("story_format") == "comic" and row.get("source_panels"):
                continue
            if key != "duration" and (not isinstance(row.get(key), str) or not row[key].strip()):
                errors.append("未填写: " + dict(COLUMNS)[key])
        for panel in row.get("source_panels", []):
            try:
                item = self.media(data, panel["asset_id"])
                if not item["mime"].startswith("image/"):
                    raise BoardError("漫画格必须是实际图片")
                if file_hash(self.safe(item["file"])) != item["sha256"]:
                    raise BoardError("原漫画格文件缺失或哈希变化")
                if not item.get("verified") or not self.check_evidence(item.get("review", {})):
                    raise BoardError("原漫画格裁切／来源尚未核验")
                if not all(panel.get(k, "").strip() for k in ("source_id", "page", "panel")):
                    raise BoardError("漫画格缺来源ID、页码或格号")
                repeated = sum(any(p.get("source_id") == panel["source_id"] for p in r.get("source_panels", []))
                               for r in data["rows"])
                if repeated > 1 and not panel.get("stage", "").strip():
                    raise BoardError("同一漫画格展开多行时须注明本行呈现阶段")
            except (BoardError, OSError, KeyError, TypeError) as exc:
                errors.append("第一列漫画来源待准备: " + str(exc))
        if row.get("story_format") == "comic" and not row.get("source_panels"):
            errors.append("第一列缺实际漫画格图片；文字概括不能替代原格")
        model = data["project"].get("model", {})
        if not all(model.get(k) for k in ("id", "provider", "mode", "selection_evidence", "capability_evidence")):
            errors.append("模型、入口或选择／能力证据待核验")
        for key in ("selection_evidence", "capability_evidence"):
            try:
                self.evidence(model.get(key, ""))
            except (BoardError, OSError):
                errors.append("模型证据待准备: " + key)
        maximum = model.get("max_duration")
        if not positive(maximum):
            errors.append("模型时长上限未核验")
        duration = row.get("duration", {})
        seconds = duration.get("seconds") if isinstance(duration, dict) else None
        errors.extend(contract.duration_errors(model, seconds))
        stages = duration.get("stages", []) if isinstance(duration, dict) else []
        cursor = 0
        if not stages:
            errors.append("缺少内部阶段时间")
        for stage in stages:
            start, end = stage.get("start"), stage.get("end")
            if (type(start) not in (int, float) or not math.isfinite(start) or not positive(end)
                    or start < cursor or end <= start or not positive(seconds) or end > seconds):
                errors.append("阶段时间无效、重叠或超出任务预算")
                break
            cursor = end
        readiness = row.get("readiness", {})
        needed = ["timing_evidence", "content_evidence"] if pilot else [
            "timing_evidence", "content_evidence", "scene_evidence", "staging_evidence"]
        for key in needed:
            try:
                self.evidence(readiness.get(key, ""))
            except (BoardError, OSError):
                errors.append("缺少核验记录: " + key)
        if not row.get("entry_state") or not row.get("exit_state") or not row.get("space_group"):
            errors.append("进入／离开状态或空间组待设计")
        if data["project"].get("scene_mode") not in ("user_scene", "pilot_video"):
            errors.append("尚未选择场景准备模式")
        try:
            self.evidence(data["project"].get("scene_mode_evidence", ""))
        except (BoardError, OSError):
            errors.append("缺少场景模式选择证据")
        docs = model.get("official_docs", [])
        if not docs or any(not x.get("url", "").startswith("https://") or
                           not x.get("checked_at") or x.get("kind") not in ("template", "guide") for x in docs):
            errors.append("缺少已核验的官方模板／指南记录")
        selected = [x for x in row.get("assets", []) if x.get("selected", True)]
        identities, slots, counts = set(), set(), {}
        for binding in selected:
            try:
                item = self.media(data, binding["asset_id"])
                state = self.media_state(data, binding)
                if state["actual_sha256"] != item["sha256"]:
                    errors.append("资产文件缺失或哈希变化: " + item["id"])
                if not item.get("verified") or not self.check_evidence(item.get("review", {})):
                    errors.append("资产尚未实际验收: " + item["id"])
                if not binding.get("role") or not binding.get("slot"):
                    errors.append("缺少实际输入用途／槽位: " + item["id"])
                if binding.get("slot") in slots:
                    errors.append("输入槽位重复: " + binding["slot"])
                slots.add(binding.get("slot"))
                kind = item["mime"].split("/")[0]
                counts[kind] = counts.get(kind, 0) + 1
                if binding.get("role") == "identity":
                    identities.add(item.get("global_id"))
            except (BoardError, OSError, KeyError, TypeError) as exc:
                errors.append("无效资产引用: " + str(exc))
        errors.extend(contract.validate_inputs(model, selected, lambda aid: self.media(data, aid),
                      lambda item: contract.probe(self.safe(item["file"])), seconds))
        if contract.entry(model) == "keyframes":
            registry = {}
            for item in data["media"]:
                if item.get("global_id"):
                    registry[item["global_id"]] = dict(item, kind="character" if item["global_id"] in row.get("visible_characters", []) else "control",
                                                     status="verified" if item.get("verified") else "pending")
            keys = {self.media(data, x["asset_id"]).get("global_id") or x["asset_id"]
                    for x in selected if contract.input_type(x, self.media(data, x["asset_id"])) == "keyframe"}
            errors.extend(contract.identity_errors(row.get("identity_provenance", []), row.get("visible_characters", []),
                                                   registry, keys, self.check_evidence))
            for character in row.get("visible_characters", []):
                source = registry.get(character, {})
                try:
                    if file_hash(self.safe(source["file"])) != source["sha256"] or not self.check_evidence(source.get("review", {})):
                        errors.append("关键帧原始身份来源／核验已变化: " + character)
                except (KeyError, OSError, BoardError):
                    errors.append("关键帧原始身份来源缺失: " + character)
        elif not set(row.get("visible_characters", [])).issubset(identities):
            errors.append("缺少对应原始人物身份资产")
        for dep in row.get("dependencies", []):
            try:
                parent = self.row(data, dep["row_id"])
                if parent["id"] == row["id"]:
                    raise BoardError("行不能依赖自身")
                adopted = parent.get("adoption")
                if not adopted or adopted.get("fingerprint") != dep.get("adoption_fingerprint"):
                    raise BoardError("前条实际采用状态未取得或已变化")
                if adopted.get("row_fingerprint") != self.fingerprint(data, parent):
                    raise BoardError("前条采用方案已经修改，后续承接失效")
                if not self.check_evidence(adopted["review"]):
                    raise BoardError("前条原速验收证据失效")
                result = next(x for x in parent["results"] if x["id"] == adopted["result_id"])
                out = self.media_state(data, {"asset_id": result["asset_id"]})
                if out["actual_sha256"] != out["sha256"]:
                    raise BoardError("前条视频文件变化")
                tail = self.media_state(data, {"asset_id": adopted["exit_asset_id"]})
                if tail["actual_sha256"] != adopted["exit_frame_sha256"]:
                    raise BoardError("实际采用尾帧文件变化")
                if not any(x["asset_id"] == adopted["exit_asset_id"] and x.get("role") == "exit_frame" for x in selected):
                    raise BoardError("真实尾帧尚未补入本行实际输入")
            except (BoardError, KeyError, StopIteration, OSError) as exc:
                errors.append("承接待准备: " + str(exc))
        review = row.get("prompt_review", {})
        if not row.get("prompt", "").strip():
            errors.append("提示词未完成")
        if review.get("inputs") != self.input_fingerprint(data, row) or review.get("prompt") != digest(row.get("prompt")):
            errors.append("提示词尚未综合当前1—12列核验／已过期")
        if not self.check_evidence(review.get("evidence", {})):
            errors.append("提示词核验记录缺失或变化")
        try:
            path = self.safe(data["project"]["record_file"])
            ledger = read_json(path)
            shots = {s["id"]: s for s in ledger.get("shots", [])}
            task = next(t for t in ledger.get("tasks", []) if t["id"] == row["mapping"]["task_id"])
            mapped = row["mapping"]["shot_ids"]
            if not mapped or any(s not in shots for s in mapped):
                raise BoardError("缺少镜头／原格映射")
            if any(shots[s].get("task_id") != task["id"] for s in mapped):
                raise BoardError("行映射的镜头不属于本行生成任务")
            source_ids = []
            for sid in mapped:
                for source_id in shots[sid].get("source_ids", []):
                    if not source_ids or source_ids[-1] != source_id:
                        source_ids.append(source_id)
            if row.get("story_format") == "comic":
                if ledger.get("source_kind") != "comic":
                    raise BoardError("漫画输入格式与来源账本不一致")
                if [p["source_id"] for p in row.get("source_panels", [])] != source_ids:
                    raise BoardError("第一列漫画格与本行来源映射遗漏／乱序／重复")
                if any(shots[s].get("addition_id") for s in mapped) and not row.get("story", "").strip():
                    raise BoardError("混合任务须在第一列文字说明影视化补全，不冒充原格")
            elif row.get("story_format") == "addition":
                if source_ids or not all(shots[s].get("addition_id") for s in mapped):
                    raise BoardError("影视化补全行必须对应新增镜头，不能替代原格")
            elif ledger.get("source_kind") == "comic":
                raise BoardError("漫画原格须使用第一列漫画图片格式；无原格新增须标影视化补全")
            if set().union(*(set(shots[s].get("visible_characters", [])) for s in mapped)) != set(row.get("visible_characters", [])):
                raise BoardError("人物清单与来源镜头不一致")
            if task.get("provider") != model.get("provider"):
                raise BoardError("账本任务入口与模型选择不一致")
            resolution = str(task.get("requested_resolution", "")).upper()
            if not resolution or resolution not in [str(x).upper() for x in task.get("supported_resolutions", [])]:
                raise BoardError("任务分辨率无能力依据")
            assets = {a["id"]: a for a in ledger.get("assets", [])}
            refs = task.get("references", [])
            for ref in refs:
                actual_ref = file_hash(self.safe(ref["file"]))
                if actual_ref != ref.get("sha256"):
                    raise BoardError("实际上传文件哈希不符")
                if task.get("status") in {"submitted", "queued", "succeeded", "downloaded"}:
                    if not contract.bound(ref):
                        raise BoardError("缺少实际上传／复用绑定证据")
                    self.evidence(ref.get("receipt", ""))
                members = ref.get("asset_ids", [])
                for aid in members:
                    asset = assets[aid]
                    if asset.get("status") != "verified" or file_hash(self.safe(asset["file"])) != asset.get("sha256"):
                        raise BoardError("账本原始资产未核实／哈希不符: " + aid)
                    expected_hash = ref.get("sha256") if len(members) == 1 else ref.get("member_hashes", {}).get(aid)
                    if expected_hash != asset.get("sha256"):
                        raise BoardError("实际引用缺少原始资产来源: " + aid)
            bound = {a for ref in refs for a in ref.get("asset_ids", [])}
            mode = contract.entry(model)
            task_mode = contract.entry({"mode": task.get("entry", "all_reference")})
            if task_mode != mode:
                raise BoardError("任务入口与表格入口不一致")
            if mode == "keyframes":
                proofs = task.get("identity_provenance", [])
                if proofs != row.get("identity_provenance", []):
                    raise BoardError("关键帧身份审查与任务不一致")
                keys = {a for ref in refs if ref.get("input_type") == "keyframe" for a in ref.get("asset_ids", [])}
                problems = contract.identity_errors(proofs, row.get("visible_characters", []), assets, keys, self.check_evidence)
                if problems:
                    raise BoardError("；".join(problems))
                if any(shots[s].get("input_contract") != contract.task_context(task) for s in mapped):
                    raise BoardError("关键帧镜头的输入合同快照已失效")
            elif not set(row.get("visible_characters", [])).issubset(bound):
                raise BoardError("任务未绑定全部出镜身份")
            selected_ids = {self.media(data, b["asset_id"]).get("global_id") or b["asset_id"] for b in selected}
            if bound != selected_ids:
                raise BoardError("实际任务引用与当前选用清单不一致")
            for binding in selected:
                item = self.media(data, binding["asset_id"])
                aid = item.get("global_id") or item["id"]
                if aid not in bound or assets[aid].get("sha256") != item["sha256"]:
                    raise BoardError("所选素材未绑定真实任务: " + aid)
                kind = contract.input_type(binding, item)
                matches = [ref for ref in refs if aid in ref.get("asset_ids", [])]
                for ref in matches:
                    if ref.get("input_type", kind) != kind:
                        raise BoardError("任务与表格输入类型不一致")
                    for field in ("provider_ref", "time"):
                        if field in binding and binding[field] != ref.get(field):
                            raise BoardError("任务与表格输入绑定／节点不一致: " + field)
        except (KeyError, StopIteration, BoardError, OSError, ValueError) as exc:
            errors.append("当前行账本就绪校验: " + str(exc))
        return errors

    def valid_lock(self, data, row):
        lock = row.get("lock")
        return bool(lock and lock.get("fingerprint") == self.fingerprint(data, row)
                    and not self.row_errors(data, row))

    def view(self, data=None):
        data = copy.deepcopy(data if data is not None else self.load())
        data["columns"] = [{"key": k, "label": v} for k, v in COLUMNS]
        data["plan_errors"] = self.plan_errors(data)
        for row in data["rows"]:
            row["errors"] = self.row_errors(data, row)
            row["locked"] = self.valid_lock(data, row) and not data["plan_errors"]
            row["input_fingerprint"] = self.input_fingerprint(data, row)
            row["fingerprint"] = self.fingerprint(data, row)
        return data

    def mutate(self, expected, operation):
        with self.guard():
            data = self.load()
            if type(expected) is not int or expected != data["revision"]:
                raise BoardError("修订冲突：请刷新后再保存", 409)
            result = operation(data)
            self.save(data)
            return result

    def update(self, patch, expected):
        def apply(data):
            if set(patch) - {"project", "rows"}:
                raise BoardError("更新不能设置批准、结果或批次")
            if "project" in patch:
                allowed = {"name", "model", "scene_mode", "scene_mode_evidence", "record_file"}
                if set(patch["project"]) - allowed:
                    raise BoardError("不支持的项目更新字段")
                data["project"].update(patch["project"])
            for change in patch.get("rows", []):
                if set(change) - ROW_KEYS or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", change.get("id", "")):
                    raise BoardError("行字段／ID无效；批准字段只能由专用操作写入")
                try:
                    row = self.row(data, change["id"])
                except BoardError:
                    row = empty_row(change["id"])
                    data["rows"].append(row)
                changed = any(row.get(k) != v for k, v in change.items() if k != "id")
                if row.get("lock") and changed:
                    raise BoardError("先解锁该行再修改: " + row["id"], 409)
                row.update(copy.deepcopy(change))
                if changed:
                    row["prompt_review"] = {}
            validate_shape(data)
            return {"ok": True}
        return self.mutate(expected, apply)

    def browser_lock(self, identifier, expected, unlock=False):
        def apply(data):
            row = self.row(data, identifier)
            if unlock:
                row["lock"] = None
            else:
                errors = self.plan_errors(data) + self.row_errors(data, row)
                if errors:
                    raise BoardError("；".join(errors))
                row["lock"] = {"fingerprint": self.fingerprint(data, row), "at": now(),
                               "method": "user_browser_button"}
            return {"ok": True}
        return self.mutate(expected, apply)

    def review_prompt(self, review, expected):
        def apply(data):
            row = self.row(data, review["row_id"])
            if row.get("lock"):
                raise BoardError("先解锁再核验提示词")
            if review.get("inputs") != self.input_fingerprint(data, row) or review.get("prompt") != digest(row["prompt"]):
                raise BoardError("核验对应的输入／提示词版本已变化")
            coverage = review.get("coverage", [])
            if (len(coverage) != 12 or {x.get("column") for x in coverage} != set(range(1, 13))
                    or any(x.get("treatment") not in ("prompt", "post", "not_applicable")
                           or not x.get("note", "").strip() for x in coverage)):
                raise BoardError("必须逐项说明1—12列如何写入提示词／后期／不适用")
            selected = {x["asset_id"] for x in row["assets"] if x.get("selected", True)}
            if set(review.get("inspected_assets", [])) != selected:
                raise BoardError("未记录所有实际选用素材的查看／听审")
            panels = {p["asset_id"] for p in row.get("source_panels", [])}
            if set(review.get("inspected_source_panels", [])) != panels:
                raise BoardError("未记录第一列全部原漫画格的实际查看")
            row["prompt_review"] = {"inputs": review["inputs"], "prompt": review["prompt"],
                "coverage": coverage, "inspected_assets": sorted(selected),
                "evidence": self.evidence(review["evidence_file"]), "at": now()}
            if panels:
                row["prompt_review"]["inspected_source_panels"] = sorted(panels)
            return {"ok": True}
        return self.mutate(expected, apply)

    def _import(self, data, raw, filename, global_id=""):
        ext = Path(filename).suffix.lower()
        # Local storage also holds source panels and provider outputs; model input
        # limits are checked separately by contract.validate_inputs.
        if ext not in MEDIA_TYPES or not raw or len(raw) > 512 * 1024 * 1024:
            raise BoardError("仅支持列明的图片／音视频，本地媒体存储上限512MiB")
        sha = hashlib.sha256(raw).hexdigest()
        identifier = "M-" + sha[:24]
        existing = next((m for m in data["media"] if m["id"] == identifier), None)
        if existing:
            if global_id and existing.get("global_id") not in ("", global_id):
                raise BoardError("同一素材已绑定其他全局资产ID")
            if global_id:
                existing["global_id"] = global_id
            return existing
        relative = "media/" + sha + ext
        target = self.safe(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and file_hash(target) != sha:
            raise BoardError("媒体目标冲突，不覆盖")
        if not target.exists():
            target.write_bytes(raw)
        item = {"id": identifier, "file": relative, "name": Path(filename).name,
                "sha256": sha, "mime": MEDIA_TYPES[ext], "global_id": global_id,
                "verified": False, "review": {}}
        data["media"].append(item)
        return item

    def import_asset(self, raw, filename, expected, row_id=None, role="reference", slot="", global_id="",
                     input_type="", provider_ref="", time=None):
        def apply(data):
            row = self.row(data, row_id) if row_id else None
            if row and row.get("lock"):
                raise BoardError("先解锁再插入素材")
            item = self._import(data, raw, filename, global_id)
            if row:
                binding = {"asset_id": item["id"], "role": role, "slot": slot, "selected": True}
                if input_type:
                    binding["input_type"] = input_type
                if provider_ref:
                    binding["provider_ref"] = provider_ref
                if time is not None:
                    binding["time"] = time
                row["assets"].append(binding)
                row["prompt_review"] = {}
            return copy.deepcopy(item)
        return self.mutate(expected, apply)

    def import_source_panel(self, raw, filename, expected, row_id, source_id="", page="", panel="", stage=""):
        if not MEDIA_TYPES.get(Path(filename).suffix.lower(), "").startswith("image/"):
            raise BoardError("第一列只接收原漫画格图片，视频／音频请放第12列")
        def apply(data):
            row = self.row(data, row_id)
            if row.get("lock"):
                raise BoardError("先解锁再插入原漫画格")
            item = self._import(data, raw, filename)
            row["story_format"] = "comic"
            row.setdefault("source_panels", []).append({"asset_id": item["id"], "source_id": source_id,
                                                       "page": page, "panel": panel, "stage": stage})
            row["prompt_review"] = {}
            validate_shape(data)
            return copy.deepcopy(item)
        return self.mutate(expected, apply)

    def verify_asset(self, identifier, evidence_file, expected):
        def apply(data):
            item = self.media(data, identifier)
            if file_hash(self.safe(item["file"])) != item["sha256"]:
                raise BoardError("文件哈希变化，不能验收")
            item["verified"] = True
            item["review"] = self.evidence(evidence_file)
            return {"ok": True}
        return self.mutate(expected, apply)

    def grant_pilot(self, identifier, row_id, evidence_file, expected):
        def apply(data):
            if data["project"].get("scene_mode") != "pilot_video":
                raise BoardError("用户未选择代理先导模式")
            row = self.row(data, row_id)
            if not row.get("space_group") or not identifier:
                raise BoardError("缺少空间组或先导ID")
            existing = next((x for x in data["pilot_grants"] if x["id"] == identifier), None)
            if existing:
                if existing["row_id"] != row_id or existing["space_group"] != row["space_group"]:
                    raise BoardError("更新先导不得改变代表行／空间组")
                prior = [b for b in data["batches"] if b.get("pilot_id") == identifier]
                if any(x.get("claimed_at") or x.get("provider_task_id") or
                       x["state"] not in {"prepared", "cancelled_unsubmitted"}
                       for b in prior for x in b["rows"]):
                    raise BoardError("先导已登记提交意图，续查原任务；不自动重投")
                evidence = self.evidence(evidence_file)
                existing["inputs"], existing["evidence"] = self.fingerprint(data, row), evidence
                for batch in prior:
                    for item in batch["rows"]:
                        item["state"] = "cancelled_unsubmitted"
                return {"ok": True, "updated_unsubmitted": True}
            if any(x["space_group"] == row["space_group"] for x in data["pilot_grants"]):
                raise BoardError("同一空间组已有先导；用原ID更新未提交授权，不创建重复建景授权")
            data["pilot_grants"].append({"id": identifier, "row_id": row_id,
                "space_group": row["space_group"], "evidence": self.evidence(evidence_file),
                "inputs": self.fingerprint(data, row)})
            return {"ok": True}
        return self.mutate(expected, apply)

    def prepare_batch(self, identifiers, instruction, evidence_file, expected, pilot_id=None):
        def apply(data):
            if not identifiers or len(set(identifiers)) != len(identifiers):
                raise BoardError("批次行集合为空或重复")
            errors = self.plan_errors(data)
            grant = None
            if pilot_id:
                grant = next((x for x in data["pilot_grants"] if x["id"] == pilot_id), None)
                if not grant or identifiers != [grant["row_id"]] or data["project"].get("scene_mode") != "pilot_video":
                    raise BoardError("先导例外只适用于已选模式的具体空间组／行")
                row = self.row(data, identifiers[0])
                if not self.check_evidence(grant["evidence"]) or grant["inputs"] != self.fingerprint(data, row):
                    raise BoardError("先导选择或输入版本已经变化")
                if any(b.get("pilot_id") == pilot_id and
                       any(x["state"] != "cancelled_unsubmitted" for x in b["rows"]) for b in data["batches"]):
                    raise BoardError("先导已有任务快照，续查原ID，不自动重投")
                evidence = grant["evidence"]
            else:
                if not isinstance(instruction, str) or not instruction.strip():
                    raise BoardError("缺少本批用户生成指令；锁行不授权提交")
                evidence = self.evidence(evidence_file)
                if any(b["evidence"]["sha256"] == evidence["sha256"] for b in data["batches"]):
                    raise BoardError("旧生成指令已经用于批次；需要新的本批指令证据")
            snapshots = []
            for identifier in identifiers:
                row = self.row(data, identifier)
                errors += [identifier + ": " + e for e in self.row_errors(data, row, pilot=bool(grant))]
                if not grant and not self.valid_lock(data, row):
                    errors.append(identifier + ": 尚未有效锁定")
                if any(x.get("state") in ACTIVE for b in data["batches"] for x in b["rows"] if x["row_id"] == identifier):
                    errors.append(identifier + ": 已有在途／状态不明任务，先续查")
                if any(dep.get("row_id") in identifiers for dep in row.get("dependencies", [])):
                    errors.append(identifier + ": 同批不能等待尚未生成的前条尾帧")
                snapshots.append({"row_id": identifier, "fingerprint": self.fingerprint(data, row),
                                  "design": copy.deepcopy(row), "inputs": self.inputs(data, row),
                                  "state": "prepared", "provider_task_id": None})
            if errors:
                raise BoardError("；".join(errors))
            identifier = "B-" + secrets.token_hex(8)
            batch = {"id": identifier, "kind": "pilot" if grant else "formal", "at": now(),
                     "instruction": instruction if not grant else "已选择代理建景先导",
                     "evidence": evidence, "pilot_id": pilot_id, "rows": snapshots}
            data["batches"].append(batch)
            return copy.deepcopy(batch)
        return self.mutate(expected, apply)

    def claim(self, batch_id, row_id, expected):
        def apply(data):
            if data["project"].get("test_only"):
                raise BoardError("测试示例禁止实际提交")
            batch = next(x for x in data["batches"] if x["id"] == batch_id)
            item = next(x for x in batch["rows"] if x["row_id"] == row_id)
            row = self.row(data, row_id)
            if item["state"] != "prepared":
                raise BoardError("提交许可已消费；查询／下载原任务，不再次create")
            if any(x is not item and x["row_id"] == row_id and x.get("state") in ACTIVE
                   for b in data["batches"] for x in b["rows"]):
                raise BoardError("同一行已有在途任务，续查原ID而非并行重复create")
            if item["fingerprint"] != self.fingerprint(data, row) or not self.check_evidence(batch["evidence"]):
                raise BoardError("批次快照／指令证据已经失效")
            errors = self.plan_errors(data) + self.row_errors(data, row, pilot=batch["kind"] == "pilot")
            if batch["kind"] == "formal" and not self.valid_lock(data, row):
                errors.append("正式行未有效锁定")
            if batch["kind"] == "pilot" and data["project"].get("scene_mode") != "pilot_video":
                errors.append("先导模式已经撤销")
            if errors:
                raise BoardError("；".join(errors))
            item["state"] = "submitting"
            item["claimed_at"] = now()
            return {"ok": True, "snapshot": copy.deepcopy(item), "kind": batch["kind"],
                    "note": "仅记录提交意图；本工具没有上传或调用模型"}
        return self.mutate(expected, apply)

    def record_result(self, receipt, expected):
        def apply(data):
            batch = next(x for x in data["batches"] if x["id"] == receipt["batch_id"])
            item = next(x for x in batch["rows"] if x["row_id"] == receipt["row_id"])
            if item["state"] == "prepared":
                raise BoardError("未登记提交意图，不能登记服务端结果")
            task_id = receipt.get("provider_task_id")
            if not task_id or item.get("provider_task_id") not in (None, task_id):
                raise BoardError("缺少任务ID或与原任务不符")
            if any(x.get("provider_task_id") == task_id and x is not item for b in data["batches"] for x in b["rows"]):
                raise BoardError("服务端任务ID重复归属")
            state = receipt.get("status")
            if state not in {"submitted", "unknown", "running", "failed", "succeeded", "downloaded"}:
                raise BoardError("无效结果状态")
            if item["state"] == "downloaded" and state != "downloaded":
                raise BoardError("不允许终态回退")
            item["provider_task_id"], item["state"] = task_id, state
            row = self.row(data, receipt["row_id"])
            if state == "downloaded":
                path = Path(receipt["file"]).resolve()
                media = self._import(data, path.read_bytes(), path.name)
                if not media["mime"].startswith("video/"):
                    raise BoardError("结果必须是真实视频文件")
                measured = probe_video(self.safe(media["file"]))
                identifier = digest({"batch": batch["id"], "row": row["id"], "task": task_id, "sha": media["sha256"]})[:24]
                if not any(x["id"] == identifier for x in row["results"]):
                    row["results"].append({"id": identifier, "batch_id": batch["id"], "kind": batch["kind"],
                        "provider_task_id": task_id, "asset_id": media["id"], "fingerprint": item["fingerprint"],
                        "status": "downloaded_unreviewed", "measured": measured, "at": now()})
            return {"ok": True, "state": state}
        return self.mutate(expected, apply)

    def adopt(self, row_id, result_id, first, last, evidence_file, expected, batch_id=None):
        def apply(data):
            row = self.row(data, row_id)
            result = next(x for x in row["results"] if x["id"] == result_id)
            reused = result["kind"] == "pilot" and batch_id
            if (not reused and result["fingerprint"] != self.fingerprint(data, row)) or not self.valid_lock(data, row):
                raise BoardError("结果属于旧版本／行未锁定，不能直接采用")
            reuse_batch = reuse_item = None
            if reused:
                reuse_batch = next(x for x in data["batches"] if x["id"] == batch_id)
                reuse_item = next(x for x in reuse_batch["rows"] if x["row_id"] == row_id)
                if (reuse_batch["kind"] != "formal" or "复用" not in reuse_batch["instruction"]
                        or reuse_item["state"] != "prepared"
                        or reuse_item["fingerprint"] != self.fingerprint(data, row)
                        or not self.check_evidence(reuse_batch["evidence"])):
                    raise BoardError("先导正式复用需要当前锁定版本及新的明确复用指令")
            media = self.media(data, result["asset_id"])
            path = self.safe(media["file"])
            if file_hash(path) != media["sha256"]:
                raise BoardError("结果视频哈希变化")
            measured = probe_video(path)
            maximum = contract.maximum(data["project"]["model"])
            if measured["duration"] > maximum + 0.002:
                raise BoardError("原始视频超过上限，先明确处理，不自动裁切")
            frames = measured["frames"]
            if type(first) is not int or type(last) is not int or not 0 <= first <= last < len(frames):
                raise BoardError("实际采用帧区间无效")
            subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"],
                           check=True, capture_output=True, timeout=120)
            review = self.evidence(evidence_file)
            with tempfile.TemporaryDirectory(dir=self.root) as temp:
                frame = Path(temp) / "exit.png"
                subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"select=eq(n\\,{last})",
                                "-frames:v", "1", str(frame)], check=True, capture_output=True, timeout=60)
                tail = self._import(data, frame.read_bytes(), "exit.png")
            tail["verified"], tail["review"] = True, review
            adopted = {"result_id": result_id, "output_sha256": media["sha256"], "in_frame": first,
                       "out_frame": last, "duration": frames[last]["end"] - frames[first]["start"],
                       "exit_asset_id": tail["id"], "exit_frame_sha256": tail["sha256"], "review": review,
                       "row_fingerprint": self.fingerprint(data, row)}
            if reused:
                adopted["reuse_batch_id"] = reuse_batch["id"]
                reuse_item["state"] = "reused_without_submission"
            adopted["fingerprint"] = digest(adopted)
            row["adoption"] = adopted
            result["status"] = "adopted_clip_not_full_film"
            return copy.deepcopy(adopted)
        return self.mutate(expected, apply)


def validate_shape(data):
    if not isinstance(data.get("project"), dict) or not isinstance(data["project"].get("model"), dict):
        raise BoardError("项目／模型必须是对象")
    if re.search(r'"(?:api_?key|secret|password|access_?token|refresh_?token|authorization)"\s*:', json.dumps(data["project"], ensure_ascii=False), re.I):
        raise BoardError("禁止在表格保存模型密钥／认证信息")
    model = data["project"]["model"]
    if (not isinstance(model.get("official_docs", []), list) or
            any(not isinstance(doc, dict) for doc in model.get("official_docs", [])) or
            not isinstance(model.get("reference_limits", {}), dict) or
            not isinstance(model.get("allowed_durations", []), list) or
            not isinstance(model.get("parameters", {}), dict)):
        raise BoardError("官方指南、引用配额或允许时长的字段类型无效")
    if any(not isinstance(doc.get(key, ""), str)
           for doc in model.get("official_docs", []) for key in ("url", "checked_at", "kind")):
        raise BoardError("官方指南字段必须为字符串")
    rows = data["rows"]
    positions = {r["id"]: i for i, r in enumerate(rows)}
    for row in rows:
        if "grouping" in row:
            grouping = row["grouping"]
            if (not isinstance(grouping, dict) or
                    set(grouping) != {"scene_id", "scene_name", "actions"} or
                    any(not isinstance(grouping.get(k), str) or not grouping[k].strip()
                        for k in ("scene_id", "scene_name")) or
                    not isinstance(grouping.get("actions"), list) or not grouping["actions"]):
                raise BoardError("场次分组需非空scene_id、scene_name及有序actions列表")
            seen_actions = set()
            for action in grouping["actions"]:
                if (not isinstance(action, dict) or set(action) != {"id", "name"} or
                        any(not isinstance(action.get(k), str) or not action[k].strip()
                            for k in ("id", "name"))):
                    raise BoardError("连续动作需非空id与name，不能包含批准／结果字段")
                if action["id"] in seen_actions:
                    raise BoardError("同一行的连续动作ID不能重复")
                seen_actions.add(action["id"])
        story_format, panels = row.get("story_format", "text"), row.get("source_panels", [])
        if story_format not in {"text", "comic", "addition"} or not isinstance(panels, list):
            raise BoardError("第一列格式或漫画格列表无效")
        if story_format != "comic" and panels:
            raise BoardError("非漫画格式不能隐藏已绑定漫画格；先明确移除原格")
        for panel in panels:
            if (not isinstance(panel, dict) or not isinstance(panel.get("asset_id"), str) or
                    any(not isinstance(panel.get(k, ""), str) for k in ("source_id", "page", "panel", "stage")) or
                    set(panel) - {"asset_id", "source_id", "page", "panel", "stage"}):
                raise BoardError("漫画格需实际媒体ID及文本来源ID／页码／格号／阶段；不接受模型槽位")
        for key in DESIGN_KEYS:
            if key not in ("duration", "assets") and not isinstance(row.get(key), str):
                raise BoardError("文本列必须是字符串: " + key)
        duration = row.get("duration")
        if not isinstance(duration, dict) or not isinstance(duration.get("stages"), list):
            raise BoardError("时间列必须包含seconds与stages")
        if any(not isinstance(s, dict) for s in duration["stages"]):
            raise BoardError("阶段必须是对象")
        if (not isinstance(row.get("identity_provenance", []), list) or
                any(not isinstance(p, dict) or not isinstance(p.get("character_id"), str) or
                    not isinstance(p.get("keyframe_ids"), list) or
                    any(not isinstance(k, str) for k in p.get("keyframe_ids", [])) or
                    not isinstance(p.get("review"), dict) for p in row.get("identity_provenance", []))):
            raise BoardError("关键帧身份溯源格式无效")
        for key in ("assets", "dependencies", "visible_characters"):
            if not isinstance(row.get(key), list):
                raise BoardError("行字段必须为列表: " + key)
        if any(not isinstance(x, dict) or not isinstance(x.get("asset_id"), str) or
               (x.get("selected", True) is not True and x.get("selected") is not False) for x in row["assets"]):
            raise BoardError("资产引用无效")
        if not isinstance(row.get("mapping"), dict) or not isinstance(row.get("readiness"), dict):
            raise BoardError("映射／就绪证据必须为对象")
        shot_ids = row["mapping"].get("shot_ids", [])
        if (not isinstance(shot_ids, list) or any(not isinstance(x, str) for x in shot_ids) or
                any(not isinstance(x, str) for x in row["visible_characters"])):
            raise BoardError("镜头映射与人物身份清单必须为字符串列表")
        for dep in row["dependencies"]:
            if not isinstance(dep, dict) or dep.get("row_id") not in positions or positions[dep["row_id"]] >= positions[row["id"]]:
                raise BoardError("承接只能依赖故事顺序中已有的前行，禁止循环／未来依赖")


def probe_video(path):
    command = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_streams",
               "-show_format", "-show_entries",
               "frame=best_effort_timestamp_time,pkt_duration_time,duration_time:stream=width,height,duration:format=duration",
               "-of", "json", str(path)]
    result = json.loads(subprocess.run(command, check=True, capture_output=True, text=True, timeout=60).stdout)
    stream = result["streams"][0]
    duration = float(stream.get("duration", result["format"]["duration"]))
    frames = result.get("frames", [])
    if not positive(duration) or not frames:
        raise BoardError("视频无有效时长或帧")
    measured = []
    for i, frame in enumerate(frames):
        start = float(frame["best_effort_timestamp_time"])
        end = (float(frames[i + 1]["best_effort_timestamp_time"]) if i + 1 < len(frames)
               else start + float(frame.get("duration_time", frame.get("pkt_duration_time", duration - start))))
        measured.append({"start": start, "end": end})
    return {"duration": duration, "width": stream["width"], "height": stream["height"], "frames": measured}


def make_server(store, port=0):
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def secure(self, write=False):
            host = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get("Host") != host:
                raise BoardError("不允许此Host", 403)
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + host:
                raise BoardError("不允许跨源请求", 403)
            if write and self.headers.get("X-Board-Token") != token:
                raise BoardError("缺少本地会话令牌", 403)

        def respond(self, value, status=200):
            raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)

        def body(self, maximum=2 * 1024 * 1024):
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= maximum:
                raise BoardError("请求体为空或超过上限", 413)
            self.connection.settimeout(20)
            raw = self.rfile.read(length)
            self._body_read = True
            if len(raw) != length:
                raise BoardError("请求体不完整")
            return raw

        def do_GET(self):
            try:
                self.secure()
                parsed = urlsplit(self.path)
                if parsed.path == "/api/table":
                    with store.guard():
                        self.respond({"table": store.view(), "token": token})
                elif parsed.path.startswith("/media/"):
                    item = store.media(store.load(), parsed.path.removeprefix("/media/"))
                    self.send_file(store.safe(item["file"]), item["mime"], ranges=True)
                elif parsed.path in ("/", "/app.js", "/style.css"):
                    name = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}[parsed.path]
                    path = HERE.parent / "assets" / "shot-table-web" / name
                    self.send_file(path, mimetypes.guess_type(name)[0] or "text/html")
                else:
                    raise BoardError("路径不存在", 404)
            except (BoardError, ValueError, KeyError, OSError, TypeError) as exc:
                self.respond({"ok": False, "error": str(exc)}, getattr(exc, "status", 400))

        def send_file(self, path, mime, ranges=False):
            size = path.stat().st_size
            start, end, status = 0, size - 1, 200
            header = self.headers.get("Range") if ranges else None
            if header:
                match = re.fullmatch(r"bytes=(\d*)-(\d*)", header)
                if not match or not any(match.groups()):
                    raise BoardError("无效Range", 416)
                a, b = match.groups()
                if a:
                    start, end = int(a), min(int(b) if b else end, end)
                else:
                    if int(b) <= 0:
                        raise BoardError("无效Range", 416)
                    start = max(0, size - int(b))
                if start > end or start >= size:
                    raise BoardError("Range超出文件", 416)
                status = 206
            self.send_response(status)
            self.send_header("Content-Type", mime + ("; charset=utf-8" if mime.startswith("text/") else ""))
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'")
            if ranges:
                self.send_header("Accept-Ranges", "bytes")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with path.open("rb") as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = stream.read(min(remaining, 65536))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        def do_POST(self):
            self._body_read = False
            try:
                self.secure(write=True)
                parsed = urlsplit(self.path)
                if parsed.path in {"/api/upload", "/api/upload-source"}:
                    params = {k: v[0] for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
                    raw = self.body(300 * 1024 * 1024)
                    if parsed.path == "/api/upload-source":
                        item = store.import_source_panel(raw, params["name"], int(params["revision"]),
                            params["row_id"], params.get("source_id", ""), params.get("page", ""),
                            params.get("panel", ""), params.get("stage", ""))
                    else:
                        item = store.import_asset(raw, params["name"], int(params["revision"]),
                            params["row_id"], params.get("role", "reference"), params.get("slot", ""),
                            params.get("global_id", ""), params.get("input_type", ""), params.get("provider_ref", ""),
                            float(params["time"]) if params.get("time") else None)
                    self.respond({"ok": True, "media": item})
                else:
                    data = json.loads(self.body())
                    if parsed.path == "/api/update":
                        self.respond(store.update(data["patch"], data["revision"]))
                    elif parsed.path == "/api/lock":
                        self.respond(store.browser_lock(data["row_id"], data["revision"], data.get("unlock", False)))
                    else:
                        raise BoardError("没有此写入接口；网页不会提交生成任务", 404)
            except (BoardError, ValueError, KeyError, OSError, TypeError) as exc:
                # Consume a small rejected request so Windows does not reset the
                # socket before the caller can receive its explicit 4xx reason.
                # Never drain unlimited untrusted uploads or wait indefinitely.
                if not self._body_read:
                    try:
                        length = int(self.headers.get("Content-Length", "0"))
                        if 0 < length <= 65536:
                            self.connection.settimeout(0.5)
                            self.rfile.read(length)
                    except (ValueError, OSError):
                        pass
                self.respond({"ok": False, "error": str(exc)}, getattr(exc, "status", 400))

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "serve", "update", "validate", "prompt-inputs",
        "review-prompt", "import-asset", "import-source-panel", "verify-asset", "grant-pilot", "prepare-batch", "claim-task",
        "record-result", "adopt-result"])
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--name", default="小说／漫画制作")
    parser.add_argument("--input", type=Path)
    parser.add_argument("--expected-revision", type=int)
    parser.add_argument("--row")
    parser.add_argument("--rows", nargs="+")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--file", type=Path)
    parser.add_argument("--asset-id")
    parser.add_argument("--source-id", default="")
    parser.add_argument("--page", default="")
    parser.add_argument("--panel", default="")
    parser.add_argument("--stage", default="")
    parser.add_argument("--global-id", default="")
    parser.add_argument("--input-type", default="", choices=[""] + sorted(contract.INPUT_TYPES))
    parser.add_argument("--provider-ref", default="")
    parser.add_argument("--time", type=float)
    parser.add_argument("--role", default="reference")
    parser.add_argument("--slot", default="")
    parser.add_argument("--evidence-file")
    parser.add_argument("--instruction", default="")
    parser.add_argument("--pilot-id")
    parser.add_argument("--batch-id")
    parser.add_argument("--result-id")
    parser.add_argument("--in-frame", type=int, default=0)
    parser.add_argument("--out-frame", type=int)
    args = parser.parse_args()
    store = Store(args.project)
    try:
        command, revision = args.command, args.expected_revision
        if command == "init":
            store.init(args.name)
            result = {"ok": True, "file": str(store.path)}
        elif command == "serve":
            server = make_server(store, args.port)
            print(json.dumps({"url": f"http://127.0.0.1:{server.server_port}/", "project": str(store.root)}, ensure_ascii=False), flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
            return
        elif command == "update":
            result = store.update(read_json(args.input), revision)
        elif command == "validate":
            data = store.load()
            chosen = args.rows or [r["id"] for r in data["rows"]]
            result = {"plan_errors": store.plan_errors(data),
                      "rows": {rid: store.row_errors(data, store.row(data, rid)) for rid in chosen}}
            result["ok"] = not result["plan_errors"] and not any(result["rows"].values())
        elif command == "prompt-inputs":
            data = store.load()
            row = store.row(data, args.row)
            result = {"inputs": store.input_fingerprint(data, row), "prompt": digest(row["prompt"]),
                      "context": store.inputs(data, row), "columns": COLUMNS[:12],
                      "note": "逐项查看素材后按已选模型官方指南写提示词；这不是自动生成的模型提示词"}
        elif command == "review-prompt":
            result = store.review_prompt(read_json(args.input), revision)
        elif command == "import-asset":
            result = store.import_asset(args.file.read_bytes(), args.file.name, revision,
                                        args.row, args.role, args.slot, args.global_id, args.input_type, args.provider_ref, args.time)
        elif command == "import-source-panel":
            result = store.import_source_panel(args.file.read_bytes(), args.file.name, revision,
                args.row, args.source_id, args.page, args.panel, args.stage)
        elif command == "verify-asset":
            result = store.verify_asset(args.asset_id, args.evidence_file, revision)
        elif command == "grant-pilot":
            result = store.grant_pilot(args.pilot_id, args.row, args.evidence_file, revision)
        elif command == "prepare-batch":
            result = store.prepare_batch(args.rows, args.instruction, args.evidence_file, revision, args.pilot_id)
        elif command == "claim-task":
            result = store.claim(args.batch_id, args.row, revision)
        elif command == "record-result":
            result = store.record_result(read_json(args.input), revision)
        else:
            result = store.adopt(args.row, args.result_id, args.in_frame, args.out_frame,
                                 args.evidence_file, revision, args.batch_id)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        if isinstance(result, dict) and result.get("ok") is False:
            raise SystemExit(1)
    except (BoardError, OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration, subprocess.SubprocessError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
