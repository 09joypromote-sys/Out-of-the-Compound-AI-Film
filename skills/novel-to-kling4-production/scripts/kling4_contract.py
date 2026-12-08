"""Offline Kling 4.0 input contracts. These are board fields, not provider API fields."""
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import subprocess

INPUT_TYPES = {"image", "video", "voice", "subject", "video_subject", "keyframe"}


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def entry(model):
    value = model.get("parameters", {}).get("entry", model.get("mode", ""))
    return {"全能参考": "all_reference", "reference": "all_reference",
            "all_reference": "all_reference", "关键帧": "keyframes", "keyframes": "keyframes"}.get(value)


def maximum(model):
    cap = 20 if model.get("parameters", {}).get("variant", "standard") == "flash" else 30
    observed = model.get("max_duration")
    return min(cap, observed) if number(observed) and observed > 0 else cap


def duration_errors(model, seconds):
    if not number(seconds) or not 3 <= seconds <= maximum(model) or int(seconds) != seconds:
        return ["任务时长必须为3–30整数秒且不超过已核验模型上限（Flash最多20秒）"]
    allowed = model.get("allowed_durations")
    return ["时长不在模型允许值中"] if allowed and seconds not in allowed else []


def input_type(binding, item):
    if "input_type" in binding:
        return binding["input_type"]
    if binding.get("role") == "keyframe":
        return "keyframe"
    return {"image": "image", "video": "video", "audio": "voice"}.get(item.get("mime", "").split("/")[0])


@lru_cache(maxsize=256)
def _probe(path, sha256):
    # Cache is keyed by actual bytes, never just a path or mtime.
    p = Path(path)
    result = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(p)],
                            check=True, capture_output=True, timeout=30)
    data = json.loads(result.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    length = data.get("format", {}).get("duration", video.get("duration"))
    return {"bytes": p.stat().st_size, "width": video.get("width"), "height": video.get("height"),
            "duration": float(length) if length is not None else None}


def probe(path):
    p = Path(path)
    with p.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    return _probe(str(p.resolve()), sha)


def bound(ref):
    """Legacy uploaded=true and explicit native/reused bindings both need a receipt."""
    return bool(ref.get("receipt") and (ref.get("uploaded") is True or
                ref.get("binding_status") in {"uploaded", "reused", "bound"}))


def validate_inputs(model, bindings, lookup, inspect, seconds):
    """lookup returns registered source media; inspect returns real metadata for that media."""
    errors, counts, lengths, nodes = [], {}, [], []
    chosen = [b for b in bindings if b.get("selected", True)]
    mode = entry(model)
    explicit = model.get("parameters", {}).get("entry")
    if explicit is not None and entry({"mode": explicit}) != entry({"mode": model.get("mode")}):
        errors.append("model.mode与parameters.entry不一致")
    if mode is None:
        errors.append("入口须核实为全能参考或关键帧；不把其他型号模式当4.0")
    params = model.get("parameters", {})
    variant = params.get("variant", "standard")
    if variant not in {"standard", "flash"}:
        errors.append("型号版本须为standard或flash")
    if variant == "flash":
        if str(params.get("resolution", "720p")).lower() != "720p":
            errors.append("Flash最高720p；不得静默降规格")
        if mode == "keyframes":
            # The guide does not establish a separate Flash keyframe entry or single-tail behavior.
            errors.append("Flash专用关键帧入口未经核验；首尾帧及多关键帧不支持，请用标准版或另核验单首帧入口")
    slots = set()
    for binding in chosen:
        try:
            item = lookup(binding["asset_id"])
            kind = input_type(binding, item)
            if kind not in INPUT_TYPES:
                errors.append("未知输入类型: " + str(kind)); continue
            counts[kind] = counts.get(kind, 0) + 1
            if mode == "keyframes" and kind != "keyframe":
                errors.append("关键帧入口只接收关键帧图片，不接收普通参考／主体／音色")
            if mode == "all_reference" and kind == "keyframe":
                errors.append("全能参考不混入专用关键帧节点；图片应作为image声明职责")
            mime = item.get("mime", "").split("/")[0]
            expected = {"image": "image", "keyframe": "image", "video": "video",
                        "video_subject": "video", "voice": "audio"}.get(kind)
            if expected and mime != expected:
                errors.append("输入类型与真实媒体不一致: " + str(binding.get("asset_id"))); continue
            if kind in {"subject", "video_subject"} and not binding.get("provider_ref"):
                errors.append("平台主体缺少真实provider_ref绑定")
            if kind == "voice" and binding.get("role") != "voice":
                errors.append("音频只允许voice音色用途，不支持BGM／音效输入")
            slot = binding.get("slot")
            if not isinstance(slot, str) or not slot.strip() or slot in slots:
                errors.append("当前任务输入槽位缺失或重复")
            slots.add(slot)
            info = inspect(item)
            if kind in {"image", "keyframe"}:
                if info.get("bytes", 0) > 30 * 1024 * 1024:
                    errors.append("图片超过30MB")
                w, h = info.get("width"), info.get("height")
                if not number(w) or not number(h) or h <= 0 or not .4 <= w/h <= 2.5:
                    errors.append("图片长宽比须在2:5–5:2内")
                if mode == "keyframes" and binding is chosen[0] and params.get("aspect_ratio") not in (None, "", "智能", "smart"):
                    try:
                        a, b = map(float, params["aspect_ratio"].split(":"))
                        if not number(w) or not number(h) or b <= 0 or h <= 0 or abs(w/h - a/b) > 1/max(w, h):
                            errors.append("关键帧输出比例跟首张关键帧；与项目比例冲突须先调整或确认")
                    except (ValueError, TypeError, AttributeError):
                        errors.append("项目画幅比例格式待核验")
            if kind in {"video", "video_subject", "voice"}:
                duration = info.get("duration")
                lo, hi = {"video": (3, 30), "video_subject": (3, 8), "voice": (5, 30)}[kind]
                if not number(duration) or not lo <= duration <= hi:
                    errors.append(f"{kind}来源时长须为{lo}–{hi}秒")
                if kind in {"video", "video_subject"}:
                    lengths.append(duration if number(duration) else float("inf"))
                    w, h = info.get("width"), info.get("height")
                    if not number(w) or not number(h) or h <= 0 or not .4 <= w/h <= 2.5:
                        errors.append("视频长宽比须在2:5–5:2内")
                cap = (50 if kind == "voice" else 300) * 1024 * 1024
                if info.get("bytes", 0) > cap:
                    errors.append(kind + "文件超过大小上限")
            if kind == "keyframe":
                time = binding.get("time")
                if not number(time) or not number(seconds) or not 0 <= time <= seconds:
                    errors.append("关键帧time须在本任务0到总时长内")
                else:
                    nodes.append(time)
        except (KeyError, OSError, ValueError, TypeError, subprocess.SubprocessError) as exc:
            errors.append("素材规格待核验: " + str(exc))
    if mode == "keyframes" and not chosen:
        errors.append("关键帧入口至少需要一张关键帧图片")
    if nodes != sorted(set(nodes)):
        errors.append("关键帧时刻须按输入顺序严格递增，不能重复")
    budgets = {"image": counts.get("image", 0) + counts.get("keyframe", 0),
               "video": counts.get("video", 0) + counts.get("video_subject", 0),
               "subject": counts.get("subject", 0) + counts.get("video_subject", 0),
               "video_subject": counts.get("video_subject", 0), "voice": counts.get("voice", 0),
               "total": len(chosen)}
    caps = {"image": 10, "video": 5, "subject": 7, "video_subject": 3, "voice": 3, "total": 15}
    limits = model.get("reference_limits", {})
    for kind, cap in caps.items():
        observed = limits.get(kind, limits.get("audio") if kind == "voice" else None)
        if observed is not None:
            if type(observed) is not int or observed < 0:
                errors.append("引用配额必须为非负整数: " + kind)
            else:
                cap = min(cap, observed)
        if budgets[kind] > cap:
            errors.append("超出模型引用配额: " + kind)
    if sum(lengths) > 30:
        errors.append("参考视频／编辑视频／视频主体共享总时长超过30秒")
    return errors


def identity_errors(provenance, visible, assets, keyframes, check_evidence):
    """All IDs here are global ledger IDs; a keyframe never pretends to be an identity sheet."""
    errors = []
    if not isinstance(provenance, list) or any(not isinstance(p, dict) for p in provenance):
        return ["关键帧身份溯源必须为列表"]
    people = [p.get("character_id") for p in provenance]
    if len(people) != len(set(people)):
        errors.append("关键帧身份溯源人物重复")
    for character in visible:
        matches = [p for p in provenance if p.get("character_id") == character]
        if len(matches) != 1:
            errors.append("关键帧缺人物身份审查: " + character); continue
        p = matches[0]
        source = assets.get(character, {})
        if source.get("kind") != "character" or source.get("status") != "verified":
            errors.append("关键帧原始身份资产未核实: " + character)
        keys = p.get("keyframe_ids", [])
        if not isinstance(keys, list) or not keys or any(k not in keyframes for k in keys):
            errors.append("身份审查未关联本次实际关键帧: " + character)
        review = p.get("review", {})
        if not isinstance(review, dict) or not check_evidence(review):
            errors.append("关键帧身份审查证据失效: " + character)
    return errors



def task_context(task):
    if entry({"mode": task.get("entry", "all_reference")}) != "keyframes":
        return None
    return {"entry": "keyframes", "identity_provenance": task.get("identity_provenance", []),
            "references": [{k: v for k, v in ref.items() if k not in {"uploaded", "binding_status", "receipt"}}
                           for ref in task.get("references", [])]}
