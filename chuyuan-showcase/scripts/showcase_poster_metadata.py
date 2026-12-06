"""Describe poster versions and attach their documented inputs or component sources."""
import json
import re
from pathlib import PurePosixPath


def poster_metadata(project, images, resolve_refs):
    by_rel = {i["rel"]: i for i in images}
    by_sha = {i["sha256"]: i["rel"] for i in images}
    cover_root = "chuyuan-showcase/media/posters/11-28-出园开源封面"
    cover_docs = (project / cover_root / "生成提示词.md").read_text(encoding="utf-8") if (project / cover_root / "生成提示词.md").is_file() else ""
    receipt_path = project / cover_root / "图片使用记录.json"
    cover_receipts = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.is_file() else []
    covers = {
        title.strip(): body.split("\n参考素材", 1)[0].strip()
        for title, body in re.findall(r"^##\s+([^\n]+)\n(.*?)(?=^##\s|\Z)", cover_docs, re.M | re.S)
    }

    def assets(paths, role):
        return [{"rel": str(path), "role": role} for path in paths if str(path) in by_rel]

    for item in images:
        if item["role"] != "poster":
            continue
        rel = item["rel"]
        path = PurePosixPath(rel)
        name = path.stem
        parent = path.parent
        refs = []
        kind = ""
        note = ""
        if str(parent) == cover_root and name in covers:
            item["prompt"] = covers[name]
            ref_data = [
                {"rel": by_sha[r["sha256"].lower()], "role": r["role"]}
                for r in cover_receipts
                if int(name[:2]) in r.get("variants", []) and r.get("sha256", "").lower() in by_sha
            ]
            item["ref_thumbs"] = [
                dict(ref, name=ref["description"]) for ref in resolve_refs(ref_data)
            ]
        if name == "五版缩略对比" and str(parent) == cover_root:
            refs = assets((parent / (title + ".jpg") for title in covers), "对比母版")
            kind = "对比图"
            note = "此图汇总五款开源封面，单张生成提示词见对应母版。"
        elif parent.name == "烟雾棋局_三层透明PNG" and name != "01_上半区 拷贝":
            kind = "透明图层"
            refs = assets([parent.parent / "01_烟雾棋局_去宣传语.png"], "完整海报版本")
            note = "《烟雾棋局》拆分图层或局部修订。图层名称标明区域及修订内容。"
        elif parent.name == "trailer-title-cards":
            kind = "片尾字卡"
            note = f"预告片片尾字卡的留档版本。该版本为「{name}」。"
        elif parent.name in {"全员办公室_3方案_概念稿", "随机狩猎_2K"}:
            kind = "概念稿"
            note = f"海报构图留档。该版本为「{name}」。"
            if "对比" in name:
                kind = "对比图"
                if "结构修正" in name:
                    candidates = ["方案1_高空俯拍_桌边围猎_2K.png", "方案1_高空俯拍_真实办公室_2K.png"]
                elif "三版演进" in name:
                    candidates = ["方案1_高空俯拍_桌边围猎_2K.png", "方案1_高空俯拍_真实办公室_2K.png", "方案1_高空紧聚_真实办公室局部_2K.png"]
                elif "3套" in name:
                    candidates = ["方案1_高空俯拍_桌边围猎.jpg", "方案2_斜角纵深_暗影众生.png", "方案3_暗室群像_伦勃朗对峙.png"]
                else:
                    candidates = ["方向2_一屋猎手.png", "方向3_暗夜随机捕猎.png"]
                refs = assets((parent / n for n in candidates), "对比母版")
        elif "艺术字" in rel and "方案" in rel:
            if name.startswith("00_"):
                kind = "对比图"
                note = "五套艺术字的并列对比。"
                refs = assets(
                    (img["rel"] for img in images if PurePosixPath(img["rel"]).parent.parent == parent and "_9x16_纯黑底" in img["rel"]),
                    "对比母版",
                )
            elif parent.name != "raw" and re.match(r"0[1-5]_", parent.name):
                kind = "艺术字衍生"
                refs = assets(
                    (img["rel"] for img in images if PurePosixPath(img["rel"]).parent == parent.parent / "raw"
                     and (parent.name[3:] + "_raw") in img["name"]),
                    "原始生成图",
                )
                note = "同方案的扣底、裁切、尺寸或背景展示版本。"
        elif parent.parent.name == "出园_梵想电影海报_20261127":
            if name.startswith("type"):
                kind = "艺术字层"
                if name == "type":
                    refs = assets([parent / "type_raw_qwen_2048.png"], "原始艺术字图")
                note = "供合成海报使用的独立片名字层。"
                item.pop("prompt", None)
            elif name == "composite":
                item["prompt_status"] = "base"
        elif "对比" in name or "总览" in name:
            kind = "对比图"
            note = f"「{name}」汇总多个独立版本。"
            item.pop("prompt", None)
        elif not item.get("prompt"):
            note = f"已归档版本「{name}」。"
        if item.get("prompt", "").startswith("【模型】") and "【方案风格】" in item["prompt"]:
            item["prompt_status"] = "design"
        if kind:
            item["poster_kind"] = kind
        if note:
            item.setdefault("design_note", note)
        if refs:
            current = list(item.get("ref_thumbs") or [])
            seen = {ref["rel"] for ref in current}
            current.extend(
                dict(ref, name=ref["description"]) for ref in resolve_refs(refs)
                if ref["rel"] not in seen and ref["rel"] != rel
            )
            item["ref_thumbs"] = current
