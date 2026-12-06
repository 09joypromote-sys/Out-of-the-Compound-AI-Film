# -*- coding: utf-8 -*-
"""
Download all missing Kling Web MP4 videos (~182 alternate/blooper/cloud takes)
and all 231 unique Kling Web reference images (with SHA-256 dedup against existing dz media),
match all 252 Kling records 1-to-1 with local files, assign exact 《出园》 story chronology
order & stage, and save chuyuan-showcase/data/kling-web-videos.json.
"""
import concurrent.futures
import hashlib
import json
import mimetypes
import os
import re
import ssl
import urllib.parse
import urllib.request
from pathlib import Path

from showcase_video_metadata import recover_kling_references

DZ_ROOT = Path(r".")
SHOWCASE = DZ_ROOT / "chuyuan-showcase"
DATA_DIR = SHOWCASE / "data"
MEDIA_DIR = SHOWCASE / "media"
VID_OUT = MEDIA_DIR / "videos" / "kling_web"
REF_OUT = MEDIA_DIR / "references" / "kling_web"
VID_OUT.mkdir(parents=True, exist_ok=True)
REF_OUT.mkdir(parents=True, exist_ok=True)

RAW_PATH = DATA_DIR / "kling-web-raw.json"
VSTORY_PATH = DATA_DIR / "video-story-matched.json"
URL_CACHE_PATH = DATA_DIR / "kling-web-url-cache.json"
OUT_PATH = DATA_DIR / "kling-web-videos.json"

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
VID_EXTS = {".mp4", ".mov", ".webm", ".mkv"}
SSL_CTX = ssl.create_default_context()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def norm_fn(s: str) -> str:
    stem = Path(s).stem
    stem = re.sub(r"\s*\(\d+\)\s*$", "", stem)
    return re.sub(r"[\W_]+", "", stem).lower()


def safe_filename(s: str, max_len: int = 72) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n]+', "_", s).strip(" ._")
    return s[:max_len] if s else "kling_clip"


def safe_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url.strip())
    path = urllib.parse.quote(urllib.parse.unquote(parts.path), safe="/:@!$&'()*+,;=-._~")
    query = urllib.parse.quote(urllib.parse.unquote(parts.query), safe="=&/:@!$'()*+,;?-._~")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, query, parts.fragment))


def download_bytes(url: str, timeout: int = 45):
    req = urllib.request.Request(
        safe_url(url),
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://klingai.com/",
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        return resp.read(), resp.headers.get("Content-Type", "")


def guess_img_ext(url: str, ct: str) -> str:
    pe = Path(urllib.parse.urlsplit(url).path).suffix.lower()
    if pe in IMG_EXTS:
        return pe
    c = ct.split(";")[0].strip().lower()
    return {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}.get(c, ".png")


def classify_story(prompt: str, created_at: str, fn: str, refs_raw: list) -> tuple[int, str, str]:
    """Classify any Kling video into exact 《出园》 story chronology (order, stage, shot_id)."""
    p = (prompt or "") + " " + (fn or "")
    ref_str = " ".join(str(x) for x in (refs_raw or []))
    all_t = p + " " + ref_str

    # 09: 片尾字幕卡
    if any(k in all_t for k in ("敬请期待", "探照灯", "破幕", "片尾字幕", "铁网混凝土")):
        return 90, "09 · 片尾字幕卡（探照铁网破幕《出园》与《敬请期待》）", "ENDCARD"

    # 05b: 商场女主苏念出场 (Nov 24 / 商场连廊 / 5切镜 / 红白圆珠手串)
    if any(k in all_t for k in ("商场连廊", "5切镜", "5 个硬切镜头", "5个硬切镜头", "红白圆珠", "女主商场出场", "蕾丝长裙下摆")):
        return 54, "05 · EP001 商场女主苏念出场（成片与运镜预演）", "MALL"

    # 04: EP001 R005 火锅店 (刀哥/芮姐/火锅/圆桌/敲桌)
    if any(k in all_t for k in ("火锅", "R005", "PH005", "圆桌", "敲木声", "筷尖触碗", "传黑色衣服的女人", "黑衣女人", "吃火锅")):
        return 41, "04 · EP001 R005 火锅店（芮姐与刀哥圆桌）", "R005"

    # 01: EP001 R001 后山靶场 (押解出逃者/靶场/木桩/阿才叼烟林道)
    if any(k in all_t for k in ("R001", "后山靶场", "出逃者", "木桩", "绑在", "靶场坡地", "押解", "叼烟", "林间泥路")):
        return 11, "01 · EP001 R001 后山靶场（阿才叼烟与押解）", "R001"

    # 02: EP001 R002 园区夜景航拍 / 话务大厅
    if any(k in all_t for k in ("R002", "园区夜间外景", "园区航拍", "话务大厅", "小轿车沿着道路", "俯冲", "灰白色楼群", "铁丝网高墙")) and "铁门" not in p:
        return 21, "02 · EP001 R002 园区全景与夜间航拍建立", "R002"

    # 03: EP001 R003~R004 经理办公室 (经理/阿才/唱片机/黑胶/嘘手势/扶手/办公室)
    if any(k in all_t for k in ("R003", "R004", "PH003", "PH004", "唱片机", "黑胶", "嘘手势", "真皮扶手", "敲扶手", "经理办公室", "经理人像", "经理主体", "图片1】是经理", "图片1是经理", "图片1】是阿才", "图片1是阿才", "办公桌", "绿罩台灯")):
        return 34, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003"

    # 05a: EP001 校园 / 奶奶家 / 雨亭 / 图书馆 / 食堂 / 稻田
    if any(k in all_t for k in ("奶奶", "奖状墙", "堂屋")):
        return 47, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R011"
    if any(k in all_t for k in ("稻田", "村口", "靠近马路", "乡下")):
        return 46, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R010"
    if any(k in all_t for k in ("图书馆", "自习室")):
        return 49, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R015"
    if any(k in all_t for k in ("食堂", "小餐馆", "餐馆", "黄波点", "女生保持微笑")):
        return 52, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R016"
    if any(k in all_t for k in ("雨亭", "屋檐", "避雨", "大理石")):
        return 53, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R018"
    if any(k in all_t for k in ("林荫道", "校园", "校门", "牵手", "大学", "R006", "图片1】是女主", "图片1是女主")):
        return 45, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R006"

    # 06: EP001 云南酒店遭伏 / 背叛 / 园区大铁门
    if any(k in all_t for k in ("倒在地上", "闷棍", "POV", "第一人称", "第一视角", "楼梯", "走廊", "酒店", "客房")):
        return 62, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "R034"
    if any(k in all_t for k in ("铁门", "大铁门", "园区大门", "关上铁门", "合拢", "新来的", "迎新")):
        return 64, "06 · EP001 R029~R036 云南酒店遭伏与押入园区铁门", "S058"

    # 07: EP002 工棚 / 大院列队 / 窄巷奔跑 / 水沟躲藏
    if any(k in all_t for k in ("工棚", "通铺", "床边", "想不想活")):
        return 68, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S065"
    if any(k in all_t for k in ("列队", "抱头", "蹲在", "报数", "大院")):
        return 70, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S069"
    if any(k in all_t for k in ("窄巷", "巷子", "水沟", "污水沟", "贴墙", "躲藏", "老刀")):
        return 73, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S071"

    # 08: EP003 吹哨 / 惊恐特写 / 山顶日出 / 东南亚广场脱险
    if any(k in all_t for k in ("哨子", "吹哨", "守卫")):
        return 76, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "S088"
    if any(k in all_t for k in ("山顶", "日出", "朝霞", "黎明", "远眺")):
        return 80, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "DAWN"
    if any(k in all_t for k in ("东南亚", "广场", "集市", "人群", "脱险", "茫然")):
        return 82, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "PLAZA"
    if any(k in all_t for k in ("瞳孔", "惊恐", "逃亡", "喘息", "林舟")):
        return 78, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "S089"

    # Date-based fallback matching the user's actual production schedule!
    if "10月2" in created_at or "10月3" in created_at:
        return 22, "02 · EP001 R002 园区全景与夜间航拍建立", "R002"
    if "11月0" in created_at or "11月10" in created_at or "11月21" in created_at or "11月22" in created_at or "11月23" in created_at:
        return 35, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003"
    if "11月11" in created_at or "11月12" in created_at or "11月13" in created_at or "11月14" in created_at:
        return 71, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S069"
    if "11月15" in created_at or "11月16" in created_at:
        return 77, "08 · EP003 S080~S089 吹哨追逃、山顶日出与广场脱险", "S089"
    if "11月17" in created_at or "11月18" in created_at or "11月19" in created_at or "11月20" in created_at:
        return 50, "05 · EP001 R006~R018 校园、乡下奶奶家与日常甜饵", "R013"
    if "11月24" in created_at:
        return 54, "05 · EP001 商场女主苏念出场（成片与运镜预演）", "MALL"
    return 79, "08 · 其他可灵候选镜头", ""


def main():
    raw_items = json.loads(RAW_PATH.read_text(encoding="utf-8"))
    vstory = json.loads(VSTORY_PATH.read_text(encoding="utf-8")) if VSTORY_PATH.exists() else {}

    print("1) Indexing existing local images & videos by SHA-256 and normalized filename...")
    img_sha_to_rel = {}
    vid_sha_to_rel = {}
    vid_norm_to_rel = {}

    for dp, dns, fns in os.walk(DZ_ROOT):
        dns[:] = [d for d in dns if d not in {"shot-workbench", "node_modules", "thumbs"}]
        for fn in fns:
            p = Path(dp) / fn
            ext = p.suffix.lower()
            if ext not in (IMG_EXTS | VID_EXTS):
                continue
            rel = p.resolve().relative_to(DZ_ROOT.resolve()).as_posix()
            try:
                s = sha256_file(p)
            except Exception:
                continue
            if ext in IMG_EXTS:
                img_sha_to_rel.setdefault(s, rel)
            else:
                vid_sha_to_rel.setdefault(s, rel)
                vid_norm_to_rel.setdefault(norm_fn(fn), rel)

    print(f"   Indexed {len(img_sha_to_rel)} local images, {len(vid_sha_to_rel)} local videos.")

    # Load URL cache
    url_cache = {}
    if URL_CACHE_PATH.exists():
        try:
            url_cache = {u: rel for u, rel in json.loads(URL_CACHE_PATH.read_text(encoding="utf-8")).items() if (DZ_ROOT / rel).exists()}
        except Exception:
            url_cache = {}

    # Queue downloads:
    # A) Ref images (unique URLs not in url_cache)
    # B) Missing Kling videos (where norm_fn(fn) is NOT already in vid_norm_to_rel and v URL not in url_cache)
    ref_jobs = {}
    vid_jobs = {}
    local_matched_count = 0

    for item in raw_items:
        fn = item.get("fn") or ""
        nfn = norm_fn(fn) if fn else ""
        vurl = item.get("v") or ""
        wid = str(item.get("id") or item.get("i"))

        if nfn and nfn in vid_norm_to_rel:
            url_cache[vurl] = vid_norm_to_rel[nfn]
            local_matched_count += 1
        elif vurl and vurl not in url_cache:
            stem = f"{wid}_{safe_filename(fn or ('kling_' + wid), 64)}"
            vid_jobs.setdefault(vurl, stem)

        for r in (item.get("r") or []):
            if isinstance(r, list) and len(r) >= 3 and r[1] == "image" and str(r[2]).startswith("http"):
                ru = r[2]
                if ru not in url_cache:
                    ref_jobs.setdefault(ru, f"kref_{hashlib.md5(ru.encode()).hexdigest()[:12]}")

    print(f"2) Matched {local_matched_count} Kling records to ALREADY-DOWNLOADED local final videos.")
    print(f"   Queued downloads: {len(vid_jobs)} missing MP4 videos + {len(ref_jobs)} unique reference images.")

    v_stats = {"new": 0, "dedup": 0, "fail": 0}
    r_stats = {"new": 0, "dedup": 0, "fail": 0}
    failed_urls = []

    def fetch_ref(kv):
        u, stem = kv
        try:
            data, ct = download_bytes(u, timeout=35)
            if not data:
                return u, None, "empty"
            s = hashlib.sha256(data).hexdigest().lower()
            if s in img_sha_to_rel:
                return u, ("dedup", img_sha_to_rel[s], s), None
            ext = guess_img_ext(u, ct)
            dst = REF_OUT / f"{stem}{ext}"
            dst.write_bytes(data)
            rel = dst.relative_to(DZ_ROOT).as_posix()
            return u, ("new", rel, s), None
        except Exception as e:
            return u, None, str(e)[:120]

    def fetch_vid(kv):
        u, stem = kv
        try:
            data, ct = download_bytes(u, timeout=75)
            if not data or len(data) < 10_000:
                return u, None, f"too_small:{len(data)}"
            s = hashlib.sha256(data).hexdigest().lower()
            if s in vid_sha_to_rel:
                return u, ("dedup", vid_sha_to_rel[s], s), None
            dst = VID_OUT / f"{stem}.mp4"
            dst.write_bytes(data)
            rel = dst.relative_to(DZ_ROOT).as_posix()
            return u, ("new", rel, s), None
        except Exception as e:
            return u, None, str(e)[:120]

    if ref_jobs:
        print("3) Downloading reference images (12 threads)...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = [ex.submit(fetch_ref, kv) for kv in ref_jobs.items()]
            done = 0
            for f in concurrent.futures.as_completed(futs):
                done += 1
                u, res, err = f.result()
                if res:
                    mode, rel, s = res
                    url_cache[u] = rel
                    img_sha_to_rel.setdefault(s, rel)
                    r_stats[mode] += 1
                else:
                    r_stats["fail"] += 1
                    failed_urls.append({"kind": "ref", "url": u, "err": err})
                if done % 50 == 0 or done == len(futs):
                    print(f"   Refs: {done}/{len(futs)} (new={r_stats['new']}, dedup={r_stats['dedup']}, fail={r_stats['fail']})")

    if vid_jobs:
        print("4) Downloading missing Kling MP4 videos (12 threads)...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = [ex.submit(fetch_vid, kv) for kv in vid_jobs.items()]
            done = 0
            for f in concurrent.futures.as_completed(futs):
                done += 1
                u, res, err = f.result()
                if res:
                    mode, rel, s = res
                    url_cache[u] = rel
                    vid_sha_to_rel.setdefault(s, rel)
                    v_stats[mode] += 1
                else:
                    v_stats["fail"] += 1
                    failed_urls.append({"kind": "video", "url": u, "err": err})
                if done % 25 == 0 or done == len(futs):
                    print(f"   Videos: {done}/{len(futs)} (new={v_stats['new']}, dedup={v_stats['dedup']}, fail={v_stats['fail']})")

    URL_CACHE_PATH.write_text(json.dumps(url_cache, ensure_ascii=False, indent=2), encoding="utf-8")

    # 5) Assemble final kling-web-videos.json mapping EVERY local/downloaded Kling video!
    print("5) Assembling kling-web-videos.json with story order, full prompts & refs...")
    recovered_bindings = recover_kling_references(raw_items, url_cache)
    out_records = []
    seen_rels = set()

    for item in raw_items:
        vurl = item.get("v") or ""
        rel = url_cache.get(vurl)
        if not rel or not (DZ_ROOT / rel).exists():
            continue
        if rel in seen_rels:
            continue
        seen_rels.add(rel)

        refs, ref_status = recovered_bindings.get(str(item.get("id") or ""), ([], "unknown"))

        is_local_final = "/videos/final/" in rel
        # Inherit visually-verified story order if this video was in video-story-matched.json!
        if rel in vstory:
            vs = vstory[rel]
            order = vs["story_order"]
            stage = vs["story_stage"]
            shot_id = vs["shot_id"]
            cat = vs.get("category") or "final"
        else:
            order, stage, shot_id = classify_story(item.get("p", ""), item.get("t", ""), item.get("fn", ""), item.get("r", []))
            # Local user-downloaded clips = final (成片); cloud-only un-downloaded alternate takes = blooper (穿帮/候选)
            cat = "final" if is_local_final else "blooper"

        out_records.append({
            "rel": rel,
            "work_id": str(item.get("id") or ""),
            "created_at": item.get("t") or "",
            "kling_filename": item.get("fn") or "",
            "model": item.get("m") or "",
            "prompt": (item.get("p") or "").strip(),
            "refs": refs,
            "ref_status": ref_status,
            "category": cat,
            "story_order": order,
            "story_stage": stage,
            "shot_id": shot_id,
            "is_cloud_extra": not is_local_final,
        })

    OUT_PATH.write_text(json.dumps(out_records, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== KLING WEB INGESTION SUMMARY ===")
    print(json.dumps({
        "total_raw_records": len(raw_items),
        "matched_local_finals": sum(1 for r in out_records if not r["is_cloud_extra"]),
        "downloaded_cloud_takes": sum(1 for r in out_records if r["is_cloud_extra"]),
        "total_mapped_videos": len(out_records),
        "ref_download_stats": r_stats,
        "video_download_stats": v_stats,
        "failed_count": len(failed_urls),
    }, ensure_ascii=False, indent=2))
    if failed_urls:
        print("Failed samples:", failed_urls[:10])


if __name__ == "__main__":
    main()
