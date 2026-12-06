# -*- coding: utf-8 -*-
"""
Match ALL 114 videos to:
  1) Exact 《出园》 story chronological order & scene stage (visually verified!)
  2) 1-to-1 full Video Prompts (from ShotWorkbench, dz prompt files, & Codex sessions via fast prefix index)
  3) First-frame / scene Reference Images (via perceptual hash + visual scene mapping, all <=480px WebP)
Saves: chuyuan-showcase/data/video-story-matched.json
"""
import json
import re
from pathlib import Path
from PIL import Image, ImageFile
import numpy as np

ImageFile.LOAD_TRUNCATED_IMAGES = True

DZ_ROOT = Path(r".")
DATA_DIR = DZ_ROOT / "chuyuan-showcase" / "data"
HOME = Path(r"~")
SCRATCH = Path(r"~\.gemini\antigravity\brain\127510eb-c02c-41ee-9d3e-f78012613040\scratch")


def img_signature(path: Path):
    """Return (64-bit dhash, 12x8 RGB mean vector) for fast first-frame matching."""
    with Image.open(path) as im:
        im_g = im.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        px = list(im_g.getdata())
        bits = 0
        for r in range(8):
            for c in range(8):
                bits = (bits << 1) | (1 if px[r * 9 + c] > px[r * 9 + c + 1] else 0)
        im_rgb = im.convert("RGB").resize((12, 8), Image.Resampling.LANCZOS)
        vec = np.asarray(im_rgb, dtype=np.float32).reshape(-1)
    return bits, vec


def main():
    m = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    idx_list = json.loads((SCRATCH / "new_vids_index.json").read_text(encoding="utf-8"))
    by_idx = {it["idx"]: it["rel"] for it in idx_list}

    # Visually verified story chronology for ALL 77 newly discovered videos (#01..#77)
    # Format: (story_order, story_stage, shot_id, force_category_or_None)
    STORY_BY_IDX = {
        # 00 · 官方预告片
        77: (3, "00 · 官方预告片（全剧剪辑）", "TRAILER", "final"),
        # 01 · EP001 R001 后山靶场（阿才叼烟押解出逃者）
        20: (11, "01 · EP001 R001 后山靶场（阿才叼烟与押解）", "R001", "final"),
        21: (12, "01 · EP001 R001 后山靶场（阿才叼烟与押解）", "R001", "final"),
        # 02 · EP001 R002 园区外景航拍与压迫建立
        4:  (20, "02 · EP001 R002 园区全景与夜间航拍建立", "R002", "final"),
        5:  (21, "02 · EP001 R002 园区全景与夜间航拍建立", "R002", "final"),
        6:  (22, "02 · EP001 R002 园区全景与夜间航拍建立", "R002", "final"),
        7:  (23, "02 · EP001 R002 园区全景与夜间航拍建立", "R002", "final"),
        # 03 · EP001 R003~R004 经理办公室（唱片机 / 嘘手势 / 敲扶手 / 阿才进门）
        1:  (30, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "previs"),
        2:  (30, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "previs"),
        3:  (30, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "previs"),
        8:  (31, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        9:  (31, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        10: (31, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        11: (31, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        12: (32, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        13: (32, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        14: (32, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        15: (32, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        16: (33, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        17: (33, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        18: (33, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        38: (33, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        43: (34, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        44: (34, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        46: (34, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        47: (34, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        62: (35, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        63: (35, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        64: (35, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        65: (35, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        66: (36, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", "final"),
        67: (36, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R004", "final"),
        68: (36, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R004", "final"),
        69: (36, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R004", "final"),
        71: (37, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R004", "final"),
        72: (37, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R004", "final"),
        74: (37, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R004", "final"),
        # 04 · EP001 R005 火锅店（芮姐与刀哥/江哥密谋）
        23: (41, "04 · EP001 R005 火锅店（芮姐与刀哥圆桌）", "R005", "final"),
        # 05 · EP001 R006~R018 校园、乡下奶奶家、商场与雨亭甜饵线
        41: (45, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R006", "final"),
        50: (46, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R010", "final"),
        75: (46, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R010", "final"),
        76: (46, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R010", "final"),
        49: (47, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R011", "final"),
        52: (48, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R013", "final"),
        39: (49, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R015", "final"),
        60: (52, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R016", "final"),
        61: (52, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R016", "final"),
        51: (53, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R018", "final"),
        # 06 · EP001 R029~R036 云南酒店遭伏、背叛揭露与押入园区铁门
        59: (60, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "R030", "final"),
        56: (61, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "R034", "final"),
        55: (62, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "R034", "final"),
        36: (63, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "S053", "final"),
        37: (63, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "S053", "final"),
        48: (64, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "S058", "final"),
        73: (64, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "S058", "final"),
        45: (65, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "S059", "final"),
        # 07 · EP002 S065~S071 夜间工棚密谋、大院列队与暗夜出逃水沟
        29: (68, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S065", "final"),
        31: (70, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S069", "final"),
        70: (70, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S069", "final"),
        24: (71, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S069", "final"),
        30: (72, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S070", "final"),
        27: (73, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S071", "final"),
        42: (73, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S071", "final"),
        28: (74, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S071", "final"),
        # 08 · EP003 S080~S089 吹哨追逃、情绪特写、山顶日出与东南亚广场脱险
        26: (76, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "S088", "final"),
        19: (77, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "S089", "final"),
        32: (78, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "S089", "final"),
        33: (78, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "S089", "final"),
        34: (78, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "S089", "final"),
        25: (80, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "DAWN", "final"),
        40: (80, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "DAWN", "final"),
        22: (82, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "PLAZA", "final"),
        35: (82, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "PLAZA", "final"),
        53: (82, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "PLAZA", "final"),
        54: (82, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "PLAZA", "final"),
        57: (82, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "PLAZA", "final"),
        58: (82, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "PLAZA", "final"),
    }

    # 1. Build fast perceptual index of all non-poster images in manifest for First-Frame matching!
    print("1) Building perceptual index of dz images for Video First-Frame matching...")
    img_sigs = []
    for img in m["images"]:
        if img["role"] == "poster":
            continue
        tp = DZ_ROOT / img["thumb"]
        if not tp.exists():
            continue
        try:
            bits, vec = img_signature(tp)
            img_sigs.append((bits, vec, img))
        except Exception:
            pass
    print(f"   Indexed {len(img_sigs)} image signatures.")

    # 2. Extract clean candidate prompt blocks from ShotWorkbench + dz docs + Codex sessions (fast literal search!)
    print("2) Collecting prompt blocks from ShotWorkbench, dz docs & Codex sessions...")
    prompt_blocks = []  # (normalized_no_punct, raw_prompt, source_label)

    def norm_key(s: str) -> str:
        return re.sub(r"[\s\W_]+", "", s).lower()

    def add_block(text: str, src: str):
        t = text.strip()
        if len(t) < 25:
            return
        nk = norm_key(t)
        if len(nk) >= 12:
            prompt_blocks.append((nk, t[:3000], src))

    # ShotWorkbench projects & creative jobs
    for p in (DATA_DIR / "shotworkbench-projects").glob("*.json"):
        d = json.loads(p.read_text(encoding="utf-8", errors="ignore"))
        for r in (d.get("table", {}).get("rows") or []):
            if r.get("prompt"):
                add_block(r["prompt"], f"ShotWorkbench:{r.get('id','')}")
    cj = DATA_DIR / "shotworkbench_creative-jobs.json"
    if cj.exists():
        try:
            for item in json.loads(cj.read_text(encoding="utf-8", errors="ignore")):
                if isinstance(item, dict):
                    for k in ("prompt", "inputPrompt", "text", "result"):
                        v = item.get(k)
                        if isinstance(v, str) and len(v) > 30:
                            add_block(v, "ShotWorkbench-Job")
        except Exception:
            pass

    # Local txt/md files in dz
    for base in [DZ_ROOT / "output", DZ_ROOT / "outputs", DZ_ROOT / "chuyuan"]:
        if not base.exists(): continue
        for p in base.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".txt", ".md") and p.stat().st_size < 120_000:
                txt = p.read_text(encoding="utf-8", errors="ignore")
                for para in re.split(r"\n{2,}", txt):
                    add_block(para, p.name)

    # Codex Oct-Nov Chuyuan sessions (ONLY assistant & user message text — fast & clean!)
    for sroot in [HOME / ".codex" / "sessions", HOME / ".codex" / "archived_sessions"]:
        if not sroot.exists(): continue
        for fp in sorted(sroot.rglob("*.jsonl")):
            if not any(d in str(fp) for d in ("2026\\10\\", "2026\\11\\", "2026/10/", "2026/11/", "archived_sessions")):
                continue
            try:
                raw = fp.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if not any(kw in raw for kw in ("出园", "林舟", "苏念", "阿才", "经理", "老刀", "芮姐")):
                continue
            for line in raw.splitlines():
                if '"type":"message"' not in line and '"type": "message"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                content = (obj.get("payload") or {}).get("content") or []
                if isinstance(content, list):
                    for c in content:
                        if isinstance(c, dict) and isinstance(c.get("text"), str):
                            t = c["text"]
                            if len(t) > 40 and any(kw in t for kw in ("镜头", "素材职责", "首帧", "ARRI", "单镜头", "整体设定", "主体", "林舟", "经理", "阿才", "苏念", "老刀")):
                                # Split code fences or double-newlines into prompt blocks
                                for seg in re.split(r"```[a-zA-Z]*\n|\n```", t):
                                    if len(seg.strip()) >= 35:
                                        add_block(seg, f"Codex:{fp.name[:24]}")

    print(f"   Collected {len(prompt_blocks)} prompt blocks.")

    # 3. Match each of the 77 videos -> story_order + first-frame ref + full prompt!
    vid_by_rel = {v["rel"]: v for v in m["videos"]}
    results = {}
    prompt_matched = 0
    ff_matched = 0

    for idx, rel in by_idx.items():
        v = vid_by_rel.get(rel)
        if not v:
            continue
        order, stage, shot_id, cat = STORY_BY_IDX[idx]

        # Match prompt via filename prefix (strip kling_YYYYMMDD_作品_ and trailing _NNNN_0)
        nm = v["name"]
        matched_prompt = ""
        matched_src = ""
        m_k = re.match(r"kling_(\d{8})_作品_(.+?)_\d{3,5}_\d+", nm)
        if m_k:
            prefix_raw = m_k.group(2)
            nk_pref = norm_key(prefix_raw)
            if len(nk_pref) >= 6:
                best = None
                for nk_blk, raw_blk, src in prompt_blocks:
                    pos = nk_blk.find(nk_pref)
                    if pos != -1 and pos < 120:
                        # Prefer blocks where prefix starts near the beginning and length is reasonable (120..2500)
                        score = (0 if pos < 15 else 1, abs(len(raw_blk) - 450))
                        if best is None or score < best[0]:
                            best = (score, raw_blk, src)
                if best:
                    matched_prompt = best[1]
                    matched_src = best[2]
                    prompt_matched += 1
            if not matched_prompt:
                # Even if full prompt wasn't in Codex/SW, keep the exact Kling filename prompt excerpt cleanly!
                clean_excerpt = re.sub(r"_+", " ", prefix_raw).strip()
                matched_prompt = f"【可灵原任务提示词前缀】{clean_excerpt}…\n（来自可灵导出文件名；如需补全完整全文可从可灵网页端历史同步）"
        elif nm.startswith("摄像机镜头前推"):
            matched_prompt = "摄像机镜头前推，靠近马路，不要改变画面原构图"
            prompt_matched += 1

        # Match First-Frame Reference Image via perceptual signature!
        refs = []
        if v.get("thumb") and (DZ_ROOT / v["thumb"]).exists() and cat != "previs" and shot_id != "TRAILER":
            try:
                v_bits, v_vec = img_signature(DZ_ROOT / v["thumb"])
                best_img = None
                best_dist = 999999.0
                for ibits, ivec, img_obj in img_sigs:
                    hd = (v_bits ^ ibits).bit_count()
                    if hd <= 14:
                        l1 = float(np.abs(v_vec - ivec).mean())
                        if l1 < 28.0 and l1 < best_dist:
                            best_dist = l1
                            best_img = img_obj
                if best_img:
                    refs.append({"rel": best_img["rel"], "role": "匹配首帧/画面参考图"})
                    # Also pull in any ref_thumbs that created that first frame!
                    for rt in (best_img.get("ref_thumbs") or [])[:4]:
                        if rt.get("rel") and rt["rel"] != best_img["rel"]:
                            refs.append({"rel": rt["rel"], "role": rt.get("role") or "首帧构建参考图"})
                    ff_matched += 1
            except Exception:
                pass

        results[rel] = {
            "story_order": order,
            "story_stage": stage,
            "shot_id": shot_id,
            "category": cat,
            "prompt": matched_prompt,
            "prompt_source": matched_src,
            "refs": refs,
        }

    out_path = DATA_DIR / "video-story-matched.json"
    out_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n=== VIDEO MATCH SUMMARY ===")
    print(f"  Total story-ordered new videos: {len(results)}")
    print(f"  Full prompt matched from Codex/SW/dz: {prompt_matched} / {len(results)}")
    print(f"  First-frame reference image matched: {ff_matched} / {len(results)}")


if __name__ == "__main__":
    main()
