# -*- coding: utf-8 -*-
"""
Build the strictly curated, visually verified pure Character Design dataset
(white-background portraits + 3-view / 4-view turnaround sheets + construction prompts ONLY;
zero movie scene frames / posters) and save to data/character-designs.json.
"""
import json
import re
from pathlib import Path

DZ_ROOT = Path(r".")
DATA_DIR = DZ_ROOT / "chuyuan-showcase" / "data"
MANIFEST_PATH = DATA_DIR / "manifest.json"
XLSX_MATCHED_PATH = DATA_DIR / "toapis-xlsx-matched.json"
CHARS_MD_PATH = DZ_ROOT / "chuyuan" / "script" / "scam_park_escape" / "data" / "characters.md"
OUT_PATH = DATA_DIR / "character-designs.json"


def read_text_safe(rel: str) -> str:
    p = DZ_ROOT / rel
    return p.read_text(encoding="utf-8", errors="ignore").strip() if p.exists() else ""


def main():
    m = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    x = json.loads(XLSX_MATCHED_PATH.read_text(encoding="utf-8"))
    chars_md = CHARS_MD_PATH.read_text(encoding="utf-8", errors="ignore") if CHARS_MD_PATH.exists() else ""

    img_by_rel = {i["rel"]: i for i in m["images"]}
    task_by_id = {t["task_id"]: t for t in x.get("tasks", [])}
    aud_by_rel = {a["rel"]: a for a in m["audios"]}

    def resolve_img(rel: str, label: str, is_ref: bool = False):
        it = img_by_rel.get(rel)
        if not it:
            print(f"  [WARN] missing image in manifest: {rel}")
            return None
        return {
            "id": it["id"],
            "label": label,
            "name": it["name"],
            "rel": it["rel"],
            "thumb": it["thumb"],
            "width": it["width"],
            "height": it["height"],
            "size": it["size"],
            "is_ref": is_ref,
            "prompt": it.get("prompt", ""),
        }

    def build_toapis_step(task_id: str, step_title: str):
        t = task_by_id.get(task_id)
        if not t:
            print(f"  [WARN] missing task_id: {task_id}")
            return None
        refs = []
        for idx, r in enumerate(t.get("refs", [])):
            it = img_by_rel.get(r.get("rel", ""))
            if it:
                refs.append({
                    "label": f"输入参考 {idx + 1}",
                    "name": it["name"],
                    "rel": it["rel"],
                    "thumb": it["thumb"],
                })
        outputs = []
        for o in t.get("results", []):
            it = img_by_rel.get(o.get("rel", ""))
            if it:
                outputs.append({
                    "name": it["name"],
                    "rel": it["rel"],
                    "thumb": it["thumb"],
                    "width": it["width"],
                    "height": it["height"],
                })
        return {
            "id": task_id,
            "title": step_title,
            "date": (t.get("created_at") or "")[:16],
            "model": t.get("model", ""),
            "source": "ToAPIs 任务日志",
            "prompt": t.get("prompt", ""),
            "refs": refs,
            "outputs": outputs,
        }

    def build_local_step(step_id: str, step_title: str, date: str, model: str, prompt_rel: str, ref_rels: list[tuple[str, str]], out_rel: str):
        prompt = read_text_safe(prompt_rel)
        refs = []
        for r_label, r_rel in ref_rels:
            it = img_by_rel.get(r_rel)
            if it:
                refs.append({"label": r_label, "name": it["name"], "rel": it["rel"], "thumb": it["thumb"]})
        outputs = []
        it = img_by_rel.get(out_rel)
        if it:
            outputs.append({"name": it["name"], "rel": it["rel"], "thumb": it["thumb"], "width": it["width"], "height": it["height"]})
        return {
            "id": step_id,
            "title": step_title,
            "date": date,
            "model": model,
            "source": "本地提示词迭代",
            "prompt": prompt,
            "refs": refs,
            "outputs": outputs,
        }

    def extract_bio(name: str) -> str:
        # Match sections in characters.md
        m_bio = re.search(rf"##\s*{re.escape(name)}.*?\n(.*?)(?=\n##\s|\Z)", chars_md, re.S)
        if m_bio:
            return m_bio.group(1).strip()[:900]
        return ""

    # Visually verified character-design specs (100% white-bg portraits & turnaround sheets ONLY)
    SPECS = [
        {
            "name": "林舟",
            "role_tag": "男主 · 大学生 / 逃亡者",
            "portraits": [
                ("chuyuan-showcase/media/references/toapis/ref_99d9bcceb598.png", "原始白底全身定妆（园区白T+卡其裤）", True),
                ("chuyuan-showcase/media/references/toapis/ref_a7a943ac43ef.png", "校园白底全身定妆（黑白格纹+背包）", True),
                ("outputs/character-edits/side-20261111/tired_dirty_white_bg_v01.png", "白底状态迭代 v01 · 疲惫脏污", False),
                ("outputs/character-edits/side-20261111/tired_light_dust_white_bg_v02.png", "白底状态迭代 v02 · 轻尘柔和", False),
                ("outputs/character-edits/side-20261111/original_face_light_dust_v03.png", "白底状态迭代 v03 · 原脸锁定+轻尘终版", False),
            ],
            "turnarounds": [
                ("chuyuan-showcase/media/results/toapis/tsk_img_01M74TQAGQP7Y8SHAJB8DAD72M_1.png", "园区白T+卡其裤 · 16:9 三视图 v1", False),
                ("chuyuan-showcase/media/results/toapis/tsk_img_01M74TWCF5H13NVHM1Z82M2TRD_1.png", "园区白T+卡其裤 · 16:9 三视图 v2", False),
                ("chuyuan-showcase/media/results/toapis/tsk_img_01M751QFY9550M2N364A14DG3X_1.png", "园区轻尘版 · 16:9 三视图", False),
                ("outputs/trailer-first-frames/linzhou_injured_white_v02.png", "逃亡战损受伤版 · 16:9 三视图", False),
                ("chuyuan-showcase/media/shotworkbench/b3b509f8/media/2f7b938aa39d32122c55ce0ef0e8d5e825884ff29c042c4723e33a2e3b70777b.png", "打工黑围裙版 · 16:9 三视图", False),
                ("chuyuan-showcase/media/shotworkbench/bffdd975/media/af788151efc52161f6fc18ac2d6a08226d2b26b161158d8929f545ac165d27a4.png", "米色短袖衬衫 · 16:9 三视图", False),
                ("chuyuan-showcase/media/shotworkbench/bffdd975/media/de1ed80cb0070bd5210ac81713702cf6c8d1bfdcbdfe883590d2130e505899cb.png", "黑白格纹+背包 · 16:9 三视图", False),
                ("chuyuan-showcase/media/shotworkbench/bffdd975/media/6e498efc3fc8679ed9260fe5ee60fcbcb00998ab9a5b26353533307cfeaa50e1.png", "蓝白格纹+背包 · 16:9 三视图", False),
                ("chuyuan-showcase/media/references/d_shot/_refs/02_outfit_beige.webp", "服装参考四格板 · 米色衬衫", True),
                ("chuyuan-showcase/media/references/d_shot/_refs/03_outfit_bwplaid.webp", "服装参考四格板 · 黑白格纹", True),
                ("chuyuan-showcase/media/references/d_shot/_refs/04_outfit_blueplaid.webp", "服装参考四格板 · 蓝白格纹", True),
            ],
            "steps": [
                ("toapis", "tsk_img_01M74TQAGQP7Y8SHAJB8DAD72M", "步骤 1 · 白底人像生成 16:9 三视图设定板（v1）"),
                ("toapis", "tsk_img_01M74TWCF5H13NVHM1Z82M2TRD", "步骤 2 · 白底人像生成 16:9 三视图设定板（v2）"),
                ("local", "linzhou_v01", "步骤 3 · 白底定妆状态迭代 v01（疲惫脏污）", "2026-11-11", "Gemini / 图像编辑",
                 "outputs/character-edits/side-20261111/tired_dirty_white_bg_v01_prompt.txt",
                 [("干净白底原图", "chuyuan-showcase/media/references/toapis/ref_99d9bcceb598.png")],
                 "outputs/character-edits/side-20261111/tired_dirty_white_bg_v01.png"),
                ("local", "linzhou_v02", "步骤 4 · 白底定妆状态迭代 v02（轻尘修正）", "2026-11-11", "Gemini / 图像编辑",
                 "outputs/character-edits/side-20261111/tired_light_dust_white_bg_v02_prompt.txt",
                 [("v01 脏污底图", "outputs/character-edits/side-20261111/tired_dirty_white_bg_v01.png")],
                 "outputs/character-edits/side-20261111/tired_light_dust_white_bg_v02.png"),
                ("local", "linzhou_v03", "步骤 5 · 白底定妆状态迭代 v03（原脸锁定+轻尘终版）", "2026-11-11", "Gemini / 图像编辑",
                 "outputs/character-edits/side-20261111/original_face_light_dust_v03_prompt.txt",
                 [("v02 底图", "outputs/character-edits/side-20261111/tired_light_dust_white_bg_v02.png"),
                  ("原脸身份参考", "chuyuan-showcase/media/results/toapis/tsk_img_01M74TQAGQP7Y8SHAJB8DAD72M_1.png")],
                 "outputs/character-edits/side-20261111/original_face_light_dust_v03.png"),
                ("toapis", "tsk_img_01M751QFY9550M2N364A14DG3X", "步骤 6 · 轻尘白底定妆生成 16:9 三视图参考板"),
                ("local", "linzhou_injured", "步骤 7 · 逃亡战损/脸部擦伤版 16:9 白底三视图", "2026-11", "图像编辑",
                 "outputs/trailer-first-frames/linzhou_injured_white_v02_prompt.txt",
                 [("园区身份底图", "chuyuan-showcase/media/results/toapis/tsk_img_01M751QFY9550M2N364A14DG3X_1.png")],
                 "outputs/trailer-first-frames/linzhou_injured_white_v02.png"),
                ("toapis", "tsk_img_01M7MDPVTZGMS0Z7D56V8VDR6X", "步骤 8 · 跨服装三视图生成（米色短袖衬衫）"),
                ("toapis", "tsk_img_01M7MDSWD73PDMDRG3YN03X8JB", "步骤 9 · 跨服装三视图生成（黑白格纹+背包）"),
                ("toapis", "tsk_img_01M7MDWA0VS7JQ3QYT0KT5YY6J", "步骤 10 · 跨服装三视图生成（蓝白格纹+背包 v1）"),
                ("toapis", "tsk_img_01M7MDZ78CYB0AX4Z07FGJXW75", "步骤 11 · 跨服装三视图生成（蓝白格纹+背包 v2 锁定正面大头）"),
            ],
            "voices": [],
        },
        {
            "name": "苏念",
            "role_tag": "女主 · 甜饵 / 多服装校园与日常造型",
            "portraits": [
                ("chuyuan-showcase/media/references/d_shot/uploads/p1.png", "服装母图 01 · 米色针织+微喇牛仔", True),
                ("chuyuan-showcase/media/references/d_shot/uploads/p2.png", "服装母图 02 · 酒红无袖+蕾丝长裙", True),
                ("chuyuan-showcase/media/references/d_shot/uploads/p3.png", "服装母图 03 · 黄波点短袖+牛仔短裤", True),
                ("chuyuan-showcase/media/references/d_shot/uploads/p4.png", "服装母图 04 · 白色翻领长裙", True),
                ("chuyuan-showcase/media/references/d_shot/uploads/p5.png", "服装母图 05 · 蓝衬衫+白长裙", True),
                ("chuyuan-showcase/media/references/d_shot/_test_frames/swap_pajama_01.png", "白底换装定妆 · 米色碎花睡衣", False),
            ],
            "turnarounds": [
                ("chuyuan-showcase/media/references/d_shot/output/01_米色针织+微喇牛仔.png", "01 · 米色针织+微喇牛仔（三视图参考板）", False),
                ("chuyuan-showcase/media/references/d_shot/output/02_酒红无袖+蕾丝长裙.png", "02 · 酒红无袖+蕾丝长裙（三视图参考板）", False),
                ("chuyuan-showcase/media/references/d_shot/output/03_黄波点短袖+牛仔短裤.png", "03 · 黄波点短袖+牛仔短裤（三视图参考板）", False),
                ("chuyuan-showcase/media/references/d_shot/output/04_白色翻领长裙.png", "04 · 白色翻领长裙（三视图参考板）", False),
                ("chuyuan-showcase/media/references/d_shot/output/05_蓝衬衫+白长裙.png", "05 · 蓝衬衫+白长裙（三视图参考板）", False),
                ("chuyuan-showcase/media/results/toapis/tsk_img_01M79VMYBHDHWATAZ90KPN2BGX_1.png", "酒红长裙 · 早期 GPT-Image 三视图版本", False),
                ("chuyuan-showcase/media/shotworkbench/b3b509f8/media/0b573b56c30a72ac06800d2eefa9158ba46fbf0f2269a8544cc53dea5cdec00c.png", "酒红长裙 · 3:4 四格人物设定板", False),
            ],
            "steps": [
                ("toapis", "tsk_img_01M79VFX27CCRMZGWVQ67THS85", "步骤 1 · 早期三视图构建尝试 v1（酒红长裙）"),
                ("toapis", "tsk_img_01M79VMYBHDHWATAZ90KPN2BGX", "步骤 2 · 早期三视图构建尝试 v2（酒红长裙）"),
                ("toapis", "tsk_img_01M7F333CRED12TSPDTH14DXVC", "步骤 3 · 锁定人脸发型进行白底睡衣换装定妆"),
                ("toapis", "tsk_img_01M7J2BQFCS4429WMHZH65QKVW", "步骤 4 · 批量三视图参考板 01（米色针织+微喇牛仔）"),
                ("toapis", "tsk_img_01M7J2BYMBZ1Z1J1P48TTKB4CH", "步骤 5 · 批量三视图参考板 02（酒红无袖+蕾丝长裙）"),
                ("toapis", "tsk_img_01M7J2C1Y1C4P9RCGYVSWXD72K", "步骤 6 · 批量三视图参考板 03（黄波点短袖+牛仔短裤）"),
                ("toapis", "tsk_img_01M7J2C58SG9G999WV6B2SZXR5", "步骤 7 · 批量三视图参考板 04（白色翻领长裙）"),
                ("toapis", "tsk_img_01M7J2C8NG0FAVQHMRG5APCXG7", "步骤 8 · 批量三视图参考板 05（蓝衬衫+白长裙）"),
            ],
            "voices": [],
        },
        {
            "name": "经理",
            "role_tag": "幕后 BOSS · 园区办公室掌控者",
            "portraits": [
                ("chuyuan-showcase/media/references/toapis/ref_29a5df0004be.png", "原始白底全身定妆照（精修前）", True),
                ("chuyuan-showcase/media/characters/kling-elements/325583024226246_经理/经理_cover.png", "皮肤质感修复终版 · Kling 主体正面全身", False),
                ("chuyuan-showcase/media/characters/kling-elements/325583024226246_经理/经理_side.png", "Kling 云端主体 · 侧面半身白底", False),
                ("chuyuan-showcase/media/characters/kling-elements/325583024226246_经理/经理_back.png", "Kling 云端主体 · 背面半身白底", False),
            ],
            "turnarounds": [
                ("chuyuan-showcase/media/references/toapis/ref_2f5b02305d4c.png", "3:4 四格人物设定板（正/侧/全/背）", False),
                ("chuyuan-showcase/media/results/toapis/tsk_img_01M74YEVR1WWB2YYPZ4SVWRB0A_1.png", "16:9 正面特写 + 全身三视图设定板 v1", False),
                ("chuyuan-showcase/media/results/toapis/tsk_img_01M74YGRZD2BV8ANYVBKJE2B2M_1.png", "16:9 正面特写 + 全身三视图设定板 v2", False),
            ],
            "steps": [
                ("toapis", "tsk_img_01M6DRQQXYPX5ES1Z5MVEY35M9", "步骤 1 · 白底全身照皮肤质感修复（去蜡感/保留五官与眼镜）"),
                ("toapis", "tsk_img_01M74YEVR1WWB2YYPZ4SVWRB0A", "步骤 2 · 白底定妆生成 16:9 三视图设定参考板 v1"),
                ("toapis", "tsk_img_01M74YGRZD2BV8ANYVBKJE2B2M", "步骤 3 · 白底定妆生成 16:9 三视图设定参考板 v2"),
            ],
            "voices": ["chuyuan-showcase/media/characters/kling-elements/325583024226246_经理/经理_voice.mp3"],
        },
        {
            "name": "阿才",
            "role_tag": "贴身打手 · 经理核心执行者",
            "portraits": [
                ("chuyuan-showcase/media/references/toapis/ref_da0a2af1cf38.png", "原始白底全身定妆照（精修前）", True),
                ("chuyuan-showcase/media/characters/kling-elements/325583161104980_阿才/阿才_cover.png", "皮肤质感修复终版 · Kling 主体正面全身", False),
                ("chuyuan-showcase/media/characters/kling-elements/325583161104980_阿才/阿才_closeUp.png", "Kling 云端主体 · 正面面部特写", False),
                ("chuyuan-showcase/media/characters/kling-elements/325583161104980_阿才/阿才_sideHalf.png", "Kling 云端主体 · 侧面半身白底", False),
                ("chuyuan-showcase/media/characters/kling-elements/325583161104980_阿才/阿才_backWhole.png", "Kling 云端主体 · 背面全身白底", False),
            ],
            "turnarounds": [
                ("chuyuan/script/scam_park_escape/production/EP001_Kling4_Resplit/media/8a13d45caf20fe41a01faeacb61e01f90f49911617003c089e4c926e818dfe66.png", "3:4 四格人物设定板（正/侧/全/背）", False),
                ("chuyuan-showcase/media/results/toapis/tsk_img_01M74YEE7JGF812T7YR2VVTHHK_1.png", "16:9 正面特写 + 全身三视图设定板", False),
            ],
            "steps": [
                ("toapis", "tsk_img_01M6DRFXWN7GCTPDNFESN19ED0", "步骤 1 · 白底全身照局部皮肤质感修复（保留花衬衫/腕表/纹身）"),
                ("toapis", "tsk_img_01M74YEE7JGF812T7YR2VVTHHK", "步骤 2 · 四格图生成 16:9 三视图设定参考板"),
            ],
            "voices": ["chuyuan-showcase/media/characters/kling-elements/325583161104980_阿才/阿才_voice.mp3"],
        },
        {
            "name": "老刀",
            "role_tag": "园区老江湖 · 逃亡引路人",
            "portraits": [
                ("chuyuan-showcase/media/references/toapis/ref_e5fea20c3c56.png", "白底正面全身定妆照（迷彩短袖+军绿短裤）", True),
            ],
            "turnarounds": [
                ("chuyuan-showcase/media/shotworkbench/b3b509f8/media/0dee9c5f4165b2cd3cf9c08270fa33e535c7931e02e84642418031f50fca0848.png", "16:9 正面特写 + 全身正侧背三视图设定板", False),
            ],
            "steps": [
                ("toapis", "tsk_img_01M74X1NTQJTVCXAFHPFHPX05K", "步骤 1 · 白底全身定妆生成 16:9 三视图设定参考板"),
            ],
            "voices": [],
        },
        {
            "name": "芮姐",
            "role_tag": "园区骨干 · 冷艳反派",
            "portraits": [
                ("chuyuan-showcase/media/references/toapis/ref_0fa58f6ba593.png", "白底正面全身定妆照（黑色机能背心+长筒靴）", True),
            ],
            "turnarounds": [
                ("chuyuan-showcase/media/results/toapis/tsk_img_01M79V2JWAZY2HG72BE3QHDCA8_1.png", "16:9 正面特写 + 全身正侧背三视图设定板", False),
            ],
            "steps": [
                ("toapis", "tsk_img_01M79V2JWAZY2HG72BE3QHDCA8", "步骤 1 · 白底全身定妆生成 16:9 三视图设定参考板"),
            ],
            "voices": [],
        },
        {
            "name": "江哥",
            "role_tag": "红花衬衫骨干",
            "portraits": [],
            "turnarounds": [
                ("chuyuan-showcase/media/references/toapis/ref_328cb1a37bc0.png", "3:4 四格人物设定板（正/侧/全/背）", False),
            ],
            "steps": [],
            "voices": [],
        },
        {
            "name": "守卫与出逃者",
            "role_tag": "园区武装守卫甲 / 乙 & 靶场出逃者",
            "portraits": [
                ("chuyuan/script/scam_park_escape/production/EP001_Kling4_Resplit/media/6bf7dfc64a0483220f832940f01bf3b3314e0ea40e66eda10bf7d7ded4fb5550.png", "守卫乙 · 迷彩作战服白底全身定妆", False),
                ("chuyuan/script/scam_park_escape/production/EP001_Kling4_Resplit/media/952af6091203542b62ad65742c9448f58582d60e2593323c10595f2ff5e8ced3.png", "守卫甲 · 迷彩作战服白底全身定妆", False),
            ],
            "turnarounds": [
                ("chuyuan/script/scam_park_escape/production/EP001_Kling4_Resplit/media/fd4ea5c8887f9e087c7b3deca0863f938bba689a6e1a2b27b3d9e7a38217ff61.png", "靶场出逃者 · 破旧灰衣白底正侧背三视图", False),
            ],
            "steps": [],
            "voices": [],
        },
    ]

    out = []
    for sp in SPECS:
        portraits = [x for x in (resolve_img(r, lbl, is_ref) for r, lbl, is_ref in sp["portraits"]) if x]
        turnarounds = [x for x in (resolve_img(r, lbl, is_ref) for r, lbl, is_ref in sp["turnarounds"]) if x]
        steps = []
        for s in sp["steps"]:
            if s[0] == "toapis":
                st = build_toapis_step(s[1], s[2])
            else:
                st = build_local_step(*s[1:])
            if st:
                steps.append(st)
        voices = []
        for vrel in sp["voices"]:
            if vrel in aud_by_rel:
                a = aud_by_rel[vrel]
                voices.append({"name": a["name"], "rel": a["rel"], "duration": a.get("duration", 0)})

        out.append({
            "name": sp["name"],
            "role_tag": sp["role_tag"],
            "bio": extract_bio(sp["name"]),
            "portrait_count": len(portraits),
            "turnaround_count": len(turnarounds),
            "step_count": len(steps),
            "portraits": portraits,
            "turnarounds": turnarounds,
            "build_steps": steps,
            "voices": voices,
        })

    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved curated character designs: {len(out)} characters")
    for c in out:
        print(f"  {c['name']}: {c['portrait_count']} 白底人像 / {c['turnaround_count']} 三视图 / {c['step_count']} 构建提示词 / {len(c['voices'])} 声线")


if __name__ == "__main__":
    main()
