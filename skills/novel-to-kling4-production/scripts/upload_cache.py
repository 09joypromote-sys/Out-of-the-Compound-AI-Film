"""Service/account-scoped image upload receipts. No credentials are written here."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import urllib.parse
import urllib.request


def utcnow():
    return datetime.now(timezone.utc)


def iso(value):
    return value.astimezone(timezone.utc).isoformat()


def timestamp(value):
    if value is None:
        return None
    if type(value) in (int, float):
        return datetime.fromtimestamp(value, timezone.utc)
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("上传有效期必须包含时区")
    return result.astimezone(timezone.utc)


def https(value):
    if not isinstance(value, str):
        return False
    p = urllib.parse.urlparse(value)
    return p.scheme == "https" and bool(p.netloc) and not p.username and not p.password


def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def expiry(reply, reference, now):
    data = reply.get("data") or {}
    value = data.get("expires_at", reply.get("expires_at"))
    try:
        if value is not None:
            return iso(timestamp(value))
        ttl = data.get("expires_in", reply.get("expires_in"))
        if type(ttl) in (int, float) and ttl > 0:
            return iso(now + timedelta(seconds=ttl))
        query = urllib.parse.parse_qs(urllib.parse.urlparse(reference).query)
        if "Expires" in query:
            return iso(timestamp(float(query["Expires"][0])))
        if "X-Amz-Date" in query and "X-Amz-Expires" in query:
            start = datetime.strptime(query["X-Amz-Date"][0], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            return iso(start + timedelta(seconds=int(query["X-Amz-Expires"][0])))
    except (ValueError, TypeError, OverflowError):
        pass
    return None  # Never manufacture a TTL for an undocumented service response.


def probe_reference(reference):
    # Signed GET URLs or CDNs can reject HEAD even while the image is available.
    for method in ("HEAD", "GET"):
        try:
            headers = {"User-Agent": "novel-to-kling4-production/1"}
            if method == "GET":
                headers["Range"] = "bytes=0-0"
            req = urllib.request.Request(reference, method=method, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as response:
                if response.status in (200, 206):
                    return True
        except (OSError, ValueError):
            continue
    return False


@contextmanager
def file_lock(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(path.suffix + ".lock").open("a+b") as handle:
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b"0"); handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0); msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class UploadCache:
    def __init__(self, path, service, scope, probe=probe_reference, clock=utcnow, notify=print):
        if not https(service) or not scope:
            raise ValueError("上传缓存需要HTTPS服务与账号／项目范围")
        self.path = Path(path)
        self.service = service.rstrip("/")
        self.scope = scope
        self.probe, self.clock, self.notify = probe, clock, notify

    def guard(self):
        return file_lock(self.path)

    def save(self, data):
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                         prefix=self.path.name, suffix=".tmp", delete=False) as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            temp = Path(stream.name)
        temp.replace(self.path)

    def resolve(self, file, uploader):
        sha = file_hash(file)
        with self.guard():
            data = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {"version": 1, "uploads": []}
            if data.get("version") != 1 or not isinstance(data.get("uploads"), list):
                raise ValueError("上传记录格式错误，不能绕过记录重新上传")
            now = self.clock()
            for item in reversed(data["uploads"]):
                if (item.get("service"), item.get("scope"), item.get("sha256")) != (self.service, self.scope, sha):
                    continue
                if item.get("invalidated_at") or not https(item.get("reference")):
                    continue
                try:
                    end = timestamp(item.get("expires_at"))
                except (ValueError, TypeError, OverflowError):
                    end = now
                if end is not None and end <= now:
                    self.notify("同服务图片引用已过期，将重新上传；不是上传复用。")
                    item["invalidated_at"] = iso(now)
                    continue
                if end is None and not self.probe(item["reference"]):
                    self.notify("图片引用有效期未知且本次可用性核验失败，将重新上传；不是上传复用。")
                    item["invalidated_at"] = iso(now)
                    continue
                item["last_verified_at"] = iso(now)
                self.save(data)
                self.notify("复用同服务、同范围、内容哈希一致的现有图片引用。")
                return item["reference"], dict(item, binding_status="reused")
            # The bytes must still match the key immediately before/after the uploader call.
            if file_hash(file) != sha:
                raise ValueError("图片在计算哈希后变化，请重新核对")
            reply = uploader(file)
            if file_hash(file) != sha:
                raise ValueError("图片在上传期间变化，不能把收据绑定到旧哈希")
            body = reply.get("data") or {}
            reference = body.get("url")
            if not https(reference):
                raise ValueError("上传响应缺少有效data.url，不能缓存或继续生成")
            receipt = {"service": self.service, "scope": self.scope, "sha256": sha,
                       "upload_id": body.get("id", reply.get("id")), "reference": reference,
                       "expires_at": expiry(reply, reference, now), "created_at": iso(now),
                       "last_verified_at": iso(now)}
            if receipt["upload_id"] is None:
                receipt["id_note"] = "服务未返回独立上传ID；保留原始URL引用，不伪造ID"
            data["uploads"].append(receipt)
            self.save(data)
            return reference, dict(receipt, binding_status="uploaded")
