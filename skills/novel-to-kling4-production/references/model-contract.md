# 模型能力、输入绑定与本地脚本接口

这些字段属于本地镜头表／生产账本，不能原样当成Kling API请求。视频调用由用户实际选定且已核验的工具完成；本包没有自造视频客户端。指南来源与冲突见 [sources.md](sources.md)。

## 文档能力与实际入口

标准版生成3–30秒、1秒步长，产品默认10秒；本工作流按事件预算，不固定10秒。图片≤10张、每张≤30MB、比例2:5–5:2；视频／编辑视频≤5段、每段3–30秒、单个≤300MB、比例2:5–5:2。视频主体来源3–8秒，最多3个，和普通视频共用5段及30秒。主体总数≤7；音色≤3，创建源5–30秒、≤50MB。图片、视频、主体、音色合计≤15。视频主体同时占主体和共享视频子预算，总素材只算一次。

专用关键帧入口只接收≤10张关键帧图片，不额外收人物／场景参考、视频、主体或音色；输出比例跟第一张关键帧。全能参考支持720p／1080p／4K和21:9、16:9、1:1、9:16、智能，执行时另核验实际支持值。Flash文档只确定最长20秒、最高720p、无首尾帧及多关键帧；单首帧的实际入口若要用须另核验，本包不擅自宣称其专用关键帧入口已可用。HDR和两分钟续拍先记待开放。

8000 tokens不能用8000字符代替；入口有原生计数器／tokenizer时使用，没有则记录估算口径并保持精简，不宣称精确测量。文档规格、项目选择和实际工具能力分开保存；工具更严时只采用已核实交集，不允许自行换型号或分辨率。

## shot-table.json v1

保留15列与现有命令。`project.model`的`id`、`provider`必须来自真实入口，默认空值阻止提交；`requested_model`只是意向名称。`mode`为`all_reference`或`keyframes`（也接受对应中文）；若`parameters.entry`存在，必须与mode一致。`parameters.variant`默认`standard`，用户选择Flash时为`flash`；`parameters.aspect_ratio`默认`16:9`，分辨率按真实选择登记。`max_duration`、`allowed_durations`、`reference_limits`记录核实能力，不能提高文档硬上限；已有更严格限制继续有效。`selection_evidence`和`capability_evidence`使用项目内真实文件。`official_docs`沿用旧字段名以兼容，注明`origin: user_provided_pdf`、读取日期、PDF哈希及原链接，不冒称API验证。

每条`rows[].assets[]`仍有`asset_id`、`role`、`slot`、`selected`。增加：

| 字段 | 用途 |
| --- | --- |
| input_type | image、video、voice、subject、video_subject、keyframe；未填时按文件类型推导，keyframe须明确 |
| provider_ref | 实际平台主体／音色绑定引用，不能填写密钥；平台主体类型必须有真实引用 |
| time | 关键帧的Clip局部秒数，可小数，处于0至请求总时长内，按输入顺序严格递增 |

`role`是身份、空间、控制或音色等实际职责；voice类型必须使用voice用途。普通参考中写起始画面意图仍是image，不伪装为专用keyframe。平台主体的来源文件保留在media，input_type决定本次输入预算，不能再把来源图重复算成本次图片。媒体大小、比例和时长由真实文件读取，不靠手填绕过配额。对新入口的额外参数保存原始能力证据后再绑定。

CLI `import-asset`新增`--input-type`、`--provider-ref`、`--time`；网页第12列同样可填写，插入文件只是进入本地项目，不是上传到模型。未选用的来源图仍可留库。

本地网页接收上限300MiB，项目媒体存储上限512MiB；它们不是模型配额，选为模型输入后仍按上述图片／视频／音色上限校验。后镜承接实际采用尾帧时保留role=exit_frame；若用专用关键帧入口，同时设input_type=keyframe、time=0；全能参考则按image声明其动作状态用途。

## 关键帧身份溯源

原始C/V人物图登记在media和生产账本assets，保持verified及真实哈希。关键帧图是独立控制资产，不能伪用人物原图的ID或哈希。每个出镜身份须有审查记录，例如：

```json
[
  {
    "character_id": "C001-V1",
    "keyframe_ids": ["KF001"],
    "review": {"file": "evidence/keyframe-identity.txt", "sha256": "实际证据文件SHA256"}
  }
]
```

这里的KF001是选中关键帧的全局ID（media.global_id或无全局ID时的媒体ID）。证据必须来自实际查看关键帧与原身份图，说明人物、造型和画面对应，不能只填pass。把完整数组同时写入`row.identity_provenance`与对应`task.identity_provenance`；任务`entry`与模型入口一致。实际请求只列关键帧，不追加C/V图或音色。

生产账本`task.references`仍保存真实输入文件、哈希及asset_ids，并增加与行绑定一致的input_type、provider_ref、time。关键帧引用asset_ids填控制图ID，不假冒人物原图；人物通过identity_provenance单独溯源。每个关联shot增加`input_contract = kling4_contract.task_context(task)`快照，绑定节点、来源和审查；变更后重新核验，再更新快照和后续依赖，不自动刷新旧批准。表格、当前行就绪校验与账本ready／delivery均检查这条路径。

原始身份文件、关键帧、审查文件或模型入口变化后旧提示词和锁定失效；已有采用出点变化仍按原依赖机制失效。全能参考继续核对实际身份图或平台主体，普通四视图不自动当首帧。

## 上传与复用收据

已提交账本引用可使用原有`uploaded: true`，或`binding_status: uploaded/reused/bound`，均必须有真实`receipt`文件。reused表示复用可用上传引用，bound表示绑定已有平台主体／音色；二者不是再次上传原文件。不得用状态文字冒充服务回执。实际服务、范围、内容哈希、上传ID、引用、有效期及可用性依据写入收据，未知ID／有效期明确记null和原因，不伪造。

`toapis_image.py`只负责原图像服务的资产生成，仍最多6张生图参考；这个限制不是Kling视频的10图限制。新增共享`upload_cache.py`按服务＋账号／项目范围＋SHA256复用有效图片引用，默认写APPDATA下本技能的uploads.json；可通过`TOAPIS_UPLOAD_CACHE`指定路径、`TOAPIS_UPLOAD_SCOPE`指定已知范围。默认范围是凭据的不可逆SHA256，不保存凭据。有效期未知时先只读HEAD核验，不支持HEAD时尝试Range GET，避免把方法不支持误当失效；均无法核验时说明原因再上传，不能称为复用。文件同路径换字节会改变任务指纹；同任务文件的创建／恢复也有文件锁，防止并发重复创建。

服务返回有效期或签名URL期限时保存真实期限；没有独立上传ID则明确记录服务未返回。跨服务不直接沿用引用。测试用假的上传器和临时缓存，不花费生成额度，也不复用测试引用到真实项目。
