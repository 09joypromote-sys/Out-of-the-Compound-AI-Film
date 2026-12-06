#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《出园》全流程资产归档、剪切转移、去重、缩略图压缩与 Manifest 构建脚本
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageFile

from showcase_poster_metadata import poster_metadata
from showcase_shotworkbench_images import shotworkbench_images
from showcase_video_metadata import missing_image_slots, office_substage, recover_kling_references

ImageFile.LOAD_TRUNCATED_IMAGES = True

DZ_ROOT = Path(r".")
SHOWCASE = DZ_ROOT / "chuyuan-showcase"
DATA_DIR = SHOWCASE / "data"
MEDIA_DIR = SHOWCASE / "media"
THUMBS_DIR = MEDIA_DIR / "thumbs"
VIDEO_COMPARISON_DIR = MEDIA_DIR / "videos" / "comparison-frames"

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
VID_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
AUD_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg"}
ALL_MEDIA_EXTS = IMG_EXTS | VID_EXTS | AUD_EXTS

CHARACTERS = [
    ("林舟", ["林舟", "linzhou", "男主", "大学生", "舟舟", "C001", "校园男主", "黑白格纹"]),
    ("苏念", ["苏念", "sunian", "女主", "甜饵", "C002", "蓝裙", "商场"]),
    ("老刀", ["老刀", "laodao", "C003"]),
    ("芮姐", ["芮姐", "张芮", "ruijie", "C004"]),
    ("江哥", ["江哥", "jiangge", "C005"]),
    ("经理", ["经理", "manager", "jingli", "C007", "办公室", "耳机"]),
    ("阿才", ["阿才", "acai", "才哥", "C008"]),
    ("阿生", ["阿生", "asheng", "C011"]),
    ("围栏主管", ["围栏主管", "C012"]),
    ("奶奶", ["奶奶", "nainai", "老屋", "鸡群"]),
    ("守卫与出逃者", ["守卫", "出逃者", "C006", "C009", "C010", "靶场"]),
]

for d in [
    DATA_DIR,
    DATA_DIR / "shotworkbench-projects",
    THUMBS_DIR,
    MEDIA_DIR / "characters" / "kling-elements",
    MEDIA_DIR / "references",
    MEDIA_DIR / "images",
    MEDIA_DIR / "videos" / "final",
    MEDIA_DIR / "videos" / "blooper",
    MEDIA_DIR / "videos" / "previs",
    MEDIA_DIR / "videos" / "archive",
    MEDIA_DIR / "audio",
    MEDIA_DIR / "posters",
    MEDIA_DIR / "shotworkbench",
]:
    d.mkdir(parents=True, exist_ok=True)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rel_to_dz(path: Path) -> str:
    return path.resolve().relative_to(DZ_ROOT.resolve()).as_posix()


def detect_chars(text: str) -> list[str]:
    if not text:
        return []
    low = text.lower()
    found = []
    for name, kws in CHARACTERS:
        if any(k.lower() in low for k in kws):
            found.append(name)
    return found


def safe_download(url: str, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 0:
        return True
    try:
        parts = urllib.parse.urlsplit(url)
        safe_url = urllib.parse.urlunsplit((
            parts.scheme, parts.netloc,
            urllib.parse.quote(parts.path, safe="/%"),
            urllib.parse.quote(parts.query, safe="=&%+-_."),
            parts.fragment,
        ))
        req = urllib.request.Request(safe_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=45) as resp, open(dest, "wb") as out:
            shutil.copyfileobj(resp, out)
        return dest.exists() and dest.stat().st_size > 0
    except Exception as e:
        print(f"  [WARN] download failed {dest.name}: {e}")
        return False


def make_image_thumb(src: Path, digest: str) -> tuple[str | None, int, int]:
    """Generate compressed <=480px WebP thumbnail, return (rel_thumb_path, orig_w, orig_h)."""
    thumb_path = THUMBS_DIR / f"img_{digest[:16]}.webp"
    w, h = 0, 0
    try:
        with Image.open(src) as im:
            w, h = im.size
            if not thumb_path.exists():
                im_conv = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
                im_conv.thumbnail((480, 480), Image.Resampling.LANCZOS)
                im_conv.save(thumb_path, "WEBP", quality=72, method=4)
        return rel_to_dz(thumb_path), w, h
    except Exception as e:
        print(f"  [WARN] thumb failed {src.name}: {e}")
        return None, w, h


def make_video_thumb_and_meta(src: Path, digest: str) -> tuple[str | None, float, int, int]:
    """Extract 480px JPEG poster frame + duration/resolution via ffmpeg/ffprobe."""
    thumb_path = THUMBS_DIR / f"vid_{digest[:16]}.jpg"
    dur, w, h = 0.0, 0, 0
    try:
        pr = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height:format=duration",
                "-of", "json", str(src),
            ],
            capture_output=True, text=True, timeout=15,
        )
        if pr.returncode == 0 and pr.stdout.strip():
            info = json.loads(pr.stdout)
            if info.get("streams"):
                w = int(info["streams"][0].get("width") or 0)
                h = int(info["streams"][0].get("height") or 0)
            if info.get("format", {}).get("duration"):
                dur = round(float(info["format"]["duration"]), 2)
    except Exception:
        pass
    if not thumb_path.exists():
        try:
            seek = min(1.0, dur * 0.2) if dur > 0 else 0.5
            subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", str(seek), "-i", str(src),
                    "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "5",
                    str(thumb_path),
                ],
                capture_output=True, timeout=20,
            )
        except Exception:
            pass
    return (rel_to_dz(thumb_path) if thumb_path.exists() else None), dur, w, h


def make_video_comparison_ref(video: dict) -> dict | None:
    """Extract a frame from this video for visual comparison."""
    VIDEO_COMPARISON_DIR.mkdir(parents=True, exist_ok=True)
    frame = VIDEO_COMPARISON_DIR / f"{video['sha256']}.jpg"
    seconds = min(1.0, video["duration"] * .2) if video["duration"] else .5
    if not frame.is_file():
        pending = frame.with_suffix(f".{os.getpid()}.jpg")
        try:
            run = subprocess.run(
                ["ffmpeg", "-nostdin", "-y", "-v", "error", "-ss", str(seconds),
                 "-i", str(DZ_ROOT / video["rel"]), "-frames:v", "1", "-q:v", "2", str(pending)],
                capture_output=True, timeout=30,
            )
            if run.returncode == 0 and pending.is_file() and pending.stat().st_size:
                pending.replace(frame)
        except (OSError, subprocess.TimeoutExpired):
            pass
        finally:
            pending.unlink(missing_ok=True)
    if not frame.is_file():
        if not video.get("thumb"):
            return None
        frame = DZ_ROOT / video["thumb"]
    thumb, _, _ = make_image_thumb(frame, sha256_file(frame))
    if not thumb:
        return None
    return {"rel": rel_to_dz(frame), "thumb": thumb, "role": "本片取帧",
            "description": f"{seconds:.2f} 秒"}


def get_audio_duration(src: Path) -> float:
    try:
        pr = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(src)],
            capture_output=True, text=True, timeout=10,
        )
        if pr.returncode == 0 and pr.stdout.strip():
            return round(float(pr.stdout.strip()), 2)
    except Exception:
        pass
    return 0.0


def classify_video(name: str, rel_path: str) -> tuple[str, str]:
    """Return (video_category, auto_reason). Categories: final, blooper, previs, archive."""
    s = (name + " " + rel_path).lower()
    if any(k in s for k in ["白模", "运镜参考", "previs", "mall-oneshot"]):
        return "previs", "运镜白模/前期预演参考"
    if any(k in s for k in ["穿帮", "失败", "blooper", "bug", "error", "畸形"]):
        return "blooper", "穿帮/生成瑕疵记录"
    if any(k in s for k in ["4k双语版", "11月27日.mp4", "11月16日", "11月18日.mp4", "11月12日(1)", "trailer", "成片", "宣传片"]):
        return "final", "成片/剪辑导出版本"
    if "屏幕录制" in s:
        return "archive", "制作过程录屏"
    if any(k in s for k in ["kling_", "经理与阿才", "办公室视频制作", "r001", "6f04fae4", "生成视频"]):
        return "final", "AI生成镜头成片（可按审片结果切换为穿帮）"
    return "archive", "过程测试视频"


def main():
    xlsx_matched_path = DATA_DIR / "toapis-xlsx-matched.json"
    xd = json.loads(xlsx_matched_path.read_text(encoding="utf-8")) if xlsx_matched_path.exists() else None
    wedding_task_ids = {
        task["task_id"].lower() for task in (xd or {}).get("wedding_excluded", [])
    }
    toapis_image_task_id = re.compile(r"^(tsk_img_[a-z0-9]+)(?:_|$)", re.IGNORECASE)

    print("=== Step 1: Download Kling cloud assets (Elements + R001 video) ===")
    kling_elements = []
    for fname in ["kling-element-acai.json", "kling-element-jingli.json"]:
        fp = DATA_DIR / fname
        if not fp.exists():
            continue
        raw = json.loads(fp.read_text(encoding="utf-8-sig"))
        body = raw.get("body", {})
        el_name = (body.get("name") or fname).strip()
        el_id = body.get("id", "")
        el_dir = MEDIA_DIR / "characters" / "kling-elements" / f"{el_id}_{el_name}"
        el_dir.mkdir(parents=True, exist_ok=True)
        res = body.get("resource", {})
        downloaded_refs = []
        if res.get("cover"):
            dest = el_dir / f"{el_name}_cover.png"
            if safe_download(res["cover"], dest):
                downloaded_refs.append({"role": "cover", "path": rel_to_dz(dest)})
        for sec in res.get("secondary", []):
            sname = sec.get("name", "ref")
            dest = el_dir / f"{el_name}_{sname}.png"
            if sec.get("url") and safe_download(sec["url"], dest):
                downloaded_refs.append({"role": sname, "path": rel_to_dz(dest)})
        voice_rel = None
        if res.get("voice"):
            vdest = el_dir / f"{el_name}_voice.mp3"
            if safe_download(res["voice"], vdest):
                voice_rel = rel_to_dz(vdest)
        kling_elements.append({
            "id": el_id,
            "name": el_name,
            "description": body.get("description", ""),
            "tags": body.get("tags", []),
            "refs": downloaded_refs,
            "voice": voice_rel,
        })
        print(f"  Kling Element [{el_name}]: {len(downloaded_refs)} images, voice={bool(voice_rel)}")

    kling_r001_video = None
    r001_q = DATA_DIR / "kling-query-R001.json"
    if r001_q.exists():
        raw = json.loads(r001_q.read_text(encoding="utf-8-sig"))
        works = raw.get("body", {}).get("works", [])
        if works:
            w0 = works[0]
            vurl = w0.get("urlWithoutWatermark") or w0.get("url")
            if vurl:
                vdest = MEDIA_DIR / "videos" / "archive" / "Kling_R001_3s_Demo_AV7Hikdf.mp4"
                if safe_download(vurl, vdest):
                    kling_r001_video = rel_to_dz(vdest)
                    print(f"  Downloaded Kling R001 3s Demo video: {kling_r001_video}")

    print("\n=== Step 2: Backup ShotWorkbench project.json files before moving media ===")
    sw_root = Path(os.environ["APPDATA"]) / "ShotWorkbench"
    sw_projects_root = sw_root / "projects"
    sw_projects_meta = []
    sw_asset_id_to_new_rel = {}

    sw_project_ids = [
        "b3b509f8-9c8c-4aba-aff7-7628e75de065",
        "9df6209f-d770-4f89-9342-eeed384a3334",
        "ac29159a-0d28-4958-95d7-1c7bfdf3f594",
        "bffdd975-10d8-474e-a9ad-0416cd88a829",
    ]
    for pid in sw_project_ids:
        pjson = sw_projects_root / pid / "project.json"
        if pjson.exists():
            backup_dst = DATA_DIR / "shotworkbench-projects" / f"{pid}_project.json"
            shutil.copy2(pjson, backup_dst)
            sw_projects_meta.append((pid, json.loads(pjson.read_text(encoding="utf-8"))))
            print(f"  Backed up project.json for {pid[:8]}")

    # Also copy creative-jobs.json, jobs.json, prompt-library.json for archival
    for jf in ["creative-jobs.json", "jobs.json", "prompt-library.json"]:
        src = sw_root / jf
        if src.exists():
            shutil.copy2(src, DATA_DIR / f"shotworkbench_{jf}")

    print("\n=== Step 3: Move (cut) all external ChuYuan assets into dz/chuyuan-showcase/media ===")
    transfer_audit = []
    hash_to_canonical = {}

    def move_file_with_audit(src: Path, dest_dir: Path, source_label: str, custom_name: str | None = None):
        if not src.exists() or not src.is_file():
            return None
        ext = src.suffix.lower()
        digest = sha256_file(src)
        dest_dir.mkdir(parents=True, exist_ok=True)
        fname = custom_name or src.name
        dest = dest_dir / fname
        # Avoid overwrite collision with different content
        if dest.exists() and sha256_file(dest) != digest:
            dest = dest_dir / f"{dest.stem}_{digest[:8]}{dest.suffix}"

        action = "moved"
        try:
            os.chmod(src, 0o666)
        except Exception:
            pass
        if digest in hash_to_canonical and Path(hash_to_canonical[digest]).exists():
            # Duplicate content: still remove source (cut semantics) and map to canonical
            canonical_path = Path(hash_to_canonical[digest])
            try:
                src.unlink()
                action = "dedup_removed_source"
            except Exception as e:
                action = f"dedup_unlink_failed:{e}"
            final_path = canonical_path
        else:
            try:
                shutil.move(str(src), str(dest))
                final_path = dest
                hash_to_canonical[digest] = str(final_path)
            except Exception as e:
                print(f"  [WARN] move failed {src}: {e}")
                return None

        transfer_audit.append({
            "source_group": source_label,
            "original_path": str(src),
            "new_path": str(final_path),
            "rel_path": rel_to_dz(final_path),
            "sha256": digest,
            "action": action,
            "ext": ext,
        })
        return final_path

    # Pre-index existing files inside dz (excl shot-workbench and chuyuan-showcase) so dedup knows them
    for dp, dns, fns in os.walk(DZ_ROOT):
        dns[:] = [d for d in dns if d not in {"shot-workbench", "node_modules", "chuyuan-showcase"}]
        for f in fns:
            p = Path(dp) / f
            if p.suffix.lower() in ALL_MEDIA_EXTS:
                try:
                    d = sha256_file(p)
                    hash_to_canonical.setdefault(d, str(p))
                except Exception:
                    pass

    # 3a. Move ShotWorkbench project media/exports/generation files
    for pid in sw_project_ids:
        pdir = sw_projects_root / pid
        if not pdir.exists():
            continue
        for sub in ["media", "exports", "generation"]:
            sdir = pdir / sub
            if not sdir.exists():
                continue
            for fp in list(sdir.rglob("*")):
                if not fp.is_file():
                    continue
                if fp.suffix.lower() in ALL_MEDIA_EXTS:
                    asset_stem = fp.stem
                    target_sub = MEDIA_DIR / "shotworkbench" / pid[:8] / sub
                    moved = move_file_with_audit(fp, target_sub, f"ShotWorkbench:{pid[:8]}:{sub}")
                    if moved:
                        sw_asset_id_to_new_rel[asset_stem] = rel_to_dz(moved)
                        sw_asset_id_to_new_rel[fp.name] = rel_to_dz(moved)

    # 3b. Move D:\shot ChuYuan assets (excluding app/code directories)
    d_shot = Path(r"D:\shot")
    d_shot_excl = {"ShotWorkbench", "shot-workbench-ui-overhaul", "dsh-shot-workbench", "dsh-image-annotator", "dsh-image-generation-release", "node_modules"}
    if d_shot.exists():
        for item in list(d_shot.iterdir()):
            if item.name in d_shot_excl:
                continue
            if item.is_dir():
                for fp in list(item.rglob("*")):
                    if fp.is_file() and fp.suffix.lower() in ALL_MEDIA_EXTS:
                        dest_dir = MEDIA_DIR / "characters" / "男主三视图资产" if "男主" in item.name else (MEDIA_DIR / "references" / "d_shot" / item.name)
                        move_file_with_audit(fp, dest_dir, f"D:\\shot\\{item.name}")
            elif item.is_file():
                if item.suffix.lower() in ALL_MEDIA_EXTS:
                    move_file_with_audit(item, MEDIA_DIR / "images" / "d_shot", "D:\\shot")
                elif item.name in {"密林夜逃_九帧反推提示词.md", "prompt-reverse.txt", "req_p1.json", "res_p1.json", "res_p2.json", "res_p3.json", "res_p4.json", "res_p5.json", "tasks.tsv"}:
                    shutil.copy2(item, DATA_DIR / f"d_shot_{item.name}")

    # 3c. Move Desktop ChuYuan media files (2026-10-23 .. 2026-11-28, strict whitelist/exclusion)
    desktop = Path(r"~\Desktop")
    desktop_exclude_names = {"829ad3699161b6700e10119481c20111.jpg", "file.webp", "21433351dadd6cb38c0b96e61d2e1505.png", "92d697230a2d0e1debf8918199c50b31.jpg"}
    cutoff_desktop = datetime(2026, 10, 23, 0, 0).timestamp()
    for fp in list(desktop.iterdir()):
        if not fp.is_file():
            continue
        if fp.name in desktop_exclude_names:
            continue
        ext = fp.suffix.lower()
        if ext in ALL_MEDIA_EXTS and fp.stat().st_mtime >= cutoff_desktop:
            if ext in VID_EXTS:
                cat, _ = classify_video(fp.name, "Desktop")
                move_file_with_audit(fp, MEDIA_DIR / "videos" / cat, "Desktop")
            elif ext in AUD_EXTS:
                move_file_with_audit(fp, MEDIA_DIR / "audio", "Desktop")
            else:
                move_file_with_audit(fp, MEDIA_DIR / "images" / "desktop", "Desktop")

    # Move Desktop\11月16日 and Desktop\11月18日
    for dname in ["11月16日", "11月18日"]:
        ddir = desktop / dname
        if ddir.exists():
            for fp in list(ddir.rglob("*")):
                if fp.is_file() and fp.suffix.lower() in ALL_MEDIA_EXTS:
                    ext = fp.suffix.lower()
                    if ext in VID_EXTS:
                        move_file_with_audit(fp, MEDIA_DIR / "videos" / "final", f"Desktop\\{dname}")
                    elif ext in AUD_EXTS:
                        move_file_with_audit(fp, MEDIA_DIR / "audio", f"Desktop\\{dname}")
                    else:
                        move_file_with_audit(fp, MEDIA_DIR / "images" / "desktop", f"Desktop\\{dname}")

    # 3d. Move Downloads ChuYuan files (strictly >= 2026-11-04 + 出园_宣传片已选镜头.txt)
    downloads = Path(os.environ["USERPROFILE"]) / "Downloads"
    cutoff_dl = datetime(2026, 11, 4, 0, 0).timestamp()
    for fp in list(downloads.iterdir()):
        if not fp.is_file():
            continue
        if fp.name == "出园_宣传片已选镜头.txt":
            shutil.move(str(fp), str(DATA_DIR / fp.name))
            continue
        ext = fp.suffix.lower()
        if ext in ALL_MEDIA_EXTS and fp.stat().st_mtime >= cutoff_dl:
            if ext in VID_EXTS:
                cat, _ = classify_video(fp.name, "Downloads")
                move_file_with_audit(fp, MEDIA_DIR / "videos" / cat, "Downloads")
            elif ext in AUD_EXTS:
                move_file_with_audit(fp, MEDIA_DIR / "audio", "Downloads")
            else:
                move_file_with_audit(fp, MEDIA_DIR / "images" / "downloads", "Downloads")

    # 3e. Move Documents\ChatGPT\AI打工人\output\11-28-出园开源封面
    doc_cover = Path(r"~\Documents\ChatGPT\AI打工人\output\11-28-出园开源封面")
    if doc_cover.exists():
        for fp in list(doc_cover.rglob("*")):
            if fp.is_file() and fp.suffix.lower() in ALL_MEDIA_EXTS:
                move_file_with_audit(fp, MEDIA_DIR / "posters" / "11-28-出园开源封面", "Documents:11-28-出园开源封面")

    audit_path = DATA_DIR / "transfer-audit.json"
    if transfer_audit:
        existing_audit = []
        if audit_path.exists():
            try:
                existing_audit = json.loads(audit_path.read_text(encoding="utf-8"))
            except Exception:
                existing_audit = []
        combined_audit = existing_audit + transfer_audit
        audit_path.write_text(json.dumps(combined_audit, ensure_ascii=False, indent=2), encoding="utf-8")
        moved_total_count = len(combined_audit)
    elif audit_path.exists():
        try:
            moved_total_count = len(json.loads(audit_path.read_text(encoding="utf-8")))
        except Exception:
            moved_total_count = 0
    else:
        moved_total_count = 0
    print(f"  Transfer complete: {len(transfer_audit)} newly moved (total audited: {moved_total_count}).")

    print("\n=== Step 4: Index ALL media files in dz & generate compressed thumbnails ===")
    all_images = []
    all_videos = []
    all_audios = []
    seen_rel = set()
    rel_to_item = {}

    for dp, dns, fns in os.walk(DZ_ROOT):
        dns[:] = [
            d for d in dns if d not in {"shot-workbench", "node_modules", "thumbs"}
            and Path(dp) / d != VIDEO_COMPARISON_DIR
        ]
        for f in sorted(fns):
            p = Path(dp) / f
            ext = p.suffix.lower()
            if ext not in ALL_MEDIA_EXTS:
                continue
            if ext in IMG_EXTS:
                task_match = toapis_image_task_id.match(p.stem)
                if task_match and task_match[1].lower() in wedding_task_ids:
                    continue
            rel = rel_to_dz(p)
            if rel in seen_rel:
                continue
            seen_rel.add(rel)
            st = p.stat()
            digest = sha256_file(p)
            mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            chars = detect_chars(rel)

            if ext in IMG_EXTS:
                thumb, w, h = make_image_thumb(p, digest)
                # Classify image role
                low = rel.lower()
                is_poster = any(k in low for k in ["海报", "封面", "艺术字", "片尾", "title-card", "开源封面"])
                is_ref = any(k in low for k in ["_ref", "refs/", "reference", "三视图", "kling-elements", "参考", "标注", "草图", "生成输入/"])
                if "refs" in low.split("/")[:-1]:
                    role = "reference"
                else:
                    role = "poster" if is_poster else ("reference" if is_ref else "result")
                item = {
                    "id": f"img_{digest[:12]}",
                    "name": f,
                    "rel": rel,
                    "thumb": thumb or rel,
                    "size": st.st_size,
                    "width": w,
                    "height": h,
                    "mtime": mtime,
                    "sha256": digest,
                    "role": role,
                    "characters": chars,
                    "folder": Path(rel).parent.as_posix(),
                }
                all_images.append(item)
                rel_to_item[rel] = item
            elif ext in VID_EXTS:
                thumb, dur, w, h = make_video_thumb_and_meta(p, digest)
                vcat, vreason = classify_video(f, rel)
                item = {
                    "id": f"vid_{digest[:12]}",
                    "name": f,
                    "rel": rel,
                    "thumb": thumb,
                    "size": st.st_size,
                    "width": w,
                    "height": h,
                    "duration": dur,
                    "mtime": mtime,
                    "sha256": digest,
                    "category": vcat,
                    "reason": vreason,
                    "characters": chars,
                    "folder": Path(rel).parent.as_posix(),
                }
                all_videos.append(item)
                rel_to_item[rel] = item
            elif ext in AUD_EXTS:
                dur = get_audio_duration(p)
                item = {
                    "id": f"aud_{digest[:12]}",
                    "name": f,
                    "rel": rel,
                    "size": st.st_size,
                    "duration": dur,
                    "mtime": mtime,
                    "sha256": digest,
                    "characters": chars,
                    "folder": Path(rel).parent.as_posix(),
                }
                all_audios.append(item)
                rel_to_item[rel] = item

    print(f"  Indexed: {len(all_images)} images, {len(all_videos)} videos, {len(all_audios)} audios")

    print("\n=== Step 5: Build V2 Structured Records (Images+Prompts, Videos+StoryOrder, Posters+Refs) ===")
    # 5-pre. Always index shotworkbench & EP001 production media by asset stem so ShotWorkbench refs resolve on every re-run!
    for scan_sw in [
        MEDIA_DIR / "shotworkbench",
        DZ_ROOT / "chuyuan" / "script" / "scam_park_escape" / "production",
    ]:
        if not scan_sw.exists():
            continue
        for fp in scan_sw.rglob("*"):
            if fp.is_file() and fp.suffix.lower() in IMG_EXTS:
                rel = rel_to_dz(fp)
                if rel in rel_to_item:
                    sw_asset_id_to_new_rel.setdefault(fp.stem, rel)
                    sw_asset_id_to_new_rel.setdefault(fp.name, rel)
                    if len(fp.stem) >= 24:
                        sw_asset_id_to_new_rel.setdefault(f"M-{fp.stem[:24]}", rel)
                        sw_asset_id_to_new_rel.setdefault(fp.stem[:24], rel)

    # 5a. ShotWorkbench EP001 shot rows (used for Video 1-to-1 prompt matching & video_prompt_slots)
    shot_rows = []
    shot_by_id = {}
    for pid, pdata in sw_projects_meta:
        rows = pdata.get("table", {}).get("rows", []) if isinstance(pdata.get("table"), dict) else []
        for r in rows:
            refs = []
            seen_r = set()
            for a in r.get("assets", []) or []:
                aid = a.get("asset_id") or a.get("id") or ""
                clean_aid = aid[2:] if aid.startswith("M-") else aid
                matched_rel = sw_asset_id_to_new_rel.get(aid) or sw_asset_id_to_new_rel.get(clean_aid)
                if not matched_rel and clean_aid:
                    for k, v in sw_asset_id_to_new_rel.items():
                        if clean_aid in k:
                            matched_rel = v
                            break
                if matched_rel and matched_rel in rel_to_item and matched_rel not in seen_r:
                    seen_r.add(matched_rel)
                    refs.append({
                        "slot": a.get("slot", ""),
                        "role": a.get("role", ""),
                        "description": a.get("description", "") or rel_to_item[matched_rel]["name"],
                        "rel": matched_rel,
                        "thumb": rel_to_item[matched_rel]["thumb"],
                    })
            sid = r.get("id", "")
            shot_entry = {
                "id": sid,
                "scene": (r.get("grouping") or {}).get("scene_name", ""),
                "duration": (r.get("duration") or {}).get("seconds", 0) if isinstance(r.get("duration"), dict) else r.get("duration", ""),
                "story": r.get("story", ""),
                "prompt": (r.get("prompt") or "").strip(),
                "refs": refs,
                "characters": detect_chars((r.get("story", "") + " " + r.get("prompt", "") + " " + " ".join(r.get("visible_characters") or []))),
            }
            shot_rows.append(shot_entry)
            if sid and (sid not in shot_by_id or (shot_entry["prompt"] and not shot_by_id[sid]["prompt"])):
                shot_by_id[sid] = shot_entry

    # 5b-1. Load Codex & Poster per-image enrichment (codex-poster-enriched.json)
    codex_enr_map = {}
    codex_enr_path = DATA_DIR / "codex-poster-enriched.json"
    if codex_enr_path.exists():
        codex_enr_map = json.loads(codex_enr_path.read_text(encoding="utf-8")).get("images", {})

    reviewed_images_path = DATA_DIR / "image-review.json"
    reviewed_images = json.loads(reviewed_images_path.read_text(encoding="utf-8")) if reviewed_images_path.is_file() else {}
    for rel, review in reviewed_images.items():
        if review.get("prompt"):
            previous = codex_enr_map.get(rel, {})
            codex_enr_map[rel] = {**previous, **review, "service": review.get("service") or "Codex ImageGen"}

    def resolve_ref_list(ref_objs):
        resolved = []
        seen_rr = set()
        for r in (ref_objs or []):
            r_rel = r.get("rel")
            if r_rel and r_rel in rel_to_item and Path(r_rel).suffix.lower() in IMG_EXTS:
                it = rel_to_item[r_rel]
                if it["sha256"] in seen_rr:
                    continue
                seen_rr.add(it["sha256"])
                resolved.append({
                    "role": r.get("role") or "参考图",
                    "description": r.get("description") or it["name"],
                    "rel": it["rel"],
                    "thumb": it["thumb"],
                })
        return resolved

    # Apply Codex/poster enrichment onto all_images (and index by sha256 for duplicate propagation)
    sha_enr = {}
    for rel, ed in codex_enr_map.items():
        it = rel_to_item.get(rel)
        if not it:
            continue
        rlist = resolve_ref_list(ed.get("refs"))
        if ed.get("design_note"):
            it["design_note"] = ed["design_note"]
        if ed.get("prompt") and not it.get("prompt"):
            it["prompt"] = ed["prompt"]
            it["model"] = ed.get("service") or "Codex / 本地生图"
        if rlist:
            existing_r = {x["rel"] for x in (it.get("ref_thumbs") or [])}
            merged = list(it.get("ref_thumbs") or [])
            for x in rlist:
                if x["rel"] not in existing_r:
                    existing_r.add(x["rel"])
                    merged.append({"rel": x["rel"], "thumb": x["thumb"], "name": x["description"], "role": x["role"]})
            it["ref_thumbs"] = merged
        if ed.get("missing_refs"):
            it["missing_refs"] = ed["missing_refs"]
        sha_enr.setdefault(it["sha256"], it)

    # 5b-2. Merge ToAPIs tasks (ONLY image tasks go into image_records; audio tasks still link prompt onto all_audios!)
    image_records = []
    toapis_note = "ToAPIs 云端记录待同步"
    toapis_path = DATA_DIR / "toapis-enriched.json"
    seen_toapis_ids = set()

    if xd is not None:
        xsum = xd.get("summary", {})
        matched_prompt_imgs = 0
        matched_prompt_auds = 0
        toapis_img_count = 0

        for t in xd.get("tasks", []):
            tid = t["task_id"]
            if tid.lower() in wedding_task_ids:
                continue
            seen_toapis_ids.add(tid)
            if t.get("status") != "成功" and not t.get("results"):
                continue

            prompt_txt = (t.get("prompt") or "").strip()
            meta_parts = []
            if t.get("style"):
                meta_parts.append(f"风格: {t['style']}")
            if t.get("size"):
                meta_parts.append(f"尺寸: {t['size']}")
            if t.get("credits"):
                meta_parts.append(f"消耗: {t['credits']}")
            meta_line = " · ".join(meta_parts)

            refs = []
            ref_texts = []
            for idx, r in enumerate(t.get("refs", [])):
                r_rel = r.get("rel")
                if not r_rel or r_rel not in rel_to_item:
                    continue
                it = rel_to_item[r_rel]
                refs.append({
                    "role": f"参考图 {idx + 1}",
                    "description": it["name"],
                    "rel": it["rel"],
                    "thumb": it["thumb"],
                })
                ref_texts.append(it["rel"])

            outs = []
            out_texts = []
            is_audio_task = (t.get("task_type") == "音乐生成") or tid.startswith("tsk_aud_")
            for o in t.get("results", []):
                o_rel = o.get("rel")
                if not o_rel or o_rel not in rel_to_item:
                    continue
                it = rel_to_item[o_rel]
                out_texts.append(it["rel"])
                if o.get("kind") == "audio" or o_rel.lower().endswith((".mp3", ".wav", ".m4a")):
                    is_audio_task = True
                    outs.append({"kind": "audio", "name": it["name"], "rel": it["rel"], "duration": it.get("duration", 0)})
                elif o.get("kind") == "video" or o_rel.lower().endswith((".mp4", ".mov", ".webm")):
                    outs.append({"kind": "video", "name": it["name"], "rel": it["rel"], "thumb": it.get("thumb"), "duration": it.get("duration", 0)})
                else:
                    outs.append({
                        "kind": "image",
                        "name": it["name"],
                        "rel": it["rel"],
                        "thumb": it.get("thumb"),
                        "width": it.get("width", 0),
                        "height": it.get("height", 0),
                    })

            if not outs and not prompt_txt:
                continue

            chars = detect_chars(prompt_txt + " " + (t.get("title") or "") + " " + " ".join(ref_texts + out_texts))
            ref_thumbs_compact = [{"rel": r["rel"], "thumb": r["thumb"], "name": r["description"], "role": r["role"]} for r in refs]
            for o in outs:
                it = rel_to_item.get(o["rel"])
                if not it:
                    continue
                if prompt_txt and not it.get("prompt"):
                    it["prompt"] = prompt_txt
                    it["model"] = t.get("model", "")
                    it["task_id"] = tid
                    it["task_date"] = t.get("created_at", "")
                    if ref_thumbs_compact and not it.get("ref_thumbs"):
                        it["ref_thumbs"] = ref_thumbs_compact
                    if o["kind"] == "audio":
                        matched_prompt_auds += 1
                    elif o["kind"] == "image":
                        matched_prompt_imgs += 1
                        sha_enr.setdefault(it["sha256"], it)
                if chars:
                    it["characters"] = sorted(set(it.get("characters") or []) | set(chars))

            # Strictly IMAGE ONLY for image_records (audio stays in 声音与配音库!)
            img_outs = [o for o in outs if o["kind"] == "image"]
            if is_audio_task or not img_outs:
                continue

            title_base = (t.get("title") or "").strip()
            if not title_base and prompt_txt:
                first_line = prompt_txt.splitlines()[0].strip()
                title_base = (first_line[:36] + "…") if len(first_line) > 36 else first_line
            if not title_base:
                title_base = f"{t.get('model', 'ToAPIs')} 生图任务"

            image_records.append({
                "id": f"toapis_{tid}",
                "title": title_base,
                "folder": f"ToAPIs/{t.get('model', '')} · {tid}",
                "source": "ToAPIs 生图",
                "model": t.get("model", ""),
                "kind": "image",
                "prompt": (f"[{meta_line}]\n{prompt_txt}" if meta_line else prompt_txt),
                "refs": refs,
                "missing_refs": [],
                "outputs": img_outs,
                "characters": chars,
                "mtime": (t.get("created_at") or "")[:16],
            })
            toapis_img_count += 1

        toapis_note = (
            f"已导入 ToAPIs 图片任务 {toapis_img_count} 条 + Codex/本地记录 {len(codex_enr_map)} 条"
            f"（剔除无关婚纱任务 {xsum.get('wedding_excluded', 0)} 条，关联音频 {matched_prompt_auds} 条）。"
        )

    # Propagate prompt & ref_thumbs to any duplicate-sha256 images
    for it in all_images:
        src_it = sha_enr.get(it["sha256"])
        if src_it and src_it is not it:
            if not it.get("prompt") and src_it.get("prompt"):
                it["prompt"] = src_it["prompt"]
                it["model"] = src_it.get("model", "")
            if not it.get("ref_thumbs") and src_it.get("ref_thumbs"):
                it["ref_thumbs"] = src_it["ref_thumbs"]

    # 5b-3. Add per-image Codex & Local edited image records (non-poster, with recovered refs + prompts!)
    covered_img_rels = set()
    for rec in image_records:
        for o in rec["outputs"]:
            covered_img_rels.add(o["rel"])

    for rel, ed in sorted(codex_enr_map.items()):
        it = rel_to_item.get(rel)
        if (not it or it["role"] == "poster" or rel in covered_img_rels
                or rel.startswith("chuyuan-showcase/media/references/")):
            continue
        rlist = resolve_ref_list(ed.get("refs"))
        miss = ed.get("missing_refs") or []
        pr = (ed.get("prompt") or "").strip()
        if not pr and not rlist and not miss:
            continue
        covered_img_rels.add(rel)
        chars = detect_chars(rel + " " + pr)
        image_records.append({
            "id": f"codex_{it['id']}",
            "title": f"{Path(rel).parent.name} / {it['name']}",
            "folder": it["folder"],
            "source": "Codex · 本地编辑",
            "model": ed.get("service") or "Codex ImageGen",
            **({"origin": ed["origin"]} if ed.get("origin") else {}),
            "kind": "image",
            "prompt": pr,
            "refs": rlist,
            "missing_refs": miss,
            "outputs": [{
                "kind": "image",
                "name": it["name"],
                "rel": it["rel"],
                "thumb": it["thumb"],
                "width": it["width"],
                "height": it["height"],
            }],
            "characters": chars,
            "mtime": ed.get("date") or it["mtime"],
        })

    # 5b-4. Add remaining local dz/output & dz/outputs IMAGE-ONLY folders (excluding posters, pure video/previs, and already covered images)
    for base_sub in ["output", "outputs"]:
        base_dir = DZ_ROOT / base_sub
        if not base_dir.exists():
            continue
        for dp, dns, fns in os.walk(base_dir):
            dpath = Path(dp)
            rel_folder = rel_to_dz(dpath)
            if rel_folder in {"output", "outputs"}:
                continue
            if any(k in rel_folder for k in ["海报", "封面", "艺术字", "片尾", "trailer-title-cards", "白模预演", "kling4-scene-priority-validation"]):
                continue
            dir_imgs = [
                rel_to_item[rel_to_dz(dpath / f)]
                for f in sorted(fns)
                if (dpath / f).suffix.lower() in IMG_EXTS
                and rel_to_dz(dpath / f) in rel_to_item
                and rel_to_dz(dpath / f) not in covered_img_rels
            ]
            if not dir_imgs:
                continue
            prompt_texts = []
            for f in sorted(fns):
                if f.endswith((".txt", ".md")) and any(k in f.lower() for k in ["prompt", "提示词", "说明", "plan"]):
                    if "视频提示词" in f:
                        continue
                    try:
                        txt = (dpath / f).read_text(encoding="utf-8", errors="ignore").strip()
                        if txt:
                            prompt_texts.append(f"【{f}】\n{txt}")
                    except Exception:
                        pass
            refs = [{"role": "ref", "description": x["name"], "rel": x["rel"], "thumb": x["thumb"]} for x in dir_imgs if x["role"] == "reference"]
            outs = [{"kind": "image", "name": x["name"], "rel": x["rel"], "thumb": x["thumb"], "width": x["width"], "height": x["height"]} for x in dir_imgs if x["role"] != "reference"]
            if not outs:
                continue
            combined_prompt = "\n\n".join(prompt_texts)[:5000]
            chars = detect_chars(rel_folder + " " + combined_prompt)
            image_records.append({
                "id": f"dir_{hashlib.md5(rel_folder.encode()).hexdigest()[:10]}",
                "title": dpath.name,
                "folder": rel_folder,
                "source": "Codex · 本地编辑",
                "model": "本地图像开发",
                "kind": "image",
                "prompt": combined_prompt,
                "refs": refs,
                "missing_refs": [],
                "outputs": outs,
                "characters": chars,
                "mtime": datetime.fromtimestamp(dpath.stat().st_mtime).strftime("%Y-%m-%d"),
            })

    covered_img_rels = {o["rel"] for record in image_records for o in record["outputs"]}
    image_records.extend(shotworkbench_images(DATA_DIR, DZ_ROOT, sw_projects_meta, all_images, covered_img_rels))
    covered_shas = {
        rel_to_item[o["rel"]]["sha256"] for record in image_records for o in record["outputs"]
    }
    for it in all_images:
        if it["role"] == "result":
            it["has_generation_record"] = it["sha256"] in covered_shas

    # Sort image_records newest first
    image_records.sort(key=lambda r: r.get("mtime") or "", reverse=True)

    # 5c. Parse Trailer selection txt & R005 video prompt txt
    trailer_txt = ""
    tpath = DATA_DIR / "出园_宣传片已选镜头.txt"
    if tpath.exists():
        trailer_txt = tpath.read_text(encoding="utf-8", errors="ignore").strip()

    r005_vid_prompt = ""
    r005_p = DZ_ROOT / "outputs" / "R005" / "R005_白模对照_真人视频提示词.txt"
    if r005_p.exists():
        r005_vid_prompt = r005_p.read_text(encoding="utf-8", errors="ignore").strip()

    def quick_refs(rel_list):
        out_r = []
        for role, rel in rel_list:
            if rel in rel_to_item:
                it = rel_to_item[rel]
                out_r.append({"role": role, "description": it["name"], "rel": it["rel"], "thumb": it["thumb"]})
        return out_r

    # 5c-2. Match EVERY video 1-to-1 with Video Prompt, Reference Images & Story Chronology Order!
    matched_shot_ids = set()

    def annotate_video(v):
        nm = v["name"]
        rl = v["rel"]
        # 00: Trailers
        if "4K双语版" in nm:
            return 1, "00 · 官方预告片（全剧剪辑）", "TRAILER", trailer_txt, quick_refs([("官方主海报", "outputs/出园_封面海报_20261126/办公室前景全员_2K/烟雾棋局_三层透明PNG/01_上半区 拷贝.png")])
        if nm == "11月27日.mp4":
            return 2, "00 · 官方预告片（全剧剪辑）", "TRAILER", trailer_txt, []
        if nm.startswith("11月16日"):
            return 5, "00 · 预告片早期剪辑版", "TRAILER", trailer_txt, []
        # 01: EP001 R001 后山靶场
        if "R001" in nm or "AV7Hikdf" in nm:
            matched_shot_ids.add("R001")
            sh = shot_by_id.get("R001", {})
            return 10, "01 · EP001 R001 后山靶场（阿才叼烟与押解）", "R001", sh.get("prompt", ""), sh.get("refs", [])
        # 03: EP001 R003-R004 经理办公室与阿才
        if any(k in nm for k in ("经理与阿才", "办公室视频制作", "生成视频.mp4")):
            matched_shot_ids.add("R003")
            matched_shot_ids.add("R004")
            sh3 = shot_by_id.get("R003", {})
            sh4 = shot_by_id.get("R004", {})
            combined_p = sh3.get("prompt", "")
            if sh4.get("prompt"):
                combined_p = (combined_p + "\n\n——— R004 衔接提示词 ———\n" + sh4["prompt"]).strip()
            return 38, "03 · EP001 R003~R004 经理办公室（预演与实拍）", "R003", combined_p, sh3.get("refs", [])
        # 04: EP001 R005 火锅店（刀哥与芮姐）
        if "R005" in nm or "outputs/R005" in rl:
            matched_shot_ids.add("R005")
            r5_refs = quick_refs([
                ("开场首帧", "outputs/R005/R005_敲桌触碰首帧_01.png"),
                ("六人全景参考", "outputs/R005/R005_六人全景_去臂环修手_09.png"),
                ("芮姐近景参考", "outputs/R005/R005_芮姐近景_左侧前景虚化_12.png"),
            ])
            return 40, "04 · EP001 R005 火锅店（芮姐与刀哥圆桌）", "R005", r005_vid_prompt or shot_by_id.get("R005", {}).get("prompt", ""), r5_refs
        # 05: EP001 商场女主苏念出场
        if "kling_20261124" in nm or "mall-oneshot-previs" in rl or "女主商场出场" in nm:
            mall_refs = quick_refs([
                ("商场连廊全景参考", "mall-oneshot-previs/女主商场场景全景图_16x9.jpg"),
                ("苏念酒红长裙三视图", "chuyuan-showcase/media/references/d_shot/output/02_酒红无袖+蕾丝长裙.png"),
            ])
            is_pre = "previs" in rl or "白模" in nm or "运镜参考" in nm
            stage = "05 · EP001 商场女主苏念出场（成片与运镜预演）"
            pr = "【女主商场连廊出场 · 5切镜一镜到底】参考商场连廊全景与苏念酒红无袖+白色蕾丝长裙三视图，按5切镜白模运镜完成人物从连廊纵深走近的动态衔接。"
            return (55 if is_pre else 54), stage, "MALL", pr, mall_refs
        # 07: EP002 S069 园区大院列队受训
        if "11月12日(1)" in nm:
            return 70, "07 · EP002 S065~S071 夜间工棚、大院列队与水沟出逃", "S069", "S069｜第2集 2-2｜园区大院：众人抱头/列队受训，武装守卫持枪巡视大院与铁门（对应预告片逃跑前压迫建立镜头）。", []
        # 08: Trailer dark edit clip
        if nm == "11月18日.mp4":
            return 85, "08 · 剪辑过渡/黑幕音频轨片段", "EDIT", "", []
        # 09: 片尾字幕卡
        if "trailer-title-cards" in rl or "6f04fae4" in nm or "出园_片尾" in nm or "镜头1_出园" in nm or "镜头2_敬请期待" in nm:
            tc_refs = quick_refs([
                ("片名铁网定稿图", "outputs/trailer-title-cards/02_出园_方案二_铁网投影背景细网_终版定稿.jpg"),
                ("敬请期待暗红余烬", "outputs/trailer-title-cards/05_敬请期待_版本B_暗红余烬压迫黑幕.png"),
            ])
            return 90, "09 · 片尾字幕卡（探照铁网破幕《出园》与《敬请期待》）", "ENDCARD", "预告片片尾字幕动效序列：镜头1 探照灯扫过铁网混凝土破幕《出园》 → 镜头2 暗红余烬《敬请期待》。", tc_refs
        # 10: 屏幕录制
        if "屏幕录制" in nm:
            return 99, "10 · 制作过程录屏", "SCREEN", "", []
        return 80, "08 · 其他测试/片段", "", "", []

    # Load visually verified video story-order + first-frame + prompt matches (video-story-matched.json)
    vstory_meta = {}
    vs_path = DATA_DIR / "video-story-matched.json"
    if vs_path.exists():
        try:
            vstory_meta = json.loads(vs_path.read_text(encoding="utf-8"))
        except Exception:
            vstory_meta = {}

    # Optional: load Kling Web scraped videos metadata if present (chuyuan-showcase/data/kling-web-videos.json)
    kling_web_meta = {}
    kw_path = DATA_DIR / "kling-web-videos.json"
    if kw_path.exists():
        try:
            for kt in json.loads(kw_path.read_text(encoding="utf-8")):
                if kt.get("rel"):
                    kling_web_meta[kt["rel"]] = kt
        except Exception:
            pass

    def load_video_data(filename, default):
        path = DATA_DIR / filename
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default

    from_raw = recover_kling_references(
        load_video_data("kling-web-raw.json", []),
        load_video_data("kling-web-url-cache.json", {}),
    )
    video_review = load_video_data("video-review.json", {})
    kling_by_work = {row["work_id"]: row for row in kling_web_meta.values() if row.get("work_id")}

    for v in all_videos:
        order, stage, shot_id, prompt_v, contextual_refs = annotate_video(v)
        refs_v = []
        visual_refs = []
        ref_status = "unknown"
        prompt_status = "design" if prompt_v else "unknown"
        review = video_review.get(v["rel"], {})
        vs = vstory_meta.get(v["rel"])
        if vs:
            order = vs.get("story_order", order)
            stage = vs.get("story_stage", stage)
            shot_id = vs.get("shot_id", shot_id)
            if vs.get("category"):
                v["category"] = vs["category"]
            if vs.get("prompt"):
                prompt_v = vs["prompt"]
                prompt_status = "partial" if prompt_v.startswith("【可灵原任务提示词前缀】") else "matched"
            visual_refs = resolve_ref_list([
                ref for ref in vs.get("refs", []) if ref.get("role") == "匹配首帧/画面参考图"
            ])
            if shot_id:
                matched_shot_ids.add(shot_id)
        kw = kling_web_meta.get(v["rel"]) or kling_by_work.get(review.get("work_id"))
        if kw:
            if kw.get("prompt"):
                prompt_v = kw["prompt"]
                prompt_status = "source"
            recovered, ref_status = from_raw.get(kw.get("work_id"), ([], "unknown"))
            refs_v = resolve_ref_list(recovered)
            if not refs_v and ref_status == "recovered":
                ref_status = "unknown"
            if kw.get("story_order") is not None:
                order = kw["story_order"]
            if kw.get("story_stage"):
                stage = kw["story_stage"]
            if kw.get("shot_id"):
                shot_id = kw["shot_id"]
            if kw.get("category") and not review.get("work_id"):
                v["category"] = "unreviewed" if kw.get("is_cloud_extra") and kw["category"] == "blooper" else kw["category"]
            if kw.get("model"):
                v["model"] = kw["model"]
            if kw.get("created_at"):
                v["created_at"] = kw["created_at"]
            if kw.get("work_id"):
                v["work_id"] = kw["work_id"]
        if shot_id in {"TRAILER", "ENDCARD", "MALL"} and not kw:
            visual_refs = visual_refs or contextual_refs
        if "prompt" in review:
            prompt_v = review["prompt"]
        prompt_status = review.get("prompt_status", prompt_status)
        if "story_order" in review:
            order = review["story_order"]
            stage = review["story_stage"]
            shot_id = review["shot_id"]
        if "category" in review:
            v["category"] = review["category"]
        if "review_note" in review:
            v["review_note"] = review["review_note"]
        if "trailer_match" in review:
            v["trailer_match"] = review["trailer_match"]
        if stage.startswith("03 ·"):
            order, stage, shot_id = office_substage(prompt_v, shot_id, v["category"], v["name"])
        if review.get("ref_status") == "none":
            ref_status = "none"
            refs_v = []
        if "input_refs" in review:
            refs_v = resolve_ref_list(review["input_refs"])
            if refs_v:
                ref_status = review.get("input_ref_status", "documented")
        if "visual_refs" in review:
            inputs = {rel_to_item[r["rel"]]["sha256"] for r in refs_v}
            visual_refs = [
                r for r in resolve_ref_list(review["visual_refs"])
                if rel_to_item[r["rel"]]["sha256"] not in inputs
            ]
        elif refs_v:
            visual_refs = []
        if ref_status == "none":
            visual_refs = []
        elif not refs_v and not visual_refs:
            comparison = make_video_comparison_ref(v)
            if comparison:
                visual_refs.append(comparison)
        v["story_order"] = order
        v["story_stage"] = stage
        v["shot_id"] = shot_id
        v["prompt"] = prompt_v
        v["prompt_status"] = prompt_status
        v["refs"] = refs_v
        v["ref_status"] = ref_status
        v["visual_refs"] = visual_refs
        if ref_status != "none" and (kw or "expected_ref_slots" in review):
            missing_slots = missing_image_slots(
                prompt_v, refs_v, review.get("expected_ref_slots"),
                review.get("ref_slot_order_ambiguous", False),
            )
            if missing_slots:
                v["missing_ref_slots"] = missing_slots
                if review.get("ref_slot_order_ambiguous"):
                    v["ref_slot_order_ambiguous"] = True

    all_videos.sort(key=lambda x: (x.get("story_order", 99), x["name"]))

    # Build video_prompt_slots (ShotWorkbench shots with prompts that do NOT yet have a matched local MP4!)
    video_prompt_slots = []
    for sh in shot_rows:
        if not sh.get("prompt"):
            continue
        if sh["id"] in matched_shot_ids:
            continue
        m_num = re.search(r"(\d+)", sh["id"])
        s_ord = 10 + int(m_num.group(1)) if m_num else 60
        video_prompt_slots.append({
            "id": sh["id"],
            "scene": sh["scene"],
            "duration": sh["duration"],
            "story": sh["story"],
            "prompt": sh["prompt"],
            "refs": sh["refs"],
            "characters": sh["characters"],
            "story_order": s_ord,
            "story_stage": f"EP001 · {sh['id']} {sh['scene']}",
        })

    # 5c-3. Build enriched Posters list (excluding raw /refs folder, attaching series + prompt + refs!)
    def poster_series(rel: str) -> str:
        if "七人群像海报" in rel:
            return "七人群像海报"
        if "梵想电影海报" in rel:
            return "梵想电影海报"
        if "小红书开源封面" in rel or "11-28-出园开源封面" in rel:
            return "小红书与开源封面"
        if "艺术字" in rel or "片尾" in rel or "trailer-title-cards" in rel:
            return "片尾字幕与崩坏艺术字"
        return "主海报 · 烟雾棋局与强明暗"

    for rel, review in reviewed_images.items():
        source_rel = review.get("prompt_from")
        item = rel_to_item.get(rel)
        source = rel_to_item.get(source_rel)
        if item and source and source.get("prompt"):
            for key in ("prompt", "model", "ref_thumbs", "task_id", "task_date"):
                if key in source:
                    item[key] = source[key]

    poster_metadata(DZ_ROOT, all_images, resolve_ref_list)
    enriched_posters = []
    for x in all_images:
        if x["role"] != "poster":
            continue
        p_copy = dict(x)
        p_copy["series"] = poster_series(x["rel"])
        enriched_posters.append(p_copy)

    # 5d. Parse characters.md & load curated character designs
    chars_md = ""
    cpath = DZ_ROOT / "chuyuan" / "script" / "scam_park_escape" / "data" / "characters.md"
    if cpath.exists():
        chars_md = cpath.read_text(encoding="utf-8", errors="ignore")

    curated_chars_path = DATA_DIR / "character-designs.json"
    if curated_chars_path.exists():
        character_profiles = json.loads(curated_chars_path.read_text(encoding="utf-8"))
    else:
        character_profiles = []

    manifest = {
        "project": {
            "title": "《出园》全流程创作归档",
            "subtitle": "犯罪惊悚现实题材 AI 影视短剧 · 预告片 / 人物设定 / 图片与提示词 / 视频成片与穿帮 / 宣发海报",
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "root": str(DZ_ROOT),
            "toapis_note": toapis_note,
        },
        "stats": {
            "total_images": len(all_images),
            "ref_images": sum(1 for x in all_images if x["role"] == "reference"),
            "poster_images": len(enriched_posters),
            "poster_with_prompt": sum(1 for x in enriched_posters if x.get("prompt")),
            "poster_with_refs": sum(1 for x in enriched_posters if x.get("ref_thumbs")),
            "result_images": sum(1 for x in all_images if x["role"] == "result"),
            "prompt_matched_images": sum(1 for x in all_images if x.get("prompt")),
            "total_videos": len(all_videos),
            "video_with_prompt": sum(1 for x in all_videos if x.get("prompt")),
            "video_prompt_slots": len(video_prompt_slots),
            "final_videos": sum(1 for x in all_videos if x["category"] == "final"),
            "blooper_videos": sum(1 for x in all_videos if x["category"] == "blooper"),
            "previs_videos": sum(1 for x in all_videos if x["category"] == "previs"),
            "archive_videos": sum(1 for x in all_videos if x["category"] == "archive"),
            "unreviewed_videos": sum(1 for x in all_videos if x["category"] == "unreviewed"),
            "total_audios": len(all_audios),
            "total_gen_records": len(image_records),
            "moved_files": moved_total_count,
        },
        "kling_elements": kling_elements,
        "trailer_selection_text": trailer_txt,
        "characters": character_profiles,
        "generations": image_records,
        "videos": all_videos,
        "video_prompt_slots": video_prompt_slots,
        "audios": all_audios,
        "posters": enriched_posters,
        "images": all_images,
    }

    manifest_json = json.dumps(manifest, ensure_ascii=False, indent=2)
    (DATA_DIR / "manifest.json").write_text(manifest_json, encoding="utf-8")
    (DATA_DIR / "manifest.js").write_text("window.__CHUYUAN_MANIFEST__ = " + manifest_json + ";\n", encoding="utf-8")
    print("\n=== DONE! Summary ===")
    for k, v in manifest["stats"].items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
