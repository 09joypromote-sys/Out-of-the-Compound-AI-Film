# -*- coding: utf-8 -*-
"""
Extract ALL Codex image-editing reference images & prompts AND all Poster/Cover
reference images & prompts from:
  1) Local JSON/TXT/MD records in dz/output, dz/outputs, and 11-28-出园开源封面
  2) ~/.codex/sessions & archived_sessions JSONL transcripts (base64 user attachments
     + image_gen__imagegen referenced_image_paths + base64 output SHA-256 matching!)
  3) Cross-disk SHA-256 recovery (dz, Temp codex-clipboard, ~/.codex/generated_images,
     ~/.codex/attachments, D:/codex/2026-10..11, D:/ root) -> copied into
     chuyuan-showcase/media/references/codex/ for offline self-containment.
Saves: chuyuan-showcase/data/codex-poster-enriched.json
"""
import base64
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

DZ_ROOT = Path(r".")
SHOWCASE = DZ_ROOT / "chuyuan-showcase"
DATA_DIR = SHOWCASE / "data"
CODEX_REF_OUT = SHOWCASE / "media" / "references" / "codex"
CODEX_REF_OUT.mkdir(parents=True, exist_ok=True)
HOME = Path(os.environ["USERPROFILE"])

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def rel_to_dz(path: Path) -> str:
    return path.resolve().relative_to(DZ_ROOT.resolve()).as_posix()


def copy_meta_1128():
    src = HOME / "Documents" / "ChatGPT" / "AI打工人" / "output" / "11-28-出园开源封面"
    dst = SHOWCASE / "media" / "posters" / "11-28-出园开源封面"
    dst.mkdir(parents=True, exist_ok=True)
    copied = 0
    if src.exists():
        for fp in src.iterdir():
            if fp.is_file() and fp.suffix.lower() in (".txt", ".md", ".json"):
                target = dst / fp.name
                if not target.exists():
                    shutil.copy2(fp, target)
                    copied += 1
    return copied


def build_recovery_indexes():
    """Index existing dz images + external Codex recovery pools by lower-case sha256 & basename."""
    dz_sha_to_rel = {}
    dz_name_to_rel = {}
    for dp, dns, fns in os.walk(DZ_ROOT):
        dns[:] = [d for d in dns if d not in {"shot-workbench", "node_modules", "thumbs"}]
        for fn in fns:
            p = Path(dp) / fn
            if p.suffix.lower() not in IMG_EXTS:
                continue
            try:
                rel = rel_to_dz(p)
                s = sha256_file(p)
                dz_sha_to_rel.setdefault(s, rel)
                dz_name_to_rel.setdefault(fn.lower(), rel)
            except Exception:
                pass

    ext_sha_to_path = {}
    ext_name_to_path = {}
    ext_roots = [
        HOME / ".codex" / "generated_images",
        HOME / ".codex" / "attachments",
    ]
    # Add Temp codex-clipboard* and codex_* folders
    temp_dir = HOME / "AppData" / "Local" / "Temp"
    if temp_dir.exists():
        for item in temp_dir.iterdir():
            if "codex" in item.name.lower():
                ext_roots.append(item)
    # Add D:\codex\2026-10* and 2026-11*
    d_codex = Path("D:/codex")
    if d_codex.exists():
        for item in d_codex.iterdir():
            if item.is_dir() and (item.name.startswith("2026-10") or item.name.startswith("2026-11")):
                ext_roots.append(item)
    # Add D:\ root images
    for item in Path("D:/").iterdir():
        if item.is_file() and item.suffix.lower() in IMG_EXTS:
            ext_roots.append(item)

    def idx_file(fp: Path):
        if fp.suffix.lower() not in IMG_EXTS:
            return
        try:
            s = sha256_file(fp)
            if s not in dz_sha_to_rel:
                ext_sha_to_path.setdefault(s, fp)
            ext_name_to_path.setdefault(fp.name.lower(), fp)
        except Exception:
            pass

    for r in ext_roots:
        if not r.exists():
            continue
        if r.is_file():
            idx_file(r)
        else:
            for dp, _, fns in os.walk(r):
                for fn in fns:
                    idx_file(Path(dp) / fn)

    return dz_sha_to_rel, dz_name_to_rel, ext_sha_to_path, ext_name_to_path


def main():
    copied_1128 = copy_meta_1128()
    print(f"1) Copied {copied_1128} metadata files for 11-28-出园开源封面.")

    print("2) Building cross-disk SHA-256 recovery index (dz + Codex + Temp + D:\\codex)...")
    dz_sha, dz_name, ext_sha, ext_name = build_recovery_indexes()
    print(f"   Indexed dz={len(dz_sha)} unique images, external pool={len(ext_sha)} unique images.")

    recovered_copies = 0

    def ensure_in_dz(sha: str | None = None, path_str: str | None = None) -> tuple[str | None, str | None]:
        """Return (rel_in_dz, sha_used) or (None, sha_or_label) if unrecoverable."""
        nonlocal recovered_copies
        s = sha.strip().lower() if isinstance(sha, str) and len(sha.strip()) == 64 else None
        if s and s in dz_sha:
            return dz_sha[s], s

        # Try exact path if provided
        if path_str and isinstance(path_str, str):
            p_clean = path_str.strip().strip('"').strip("'")
            p = Path(p_clean)
            if p.is_file() and p.suffix.lower() in IMG_EXTS and (not s or sha256_file(p) == s):
                try:
                    # Already inside dz?
                    rel = rel_to_dz(p)
                    ps = sha256_file(p)
                    dz_sha.setdefault(ps, rel)
                    return rel, ps
                except ValueError:
                    # Outside dz: check sha or copy into codex refs
                    ps = sha256_file(p)
                    if ps in dz_sha:
                        return dz_sha[ps], ps
                    dst = CODEX_REF_OUT / f"codex_{ps[:12]}_{p.name}"
                    if not dst.exists():
                        shutil.copy2(p, dst)
                        recovered_copies += 1
                    rel = rel_to_dz(dst)
                    dz_sha[ps] = rel
                    return rel, ps

        # Try recovering via external SHA pool
        if s and s in ext_sha:
            ep = ext_sha[s]
            dst = CODEX_REF_OUT / f"codex_{s[:12]}{ep.suffix.lower()}"
            if not dst.exists():
                shutil.copy2(ep, dst)
                recovered_copies += 1
            rel = rel_to_dz(dst)
            dz_sha[s] = rel
            return rel, s

        # Try basename match in dz or ext
        if not s and path_str and isinstance(path_str, str):
            bn = Path(path_str.strip().strip('"').strip("'")).name.lower()
            if bn in dz_name:
                return dz_name[bn], s
            if bn in ext_name:
                ep = ext_name[bn]
                ps = sha256_file(ep)
                if ps in dz_sha:
                    return dz_sha[ps], ps
                dst = CODEX_REF_OUT / f"codex_{ps[:12]}_{ep.name}"
                if not dst.exists():
                    shutil.copy2(ep, dst)
                    recovered_copies += 1
                rel = rel_to_dz(dst)
                dz_sha[ps] = rel
                return rel, ps

        return None, s

    # Map: output_rel -> {"prompt": str, "refs": [...], "missing_refs": [...], "service": str, "source": str, "date": str}
    enrichment = {}

    def merge_entry(out_rel: str, prompt: str = "", refs: list = None, missing_refs: list = None, service: str = "", source: str = "", date: str = ""):
        if not out_rel or not (DZ_ROOT / out_rel).exists():
            return
        cur = enrichment.setdefault(out_rel, {
            "prompt": "",
            "refs": [],
            "missing_refs": [],
            "service": "",
            "source": "",
            "date": "",
        })
        if prompt and len(prompt.strip()) > len(cur["prompt"]):
            cur["prompt"] = prompt.strip()
        if service and not cur["service"]:
            cur["service"] = service
        if source and not cur["source"]:
            cur["source"] = source
        if date and not cur["date"]:
            cur["date"] = date
        seen_r = {r["rel"] for r in cur["refs"]}
        for r in (refs or []):
            if r["rel"] != out_rel and r["rel"] not in seen_r:
                seen_r.add(r["rel"])
                cur["refs"].append(r)
        seen_m = {m["label"] for m in cur["missing_refs"]}
        for m in (missing_refs or []):
            if m["label"] not in seen_m:
                seen_m.add(m["label"])
                cur["missing_refs"].append(m)

    def extract_refs_from_json_obj(obj, skip_out_sha=None):
        refs = []
        missing = []
        seen_rels = set()

        def walk(o, role_hint=""):
            if isinstance(o, dict):
                sha = o.get("sha256") or o.get("input_sha256") or o.get("referenceSha256") or o.get("reference_sha256")
                pth = o.get("path") or o.get("file") or o.get("input_path") or o.get("source") or o.get("asset") or o.get("local_path")
                role = o.get("role") or o.get("asset") or o.get("input") or role_hint or "参考图"
                if isinstance(sha, str) and len(sha.strip()) == 64:
                    sl = sha.strip().lower()
                    if sl != skip_out_sha:
                        rel, _ = ensure_in_dz(sl, pth if isinstance(pth, str) else None)
                        if rel and rel not in seen_rels:
                            seen_rels.add(rel)
                            refs.append({"rel": rel, "role": str(role)[:50]})
                        elif not rel:
                            lbl = f"{Path(pth).name if isinstance(pth, str) and pth else '临时参考图'} (sha256:{sl[:10]})"
                            missing.append({"label": lbl, "role": str(role)[:50]})
                elif isinstance(pth, str) and any(pth.lower().endswith(e) for e in IMG_EXTS):
                    rel, _ = ensure_in_dz(None, pth)
                    if rel and rel not in seen_rels:
                        seen_rels.add(rel)
                        refs.append({"rel": rel, "role": str(role)[:50]})
                    elif not rel:
                        missing.append({"label": Path(pth).name, "role": str(role)[:50]})

                for k, v in o.items():
                    if k in ("output", "outputs", "output_sha256", "export", "verification", "checks", "file_checks"):
                        continue
                    walk(v, k if k in ("inputs", "references", "sources") else role_hint)
            elif isinstance(o, list):
                for it in o:
                    walk(it, role_hint)

        walk(obj)
        return refs, missing

    print("3) Parsing ALL local JSON/TXT/MD metadata records in dz/output, dz/outputs & posters...")
    scan_dirs = [
        DZ_ROOT / "output",
        DZ_ROOT / "outputs",
        SHOWCASE / "media" / "posters" / "11-28-出园开源封面",
    ]
    SKIP_JSON = {
        "verification.json", "after-hashes.json", "before.json", "changes.json",
        "legacy-check.json", "grid.json", "project-brief.json", "selected-shots.json",
        "shot-table.json", "merge-plan.json",
    }

    for sd in scan_dirs:
        if not sd.exists():
            continue
        for fp in sorted(sd.rglob("*.json")):
            if fp.name in SKIP_JSON:
                continue
            try:
                j = json.loads(fp.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                continue
            parent = fp.parent
            service = j.get("service", "Codex / 本地生图") if isinstance(j, dict) else "Codex / 本地生图"
            out_sha = str(j.get("output_sha256") or "").lower() if isinstance(j, dict) else ""

            # Determine prompt text from json or sibling *_prompt.txt
            prompt_txt = ""
            if isinstance(j, dict):
                p_field = j.get("prompt")
                if isinstance(p_field, str):
                    cand_p = parent / p_field
                    if cand_p.exists() and cand_p.is_file():
                        prompt_txt = cand_p.read_text(encoding="utf-8", errors="ignore").strip()
                    elif len(p_field) > 8:
                        prompt_txt = p_field.strip()
            # Also check matching stem + _prompt.txt / .prompt.txt
            stem_clean = re.sub(r'(_reference_records|_record|\.record|-record|\.references|\.参考记录|_参考记录|参考记录|图片使用记录)$', '', fp.stem)
            for p_cand in [parent / f"{stem_clean}_prompt.txt", parent / f"{stem_clean}.prompt.txt", parent / f"{stem_clean}-生成提示词.txt"]:
                if not prompt_txt and p_cand.exists():
                    prompt_txt = p_cand.read_text(encoding="utf-8", errors="ignore").strip()

            refs, missing = extract_refs_from_json_obj(j, skip_out_sha=out_sha if out_sha else None)

            # Determine target output image(s)
            targets = []
            if isinstance(j, dict) and isinstance(j.get("output"), str):
                op = Path(j["output"])
                if not op.is_absolute():
                    op = parent / op
                if op.exists():
                    try:
                        targets.append(rel_to_dz(op))
                    except ValueError:
                        pass
            if not targets and out_sha and out_sha in dz_sha:
                targets.append(dz_sha[out_sha])
            # Match by stem_clean in same folder
            if not targets and stem_clean:
                for img_f in parent.iterdir():
                    if img_f.is_file() and img_f.suffix.lower() in IMG_EXTS:
                        if img_f.stem == stem_clean:
                            targets.append(rel_to_dz(img_f))
            # Special multi-file record handlers:
            if fp.name == "参考记录.json" and parent.name == "出园_七人群像海报_20261127":
                for img_f in parent.glob("0*_*.png"):
                    targets.append(rel_to_dz(img_f))
            elif fp.name == "换脸参考记录.json":
                p_t = parent / "出园_女主与经理换脸版.png"
                if p_t.exists(): targets.append(rel_to_dz(p_t))
            elif fp.name == "经理参考表情记录.json":
                p_t = parent / "出园_经理参考表情版.png"
                if p_t.exists(): targets.append(rel_to_dz(p_t))
            elif fp.name == "经理浅笑参考记录.json":
                p_t = parent / "出园_经理挑衅浅笑版.png"
                if p_t.exists(): targets.append(rel_to_dz(p_t))
            elif fp.name == "手指修复_参考记录.json":
                for nm in ["02_下半区_手指修复.png", "出园_手部修复_1086x1448.png"]:
                    for found in (DZ_ROOT / "outputs").rglob(nm):
                        targets.append(rel_to_dz(found))
            elif fp.name == "标记手指补全_参考记录.json":
                for found in (DZ_ROOT / "outputs").rglob("02_下半区_标记手指补全.png"):
                    targets.append(rel_to_dz(found))
            elif fp.name == "经理冷笑_参考记录.json":
                for found in (DZ_ROOT / "outputs").rglob("02_下半区_经理冷笑.png"):
                    targets.append(rel_to_dz(found))
            elif fp.name == "经理微笑_参考记录.json":
                for found in (DZ_ROOT / "outputs").rglob("02_下半区_经理微笑.png"):
                    targets.append(rel_to_dz(found))
            elif fp.name == "烟雾棋局_三层透明PNG.参考记录.json":
                sub = parent / "烟雾棋局_三层透明PNG"
                if sub.exists():
                    for img_f in sub.glob("*.png"):
                        targets.append(rel_to_dz(img_f))
            elif fp.name == "图片使用记录.json" and "11-28-出园开源封面" in str(parent):
                md_p = parent / "生成提示词.md"
                md_txt = md_p.read_text(encoding="utf-8", errors="ignore") if md_p.exists() else ""
                for img_f in parent.glob("0*-*.*"):
                    if img_f.suffix.lower() in IMG_EXTS:
                        targets.append(rel_to_dz(img_f))
                if md_txt and not prompt_txt:
                    prompt_txt = md_txt[:3500]
            elif fp.name == "省略号版-图片使用记录.json":
                t_p = parent / "加急整理中-生成提示词.txt"
                if t_p.exists() and not prompt_txt:
                    prompt_txt = t_p.read_text(encoding="utf-8", errors="ignore").strip()
                for img_f in parent.glob("加急整理中-敬请期待*.*"):
                    if img_f.suffix.lower() in IMG_EXTS and "雨夜" not in img_f.name:
                        targets.append(rel_to_dz(img_f))
            elif fp.name == "雨夜资料室版-图片使用记录.json":
                for img_f in parent.glob("*雨夜资料室版.*"):
                    if img_f.suffix.lower() in IMG_EXTS:
                        targets.append(rel_to_dz(img_f))
            elif fp.name == "generation-record.json":
                # Handle 梵想电影海报 & 艺术字 5套方案
                if isinstance(j, dict) and "posters" in j:
                    for pname, pinfo in j["posters"].items():
                        sub = parent / pname
                        if not sub.exists(): continue
                        bp = sub / "generated-base-prompt.txt"
                        dp_md = sub / "poster-design-plan.md"
                        ptxt = bp.read_text(encoding="utf-8", errors="ignore").strip() if bp.exists() else ""
                        if not ptxt and dp_md.exists():
                            ptxt = dp_md.read_text(encoding="utf-8", errors="ignore").strip()[:2500]
                        sub_refs = []
                        if (sub / "base.png").exists():
                            sub_refs.append({"rel": rel_to_dz(sub / "base.png"), "role": "海报无字底图"})
                        if (sub / "type.png").exists():
                            sub_refs.append({"rel": rel_to_dz(sub / "type.png"), "role": "片名艺术字层"})
                        for img_f in sub.glob("*.png"):
                            r_this = rel_to_dz(img_f)
                            merge_entry(r_this, prompt=ptxt, refs=sub_refs if img_f.name == "composite.png" else [], service=j.get("service", "RunningHub Canvas"), source="海报生成记录")
                elif isinstance(j, dict) and "schemes" in j:
                    direction = j.get("direction", "")
                    mdl = j.get("model", "")
                    for sname, sinfo in j["schemes"].items():
                        style_txt = sinfo.get("style", "") if isinstance(sinfo, dict) else ""
                        ptxt = f"【模型】{mdl}\n【设计方向】{direction}\n【方案风格】{sname}：{style_txt}".strip()
                        sub = parent / sname
                        if sub.exists():
                            for img_f in sub.glob("*.png"):
                                merge_entry(rel_to_dz(img_f), prompt=ptxt, service=j.get("service", "RunningHub Canvas"), source="艺术字生成记录")
                        # also raw dir
                        raw_d = parent / "raw"
                        if raw_d.exists():
                            for img_f in raw_d.glob(f"*{sname.split('_')[-1]}*.png"):
                                merge_entry(rel_to_dz(img_f), prompt=ptxt, service=j.get("service", "RunningHub Canvas"), source="艺术字生成记录")

            for t_rel in set(targets):
                merge_entry(t_rel, prompt=prompt_txt, refs=refs, missing_refs=missing, service=service, source="本地记录JSON")

    # 3b. Special poster folders with markdown/txt docs & shared refs folder
    # 出园_小红书开源封面_20261128
    xhs_dir = DZ_ROOT / "outputs" / "出园_小红书开源封面_20261128"
    if xhs_dir.exists():
        md_f = xhs_dir / "提示词与排版说明.md"
        md_txt = md_f.read_text(encoding="utf-8", errors="ignore") if md_f.exists() else ""
        # Shared poster ref = official main poster
        main_poster_rel = "outputs/出园_封面海报_20261126/办公室前景全员_2K/烟雾棋局_三层透明PNG/01_上半区 拷贝.png"
        xhs_refs = [{"rel": main_poster_rel, "role": "主海报视觉参考"}] if (DZ_ROOT / main_poster_rel).exists() else []
        for img_f in xhs_dir.glob("*.png"):
            # Try to extract scheme-specific section from markdown
            m_num = re.match(r"0(\d)_", img_f.name)
            p_sec = md_txt[:2200]
            if m_num:
                m_block = re.search(rf"(?:###|##)\s*方案\s*{m_num.group(1)}.*?(?=\n(?:###|##)\s*方案|\Z)", md_txt, re.S)
                if m_block:
                    p_sec = m_block.group(0).strip()
            this_refs = list(xhs_refs)
            # If this is 封面_3x4, link its corresponding 底图!
            if "封面_3x4" in img_f.name:
                base_f = xhs_dir / img_f.name.replace("封面_3x4", "底图")
                if base_f.exists():
                    this_refs.append({"rel": rel_to_dz(base_f), "role": "无字底图"})
            merge_entry(rel_to_dz(img_f), prompt=p_sec, refs=this_refs, service="RunningHub Canvas (Seedream 5.5) + SVG排版", source="小红书封面说明")

    # 出园_片尾形式衍生五案
    pw_dir = DZ_ROOT / "outputs" / "出园_片尾形式衍生五案"
    if pw_dir.exists() and (pw_dir / "生成提示词.txt").exists():
        pw_txt = (pw_dir / "生成提示词.txt").read_text(encoding="utf-8", errors="ignore").strip()
        for img_f in pw_dir.glob("*.png"):
            merge_entry(rel_to_dz(img_f), prompt=pw_txt, service="片尾艺术字衍生", source="片尾提示词")

    # Recover exact or uniquely versioned image prompts, including appended input receipts.
    for sd in scan_dirs[:2]:
        for pf in sd.rglob("*_prompt.txt"):
            stem = pf.stem.removesuffix("_prompt")
            exact = [f for f in pf.parent.iterdir() if f.is_file() and f.suffix.lower() in IMG_EXTS and f.stem == stem]
            candidates = exact or [
                f for f in pf.parent.iterdir()
                if f.is_file() and f.suffix.lower() in IMG_EXTS and f.stem.startswith(stem + "_")
            ]
            if len(candidates) != 1:
                continue
            ptxt = pf.read_text(encoding="utf-8", errors="ignore").strip()
            if "参考素材记录" in ptxt:
                ptxt, receipt = ptxt.split("参考素材记录", 1)
            else:
                receipt = ""
            refs, missing = extract_refs_from_json_obj([
                {"role": "图" + number, "sha256": sha}
                for number, sha in re.findall(r"图(\d+)\s+([0-9a-fA-F]{64})", receipt)
            ])
            merge_entry(rel_to_dz(candidates[0]), prompt=ptxt, refs=refs, missing_refs=missing, source="本地 Prompt 文件")

    acai = DZ_ROOT / "outputs" / "R003_阿才进门"
    inputs = acai / "六格分镜_01生成输入"
    board = acai / "阿才进门_六格分镜_01.png"
    prompt_file = inputs / "ImageGen_原始提示词.txt"
    if board.is_file() and prompt_file.is_file():
        refs = [
            {"rel": rel_to_dz(p), "role": p.stem}
            for p in sorted(inputs.iterdir()) if p.suffix.lower() in IMG_EXTS
        ]
        merge_entry(rel_to_dz(board), prompt=prompt_file.read_text(encoding="utf-8"),
                    refs=refs, source="六格分镜输入目录")

    print("4) Mining Codex sessions (base64 user attachments + image_gen__imagegen base64 outputs)...")
    codex_hits = 0
    codex_ref_links = 0
    codex_b64_saved = 0
    sroots = [HOME / ".codex" / "sessions", HOME / ".codex" / "archived_sessions"]

    def save_b64_image(data_url: str, prefix: str = "codex_b64") -> tuple[str | None, str | None]:
        nonlocal codex_b64_saved
        m = re.match(r"data:image/([a-zA-Z0-9+.-]+);base64,(.+)", data_url, re.S)
        if not m:
            return None, None
        ext_raw = m.group(1).lower()
        ext = ".jpg" if "jpeg" in ext_raw or ext_raw == "jpg" else (".webp" if "webp" in ext_raw else ".png")
        try:
            raw = base64.b64decode(m.group(2))
        except Exception:
            return None, None
        s = hashlib.sha256(raw).hexdigest().lower()
        if s in dz_sha:
            return dz_sha[s], s
        dst = CODEX_REF_OUT / f"{prefix}_{s[:12]}{ext}"
        if not dst.exists():
            dst.write_bytes(raw)
            codex_b64_saved += 1
        rel = rel_to_dz(dst)
        dz_sha[s] = rel
        return rel, s

    def iter_b64_images(obj):
        if isinstance(obj, dict):
            u = obj.get("image_url")
            if isinstance(u, str) and u.startswith("data:image/"):
                yield u
            elif isinstance(u, dict) and isinstance(u.get("url"), str) and u["url"].startswith("data:image/"):
                yield u["url"]
            for v in obj.values():
                yield from iter_b64_images(v)
        elif isinstance(obj, list):
            for it in obj:
                yield from iter_b64_images(it)
        elif isinstance(obj, str) and obj.startswith(("[", "{")) and "data:image/" in obj:
            try:
                decoded = json.loads(obj)
            except ValueError:
                return
            yield from iter_b64_images(decoded)

    for sroot in sroots:
        if not sroot.exists(): continue
        for fp in sorted(sroot.rglob("*.jsonl")):
            sp = str(fp)
            if not any(d in sp for d in ("2026\\10\\", "2026\\11\\", "2026/10/", "2026/11/", "archived_sessions")):
                continue
            try:
                lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
            except Exception:
                continue
            full_txt = "\n".join(lines)
            if not re.search(r"\bawait\s+tools\.image_gen__imagegen\(", full_txt):
                continue
            if not any(kw in full_txt for kw in ("出园", "Desktop\\dz", "Desktop/dz", "林舟", "苏念", "经理", "阿才", "老刀", "芮姐", "开源封面", "海报", "片尾")):
                continue

            session_vars = {}
            recent_imgs = []          # ordered list of rels (user attachments + view_image + prior gen)
            pending_calls = {}        # call_id -> (prompt, call_refs, call_miss, sess_date)

            m_dt = re.search(r"rollout-(\d{4}-\d{2}-\d{2})", fp.name)
            sess_date = m_dt.group(1) if m_dt else ""

            for line in lines:
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                payload = obj.get("payload") or {}
                ptype = payload.get("type")

                # 4a) Capture user-attached base64 images & disk paths from user messages!
                if ptype == "message" and payload.get("role") == "user":
                    recent_imgs.extend(iter_b64_images(payload.get("content")))
                    raw_m = json.dumps(payload.get("content") or "", ensure_ascii=False)
                    for m_p in re.finditer(r'([A-Za-z]:[/\\][^"\'\s\\<>|]+?\.(?:png|jpg|jpeg|webp))', raw_m, re.I):
                        p_cand = m_p.group(1).replace("\\\\", "\\")
                        if p_cand not in recent_imgs:
                            recent_imgs.append(p_cand)

                # 4b) Capture JS tool calls
                if ptype in ("function_call", "custom_tool_call"):
                    code = str(payload.get("arguments") or payload.get("input") or "")
                    call_id = payload.get("call_id") or ""
                    for m_st in re.finditer(r'store\(\s*["\']([^"\']+)["\']\s*,\s*["\']([^"\']+)["\']\s*\)', code):
                        session_vars[m_st.group(1)] = m_st.group(2).replace("\\\\", "\\")
                    for m_v in re.finditer(r'(?:const|let|var)\s+(\w+)\s*=\s*["\']([A-Za-z]:[/\\][^"\']+)["\']', code):
                        session_vars[m_v.group(1)] = m_v.group(2).replace("\\\\", "\\")
                    for m_vi in re.finditer(r'view_image\(\s*\{\s*path\s*:\s*["\']([^"\']+)["\']', code):
                        p_cand = m_vi.group(1).replace("\\\\", "\\")
                        if p_cand not in recent_imgs:
                            recent_imgs.append(p_cand)

                    if re.search(r"\bawait\s+tools\.image_gen__imagegen\(", code):
                        pr_txt = ""
                        m_pr = re.search(r'(?:const|let|var)\s+prompt\s*=\s*`([\s\S]{15,6000}?)`', code)
                        if not m_pr:
                            m_pr = re.search(r'prompt\s*:\s*`([\s\S]{15,6000}?)`', code)
                        if not m_pr:
                            m_pr = re.search(r'prompt\s*:\s*"((?:[^"\\]|\\.){15,5000})"', code)
                        if m_pr:
                            pr_txt = m_pr.group(1).replace("\\n", "\n").replace('\\"', '"').strip()

                        call_refs = []
                        call_miss = []
                        seen_cr = set()
                        m_arr = re.search(r'referenced_image_paths\s*:\s*\[([^\]]+)\]', code)
                        if m_arr:
                            arr_body = m_arr.group(1)
                            for m_q in re.finditer(r'["\']([^"\']+\.(?:png|jpg|jpeg|webp))["\']', arr_body, re.I):
                                raw_p = m_q.group(1).replace("\\\\", "\\")
                                if raw_p.startswith("/") and "d" in session_vars:
                                    raw_p = session_vars["d"].rstrip("/\\") + raw_p
                                rel, _ = ensure_in_dz(None, raw_p)
                                if rel and rel not in seen_cr:
                                    seen_cr.add(rel)
                                    call_refs.append({"rel": rel, "role": "Codex 输入参考图"})
                                elif not rel:
                                    call_miss.append({"label": Path(raw_p).name, "role": "Codex 临时参考图"})
                            for m_ld in re.finditer(r'load\(\s*["\']([^"\']+)["\']\s*\)', arr_body):
                                val = session_vars.get(m_ld.group(1), "")
                                if val:
                                    rel, _ = ensure_in_dz(None, val)
                                    if rel and rel not in seen_cr:
                                        seen_cr.add(rel)
                                        call_refs.append({"rel": rel, "role": f"Codex 参考 ({m_ld.group(1)})"})
                        # Also handle num_last_images_to_include OR fallback to recent user attachments
                        m_n = re.search(r'num_last_images_to_include\s*:\s*(\d+)', code)
                        include_count = min(int(m_n.group(1)), 5) if m_n else 0
                        recent_inputs = recent_imgs[-include_count:] if include_count else []
                        if not recent_inputs and not call_refs and any(k in pr_txt for k in ("Input 1", "Image 1", "参考图", "Edit ", "输入图", "附件")):
                            call_miss.append({"role": "Codex 输入参考图", "label": "会话中未能核实输入文件"})

                        if call_id:
                            pending_calls[call_id] = (pr_txt, call_refs, call_miss, sess_date, recent_inputs)

                # 4c) Match base64 generated output back to dz image via SHA-256!
                if ptype in ("function_call_output", "custom_tool_call_output"):
                    cid = payload.get("call_id") or ""
                    if cid in pending_calls:
                        pr_txt, call_refs, call_miss, sess_date, recent_inputs = pending_calls.pop(cid)
                        for b64u in iter_b64_images(payload.get("output")):
                            m_b = re.match(r"data:image/[a-zA-Z0-9+.-]+;base64,(.+)", b64u, re.S)
                            if not m_b:
                                continue
                            try:
                                raw = base64.b64decode(m_b.group(1))
                            except Exception:
                                continue
                            gsha = hashlib.sha256(raw).hexdigest().lower()
                            if gsha in dz_sha:
                                orel = dz_sha[gsha]
                                # Don't include self as ref
                                clean_refs = [r for r in call_refs if r["rel"] != orel]
                                for asset in recent_inputs:
                                    if asset.startswith("data:image/"):
                                        input_rel, _ = save_b64_image(asset, "codex_user_ref")
                                    else:
                                        input_rel, _ = ensure_in_dz(None, asset)
                                    if input_rel and input_rel != orel:
                                        clean_refs.append({"rel": input_rel, "role": "Codex 对话输入参考图"})
                                merge_entry(orel, prompt=pr_txt, refs=clean_refs, missing_refs=call_miss, service="Codex ImageGen", source="Codex 会话提取", date=sess_date)
                                codex_hits += 1
                                codex_ref_links += len(clean_refs)
                                if orel not in recent_imgs:
                                    recent_imgs.append(orel)

    # Save enriched index
    out_payload = {
        "summary": {
            "total_enriched_images": len(enrichment),
            "with_prompt": sum(1 for v in enrichment.values() if v["prompt"]),
            "with_refs": sum(1 for v in enrichment.values() if v["refs"]),
            "with_missing_ref_notes": sum(1 for v in enrichment.values() if v["missing_refs"] and not v["refs"]),
            "recovered_external_ref_copies": recovered_copies,
            "codex_b64_refs_saved": codex_b64_saved,
            "codex_session_hits": codex_hits,
            "codex_session_ref_links": codex_ref_links,
        },
        "images": enrichment,
    }
    out_path = DATA_DIR / "codex-poster-enriched.json"
    out_path.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== ENRICHMENT SUMMARY ===")
    print(json.dumps(out_payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
