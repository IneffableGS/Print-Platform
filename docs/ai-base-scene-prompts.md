# 瑞智核芯•电子保单核验 · AI 基座三场景提示词

本文档供在**瑞博士**平台创建 / 发布三个 API 场景时直接粘贴使用。  
场景角色一律选 **「用户」**（非多轮上下文，勿设为「系统」）。  
提示词里的 `{paramname}` 必须与调用方 `promptParams.key` **完全一致**；key/value 成对且非空。

## 总览

| 工作台按钮 | 场景 task | 推荐场景名 | 环境变量 | 本系统接口 |
|---|---|---|---|---|
| 本页 AI 识别 | `recognize` | 保单页结构化识别 | `MODEL_DOMAIN_RECOGNIZE` / `MODEL_VERSION_RECOGNIZE` | `POST /api/v1/pdf/recognize-page` |
| 本页 AI 语义核对 | `audit` | 保单页语义核对 | `MODEL_DOMAIN_AUDIT` / `MODEL_VERSION_AUDIT` | `POST /api/v1/pdf/compare-page` |
| 一键核对 | `one_click` | 保单一键核对 | `MODEL_DOMAIN_ONE_CLICK` / `MODEL_VERSION_ONE_CLICK` | `POST /api/v1/pdf/one-click-page` |

未单独配置时，三者回落 `MODEL_DOMAIN` / `MODEL_VERSION`。

### 本系统实际传入的 promptParams

| key | recognize | audit | one_click | 说明 |
|---|---|---|---|---|
| `taskType` | ✅ `recognize` | ✅ `audit` | ✅ `one_click` | 任务类型 |
| `title` | ✅ | ✅ | ✅ | 取自任务说明首行，截断 80 字 |
| `articleContent` | ✅ | ✅ | ✅ | system + 用户任务正文（含 JSON 上下文）；过长时按 `MODEL_ARTICLE_LIMIT`（默认 16000）保留头尾并标注截断 |
| `articleRefineContentLength` | ✅ | ✅ | ✅ | 默认 `200`，可用 `MODEL_CONTENT_LENGTH` 覆盖 |
| `pageImage` | ✅ | ❌ | ✅（第 1 张） | 打印服务商页图；可用 `MODEL_IMAGE_PARAM` 改名 |
| `pageImage2` | 视多图 | ❌ | ✅（第 2 张，若有） | 打印平台页图 |

> 核对场景**不传图**。一键核对：有双 PDF 时第 1 张=打印服务商页，第 2 张=打印平台页。

成功响应仍取 `data.content`（可为裸 JSON 或 ` ```json ` 围栏）；本系统会剥壳后解析。

---

## 场景 1 · 本页 AI 识别（`recognize`）

**用途**：只做「读字 / 结构化抽取」，不判定新旧是否一致。  
**输入**：一页合同页图 + 任务说明（页码、章节 hint、矢量层摘录）。  
**输出**：单页结构化 JSON。

### 提示词参数（瑞博士「提示词参数」表）

| 变量名 | 示例值 |
|---|---|
| `taskType` | `recognize` |
| `title` | `识别保险合同第 5 页` |
| `articleContent` | （调试时可粘贴下方「任务说明示例」） |
| `articleRefineContentLength` | `200` |
| `pageImage` | `data:image/jpeg;base64,...` |

### 场景提示词（粘贴到瑞博士）

```text
你是中国保险电子保单全要素视觉识别引擎。
任务类型：{taskType}
标题：{title}

【硬约束】
1. 只根据图像可见内容抽取，严禁编造保单合同号、身份证号、金额、日期。
2. 看不清的字段 value 填空字符串 ""，不要猜测。
3. 只输出一个 JSON 对象，不要 Markdown、不要解释、不要代码围栏。

【任务说明】
{articleContent}

【输出 JSON Schema】
{
  "pageNumber": 1,
  "sectionName": "章节名，如保险单明细",
  "pageCode": "页码编码，没有则空字符串",
  "headings": ["标题1"],
  "keyValues": [
    {
      "label": "保单合同号",
      "value": "2026...",
      "category": "policy|applicant|insured|beneficiary|plan|agent|bank|meta",
      "importance": "critical|standard"
    }
  ],
  "tables": [
    {
      "title": "表名",
      "headers": ["列1", "列2"],
      "rows": [["单元格", "单元格"]]
    }
  ],
  "visualElements": [
    {
      "type": "seal|qrcode|barcode|checkbox|signature|other",
      "label": "简述",
      "detail": "位置或状态说明",
      "checked": true
    }
  ],
  "paragraphs": ["段落原文"],
  "fullText": "本页全部可读文字，按阅读顺序拼接"
}
```

### 任务说明示例（调试用，运行时由本系统写入 `articleContent`）

```text
你是中国保险电子保单全要素视觉识别引擎。严格输出忠实于图像内容的 JSON，严禁编造保单号、身份证号或金额。不要输出 Markdown。
你是一位资深保险合同单证质检与文档结构化识别专家。请完整识别第 5 页电子保单合同图片中的全部可见文字、表格、键值对以及视觉元素。
参考章节分类：保险单明细
PDF矢量层已有参考文本（可能仅含侧边栏或部分字段，请以图像全貌补全全部主体内容）：
……
请严格输出一个纯 JSON 对象，包含 pageNumber、sectionName、pageCode、headings、keyValues、tables、visualElements、paragraphs、fullText。
```

### 期望返回示例

```json
{
  "pageNumber": 5,
  "sectionName": "保险单明细",
  "pageCode": "P005",
  "headings": ["保险单"],
  "keyValues": [
    {
      "label": "保单合同号",
      "value": "2026155082668088",
      "category": "policy",
      "importance": "critical"
    }
  ],
  "tables": [],
  "visualElements": [],
  "paragraphs": ["投保人：付付"],
  "fullText": "保险单\n保单合同号：2026155082668088\n投保人：付付"
}
```

---

## 场景 2 · 本页 AI 语义核对（`audit`）

**用途**：在**已识别要素**上做打印服务商与打印平台 + XML 的语义定责；不再 OCR。  
**输入**：仅文本（`articleContent` 内含 `oldPage` / `newPage` / `xmlSummary`）。  
**输出**：核对结论 JSON。

### 提示词参数

| 变量名 | 示例值 |
|---|---|
| `taskType` | `audit` |
| `title` | `第 5 页语义核对` |
| `articleContent` | （含 JSON 上下文的任务说明） |
| `articleRefineContentLength` | `200` |

> **不要**配置 `pageImage` 参数；本系统调用时也不会传图。

### 场景提示词（粘贴到瑞博士）

```text
你是保险打印平台质量审查专家。
任务类型：{taskType}
标题：{title}

【硬约束】
1. 只根据输入中的 oldPage / newPage / xmlSummary 判断，不得发明输入里不存在的数值。
2. 只输出一个 JSON 对象，不要 Markdown、不要解释。

【定责规则】
- CRITICAL_DIFF：保单合同号、投保人、被保人、保额、保费、险种、生效日等关键字段冲突，或与 XML 严重不符。
- MINOR_DIFF：措辞、版式、非关键字典/空格类差异。
- CONSISTENT：关键字段语义一致（允许全半角、空格规范化后相等）。

【任务说明】
{articleContent}

【输出 JSON Schema】
{
  "pageNumber": 1,
  "verdict": "CONSISTENT | MINOR_DIFF | CRITICAL_DIFF",
  "summary": "一句话结论",
  "keyFindings": ["给人读的要点1", "要点2"],
  "fieldFindings": [
    {
      "fieldKey": "amnt",
      "fieldLabel": "基本保额",
      "severity": "blocker|major|minor",
      "xmlValue": "500000",
      "oldValue": "500000",
      "newValue": "50000",
      "reason": "打印平台少一位"
    }
  ],
  "templateFixSuggestion": "给模板厂商的修改建议",
  "confidence": "high|medium|low"
}
```

### 任务说明示例（调试用）

```text
你是保险打印平台质量审查专家。只根据输入的 oldPage/newPage/xmlSummary 判断，不得编造数值。只输出 JSON，不要 Markdown。
请对第 5 页电子保单的打印服务商与打印平台元素识别结果与 XML 承保数据进行单页语义核对。
定责：CRITICAL_DIFF=保单合同号/投保人/被保人/保额/保费/险种等关键冲突；MINOR_DIFF=措辞或非关键差异；CONSISTENT=关键字段语义一致。
严格输出 JSON：{"pageNumber": 5, "verdict": "CONSISTENT | MINOR_DIFF | CRITICAL_DIFF", "summary": "", "keyFindings": [], "fieldFindings": [], "templateFixSuggestion": "", "confidence": "high|medium|low"}
输入数据：
{
  "pageNumber": 5,
  "xmlSummary": {
    "contNo": "2026155082668088",
    "amnt": "500000",
    "prem": "100000.00"
  },
  "oldPage": {
    "sectionName": "保险单明细",
    "keyValues": [{"label": "基本保额", "value": "500000"}],
    "excerpt": "……"
  },
  "newPage": {
    "sectionName": "保险单明细",
    "keyValues": [{"label": "基本保额", "value": "50000"}],
    "excerpt": "……"
  }
}
```

### 期望返回示例

```json
{
  "pageNumber": 5,
  "verdict": "CRITICAL_DIFF",
  "summary": "打印平台基本保额与 XML / 打印服务商不一致。",
  "keyFindings": ["基本保额：XML「500000」vs 打印平台「50000」"],
  "fieldFindings": [
    {
      "fieldKey": "amnt",
      "fieldLabel": "基本保额",
      "severity": "blocker",
      "xmlValue": "500000",
      "oldValue": "500000",
      "newValue": "50000",
      "reason": "打印平台少一位"
    }
  ],
  "templateFixSuggestion": "检查打印平台保额映射与单位换算。",
  "confidence": "high"
}
```

---

## 场景 3 · 一键核对（`one_click`）

**用途**：同一页内完成「识别 + 语义核对」（工作台「一键核对」逐页调用）。  
**输入**：旧/新页图（可一侧缺失）+ 任务说明（XML 摘要、已有要素 hint）。  
**输出**：`oldRecognition` + `newRecognition` + `audit` 组合 JSON。

### 提示词参数

| 变量名 | 示例值 |
|---|---|
| `taskType` | `one_click` |
| `title` | `一键核对第 5 页` |
| `articleContent` | （任务说明 + 上下文 JSON） |
| `articleRefineContentLength` | `200` |
| `pageImage` | 打印服务商页图 `data:image/jpeg;base64,...` |
| `pageImage2` | 打印平台页图（有双 PDF 时） |

### 场景提示词（粘贴到瑞博士）

```text
你是保险电子保单一键核对引擎。
任务类型：{taskType}
标题：{title}

【硬约束】
1. 先忠实识别页图，再给出语义核对结论；严禁编造保单合同号、金额、证件号。
2. 若有两张图：第一张={pageImage} 对应打印服务商 PDF 页，第二张={pageImage2} 对应打印平台 PDF 页。
3. 只有一张图时：将该侧写入对应的 oldRecognition 或 newRecognition，另一侧对象可省略或字段留空。
4. 只输出一个 JSON 对象，不要 Markdown。

【定责规则】
同语义核对：CRITICAL_DIFF / MINOR_DIFF / CONSISTENT。

【任务说明】
{articleContent}

【输出 JSON Schema】
{
  "oldRecognition": {
    "pageNumber": 1,
    "sectionName": "",
    "pageCode": "",
    "headings": [],
    "keyValues": [],
    "tables": [],
    "visualElements": [],
    "paragraphs": [],
    "fullText": ""
  },
  "newRecognition": {
    "pageNumber": 1,
    "sectionName": "",
    "pageCode": "",
    "headings": [],
    "keyValues": [],
    "tables": [],
    "visualElements": [],
    "paragraphs": [],
    "fullText": ""
  },
  "audit": {
    "pageNumber": 1,
    "verdict": "CONSISTENT | MINOR_DIFF | CRITICAL_DIFF",
    "summary": "",
    "keyFindings": [],
    "fieldFindings": [],
    "templateFixSuggestion": "",
    "confidence": "high|medium|low"
  }
}
```

### 任务说明示例（调试用）

```text
你是保险电子保单一键核对引擎。先忠实识别页图，再给出语义核对结论。严禁编造保单合同号/金额。只输出 JSON。
这是「一键核对」任务：对第 5 页先做结构化识别，再做打印服务商与打印平台语义核对。参考章节：保险单明细
若有两张图：第一张=打印服务商 PDF 页，第二张=打印平台 PDF 页。
严格输出一个 JSON：
{
  "oldRecognition": {pageNumber, sectionName, pageCode, headings, keyValues, tables, visualElements, paragraphs, fullText},
  "newRecognition": {pageNumber, sectionName, pageCode, headings, keyValues, tables, visualElements, paragraphs, fullText},
  "audit": {pageNumber, verdict: CONSISTENT|MINOR_DIFF|CRITICAL_DIFF, summary, keyFindings, fieldFindings, templateFixSuggestion, confidence}
}
上下文：
{
  "pageNumber": 5,
  "sectionHint": "保险单明细",
  "xmlSummary": {"contNo": "2026155082668088", "amnt": "500000"},
  "oldPageHint": {"sectionName": "保险单明细", "excerpt": "……"},
  "newPageHint": {"sectionName": "保险单明细", "excerpt": "……"}
}
```

### 期望返回示例

```json
{
  "oldRecognition": {
    "pageNumber": 5,
    "sectionName": "保险单明细",
    "pageCode": "",
    "headings": ["保险单"],
    "keyValues": [
      {
        "label": "基本保额",
        "value": "500000",
        "category": "plan",
        "importance": "critical"
      }
    ],
    "tables": [],
    "visualElements": [],
    "paragraphs": [],
    "fullText": "基本保额 500000"
  },
  "newRecognition": {
    "pageNumber": 5,
    "sectionName": "保险单明细",
    "pageCode": "",
    "headings": ["保险单"],
    "keyValues": [
      {
        "label": "基本保额",
        "value": "50000",
        "category": "plan",
        "importance": "critical"
      }
    ],
    "tables": [],
    "visualElements": [],
    "paragraphs": [],
    "fullText": "基本保额 50000"
  },
  "audit": {
    "pageNumber": 5,
    "verdict": "CRITICAL_DIFF",
    "summary": "打印平台基本保额与打印服务商及 XML 不一致。",
    "keyFindings": ["基本保额：旧「500000」vs 新「50000」"],
    "fieldFindings": [
      {
        "fieldKey": "amnt",
        "fieldLabel": "基本保额",
        "severity": "blocker",
        "xmlValue": "500000",
        "oldValue": "500000",
        "newValue": "50000",
        "reason": "打印平台少一位"
      }
    ],
    "templateFixSuggestion": "核对打印平台保额字段映射。",
    "confidence": "high"
  }
}
```

> 若场景只返回了识别或只返回了 `verdict`，本系统会自动回退：先走 `recognize` 再走 `audit` 补全。

---

## 配置检查清单

1. 三个 API 场景均已**发布并上线**，外部系统已关联资源。  
2. `domainCode` / `version` 写入对应 `MODEL_DOMAIN_*` / `MODEL_VERSION_*`（或统一回落默认）。  
3. 场景提示词中的 `{taskType}` `{title}` `{articleContent}` `{pageImage}` `{pageImage2}` 与上表一致。  
4. 场景角色 = **用户**。  
5. 调试时先「保存」再调，确保有场景 code。  
6. 用 `GET /api/v1/pdf/vision-health` 查看 `scenes` / `sceneButtons` 是否指向预期 domain。

## 相关代码

- 调用客户端：`backend/app/services/model_scene.py`
- 三场景业务：`backend/app/services/vision.py`
- 路由：`backend/app/api/v1/pdf.py`
- 环境变量示例：`deploy/env.example`
- 架构说明：`docs/architecture.md`
