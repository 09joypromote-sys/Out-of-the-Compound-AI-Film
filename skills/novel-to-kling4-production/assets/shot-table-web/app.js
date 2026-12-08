"use strict";
let table, token, busy = false;
const dirty = new Map(), chosen = new Set(), invalidTime = new Set(), invalidProof = new Set();
const $ = s => document.querySelector(s);
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function status(text, error = false) {
  $("#status").textContent = text;
  $("#status").className = error ? "error" : "success";
}
async function request(path, body, raw = false) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: {"X-Board-Token": token, ...(raw ? {} : {"Content-Type": "application/json"})},
    body: raw ? body : JSON.stringify(body)
  });
  const result = await response.json();
  if (!response.ok || result.ok === false) throw new Error(result.error || "请求失败");
  return result;
}
async function refresh() {
  if (dirty.size || invalidTime.size || invalidProof.size) throw new Error("有未保存编辑，请先按本行“保存编辑”；刷新不会覆盖你的内容。");
  const result = await request("/api/table");
  table = result.table; token = result.token; render();
}
function mark(row, key, value, tr) {
  if (!dirty.has(row.id)) dirty.set(row.id, {id: row.id});
  dirty.get(row.id)[key] = value;
  tr.querySelector(".lock-button").disabled = true;
  tr.querySelector(".save-button").disabled = false;
  tr.querySelector(".dirty-label").textContent = "未保存；保存后提示词须重新核验";
}
async function perform(fn) {
  if (busy) return;
  busy = true;
  try { await fn(); } catch (error) { status(error.message, true); }
  finally { busy = false; }
}
function textCell(row, key, tr) {
  const area = el("textarea");
  area.value = row[key] || "";
  area.disabled = !!row.lock;
  area.setAttribute("aria-label", row.id + " " + table.columns.find(c => c.key === key).label);
  area.addEventListener("input", () => mark(row, key, area.value, tr));
  return area;
}
function preview(id) {
  const media = table.media.find(m => m.id === id);
  if (!media) return el("p", "待提供：" + id);
  const type = media.mime.split("/")[0];
  const node = el(type === "image" ? "img" : type === "video" ? "video" : "audio");
  node.src = "/media/" + encodeURIComponent(id);
  if (type === "image") { node.alt = media.name; node.loading = "lazy"; }
  else { node.controls = true; node.preload = "metadata"; }
  return node;
}
function sourceCell(row, tr) {
  const box = el("div", undefined, "source-cell"), mode = el("select");
  for (const [value, label] of [["text","小说／文字故事"],["comic","原漫画格图片"],["addition","影视化补全（无原格）"]]) {
    const option = el("option", label); option.value = value; mode.append(option);
  }
  mode.value = row.story_format || "text"; mode.disabled = !!row.lock;
  mode.setAttribute("aria-label", row.id + " 第一列输入格式");
  mode.onchange = () => {
    if ((row.source_panels || []).length && mode.value !== "comic") {
      mode.value = "comic"; status("先明确移除漫画格，不能切格式隐藏已绑定来源。", true); return;
    }
    row.story_format = mode.value; mark(row, "story_format", mode.value, tr);
    note.classList.toggle("source-note",mode.value === "comic");
    note.placeholder = mode.value === "addition" ? "影视化补全：说明新增内容，不冒充原格。" :
      mode.value === "comic" ? "可选原格说明／本行呈现阶段；不能用文字代替图片。" : "切分好的文字故事";
    panelArea.hidden = mode.value !== "comic";
  };
  box.append(mode);
  const note = textCell(row, "story", tr);
  note.classList.toggle("source-note",mode.value === "comic");
  note.placeholder = (row.story_format === "comic" ? "可选原格说明；原漫画格图片显示在下方。" : "切分好的文字故事／补全说明");
  box.append(note);
  const panelArea = el("div", undefined, "source-panels"), cards = el("div");
  panelArea.hidden = mode.value !== "comic";
  function changePanels(panels) {
    row.source_panels = panels;
    mark(row, "source_panels", panels, tr);
  }
  function drawCards() {
    cards.replaceChildren();
    for (const [index, panel] of (row.source_panels || []).entries()) {
      const card = el("div", undefined, "media-card source-panel");
      card.append(el("div", "原格 " + (index+1) + " · " + (panel.source_id || "来源ID待填写") +
        " · 页" + (panel.page || "待定") + "／格" + (panel.panel || "待定"), "row-meta"), preview(panel.asset_id));
      for (const [key, label] of [["source_id","来源格ID"],["page","页码"],["panel","格号"],["stage","本行呈现阶段"]]) {
        const field = el("input"); field.value = panel[key] || ""; field.placeholder = label;
        field.disabled = !!row.lock; field.setAttribute("aria-label", row.id + " 原格" + (index+1) + " " + label);
        field.oninput = () => {
          const panels = (row.source_panels || []).map(p=>({...p}));
          panels[index][key] = field.value; changePanels(panels);
        };
        card.append(field);
      }
      const controls = el("div", undefined, "media-controls");
      for (const [label, offset] of [["前移",-1],["后移",1],["移除",0]]) {
        const button = el("button", label); button.disabled = !!row.lock ||
          (offset < 0 && index===0) || (offset > 0 && index === row.source_panels.length-1);
        button.onclick = () => {
          const panels = (row.source_panels || []).map(p=>({...p}));
          if (!offset) panels.splice(index,1);
          else [panels[index],panels[index+offset]] = [panels[index+offset],panels[index]];
          changePanels(panels); drawCards();
        };
        controls.append(button);
      }
      card.append(controls); cards.append(card);
    }
  }
  drawCards(); panelArea.append(cards);
  const settings = el("div", undefined, "upload-settings");
  const fields = {};
  for (const [key,label] of [["source_id","来源格ID，例如 P10-G01"],["page","页码，例如10"],["panel","格号，例如1"],["stage","本行阶段（同格多任务必填）"]]) {
    fields[key] = el("input"); fields[key].placeholder = label; fields[key].disabled = !!row.lock;
    fields[key].setAttribute("aria-label", row.id + " 上传原格 " + key); settings.append(fields[key]);
  }
  const picker = el("input"); picker.type = "file"; picker.accept = ".png,.jpg,.jpeg,.webp,.gif"; picker.disabled = !!row.lock;
  picker.setAttribute("aria-label", row.id + " 插入原漫画格");
  picker.onchange = () => perform(async()=>{
    if (dirty.size || invalidTime.size || invalidProof.size) throw new Error("请先保存编辑再插入漫画格");
    const file = picker.files[0]; if (!file) return;
    const params = new URLSearchParams({name:file.name,row_id:row.id,revision:table.revision,
      ...Object.fromEntries(Object.entries(fields).map(([key,input])=>[key,input.value.trim()]))});
    await request("/api/upload-source?" + params,file,true);
    await refresh(); status("原漫画格已放入第1列，未加入模型输入。页码／格号与裁切来源须核验，提示词须重新核验。");
  });
  settings.append(el("span","按原作阅读顺序逐格插入；来源图片不自动上传模型。","row-meta"),picker);
  const reuse = el("select"); reuse.setAttribute("aria-label",row.id + " 复用已有漫画格"); reuse.disabled = !!row.lock;
  reuse.append(el("option","选择已登记原格复用"));
  const known = new Map();
  for (const other of table.rows) for (const panel of (other.source_panels || [])) {
    const key = JSON.stringify([panel.asset_id,panel.source_id,panel.page,panel.panel]);
    if (!known.has(key)) {
      known.set(key,panel);
      const option = el("option", (panel.source_id || "待编号") + " · 页" + (panel.page || "?") + "格" + (panel.panel || "?"));
      option.value = key; reuse.append(option);
    }
  }
  const use = el("button","复用到本行"); use.disabled = !!row.lock;
  use.onclick = () => {
    const panel = known.get(reuse.value); if (!panel) { status("请先选择已登记的原格。",true); return; }
    changePanels([...(row.source_panels || []),{...panel,stage:fields.stage.value.trim()}]);
    mark(row,"story_format","comic",tr); row.story_format="comic"; mode.value="comic"; panelArea.hidden=false; drawCards();
  };
  settings.append(reuse,use); panelArea.append(settings); box.append(panelArea);
  return box;
}
function assetsCell(row, tr) {
  const box = el("div");
  for (const [index, binding] of row.assets.entries()) {
    const item = table.media.find(m => m.id === binding.asset_id);
    const card = el("div", undefined, "media-card");
    card.append(preview(binding.asset_id));
    card.append(el("div", (item?.global_id || binding.asset_id) + " · " + binding.role + " · " + (binding.slot || "槽位待绑定") + "\n" + (item?.verified ? "已验收" : "待实际验收"), "media-meta"));
    const controls = el("div", undefined, "media-controls");
    const select = el("input"); select.type = "checkbox"; select.checked = binding.selected !== false;
    select.disabled = !!row.lock;
    select.onchange = () => { const values = structuredClone(dirty.get(row.id)?.assets || row.assets); values[index].selected = select.checked; mark(row, "assets", values, tr); };
    controls.append(select, el("span", "选用"));
    const remove = el("button", "移除引用"); remove.disabled = !!row.lock;
    remove.onclick = () => perform(async () => {
      if (dirty.size || invalidTime.size || invalidProof.size) throw new Error("请先保存当前编辑");
      await request("/api/update", {revision: table.revision, patch: {rows: [{id: row.id, assets: row.assets.filter((_, i) => i !== index)}]}});
      await refresh(); status("已移除引用，原文件保留；提示词待重新核验。");
    });
    controls.append(remove); card.append(controls); box.append(card);
  }
  const settings = el("div", undefined, "upload-settings"), role = el("select");
  for (const [value, label] of [["identity","人物身份"],["scene","场景"],["staging","站位关系"],["control","控制图"],["keyframe","关键帧"],["exit_frame","实际尾帧"],["voice","音色"],["reference","其他参考"]]) {
    const option = el("option", label); option.value = value; role.append(option);
  }
  const globalId = el("input"); globalId.placeholder = "全局资产ID，例如 C001-V1"; globalId.setAttribute("aria-label", row.id + " 全局资产ID");
  const slot = el("input"); slot.placeholder = "实际编号，例如 @图片 1；音色按入口绑定"; slot.setAttribute("aria-label", row.id + " 模型槽位");
  const inputType = el("select"); inputType.setAttribute("aria-label",row.id + " 输入类型");
  for (const [value,label] of [["","按文件类型"],["image","参考图片"],["video","参考或编辑视频"],["voice","音色来源"],["subject","平台主体来源"],["video_subject","视频主体来源"],["keyframe","关键帧图片"]]) {
    const option=el("option",label); option.value=value; inputType.append(option);
  }
  const providerRef=el("input"); providerRef.placeholder="平台主体／音色实际绑定ID（非密钥）";
  providerRef.setAttribute("aria-label",row.id + " 平台引用");
  const nodeTime=el("input"); nodeTime.type="number"; nodeTime.min="0"; nodeTime.step=".001";
  nodeTime.placeholder="关键帧局部秒数"; nodeTime.setAttribute("aria-label",row.id + " 关键帧时刻");
  const picker = el("input"); picker.type = "file"; picker.accept = ".png,.jpg,.jpeg,.webp,.gif,.mp4,.webm,.wav,.mp3,.m4a,.ogg";
  picker.setAttribute("aria-label", row.id + " 插入实际资产"); picker.disabled = !!row.lock;
  picker.onchange = () => perform(async () => {
    if (dirty.size || invalidTime.size || invalidProof.size) throw new Error("请先保存编辑再插入文件");
    const file = picker.files[0]; if (!file) return;
    const params = new URLSearchParams({name: file.name, row_id: row.id, revision: table.revision,
      role: role.value, slot: slot.value.trim(), global_id: globalId.value.trim(),
      input_type: inputType.value, provider_ref: providerRef.value.trim(), time: nodeTime.value});
    await request("/api/upload?" + params, file, true);
    await refresh(); status("已插入真实文件。上传到本地不等于验收或上传模型；提示词待核验。");
  });
  settings.append(role, globalId, slot, inputType, providerRef, nodeTime, picker); box.append(settings);
  const proof=el("textarea"); proof.value=JSON.stringify(row.identity_provenance || [],null,2); proof.disabled=!!row.lock;
  proof.setAttribute("aria-label",row.id + " 关键帧身份审查JSON");
  proof.oninput=()=>{
    try { const values=JSON.parse(proof.value); if(!Array.isArray(values)) throw new Error("array required");
      invalidProof.delete(row.id); mark(row,"identity_provenance",values,tr);
    } catch { invalidProof.add(row.id); tr.querySelector(".lock-button").disabled=true;
      tr.querySelector(".save-button").disabled=false; status("关键帧身份审查须为JSON数组，请修正后保存。",true); }
  };
  box.append(el("p","关键帧身份审查（原身份图留库，勾选仅表示本次输入）","row-meta"),proof);
  return box;
}
function resultsCell(row) {
  const box = el("div");
  for (const result of row.results) {
    const card = el("div", undefined, "media-card"); card.append(preview(result.asset_id));
    const labels = {downloaded_unreviewed:"已下载，原速视听待验", adopted_clip_not_full_film:"段落已采用，不代表整片通过"};
    card.append(el("div", (result.kind === "pilot" ? "建景先导／候选" : "正式批次结果") + "\n" + (labels[result.status] || result.status) + "\n任务：" + result.provider_task_id + "\n实际时长：" + (result.measured?.duration ?? "待测") + "秒", "media-meta"));
    if (result.fingerprint !== row.fingerprint) card.append(el("div", "归属旧输入版本；不可直接认定新版完成", "dirty-label"));
    box.append(card);
  }
  if (!row.results.length) box.append(el("p", "未生成", "row-meta"));
  return box;
}
function actionLabels(rows) {
  const totals = new Map(), seen = new Map(), labels = new Map();
  const key = (group, action) => JSON.stringify([group.scene_id, action.id]);
  for (const row of rows) {
    for (const action of row.grouping?.actions || []) {
      const id = key(row.grouping, action);
      totals.set(id, (totals.get(id) || 0) + 1);
    }
  }
  for (const row of rows) {
    const names = (row.grouping?.actions || []).map(action => {
      const id = key(row.grouping, action), part = (seen.get(id) || 0) + 1;
      seen.set(id, part);
      return action.name + (totals.get(id) > 1 ? ` · 第${part}/${totals.get(id)}段` : "");
    });
    labels.set(row.id, names.join(" → "));
  }
  return labels;
}
function render() {
  $("#title").textContent = table.project.name;
  const model = table.project.model;
  $("#project-info").textContent = "模型：" + (model.id || "待用户选择") + " · " + (model.mode || "入口待核验") + "\n场景模式：" + (({user_scene:"用户提供场景图",pilot_video:"代理先导视频"})[table.project.scene_mode] || "待用户选择") + "\n修订：" + table.revision + (table.project.test_only ? " · 测试示例，禁止实际提交" : "");
  $("#summary").textContent = table.rows.length + "条任务 · " + table.rows.filter(r=>r.locked).length + "条已有效锁定";
  $("#plan-errors pre").textContent = table.plan_errors.length ? table.plan_errors.join("\n") : "来源顺序与映射计划校验通过；不代表视频已经验收。";
  const head = $("thead"), body = $("tbody"); head.replaceChildren(); body.replaceChildren();
  const hr = el("tr"); table.columns.forEach((column, i) => hr.append(el("th", (i+1) + ". " + column.label))); head.append(hr);
  const labels = actionLabels(table.rows);
  let previousScene = null;
  for (const row of table.rows) {
    const group = row.grouping;
    if (group && group.scene_id !== previousScene) {
      const section = el("tr", undefined, "scene-group"), title = el("td");
      title.colSpan = table.columns.length;
      title.append(el("div", group.scene_name + " · " + group.scene_id, "scene-title"));
      section.append(title); body.append(section);
    }
    previousScene = group?.scene_id ?? null;
    const tr = el("tr"); tr.dataset.rowId = row.id; tr.classList.toggle("locked", row.locked);
    for (const column of table.columns) {
      const td = el("td");
      if (column.key === "story") {
        const top = el("div", undefined, "row-head"), check = el("input"); check.type = "checkbox";
        check.checked = chosen.has(row.id); check.disabled = !row.locked;
        check.setAttribute("aria-label", row.id + " 加入当前批次");
        check.onchange = () => check.checked ? chosen.add(row.id) : chosen.delete(row.id);
        top.append(check, el("span", " " + row.id)); td.append(top);
        if (labels.get(row.id)) td.append(el("div", "连续动作：" + labels.get(row.id), "action-label"));
        td.append(sourceCell(row, tr));
        td.append(el("div", "任务 " + (row.mapping.task_id || "待登记") + " · " + (row.mapping.shot_ids.join(", ") || "覆盖待登记"), "row-meta"));
      } else if (column.key === "duration") {
        const seconds = el("input"); seconds.type = "number"; seconds.min = "3"; seconds.max = String(Math.min(model.parameters?.variant === "flash" ? 20 : 30, model.max_duration || 30)); seconds.step = "1";
        seconds.value = row.duration.seconds ?? ""; seconds.disabled = !!row.lock; seconds.setAttribute("aria-label", row.id + " 总时长");
        const phases = el("textarea"); phases.value = JSON.stringify(row.duration.stages, null, 2);
        phases.disabled = !!row.lock; phases.setAttribute("aria-label", row.id + " 内部阶段时间");
        const update = () => {
          try {
            const stages = JSON.parse(phases.value);
            if (!Array.isArray(stages)) throw new Error("not an array");
            invalidTime.delete(row.id);
            mark(row, "duration", {seconds:Number(seconds.value), stages}, tr);
          } catch {
            invalidTime.add(row.id);
            status("阶段时间须为JSON数组；请修正后保存，不会沿用旧时间。", true);
            tr.querySelector(".lock-button").disabled = true;
            tr.querySelector(".save-button").disabled = false;
          }
        };
        seconds.oninput = update; phases.oninput = update; td.append(el("span", "总时长（秒） "), seconds, el("p", "内部阶段：start / end / 描述", "row-meta"), phases);
      } else if (column.key === "assets") td.append(assetsCell(row, tr));
      else if (column.key === "results") td.append(resultsCell(row));
      else if (column.key === "lock") {
        const lock = el("button", row.lock ? (row.locked ? "已锁定 · 解锁" : "旧锁定已失效 · 解锁") : "锁定该行", "lock-button");
        lock.disabled = !row.lock && (row.errors.length > 0 || table.plan_errors.length > 0);
        lock.onclick = () => perform(async () => {
          if (dirty.size || invalidTime.size || invalidProof.size) throw new Error("请先保存编辑");
          await request("/api/lock", {row_id:row.id, revision:table.revision, unlock:!!row.lock});
          await refresh(); status(row.lock ? "已解锁；旧批次批准不得用于修改版。" : "该行已批准。正式生成仍等待本批聊天指令。");
        });
        const save = el("button", "保存编辑", "save-button"); save.disabled = true;
        save.onclick = () => perform(async () => {
          if (invalidTime.has(row.id) || invalidProof.has(row.id)) throw new Error("阶段时间或身份审查JSON格式无效，请修正后再保存。");
          const change = dirty.get(row.id); if (!change) return;
          await request("/api/update", {revision:table.revision, patch:{rows:[change]}});
          dirty.delete(row.id);
          if (!dirty.size && !invalidTime.size && !invalidProof.size) await refresh(); else { save.disabled = true; table.revision++; }
          status("已保存；请在聊天中要求按最新1—12列重新核验提示词。");
        });
        const notes = el("ul", undefined, "issues"); row.errors.forEach(error=>notes.append(el("li", error)));
        td.append(lock, save, el("div", "", "dirty-label"), notes);
      } else td.append(textCell(row, column.key, tr));
      tr.append(td);
    }
    body.append(tr);
  }
}
$("#refresh").onclick = () => perform(async()=>{await refresh();status("已刷新，锁定状态已重新核验。");});
$("#add-row").onclick = () => perform(async()=> {
  if (dirty.size || invalidTime.size || invalidProof.size) throw new Error("请先保存编辑");
  let index = table.rows.length + 1, id; do { id = "R" + String(index++).padStart(3,"0"); } while (table.rows.some(r=>r.id===id));
  await request("/api/update",{revision:table.revision,patch:{rows:[{id}]}});
  await refresh(); status("已添加空行；故事补全和场次设计后再拆分填写。");
});
$("#copy-batch").onclick = () => perform(async()=>{
  if (dirty.size || invalidTime.size || invalidProof.size) throw new Error("请先保存编辑");
  const ids = table.rows.filter(r=>r.locked && chosen.has(r.id)).map(r=>r.id);
  if (!ids.length) throw new Error("请在第1列勾选当前已有效锁定的行");
  $("#batch-dialog textarea").value = "请生成当前批次 " + ids.join("、") + "。仅限当前已锁定版本；不授权未来行、修改版或付费重投。";
  $("#batch-dialog").showModal();
});
$("#close-dialog").onclick = () => $("#batch-dialog").close();
perform(refresh);
