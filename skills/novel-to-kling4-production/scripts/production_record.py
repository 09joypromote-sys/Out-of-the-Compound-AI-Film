"""Offline coverage, provenance and adoption checks. Never uploads or submits."""
import argparse
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess


_contract_spec = importlib.util.spec_from_file_location("kling4_contract", Path(__file__).resolve().parent / "kling4_contract.py")
contract = importlib.util.module_from_spec(_contract_spec)
_contract_spec.loader.exec_module(contract)

LAYERS = {"source", "narrative", "space_action", "rhythm", "technical"}
SHA = re.compile(r"^[0-9a-f]{64}$")


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def shot_fingerprint(shot, assets):
    """Bind a selected take, scene, action states and actual identity versions."""
    return digest({"id": shot["id"], "scene": shot.get("scene_version"),
                   "entry": shot.get("entry_state"), "exit": shot.get("exit_state"),
                   "take": shot.get("take"), "input_contract": shot.get("input_contract"),
                   "characters": {a: assets.get(a, {}).get("sha256")
                                  for a in shot.get("visible_characters", [])}})


def sequence_fingerprint(record):
    assets = {a["id"]: a for a in record.get("assets", [])}
    shots = {s["id"]: s for s in record.get("shots", [])}
    return digest({"order": record.get("sequence", []),
                   "shots": {s: shot_fingerprint(shots[s], assets)
                             for s in record.get("sequence", [])},
                   "cuts": record.get("cuts", []), "output": record.get("output")})


def stale_shots(record):
    assets = {a["id"]: a for a in record.get("assets", [])}
    shots = {s["id"]: s for s in record.get("shots", [])}
    tasks = {t["id"]: t for t in record.get("tasks", [])}
    invalid = {sid for sid, shot in shots.items()
               if contract.task_context(tasks.get(shot.get("take", {}).get("task_id") or shot.get("task_id"), {}))
               != shot.get("input_contract")}
    for sid, shot in shots.items():
        for dep in shot.get("depends_on", []):
            parent = shots.get(dep.get("shot_id"))
            if parent is None or dep.get("fingerprint") != shot_fingerprint(parent, assets):
                invalid.add(sid)
    while True:
        expanded = invalid | {sid for sid, shot in shots.items()
                              if any(d.get("shot_id") in invalid
                                     for d in shot.get("depends_on", []))}
        if expanded == invalid:
            return invalid
        invalid = expanded


def invalidate(record):
    """Return a new record; never refresh snapshots or approve candidates."""
    result = copy.deepcopy(record)
    bad = stale_shots(result)
    assets = {a["id"]: a for a in result.get("assets", [])}
    shots = {s["id"]: s for s in result.get("shots", [])}
    for sid in bad:
        shots[sid]["status"] = "needs_review"
    for review in result.get("reviews", []):
        scoped = review.get("shot_ids", [])
        changed = any(s not in shots or review.get("fingerprints", {}).get(s) !=
                      shot_fingerprint(shots[s], assets) for s in scoped)
        if (changed or bad.intersection(scoped) or
                (review.get("target") == "sequence" and
                 review.get("sequence_fingerprint") != sequence_fingerprint(result))):
            review["result"] = "stale"
    return result, sorted(bad)


def probe_media(path):
    probe = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
                            "-of", "json", str(path)], capture_output=True, check=True)
    data = json.loads(probe.stdout)
    video = next(s for s in data["streams"] if s.get("codec_type") == "video")
    frames = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
                             "-show_entries", "frame=best_effort_timestamp_time,duration_time,pkt_duration_time",
                             "-of", "json", str(path)], capture_output=True, check=True)
    timeline = json.loads(frames.stdout)["frames"]
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(path),
                    "-f", "null", "-"], capture_output=True, check=True)
    return {"width": video["width"], "height": video["height"],
            "frames": int(video["nb_read_frames"]),
            "timeline": timeline,
            "video_duration": float(video.get("duration", data["format"]["duration"])),
            "duration": float(data["format"]["duration"]),
            "has_audio": any(s.get("codec_type") == "audio" for s in data["streams"])}


def validate(record, phase="plan", base=None, verify_files=False, verify_media=False):
    """Validate evidence records; human visual judgments remain separate."""
    errors, warnings = [], []
    verify_files = verify_files or phase == "delivery"
    base = Path(base or ".")

    def error(code, detail):
        errors.append({"code": code, "detail": detail})

    def index(name):
        rows = record.get(name, [])
        if not isinstance(rows, list) or any(not isinstance(x, dict) or
                not isinstance(x.get("id"), str) or not x["id"] for x in rows):
            raise ValueError(name + " must be a list with nonempty string IDs")
        mapping = {x["id"]: x for x in rows}
        if len(mapping) != len(rows):
            error("duplicate_id", name)
        return mapping

    def file_check(file, sha=None):
        if not isinstance(file, str) or not file:
            error("missing_file", str(file)); return None
        p = Path(file)
        p = p if p.is_absolute() else base / p
        if not p.is_file():
            error("missing_file", str(p)); return None
        if sha is not None:
            if not isinstance(sha, str) or not SHA.fullmatch(sha):
                error("invalid_hash", str(p)); return None
            h = hashlib.sha256()
            with p.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    h.update(chunk)
            if h.hexdigest() != sha:
                error("hash_mismatch", str(p)); return None
        return p

    try:
        if record.get("version") != 1:
            error("schema_version", "expected version 1")
        if record.get("source_kind") not in {"comic", "novel"}:
            error("source_kind", "comic or novel required")
        sources, additions, assets, shots, tasks = (
            index(n) for n in ("sources", "additions", "assets", "shots", "tasks"))
        index("reviews")
        expected = record.get("expected_source_order", [])
        order = record.get("sequence", [])
        if not expected or len(expected) != len(set(expected)):
            error("source_scope", "expected_source_order must be unique and nonempty")
        if set(sources) != set(expected):
            error("source_scope", "source ledger differs from explicit scope")
        for s in sources.values():
            if not s.get("evidence"):
                error("source_evidence", s["id"])
            if verify_files:
                file_check(s.get("evidence"))
        if len(order) != len(set(order)) or set(order) != set(shots):
            error("sequence_scope", "sequence must contain every shot exactly once")
        flattened = []
        for sid in order:
            if sid not in shots:
                error("unknown_shot", str(sid)); continue
            shot = shots[sid]
            original_ids = shot.get("source_ids", [])
            aid = shot.get("addition_id")
            if not original_ids and not aid:
                error("unmapped_shot", sid)
            if aid and (aid not in additions or original_ids):
                error("addition_covers_source", sid)
            if record.get("source_kind") == "comic" and len(original_ids) > 1:
                error("indistinct_panels", sid + ": use distinct temporal stage IDs")
            for unit in original_ids:
                if unit not in sources:
                    error("unknown_source", unit)
                if not flattened or flattened[-1] != unit:
                    flattened.append(unit)
            for key in ("purpose", "scene_version", "entry_state", "exit_state"):
                if not shot.get(key):
                    error("shot_design", sid + ": missing " + key)
            for actor in shot.get("visible_characters", []):
                if actor not in assets or assets[actor].get("kind") != "character":
                    error("actor_asset", sid + ": " + str(actor))
        if flattened != expected:
            error("source_coverage_order", "actual=" + repr(flattened))
        for aid, addition in additions.items():
            for field in ("category", "trigger", "value", "entry_state", "exit_state", "connection", "impact"):
                if not addition.get(field):
                    error("addition_design", aid + ": missing " + field)
            if not addition.get("source_ids") or any(x not in sources for x in addition["source_ids"]):
                error("addition_source", aid)
            if addition.get("changes_key_fact") and not addition.get("approval_evidence"):
                error("unapproved_key_fact", aid)
            if not any(s.get("addition_id") == aid for s in shots.values()):
                error("unused_addition", aid)
        positions = {s: i for i, s in enumerate(order)}
        for sid, shot in shots.items():
            for dep in shot.get("depends_on", []):
                if dep.get("shot_id") not in shots or positions.get(dep["shot_id"], 0) >= positions.get(sid, 0):
                    error("dependency_order", sid)
        bad = stale_shots(record)
        for sid in sorted(bad):
            error("stale_dependency", sid)
        cuts = record.get("cuts", [])
        if [(c.get("from"), c.get("to")) for c in cuts] != list(zip(order, order[1:])):
            error("cut_coverage", "every adjacent shot requires a join design")
        for cut in cuts:
            if cut.get("join") not in {"action", "eyeline", "spatial", "montage", "time_jump"} or not cut.get("reason"):
                error("cut_design", str(cut))
        executed = {"submitted", "queued", "succeeded", "downloaded"}
        if phase != "plan":
            for asset in assets.values():
                if asset.get("status") != "verified" or not SHA.fullmatch(str(asset.get("sha256", ""))):
                    error("asset_not_ready", asset["id"])
                if verify_files:
                    file_check(asset.get("file"), asset.get("sha256"))
        for tid, task in tasks.items():
            if task.get("status") in {"unknown", "submitting"}:
                warnings.append({"code": "do_not_resubmit", "detail": tid})
            if phase != "plan":
                requested = str(task.get("requested_resolution", "")).upper()
                supported = [str(x).upper() for x in task.get("supported_resolutions", [])]
                if not requested or requested not in supported:
                    error("unsupported_resolution", tid)
            refs = task.get("references", [])
            for ref in refs:
                members = ref.get("asset_ids", [])
                if not members or any(a not in assets for a in members):
                    error("reference_asset", tid)
                if phase != "plan" and verify_files:
                    file_check(ref.get("file"), ref.get("sha256"))
                if task.get("status") in executed and not contract.bound(ref):
                    error("upload_evidence", tid)
                if task.get("status") in executed and verify_files:
                    file_check(ref.get("receipt"))
                if len(members) == 1 and members[0] in assets and phase != "plan":
                    if ref.get("sha256") != assets[members[0]].get("sha256"):
                        error("reference_identity_hash", tid)
                if len(members) > 1 and phase != "plan":
                    for member in members:
                        if ref.get("member_hashes", {}).get(member) != assets.get(member, {}).get("sha256"):
                            error("combined_reference_provenance", tid + ": " + member)
        if phase != "plan":
            for sid, shot in shots.items():
                tid = shot.get("take", {}).get("task_id") or shot.get("task_id")
                task = tasks.get(tid)
                if not task:
                    error("missing_task_plan", sid)
                    continue
                bound = {a for ref in task.get("references", []) for a in ref.get("asset_ids", [])}
                if contract.entry({"mode": task.get("entry", "all_reference")}) == "keyframes":
                    def checked(proof):
                        if not SHA.fullmatch(str(proof.get("sha256", ""))) or not proof.get("file"):
                            return False
                        return file_check(proof.get("file"), proof.get("sha256")) is not None if verify_files else True
                    keys = {a for ref in task.get("references", []) if ref.get("input_type") == "keyframe"
                            for a in ref.get("asset_ids", [])}
                    for problem in contract.identity_errors(task.get("identity_provenance", []),
                            shot.get("visible_characters", []), assets, keys, checked):
                        error("keyframe_identity", sid + ": " + problem)
                    if shot.get("input_contract") != contract.task_context(task):
                        error("identity_snapshot_changed", sid)
                elif not set(shot.get("visible_characters", [])).issubset(bound):
                    error("actor_reference_missing", sid)
        seen_output = {}
        for tid, task in tasks.items():
            h = task.get("output", {}).get("sha256")
            if h:
                if h in seen_output:
                    error("duplicate_provider_output", tid + " duplicates " + seen_output[h])
                seen_output[h] = tid
        intervals = {}
        checked = {}
        for sid, shot in shots.items():
            take = shot.get("take")
            if phase == "delivery" and not take:
                error("missing_video", sid); continue
            if not take:
                continue
            task = tasks.get(take.get("task_id"))
            if not task:
                error("unknown_task", sid); continue
            if task.get("status") not in {"succeeded", "downloaded"}:
                error("task_not_successful", sid)
            if phase != "plan":
                uploaded = {a for r in task.get("references", []) if contract.bound(r)
                            for a in r.get("asset_ids", [])}
                if contract.entry({"mode": task.get("entry", "all_reference")}) != "keyframes":
                    if not set(shot.get("visible_characters", [])).issubset(uploaded):
                        error("actor_not_uploaded", sid)
            start, end = take.get("in_frame"), take.get("out_frame")
            if type(start) is not int or type(end) is not int or start < 0 or end < start:
                error("take_interval", sid); continue
            key = take.get("sha256")
            if not isinstance(key, str) or not SHA.fullmatch(key):
                error("invalid_hash", sid)
            for a, b, other in intervals.get(key, []):
                if max(a, start) <= min(b, end):
                    error("repeated_action_interval", sid + " overlaps " + other)
            intervals.setdefault(key, []).append((start, end, sid))
            if not SHA.fullmatch(str(take.get("exit_frame_sha256", ""))):
                error("exit_frame_evidence", sid)
            if verify_files:
                file_check(take.get("exit_frame_file"), take.get("exit_frame_sha256"))
            raw = task.get("output", {})
            if take.get("sha256") != raw.get("sha256") or take.get("file") != raw.get("file"):
                error("take_provenance", sid)
            requested = str(task.get("requested_resolution", "")).upper()
            if requested != str(raw.get("native_resolution", "")).upper():
                error("native_resolution", sid)
            if requested.endswith("P") and requested[:-1].isdigit() and raw.get("height") != int(requested[:-1]):
                error("native_dimensions", sid)
            if verify_files or verify_media:
                path = None if key in checked else file_check(raw.get("file"), key)
                if path and verify_media:
                    try:
                        measured = probe_media(path)
                        if measured["width"] != raw.get("width") or measured["height"] != raw.get("height"):
                            error("probe_dimensions", sid)
                        checked[key] = measured
                    except (OSError, ValueError, StopIteration, subprocess.CalledProcessError) as exc:
                        error("media_decode", sid + ": " + str(exc))
                if key in checked and end >= checked[key]["frames"]:
                    error("take_out_of_bounds", sid)
                elif key in checked:
                    frames = checked[key]["timeline"]
                    first = float(frames[start]["best_effort_timestamp_time"])
                    last = float(frames[end]["best_effort_timestamp_time"])
                    length = frames[end].get("duration_time", frames[end].get("pkt_duration_time"))
                    if length is None:
                        length = (float(frames[end + 1]["best_effort_timestamp_time"]) - last
                                  if end + 1 < len(frames) else checked[key]["video_duration"] - last)
                    actual_length = last + float(length) - first
                    if "duration" in take and abs(float(take["duration"]) - actual_length) > 0.002:
                        error("take_duration", sid)
                    if phase == "delivery" and (not isinstance(take.get("duration"), (int, float)) or
                                                 type(take.get("duration")) is bool or take["duration"] <= 0):
                        error("take_duration_missing", sid)
            if phase == "delivery" and not verify_media:
                error("media_not_checked", "delivery requires --verify-media")
        for review in record.get("reviews", []):
            if review.get("result") != "pass":
                continue
            if not review.get("shot_ids") or not review.get("evidence"):
                error("review_scope", review["id"])
            for sid in review.get("shot_ids", []):
                if sid not in shots or review.get("fingerprints", {}).get(sid) != shot_fingerprint(shots[sid], assets) or sid in bad:
                    error("stale_review", review["id"])
            if review.get("target") == "sequence" and review.get("sequence_fingerprint") != sequence_fingerprint(record):
                error("stale_sequence_review", review["id"])
        if phase == "delivery":
            accepted = [r for r in record.get("reviews", []) if r.get("target") == "sequence"
                        and r.get("kind") in {"fullspeed", "user"} and r.get("result") == "pass"
                        and r.get("shot_ids") == order and set(r.get("layers", [])) >= LAYERS]
            if not accepted:
                error("full_picture_acceptance", "exact full sequence needs five-layer original-speed review")
            output = record.get("output", {})
            path = file_check(output.get("file"), output.get("sha256"))
            if path and verify_media:
                try:
                    measured = probe_media(path)
                    if measured["width"] != output.get("width") or measured["height"] != output.get("height"):
                        error("composite_dimensions", str(path))
                    expected_duration = sum(float(s["take"].get("duration", 0)) for s in shots.values() if s.get("take"))
                    for cut in cuts:
                        overlap = float(cut.get("overlap_seconds", 0))
                        if overlap < 0:
                            error("transition_overlap", str(cut))
                        expected_duration -= overlap
                    if abs(measured["video_duration"] - expected_duration) > 0.05:
                        error("composite_duration", "selected footage and output length differ")
                except (OSError, ValueError, StopIteration, subprocess.CalledProcessError) as exc:
                    error("composite_decode", str(exc))
        elif not all(s.get("take") for s in shots.values()):
            warnings.append({"code": "planned_only", "detail": "not a generated or accepted film"})
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        error("invalid_record", str(exc))
    return {"ok": not errors, "phase": phase, "errors": errors, "warnings": warnings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["validate", "invalidate"])
    parser.add_argument("record", type=Path)
    parser.add_argument("--phase", choices=["plan", "ready", "delivery"], default="plan")
    parser.add_argument("--verify-files", action="store_true")
    parser.add_argument("--verify-media", action="store_true")
    parser.add_argument("--output", type=Path, help="new invalidation record; input is never overwritten")
    args = parser.parse_args()
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"))
        if args.command == "invalidate":
            if not args.output or args.output.resolve() == args.record.resolve():
                parser.error("invalidate requires a distinct --output path")
            if args.output.exists():
                parser.error("output exists; choose a new version")
            updated, invalid = invalidate(record)
            args.output.write_text(json.dumps(updated, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            result = {"ok": True, "invalidated_shots": invalid, "output": str(args.output)}
        else:
            result = validate(record, args.phase, args.record.parent,
                              args.verify_files, args.verify_media)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        result = {"ok": False, "errors": [{"code": "invalid_record", "detail": str(exc)}]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
