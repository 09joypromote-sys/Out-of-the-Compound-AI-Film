# -*- coding: utf-8 -*-
"""
Ingest ToAPIs exported Excel task log (toapis-task-log.xlsx),
exclude non-Chuyuan (wedding face-swap) tasks, download/deduplicate all
reference images and any missing result files, match 1-to-1 with local
assets, and save toapis-xlsx-matched.json.
"""
import concurrent.futures
import hashlib
import json
import mimetypes
import os
import re
import ssl
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from PIL import Image, ImageFile

ImageFile.LOAD_TRUNCATED_IMAGES = True
Image.MAX_IMAGE_PIXELS = None

DZ_ROOT = Path(r".")
SHOWCASE = DZ_ROOT / "chuyuan-showcase"
DATA_DIR = SHOWCASE / "data"
MEDIA_DIR = SHOWCASE / "media"
THUMBS_DIR = SHOWCASE / "thumbs"
REF_OUT = MEDIA_DIR / "references" / "toapis"
RES_IMG_OUT = MEDIA_DIR / "results" / "toapis"
RES_AUD_OUT = MEDIA_DIR / "audio" / "toapis"

for d in (REF_OUT, RES_IMG_OUT, RES_AUD_OUT, THUMBS_DIR):
    d.mkdir(parents=True, exist_ok=True)

XLSX_PATH = DATA_DIR / "toapis-task-log.xlsx"
ENRICHED_PATH = DATA_DIR / "toapis-enriched.json"
URL_CACHE_PATH = DATA_DIR / "toapis-url-cache.json"
OUT_PATH = DATA_DIR / "toapis-xlsx-matched.json"

WEDDING_KEYWORDS = (
    "新娘", "新郎", "凤冠", "婚纱", "花船", "红汉服", "吉服",
    "旗袍", "民国制服", "中式婚礼", "婚照", "结婚", "嫁衣",
)

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
AUD_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"}
VID_EXTS = {".mp4", ".mov", ".webm", ".mkv"}

SSL_CTX = ssl.create_default_context()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def build_existing_indexes():
    """Index existing media files by SHA-256 and basename."""
    sha_to_rel = {}
    name_to_rel = {}
    for root, _, files in os.walk(MEDIA_DIR):
        for fn in files:
            p = Path(root) / fn
            ext = p.suffix.lower()
            if ext not in (IMG_EXTS | AUD_EXTS | VID_EXTS):
                continue
            rel = p.relative_to(DZ_ROOT).as_posix()
            name_to_rel.setdefault(fn.lower(), rel)
            try:
                sha_to_rel.setdefault(sha256_file(p), rel)
            except Exception:
                pass
    return sha_to_rel, name_to_rel


def safe_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url.strip())
    path = urllib.parse.quote(urllib.parse.unquote(parts.path), safe="/:@!$&'()*+,;=-._~")
    query = urllib.parse.quote(urllib.parse.unquote(parts.query), safe="=&/:@!$'()*+,;?-._~")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, query, parts.fragment))


def guess_ext(url: str, content_type: str, default_ext: str) -> str:
    path_ext = Path(urllib.parse.urlsplit(url).path).suffix.lower()
    if path_ext in (IMG_EXTS | AUD_EXTS | VID_EXTS):
        return path_ext
    if content_type:
        ct = content_type.split(";")[0].strip().lower()
        mapping = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/webp": ".webp",
            "image/gif": ".gif",
            "audio/mpeg": ".mp3",
            "audio/mp3": ".mp3",
            "audio/wav": ".wav",
            "audio/x-wav": ".wav",
            "audio/mp4": ".m4a",
            "video/mp4": ".mp4",
        }
        if ct in mapping:
            return mapping[ct]
        guessed = mimetypes.guess_extension(ct)
        if guessed:
            return guessed
    return default_ext


def download_url_bytes(url: str, timeout: int = 35):
    req = urllib.request.Request(
        safe_url(url),
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as resp:
        data = resp.read()
        ct = resp.headers.get("Content-Type", "")
        return data, ct


def make_thumb(img_path: Path, max_side: int = 480):
    """Return (thumb_rel, w, h) for an image, generating <=480px WebP thumbnail."""
    rel = img_path.relative_to(DZ_ROOT).as_posix()
    key = hashlib.md5(rel.encode("utf-8")).hexdigest()[:16]
    thumb_path = THUMBS_DIR / f"{key}.webp"
    w = h = 0
    try:
        with Image.open(img_path) as im:
            w, h = im.size
            if not thumb_path.exists():
                im_rgb = im.convert("RGB") if im.mode not in ("RGB", "RGBA") else im.copy()
                im_rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                im_rgb.save(thumb_path, "WEBP", quality=78, method=4)
    except Exception:
        return None, w, h
    return thumb_path.relative_to(DZ_ROOT).as_posix(), w, h


def extract_refs_from_params(params: dict) -> list[str]:
    urls = []
    seen = set()

    def add(u):
        if isinstance(u, str):
            u = u.strip()
            if u.startswith("http") and u not in seen:
                seen.add(u)
                urls.append(u)

    for k in ("image_urls", "images", "reference_images", "input_images"):
        val = params.get(k)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    add(item)
                elif isinstance(item, dict):
                    add(item.get("url") or item.get("image_url"))
        elif isinstance(val, str):
            add(val)

    for k in ("image_url", "image", "first_frame_image", "last_frame_image", "mask_url"):
        add(params.get(k))

    return urls


def main():
    import openpyxl

    print("1) Indexing existing local media...")
    sha_to_rel, name_to_rel = build_existing_indexes()
    print(f"   Indexed {len(sha_to_rel)} unique local files.")

    # Load existing toapis-enriched.json mapping (task_id -> local_results)
    enriched_by_tid = {}
    if ENRICHED_PATH.exists():
        enr = json.loads(ENRICHED_PATH.read_text(encoding="utf-8"))
        for t in enr.get("tasks", []):
            tid = t.get("task_id")
            if tid:
                enriched_by_tid[tid] = t

    # Load URL cache if present
    url_cache = {}
    if URL_CACHE_PATH.exists():
        try:
            url_cache = json.loads(URL_CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            url_cache = {}
    # Verify cached paths still exist
    url_cache = {u: rel for u, rel in url_cache.items() if (DZ_ROOT / rel).exists()}

    # Pre-seed url_cache from enriched_by_tid
    for tid, t in enriched_by_tid.items():
        for lr in t.get("local_results", []):
            u = lr.get("url")
            rel = lr.get("rel")
            if u and rel and (DZ_ROOT / rel).exists():
                url_cache[u] = rel

    print("2) Parsing Excel task log...")
    wb = openpyxl.load_workbook(XLSX_PATH, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()

    tasks = []
    wedding_excluded = []
    download_jobs = {}  # url -> (kind, prefix_hint)

    for r in rows[1:]:
        if not r or not r[0]:
            continue
        tid = str(r[0]).strip()
        created_at = str(r[1] or "").strip().replace("/", "-")
        completed_at = str(r[3] or "").strip().replace("/", "-")
        task_type = str(r[4] or "").strip()
        model = str(r[5] or "").strip()
        status = str(r[6] or "").strip()
        duration = str(r[8] or "").strip()
        credits = str(r[9] or "").strip()
        fail_reason = str(r[10] or "").strip()
        res_raw = str(r[11] or "").strip()
        req_raw = str(r[12] or "").strip()

        params = {}
        try:
            params = json.loads(req_raw) if req_raw else {}
        except Exception:
            params = {"raw": req_raw}

        prompt = str(params.get("prompt") or "").strip()
        title = str(params.get("title") or "").strip()
        style = str(params.get("style") or "").strip()
        if not prompt and (title or style):
            prompt = " | ".join(x for x in (title, style) if x)

        # Exclude non-Chuyuan wedding face-swap tasks
        check_text = f"{prompt} {title}"
        if any(kw in check_text for kw in WEDDING_KEYWORDS):
            wedding_excluded.append({"task_id": tid, "created_at": created_at, "prompt": prompt[:80]})
            continue

        ref_urls = extract_refs_from_params(params)
        res_urls = [line.strip() for line in res_raw.splitlines() if line.strip().startswith("http")]

        # Queue downloads for uncached URLs
        is_audio = (task_type == "音乐生成") or tid.startswith("tsk_aud_")
        for idx, u in enumerate(ref_urls):
            if u not in url_cache:
                download_jobs.setdefault(u, ("ref", f"ref_{hashlib.md5(u.encode()).hexdigest()[:12]}"))
        for idx, u in enumerate(res_urls):
            if u not in url_cache:
                # Check if filename already exists locally
                fn = Path(urllib.parse.urlsplit(u).path).name.lower()
                if fn and fn in name_to_rel:
                    url_cache[u] = name_to_rel[fn]
                else:
                    kind = "aud" if is_audio else "res"
                    download_jobs.setdefault(u, (kind, f"{tid}_{idx+1}"))

        tasks.append({
            "task_id": tid,
            "created_at": created_at,
            "completed_at": completed_at,
            "task_type": task_type,
            "model": model,
            "status": status,
            "duration": duration,
            "credits": credits,
            "fail_reason": fail_reason,
            "prompt": prompt,
            "title": title,
            "style": style,
            "size": str(params.get("size") or params.get("aspect_ratio") or ""),
            "ref_urls": ref_urls,
            "res_urls": res_urls,
        })

    print(f"   Chuyuan tasks: {len(tasks)} (excluded {len(wedding_excluded)} wedding tasks)")
    print(f"   URLs to download: {len(download_jobs)} (refs + missing results)")

    stats = {"downloaded": 0, "dedup_existing": 0, "failed": 0}
    failed_urls = []

    def fetch_one(item):
        url, (kind, stem) = item
        try:
            data, ct = download_url_bytes(url)
            if not data:
                return url, None, "empty"
            digest = hashlib.sha256(data).hexdigest()
            if digest in sha_to_rel:
                return url, ("dedup", sha_to_rel[digest], digest), None
            default_ext = ".mp3" if kind == "aud" else ".png"
            ext = guess_ext(url, ct, default_ext)
            out_dir = REF_OUT if kind == "ref" else (RES_AUD_OUT if kind == "aud" else RES_IMG_OUT)
            out_path = out_dir / f"{stem}{ext}"
            out_path.write_bytes(data)
            rel = out_path.relative_to(DZ_ROOT).as_posix()
            return url, ("new", rel, digest), None
        except Exception as e:
            return url, None, str(e)[:120]

    if download_jobs:
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = [ex.submit(fetch_one, it) for it in download_jobs.items()]
            done = 0
            total = len(futs)
            for f in concurrent.futures.as_completed(futs):
                done += 1
                url, res, err = f.result()
                if res:
                    mode, rel, digest = res
                    url_cache[url] = rel
                    sha_to_rel.setdefault(digest, rel)
                    if mode == "new":
                        stats["downloaded"] += 1
                    else:
                        stats["dedup_existing"] += 1
                else:
                    stats["failed"] += 1
                    failed_urls.append({"url": url, "error": err})
                if done % 50 == 0 or done == total:
                    print(f"   Progress: {done}/{total} (new={stats['downloaded']}, dedup={stats['dedup_existing']}, fail={stats['failed']})")

    URL_CACHE_PATH.write_text(json.dumps(url_cache, ensure_ascii=False, indent=2), encoding="utf-8")

    print("3) Generating <=480px WebP thumbnails and assembling 1-to-1 matched records...")
    thumb_cache = {}  # rel -> (thumb_rel, w, h)

    def resolve_media(url: str, is_audio: bool = False):
        rel = url_cache.get(url)
        if not rel:
            return None
        p = DZ_ROOT / rel
        if not p.exists():
            return None
        ext = p.suffix.lower()
        if ext in AUD_EXTS or is_audio:
            return {"url": url, "rel": rel, "kind": "audio"}
        if ext in VID_EXTS:
            return {"url": url, "rel": rel, "kind": "video"}
        if rel not in thumb_cache:
            thumb_cache[rel] = make_thumb(p, 480)
        th, w, h = thumb_cache[rel]
        return {"url": url, "rel": rel, "thumb": th, "w": w, "h": h, "kind": "image"}

    matched_tasks = []
    matched_with_result = 0
    matched_with_refs = 0
    total_ref_links = 0
    total_res_links = 0

    for t in tasks:
        is_aud = (t["task_type"] == "音乐生成") or t["task_id"].startswith("tsk_aud_")
        refs = []
        for u in t["ref_urls"]:
            m = resolve_media(u, is_audio=False)
            if m:
                refs.append(m)
        results = []
        for u in t["res_urls"]:
            m = resolve_media(u, is_audio=is_aud)
            if m:
                results.append(m)

        # Fallback: check enriched_by_tid local_results if res_urls was empty
        if not results and t["task_id"] in enriched_by_tid:
            for lr in enriched_by_tid[t["task_id"]].get("local_results", []):
                rel = lr.get("rel")
                if rel and (DZ_ROOT / rel).exists():
                    url_cache[lr.get("url", rel)] = rel
                    m = resolve_media(lr.get("url", rel), is_audio=is_aud)
                    if m:
                        results.append(m)

        if results:
            matched_with_result += 1
            total_res_links += len(results)
        if refs:
            matched_with_refs += 1
            total_ref_links += len(refs)

        matched_tasks.append({
            "task_id": t["task_id"],
            "created_at": t["created_at"],
            "completed_at": t["completed_at"],
            "task_type": t["task_type"],
            "model": t["model"],
            "status": t["status"],
            "duration": t["duration"],
            "credits": t["credits"],
            "fail_reason": t["fail_reason"],
            "prompt": t["prompt"],
            "title": t["title"],
            "style": t["style"],
            "size": t["size"],
            "refs": refs,
            "results": results,
        })

    summary = {
        "total_xlsx_rows": len(rows) - 1,
        "wedding_excluded": len(wedding_excluded),
        "chuyuan_tasks": len(matched_tasks),
        "succeeded_tasks": sum(1 for t in matched_tasks if t["status"] == "成功"),
        "failed_tasks": sum(1 for t in matched_tasks if t["status"] != "成功"),
        "matched_with_result": matched_with_result,
        "matched_with_refs": matched_with_refs,
        "total_ref_links": total_ref_links,
        "total_res_links": total_res_links,
        "download_stats": stats,
        "failed_urls_count": len(failed_urls),
    }

    OUT_PATH.write_text(
        json.dumps(
            {"summary": summary, "wedding_excluded": wedding_excluded, "failed_urls": failed_urls[:30], "tasks": matched_tasks},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
