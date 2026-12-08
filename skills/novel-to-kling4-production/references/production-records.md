# 生产记录、校验与分层验收

## 记录接口

随包提供 production-plan.template.json（assets目录）和 production_record.py（scripts目录）。模板是计划记录，未生成或通过。所有文件相对记录自身目录解析。脚本只读校验，invalidate仅按明确输出路径写新版本，从不上传或提交任务。

JSON version=1，接口为：
- source_kind: comic或novel；expected_source_order: 经源文件核对后的完整有序ID，不能从现有镜头反推范围。
- sources: id、evidence（原格裁切或原文文件）、facts、可选dialogue（逐字text、speaker、speaker_evidence）。漫画气泡归属需实际看原图，脚本不做OCR判断。
- additions: id、category、source_ids、trigger、value、entry_state、exit_state、connection、impact；影响关键事实时 changes_key_fact=true并提供approval_evidence。
- assets: id（含版本）、kind、file、sha256、status。角色kind=character；计划阶段可pending，实际执行记录用verified与真实哈希。
- shots: id、source_ids或addition_id（二选一）、purpose、scene_version、visible_characters、entry_state、exit_state、camera、estimated_duration。阶段ID可对应同一连续Shot的不同原格区间；保留edit_shot_id说明实际切镜。
- sequence:全部阶段／镜头ID的最终顺序；cuts:每个相邻条目的from、to、join、reason。连续母片阶段交接用action并明确“连续，无硬切”；其他join可eyeline、spatial、montage、time_jump。
- tasks: id、provider、status、supported_resolutions、requested_resolution、references。准备中用prepared；结果不明unknown／submitting，续查不重发。references列asset_ids、真实file／sha256、uploaded布尔、receipt；联合图另列member_hashes，不能称它就是原始人物图。
- 真实采用shot.take: task_id、原始file／sha256、in_frame／out_frame（首尾均含）、duration、exit_frame_file／exit_frame_sha256。实际frame区间不能超出原文件，不能重叠重复动作；duration按所选帧的解码PTS及末帧时长计算，VFR不能用固定fps推时间。
- task.output: file／sha256、width／height、native_resolution。提交参数与原始文件共同证明原生；剪辑output另登记file／sha256／width／height及缩放来源。
- depends_on: {shot_id, fingerprint}。用shot_fingerprint绑定前镜实际取用区间、出点图、动作状态、场景版本及角色资产哈希。计划与实际采用状态区分，升级为实际take也会使旧依赖失效。
- reviews: id、target（shot/cut/sequence）、shot_ids、kind（frame/fullspeed/user）、result（pending/pass/fail/stale）、layers、fingerprints、evidence。全片另绑定sequence_fingerprint及完整sequence范围。

引用全局C/L/P/S与本地@图片编号不混淆。状态字段是证据索引，不能单凭填写“pass”证明视频真的通过。

## 镜头组路线与可选图片

按 [shot-control-strategy.md](shot-control-strategy.md) 在现有分镜卡或配套制作记录保存组路线、理由、实际输入与用途、必须固定的状态、允许机位变化及验收点；不新增JSON必填字段，version=1与CLI保持兼容。每Shot仍完整记录入点、动作、对白、站位、视线和道具；没有逐镜图片不影响正常计划／就绪校验。

JSON的assets登记本次必需的输入及身份溯源资产。未选用的可选控制图留在候选说明，不登记为pending必需资产。关键帧模式的原始人物身份图是溯源资产，必须核实，但不放入task.references作为额外上传。实际引用、identity_provenance和shot.input_contract按 [model-contract.md](model-contract.md) 记录。脚本检查全部已登记资产的文件、哈希与状态。取消生成首帧不取消take.exit_frame_file／exit_frame_sha256：它们是实际采用出点证据。

同一母片的不同实际阶段可覆盖多个有序原格；逐项记录实际内部切镜与采用帧区间，不能重叠、虚报画面阶段或把提示词预计切点当结果。一图、一格、一Shot、一任务不要求一对一，原格完整性与实际动态／声音验收不放宽。

## 本地命令与阶段

交互表格按 [shot-table-workflow.md](shot-table-workflow.md) 另存shot-table.json，行映射现有task_id与shot_ids，不修改本账本version=1或CLI。完整来源顺序先走本文件plan；当前批次输入、提示词指纹、锁定和指令由shot_table.py单独校验，不要求未来缺尾帧行通过整账本ready，不缩小expected_source_order伪称全片通过。原有ready／delivery语义不变。

表格的绿色输入批准与原速视频／全片评审分开。所选素材需实际文件、哈希和提交后的上传／复用绑定收据；原始人物身份始终留库溯源，关键帧模式另核对身份审查，不强迫提交原身份图。实际采用出点从核验视频中提取，未采用物理末帧不计承接。表格保存1—12列提示词关联、1—13列批准和提交快照；第15列结果不能刷新旧批准或替代源格实际采用记录。

在总包根目录运行：
```text
python -X utf8 scripts/production_record.py validate production-record.json --phase plan
python -X utf8 scripts/production_record.py validate production-record.json --phase ready --verify-files
python -X utf8 scripts/production_record.py validate production-record.json --phase delivery --verify-files --verify-media
python -X utf8 scripts/production_record.py invalidate production-record.json --output production-record-v2.json
```

plan检查来源范围、映射顺序、新增理由、镜头状态、连接与依赖；未生成返回planned_only，不能称视频通过。ready是输入／执行证据检查：真实资产、参数能力、引用与上传／绑定凭证；prepared允许尚未上传，已提交状态必须有证据。delivery强制实际视频、原始分辨率、完整解码、采用区间实测时长与合片时长，以及准确全片原速评审；叠化重叠另记cuts.overlap_seconds。脚本依赖Python标准库，媒体检查另需ffprobe／ffmpeg。

出点、take、动作、场景或角色变化时，validate拒绝旧依赖／评审，invalidate生成新记录将直接和间接后镜及相关评审标待复核，不自动刷新指纹或重新批准。无关镜头评审保留。操作前后保存真实版本，不将待复核解释成“已修复”。

## 五层作品验收

| 层 | 验收事实 |
|---|---|
| source | 原格完整、顺序、构图硬要素、道具文字、逐字对白与说话人 |
| narrative | 新增有作用、有前后状态，信息揭示／选择／后果可理解 |
| space_action | 同一布局、位置／路线、动作进度、视线、关键接触、群演与天气 |
| rhythm | 原速组与全片观看；切点前后至少2秒，插镜组完整检查，无反复重新定位 |
| technical | 参数、实际上传、原始文件、尺寸、时长、音轨与完整解码 |

原页、静帧、提示词、成功下载、程序检查不能代替动态观看。未有播放能力或没看过时原速待验；用户仅通过一试片就只登记该文件／区间／切点。全片通过需绑定真实顺序、所有取用区间、合片哈希和五层评审，变更后重验受影响范围。

素材状态区分待准备、已提交、已生成未核实、候选、局部通过、正式采用。音频被用户暂时排除时画面五层验收仍记录静音观看，声音制作待验，不宣称完整声画交付。
