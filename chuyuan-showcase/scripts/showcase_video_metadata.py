"""Recover individual video inputs from the archived Kling capture."""
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import PurePosixPath


NO_INPUT = re.compile(r"^(?:【素材职责】\s*)?(?:本(?:行|段)\s*)?(?:无外部(?:图片|参考)|纯文生视频)")


def recover_kling_references(raw, url_cache):
    """Remove page-level assets carried forward across consecutive work records."""
    rows = [
        [(ref[0], url_cache[ref[2]]) for ref in (item.get("r") or [])
         if isinstance(ref, list) and len(ref) >= 3 and ref[1] == "image" and ref[2] in url_cache]
        for item in raw
    ]
    explicit_no_input = [bool(NO_INPUT.match(item.get("p", "").strip())) for item in raw]
    no_input_examples = [Counter(row) for row, no_input in zip(rows, explicit_no_input) if no_input]
    known_carryover = Counter()
    if no_input_examples:
        known_carryover = no_input_examples[0].copy()
        for sample in no_input_examples[1:]:
            known_carryover &= sample

    appearances = defaultdict(list)
    for index, row in enumerate(rows):
        for binding in set(row):
            appearances[binding].append(index)

    blocked = [Counter() for _ in rows]
    for binding, indexes in appearances.items():
        starts = [0] + [i for i in range(1, len(indexes)) if indexes[i] != indexes[i - 1] + 1]
        for left, right in zip(starts, starts[1:] + [len(indexes)]):
            if right - left < 12:
                continue
            run = indexes[left:right]
            initial_prompt = raw[run[0]].get("p", "")[:180]
            preserve = 1
            for index in run[1:6]:
                if SequenceMatcher(None, initial_prompt, raw[index].get("p", "")[:180]).ratio() < .68:
                    break
                preserve += 1
            for index in run[preserve:]:
                blocked[index][binding] = 1

    recovered = {}
    for index, (item, row) in enumerate(zip(raw, rows)):
        work_id = str(item.get("id") or "")
        if explicit_no_input[index]:
            recovered[work_id] = ([], "none")
            continue
        drop = blocked[index].copy()
        # The explicitly text-only neighbouring records expose the same recycled page assets.
        if len(Counter(row) & known_carryover) >= len(known_carryover) * .8:
            drop |= known_carryover
        bindings = Counter(row) - drop
        slots = defaultdict(set)
        for role, rel in bindings:
            if re.fullmatch(r"图片\d+|首帧|中间帧|尾帧", role):
                slots[role].add(rel)
        refs = []
        seen = set()
        for role, rel in bindings:
            if len(slots[role]) > 1 or rel in seen:
                continue
            seen.add(rel)
            refs.append({"rel": rel, "role": role, "description": PurePosixPath(rel).name})
        recovered[work_id] = (refs, "recovered" if refs else "unknown")
    return recovered


_IMAGE_NUMBERS = dict(zip("一二三四五六七八九十", range(1, 11)))
_NUMBERED_IMAGE = re.compile(r"(?:图片|图|image[-_ ]*)\s*([0-9]{1,2}|[一二三四五六七八九十])(?![0-9])", re.I)


def _number(value):
    if value.isdecimal():
        return int(value)
    return _IMAGE_NUMBERS[value]


def missing_image_slots(prompt, refs, reviewed_slots=None, ambiguous_order=False):
    """Report explicit image slots whose original binding is still unverified."""
    if reviewed_slots is None:
        referenced = {_number(match.group(1)) for match in _NUMBERED_IMAGE.finditer(prompt)}
        reviewed_slots = [
            {"number": n, "description": ""} for n in sorted(referenced) if 0 < n <= 12
        ]
    if (
        len(reviewed_slots) == 1 and reviewed_slots[0]["number"] == 1
        and len(refs) == 1 and refs[0].get("role") in {"ref", "参考", "参考图", "首帧"}
    ):
        return []
    known = set()
    if not ambiguous_order:
        for ref in refs:
            role = ref.get("role") or ""
            match = _NUMBERED_IMAGE.fullmatch(role)
            if match:
                known.add(_number(match.group(1)))
            elif re.fullmatch(r"ref[1-9][0-9]?", role, re.I):
                known.add(int(role[3:]))
    return [slot for slot in reviewed_slots if slot["number"] not in known]


def office_substage(prompt, shot_id, category, name):
    text = prompt + "\n" + name
    intro = text[:650]
    if category == "previs":
        return 38, "03d · R003 办公室白模与运镜预演", shot_id
    if re.search(r"敲(?:击)?(?:黑色皮革沙发)?(?:真皮)?扶手|嘘手势|食指(?:竖|放|贴).{0,8}(?:嘴|唇)|PH004|4 秒内均匀敲", intro):
        return 36, "03c · R004 经理反打、嘘手势与敲扶手", "R004"
    if re.search(r"PH003[-_ ]?0[5-9]|阿才.{0,18}(?:进门|推门|开关门|关门|汇报|走进|进入)|(?:推门|打开门|跨入|汇报|对话轴线)|门把手", intro):
        return 34, "03b · R003 阿才进门、汇报与对话", "R003"
    if re.search(r"过肩|反打|唱片机.{0,10}(?:特写|旁的经理)", intro) and shot_id == "R004":
        return 36, "03c · R004 经理反打、嘘手势与敲扶手", "R004"
    if re.search(r"唱片机|黑胶|起舞|跳舞|PH003[-_ ]?0[1-4]|办公室.{0,8}(?:建立|多视角)|经理.{0,8}独处", text):
        return 32, "03a · R003 办公室建立与唱片机起舞", "R003"
    if re.search(r"阿才.{0,24}(?:对话|经理|站|门)|对话", intro):
        return 34, "03b · R003 阿才进门、汇报与对话", "R003"
    if shot_id == "R004":
        return 36, "03c · R004 经理反打、嘘手势与敲扶手", "R004"
    return 39, "03e · R003–R004 办公室其他候选镜头", shot_id
