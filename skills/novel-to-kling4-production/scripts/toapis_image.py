#!/usr/bin/env python3
"""Submit or resume one ToAPIs GPT-Image-2 asset image task."""

import argparse
import hashlib
import importlib.util
import io
import json
import mimetypes
import os
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from PIL import Image, UnidentifiedImageError

_cache_spec = importlib.util.spec_from_file_location("upload_cache", Path(__file__).resolve().parent / "upload_cache.py")
upload_cache = importlib.util.module_from_spec(_cache_spec)
_cache_spec.loader.exec_module(upload_cache)


MODEL = "gpt-image-2"
MAX_UPLOAD = 10 * 1024 * 1024
MAX_DOWNLOAD = 40 * 1024 * 1024
RATIOS = {"1:1", "3:2", "2:3", "4:3", "3:4", "5:4", "4:5", "16:9", "9:16", "2:1", "1:2", "21:9", "9:21"}
KEY_FILE = Path(os.environ.get("APPDATA", str(Path.home()))) / "novel-film-skills" / "toapis-key.dpapi"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        raise RuntimeError("API 重定向已拦截；请核对 ToAPIs 接口地址")


API_OPENER = urllib.request.build_opener(NoRedirect())


def valid_url(value):
    parsed = urllib.parse.urlparse(value)
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password


def load_api_key():
    key = os.environ.get("TOAPIS_API_KEY", "").strip()
    if key:
        return key
    if os.name == "nt" and KEY_FILE.is_file():
        try:
            import win32crypt
            return win32crypt.CryptUnprotectData(KEY_FILE.read_bytes(), None, None, None, 0)[1].decode("utf-8").strip()
        except (ImportError, OSError, ValueError) as error:
            raise RuntimeError("无法读取 Windows 加密的 ToAPIs 密钥；请检查 pywin32 与当前用户") from error
    raise ValueError("请配置 TOAPIS_API_KEY，或使用 store_toapis_key.py 保存 Windows 加密密钥")


def api_json(base, key, method, path, payload=None, multipart=None):
    if not valid_url(base):
        raise ValueError("接口地址必须是 HTTPS URL")
    headers = {"Authorization": f"Bearer {key}"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if multipart is not None:
        file_path = Path(multipart)
        raw = file_path.read_bytes()
        if not raw or len(raw) > MAX_UPLOAD:
            raise ValueError(f"参考图必须大于 0 且不超过 {MAX_UPLOAD} 字节: {file_path}")
        mime = mimetypes.guess_type(file_path.name)[0]
        if mime not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
            raise ValueError("参考图仅支持 PNG、JPEG、WebP、GIF")
        boundary = "codex" + uuid.uuid4().hex
        filename = file_path.name.replace('"', "_").replace("\r", "_").replace("\n", "_")
        data = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
                f"Content-Type: {mime}\r\n\r\n").encode() + raw + f"\r\n--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    request = urllib.request.Request(base.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with API_OPENER.open(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read(1000).decode("utf-8", "replace")
        raise RuntimeError(f"ToAPIs HTTP {error.code}: {detail}") from error


def save_job(path, job):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def result_url(status):
    if isinstance(status.get("url"), str):
        return status["url"]
    result = status.get("result") or {}
    data = result.get("data") or []
    if data and isinstance(data[0], dict):
        return data[0].get("url")
    return None


def download_image(url, output):
    if not valid_url(url):
        raise ValueError("结果图不是有效的 HTTPS URL")
    # Result downloads do not carry the API key, including across redirects.
    request = urllib.request.Request(url, headers={"User-Agent": "novel-to-kling4-production/1"})
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read(MAX_DOWNLOAD + 1)
    if not raw or len(raw) > MAX_DOWNLOAD:
        raise ValueError("结果图为空或过大")
    try:
        image = Image.open(io.BytesIO(raw))
        image.verify()
        image = Image.open(io.BytesIO(raw))
    except (UnidentifiedImageError, OSError) as error:
        raise ValueError("结果不是可解码的图片") from error
    ext = output.suffix.lower()
    format_name = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}.get(ext)
    if format_name is None:
        raise ValueError("输出文件名须以 .png、.jpg、.jpeg 或 .webp 结尾")
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_name(output.stem + ".tmp" + output.suffix)
    if format_name == "JPEG" and image.mode not in {"RGB", "L"}:
        image = image.convert("RGB")
    image.save(temp, format=format_name)
    temp.replace(output)


def run(args):
    if args.dry_run:
        return _run_locked(args)
    output = Path(args.output).resolve()
    job_path = Path(args.job_file).resolve() if args.job_file else Path(str(output) + ".job.json")
    # Serialize read/create/resume for the same job, as well as per-image uploads.
    # A second process must see the first process's durable task ID before any create.
    with upload_cache.file_lock(job_path):
        return _run_locked(args)


def _run_locked(args):
    prompt = Path(args.prompt_file).read_text(encoding="utf-8").strip()
    if not prompt or len(prompt) > 32000:
        raise ValueError("提示词必须为 1 至 32000 字符")
    if args.size not in RATIOS or args.resolution not in {"1k", "2k", "4k"}:
        raise ValueError("不支持的 size 或 resolution")
    if len(args.reference) > 6:
        raise ValueError("reference_images 最多 6 张")
    output = Path(args.output).resolve()
    job_path = Path(args.job_file).resolve() if args.job_file else Path(str(output) + ".job.json")
    source_references = [{"sha256": upload_cache.file_hash(ref)} if Path(ref).is_file() else {"url": ref}
                         for ref in args.reference]
    base = os.environ.get("TOAPIS_BASE_URL", "https://toapis.cn").rstrip("/")
    if not valid_url(base):
        raise ValueError("TOAPIS_BASE_URL 必须是 HTTPS URL")
    digest = hashlib.sha256(json.dumps({"prompt": prompt, "size": args.size, "service": base,
                                       "resolution": args.resolution, "references": source_references},
                                      ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    job = json.loads(job_path.read_text(encoding="utf-8")) if job_path.exists() else None
    if job and job.get("digest") != digest:
        raise ValueError(f"任务文件对应其他参数；请检查 {job_path}")
    if job and job.get("status") == "completed" and output.is_file():
        print(f"已完成: {output}")
        return
    if args.dry_run:
        print(json.dumps({"model": MODEL, "size": args.size, "resolution": args.resolution,
                          "reference_count": len(args.reference), "output": str(output),
                          "job_file": str(job_path), "existing_task": bool(job)}, ensure_ascii=False))
        return
    key = load_api_key()
    scope = os.environ.get("TOAPIS_UPLOAD_SCOPE") or "credential-sha256:" + hashlib.sha256(key.encode()).hexdigest()
    if job and job.get("upload_scope", scope) != scope:
        raise ValueError("任务记录属于不同账号／项目范围，不能自动续查或重新提交")
    cache_path = os.environ.get("TOAPIS_UPLOAD_CACHE") or str(Path(os.environ.get("APPDATA", str(Path.home()))) / "novel-to-kling4-production" / "uploads.json")
    cache = upload_cache.UploadCache(cache_path, base, scope)
    if job is None:
        references, upload_receipts = [], []
        for ref in args.reference:
            if valid_url(ref):
                references.append(ref)
            elif Path(ref).is_file():
                url, receipt = cache.resolve(ref, lambda file: api_json(base, key, "POST", "/v1/uploads/images", multipart=file))
                references.append(url)
                upload_receipts.append(receipt)
            else:
                raise ValueError(f"参考图须是存在的本地文件或 HTTPS URL: {ref}")
        job = {"digest": digest, "business_id": "asset_" + uuid.uuid4().hex,
               "task_id": None, "status": "submitting", "output": str(output), "reference_urls": references,
               "source_references": source_references, "upload_receipts": upload_receipts, "upload_scope": scope}
        save_job(job_path, job)
        payload = {"model": MODEL, "prompt": prompt, "n": 1, "size": args.size,
                   "resolution": args.resolution, "response_format": "url",
                   "client_business_id": job["business_id"]}
        if references:
            payload["reference_images"] = references
        reply = api_json(base, key, "POST", "/v1/images/generations", payload=payload)
        job["task_id"] = reply.get("id")
        job["status"] = reply.get("status", "queued")
        save_job(job_path, job)
    if job.get("status") == "failed":
        raise RuntimeError(f"任务已失败；详情见 {job_path}，不会自动重投")
    lookup = job.get("task_id") or job["business_id"]
    for attempt in range(args.max_polls):
        status = api_json(base, key, "GET", "/v1/images/generations/" + urllib.parse.quote(lookup, safe=""))
        state = status.get("status")
        job["status"] = state
        job["task_id"] = status.get("id") or job.get("task_id")
        if state == "failed":
            job["error"] = status.get("error")
        save_job(job_path, job)
        if state == "completed":
            url = result_url(status)
            if not url:
                raise RuntimeError("任务完成但没有结果图片 URL；保留任务文件以便复查")
            download_image(url, output)
            job["result_url"] = url
            save_job(job_path, job)
            print(f"已保存: {output}\n任务 ID: {job['task_id']}")
            return
        if state == "failed":
            raise RuntimeError(f"任务失败: {job.get('error')}; 任务 ID: {job['task_id']}")
        if state not in {"queued", "in_progress"}:
            raise RuntimeError(f"未知任务状态 {state!r}；保留任务文件以便复查")
        if attempt + 1 < args.max_polls:
            time.sleep(args.poll_interval)
    raise RuntimeError(f"轮询未完成；保留任务 ID {job.get('task_id') or lookup}，原命令重跑会续查而不重投")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt-file", required=True, help="UTF-8 提示词文件")
    parser.add_argument("--output", required=True, help="稳定的 .png/.jpg/.webp 输出文件名")
    parser.add_argument("--reference", action="append", default=[], help="依次传参考图本地路径或 HTTPS URL，可重复，最多 6 张")
    parser.add_argument("--size", default="1:1", choices=sorted(RATIOS))
    parser.add_argument("--resolution", default="1k", choices=["1k", "2k", "4k"])
    parser.add_argument("--job-file", help="任务记录 JSON；默认 输出文件.job.json")
    parser.add_argument("--max-polls", type=int, default=60)
    parser.add_argument("--poll-interval", type=float, default=3)
    parser.add_argument("--dry-run", action="store_true", help="校验参数并打印计划，不调用 API")
    args = parser.parse_args()
    if args.max_polls < 1 or args.poll_interval < 0:
        parser.error("max-polls 须大于 0，poll-interval 不能为负")
    try:
        run(args)
    except (ValueError, RuntimeError, OSError, urllib.error.URLError) as error:
        parser.exit(1, f"错误: {error}\n")


if __name__ == "__main__":
    main()
