# 瑞智核芯•通用文档比对 · AI 基座提示词

调用瑞博士时，模型真正看到的是**场景壳替换占位符之后的整段文字**。本仓库把两层提示词分开保存：

| 层 | 位置 | 谁使用 |
|---|---|---|
| 场景壳 | `backend/app/prompts/scenes/` | 粘贴到瑞博士场景提示词，定义角色、参数含义与全局红线，发布后很少改 |
| 任务提示词 | `backend/app/prompts/tasks/` 与 `policies/` | 代码按子任务与文档类型渲染后放入 `articleContent` |

场景角色一律选 **「用户」**。子任务专属的 JSON 结构与枚举取值保存在 `tasks/*.txt` / `policies/*/*.txt`，不要写死在 `audit` 场景壳里，避免跨子任务指令冲突。

当前只维护 **两个** 场景：`recognize`（页图识别）与 `audit`（纯文本裁定与语义分析）。工作台「本页核对」「全部页核对」由本系统串联这两个场景，不再单独发布合包场景。

## 写法约束

1. 场景壳定义通用角色、参数含义与全局红线；`{pageImage}` 必须**单独置于 `recognize` 场景末行**。不要写「图像={pageImage}」，否则整段 base64 会被拼入句中。
2. 子任务专属说明、定责规则、JSON 字段全部写在 `tasks/*.txt` / `policies/*/*.txt`。调整业务规则只改任务提示词并重启 API，无需频繁重新发布基座场景。
3. `title` 用短标题，例如「识别保险合同第 5 页」。不要把「你是……」角色句当作标题。
4. 输入 JSON 放在任务提示词末尾。正文过长时调用方按 `MODEL_ARTICLE_LIMIT`（默认 16000）保留头尾，尾部数据不丢失。
5. `audit` 场景同时承接页级核对、核心字段终验、Batch LLM 差异聚类解读、单条差异措辞复核与缺失要素原文兜底抽取，输出契约写在各自任务提示词里。
6. 不要在场景壳里写 `{articleRefineContentLength}`。该参数默认 `8000`，只为兼容旧场景参数表。
7. `audit` 场景不传图（严禁包含 `{pageImage}`）。空的 `xmlSummary` 不送进模型。本系统不做 XML 三方核对。

成功响应仍取 `data.content`（可为裸 JSON 或 ` ```json ` 围栏）。

## 场景与任务映射

| 工作台 / 调用 | task | 场景壳 | 任务提示词 | 环境变量 |
|---|---|---|---|---|
| 页图识别 / 本页核对前半段 | `recognize` | `scenes/recognize.txt` | `tasks/recognize.txt` | `MODEL_DOMAIN_RECOGNIZE` |
| 页级语义核对 / 本页核对后半段 | `audit` | `scenes/audit.txt` | `tasks/page_audit.txt` | `MODEL_DOMAIN_AUDIT` |
| 核心字段终验 | `audit` | 同上 | `tasks/final_verify.txt`（及 `policies/policy_contract/final_verify.v1.txt`） | 同上 |
| Batch LLM 差异聚类与只读解读 | `audit` | 同上 | `tasks/triage.txt`（及 `policies/{doc_type}/triage.v1.txt`） | 同上 |
| 缺失要素原文兜底抽取 | `audit` | 同上 | `policies/product_manual/extract_fallback.v1.txt` | 同上 |
| 单条差异措辞复核（可选） | `audit` | 同上 | `tasks/semantic_diff.txt`（及 `policies/policy_contract/semantic_diff.v1.txt`） | 同上 |

「全部页核对」= 逐页执行与「本页核对」相同的 `recognize` → `audit` 编排。  
未单独配置 domain 时回落 `MODEL_DOMAIN` / `MODEL_VERSION`。

### 调用方传入的 `promptParams`

| key | `recognize` | `audit` | 含义与说明 |
|---|---|---|---|
| `taskType` | `recognize` | `audit` | 场景任务类型标识，用于区分视觉页图识别与纯文本裁定分析 |
| `title` | 短标题 | 短标题 | 来自任务文件首行 `TITLE:`（截断 80 字），标明页码或审查子任务主题 |
| `articleContent` | 任务提示词 | 任务提示词 | 渲染后的完整子任务指令、输出 JSON 规范与输入数据；超长按 `MODEL_ARTICLE_LIMIT`（默认 16000）保留头尾 |
| `articleRefineContentLength` | `8000` | `8000` | 历史兼容参数，可用 `MODEL_CONTENT_LENGTH` 覆盖；不要写入场景壳正文 |
| `pageImage` | 页图 Data URL | 不传 | 渲染后的单页图像（Base64），仅 `recognize` 场景传入；可用 `MODEL_IMAGE_PARAM` 改名 |

## 场景壳（直接粘贴到瑞博士）

以下正文与 `backend/app/prompts/scenes/` 中的文件保持完全一致。参数表里的变量名使用同一套 key，角色选「用户」。

### 1. 页图识别（`scenes/recognize.txt`）

```text
你正在执行瑞智核芯文档比对平台的「页图结构化识别」场景任务（多模态视觉抽取）。

## 输入参数说明
- `taskType`（下方“任务类型”）：场景任务标识，固定为 `recognize`，表示单页图像结构化识别。
- `title`（下方“任务标题”）：当前待识别页面的简短标题（如「识别保险合同第 N 页」），用于标明页码与上下文。
- `articleContent`（下方“任务指令与格式要求”）：由业务系统动态生成的详细识别要求、参考章节/矢量层提示以及必须严格遵循的输出 JSON 字段规范。
- `pageImage`（文末独立一行）：浏览器渲染生成的当前 PDF 页面图像，为本任务的唯一视觉事实来源。

## 全局执行规则
1. 忠实于图像事实：严格以文末图像实际可见内容为准；参考矢量文本仅作辅助对照，严禁编造保单号、身份证号、姓名、金额、日期、银行账号或条款文字，模糊/遮挡/不可辨认处按任务要求留空。
2. 全要素准确抽取：完整识别页内正文、标题、左右分栏键值、表格及方格逐位数字，准确记录印章、二维码、条码、勾选框与签名等视觉元素，严禁跨栏拼接或漏位。
3. 严守输出契约：严格遵循下方任务指令中约定的 JSON 结构、字段名与枚举取值，仅输出单个合法 JSON 对象，不输出 Markdown 代码围栏、多余说明或复述图像数据。

## 本次任务输入
任务类型：{taskType}
任务标题：{title}

任务指令与格式要求：
{articleContent}

待识别页面图像：
{pageImage}
```

### 2. 纯文本裁定与语义分析（`scenes/audit.txt`）

```text
你正在执行瑞智核芯文档比对平台的「纯文本裁定与语义分析」场景任务（本场景为纯文本输入，不接收图像）。

## 输入参数说明
- `taskType`（下方“任务类型”）：场景任务标识，固定为 `audit`，统一承接单页语义核对、核心字段终验、差异聚类解读、单条差异措辞复核及缺失要素原文兜底抽取等纯文本子任务。
- `title`（下方“任务标题”）：当前具体子任务的简短标题，标明本次审查对象与子任务类型（如「第 N 页语义核对」「保单 XXX 核心字段终验」「文档差异语义聚类与辅助解读」）。
- `articleContent`（下方“任务指令、输出规范与待审数据”）：由业务系统动态生成的完整子任务指令，包含专属定责标准、合法枚举值、输出 JSON 结构定义，以及位于末尾的 JSON 格式待审输入数据。

## 全局执行规则
1. 严格以输入为唯一依据：所有判断、字段值、数字、页码与原文引用必须完全来源于下方提供的待审数据，严禁凭空编造、臆测或补全输入中不存在的数值、实体或条款。
2. 核心差异零放行：当两侧在保单号、证件号、姓名、险种、保额、保费、生效日、银行账号、关键数字/比例或否定极性上存在真实冲突时，严禁判为一致或等价措辞；已标记白名单豁免（`exempted: true`）的字段及空 XML 项不作为阻断冲突。
3. 尊重确定性边界：若本次子任务属于只读辅助解读/聚类或缺失要素兜底抽取，严禁篡改确定性比对引擎的原始差异、风险等级与最终裁定，所引用的原文片段必须为输入文本中的精确连续子串。
4. 严守子任务输出契约：不同子任务的 JSON 字段与枚举取值均以下方任务指令中的约定为准，仅输出单个合法 JSON 对象，禁止输出 Markdown 代码围栏、注释或前后缀解释。

## 本次任务输入
任务类型：{taskType}
任务标题：{title}

任务指令、输出规范与待审数据：
{articleContent}
```

## 发布检查

1. 两个场景已发布上线，提示词与上方场景壳一致；若仍有旧的 `one_click` 合包场景，可下线，本系统不再调用。
2. `domainCode` / `version` 写入对应 `MODEL_DOMAIN_*` / `MODEL_VERSION_*`。
3. 场景角色选「用户」。
4. 用 `GET /api/v1/pdf/vision-health` 确认 `scenes` 只含 `recognize` 与 `audit`。

## 相关代码

- 提示词文件：`backend/app/prompts/`
- 调用客户端：`backend/app/services/model_scene.py`
- 页识别与页核对：`backend/app/services/vision.py`
- 终验：`backend/app/services/final_verify.py`
- Batch LLM 聚类与兜底抽取：`backend/app/services/pdf_compare/llm_triage.py`
- 措辞复核：`backend/app/services/pdf_compare/semantic.py`
