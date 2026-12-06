"""Build image generation records from ShotWorkbench's saved output provenance."""
import json
from pathlib import PurePosixPath

from PIL import Image


def shotworkbench_images(data_dir, project_root, projects, images, covered_rels):
    by_sha = {}
    by_project_file = {}
    project_prefix = "chuyuan-showcase/media/shotworkbench/"
    for image in images:
        if image["rel"].startswith(project_prefix):
            folder = image["rel"][len(project_prefix):].split("/", 1)[0]
            by_project_file[folder, image["name"], image["sha256"]] = image
        prior = by_sha.get(image["sha256"])
        if prior is None or (
            prior["role"] == "reference" and image["role"] != "reference"
        ):
            by_sha[image["sha256"]] = image

    covered_hashes = {image["sha256"] for image in images if image["rel"] in covered_rels or image["role"] == "poster"}
    job_path = data_dir / "shotworkbench_creative-jobs.json"
    jobs = {
        job["id"]: job for job in json.loads(job_path.read_text(encoding="utf-8"))
        if job.get("type") in {"image", "scene-generate", "fusion", "views", "portrait"}
    } if job_path.is_file() else {}

    records = {}
    for pid, project in projects:
        table = project.get("table") or {}
        creative = project.get("creative") or {}
        history = creative.get("imageHistory") or {}
        media = {asset["id"]: asset for asset in table.get("media", [])}
        known_refs = {}
        for group in (creative.get("groups") or {}).values():
            for aid in group.get("assetIds", []):
                known_refs[aid] = group.get("referenceIds") or []

        for aid, asset in media.items():
            sha = (asset.get("sha256") or "").lower()
            filename = PurePosixPath(asset.get("file", "").replace("\\", "/")).name
            item = by_project_file.get((pid[:8], filename, sha)) or by_sha.get(sha)
            if not item or sha in covered_hashes or not asset.get("mime", "").startswith("image/"):
                continue
            provenance = [
                p for p in (asset.get("provenance") or [])
                if p.get("jobId") and p.get("kind") in {"image", "grid"}
            ]
            if not provenance:
                continue
            source = provenance[-1]
            job_id = source["jobId"]
            entry = history.get(job_id) or {}
            job = jobs.get(job_id) or {}
            if job and job.get("projectId") != pid:
                job = {}
            request = job.get("request") or {}
            prompt = (
                source.get("originalPrompt") or entry.get("originalPrompt") or
                request.get("originalPrompt") or entry.get("prompt") or request.get("prompt") or
                source.get("submittedPrompt") or ""
            ).strip()
            if not prompt and PurePosixPath(item["rel"]).suffix.lower() == ".png":
                with Image.open(project_root / item["rel"]) as img:
                    prompt = str(getattr(img, "text", {}).get("prompt") or "").strip()

            ref_ids = entry.get("referenceIds")
            if ref_ids is None:
                ref_ids = job.get("assets")
            if ref_ids is None:
                ref_ids = known_refs.get(aid)
            refs = []
            missing_refs = []
            for n, ref_id in enumerate(ref_ids or [], 1):
                ref = media.get(ref_id) or {}
                matched = by_sha.get((ref.get("sha256") or "").lower())
                if matched and matched["sha256"] != sha:
                    refs.append({"rel": matched["rel"], "thumb": matched["thumb"],
                                 "role": f"图{n}", "description": ref.get("name") or matched["name"]})
                elif not matched:
                    missing_refs.append({"label": ref.get("name") or ref_id, "role": f"图{n}"})

            record_key = (pid, job_id)
            model = source.get("model") or entry.get("model") or job.get("model") or "ShotWorkbench"
            record = records.setdefault(record_key, {
                "id": f"shotworkbench_{pid}_{job_id}",
                "title": f"ShotWorkbench / {asset['name']}",
                "folder": "ShotWorkbench / " + (project.get("name") or pid[:8]),
                "source": "Codex · 本地编辑", "origin": "ShotWorkbench",
                "model": model, "kind": "image", "prompt": "", "refs": [], "missing_refs": [],
                "outputs": [], "characters": item["characters"],
                "mtime": source.get("at") or asset.get("generatedAt") or item["mtime"],
            })
            if prompt and not record["prompt"]:
                record["prompt"] = prompt
            if ref_ids is not None:
                record["ref_status"] = "none" if not ref_ids else "recorded"
            if refs and not record["refs"]:
                record["refs"] = refs
            if missing_refs and not record["missing_refs"]:
                record["missing_refs"] = missing_refs
            record["outputs"].append({
                "kind": "image", "rel": item["rel"], "thumb": item["thumb"],
                "name": asset["name"], "width": item["width"], "height": item["height"],
            })
            covered_hashes.add(sha)
    return list(records.values())
