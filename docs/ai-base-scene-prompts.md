# 瑞智核芯•电子保单核验 · AI 基座提示词

调用瑞博士时，模型真正看到的是**场景壳替换占位符之后的整段文字**。本仓库把这两层分开保存：

| 层 | 位置 | 谁使用 |
|---|---|---|
| 场景壳 | `backend/app/prompts/scenes/` | 粘贴到瑞博士场景提示词，发布后很少改 |
| 任务提示词 | `backend/app/prompts/tasks/` | 代码渲染后放入 `articleContent` |

场景角色一律选 **「用户」**。不要把任务说明再贴进场景壳，否则模型会看到两套互相冲突的指令。

当前只维护 **两个** 场景：`recognize`（页图识别）与 `audit`（文本裁定）。工作台「本页核对」「全部页核对」由本系统串联这两个场景，不再单独发布合包场景。

## 写法

1. 场景壳只放占位符。`{pageImage}` 单独成行。不要写「图像={pageImage}」，否则整段 base64 会被替换进句子。
2. 任务说明、定责规则、JSON 字段全部写在任务提示词里。改提示词只改 `tasks/*.txt`，然后重启 API。
3. `title` 用短标题，例如「识别保险合同第 5 页」。不要把「你是……」角色句当作标题。
4. 输入 JSON 放在任务提示词末尾。正文过长时调用方保留头尾，尾部数据还在。
5. `audit` 场景同时给页级核对、核心字段终验、差异措辞复核使用，输出契约写在各自的任务提示词里，不要写死在场景壳。
6. 不要在场景壳里写 `{articleRefineContentLength}`。该参数默认 `8000`，只为兼容旧场景。
7. 核对 / 终验不传图。空的 `xmlSummary` 不送进模型。本系统不做 XML 三方核对。

成功响应仍取 `data.content`（可为裸 JSON 或 ` ```json ` 围栏）。

## 场景与任务

| 工作台 / 调用 | task | 场景壳 | 任务提示词 | 环境变量 |
|---|---|---|---|---|
| 页图识别 / 本页核对前半段 | `recognize` | `scenes/recognize.txt` | `tasks/recognize.txt` | `MODEL_DOMAIN_RECOGNIZE` |
| 页级语义核对 / 本页核对后半段 | `audit` | `scenes/audit.txt` | `tasks/page_audit.txt` | `MODEL_DOMAIN_AUDIT` |
| 核心字段终验 | `audit` | 同上 | `tasks/final_verify.txt` | 同上 |
| 差异措辞复核（默认关闭） | `audit` | 同上 | `tasks/semantic_diff.txt` | 同上 |

「全部页核对」= 逐页执行与「本页核对」相同的 `recognize` → `audit` 编排。  
未单独配置 domain 时回落 `MODEL_DOMAIN` / `MODEL_VERSION`。

### 调用方传入的 promptParams

| key | recognize | audit | 说明 |
|---|---|---|---|
| `taskType` | `recognize` | `audit` | 任务类型 |
| `title` | 短标题 | 短标题 | 来自任务文件首行 `TITLE:`，截断 80 字 |
| `articleContent` | 任务提示词 | 任务提示词 | 过长时按 `MODEL_ARTICLE_LIMIT`（默认 16000）保留头尾 |
| `articleRefineContentLength` | `8000` | `8000` | 可用 `MODEL_CONTENT_LENGTH` 覆盖；不要写进场景壳 |
| `pageImage` | 页图 | 不传 | 可用 `MODEL_IMAGE_PARAM` 改名 |

## 场景壳（粘贴到瑞博士）

以下正文与 `backend/app/prompts/scenes/` 中的文件一致。参数表里的变量名用同一套 key，角色选「用户」。

### 页图识别

```text
任务：{taskType}
标题：{title}

{articleContent}

{pageImage}
```

### 文本裁定（页级核对、终验、措辞复核）

```text
任务：{taskType}
标题：{title}

{articleContent}
```

## 发布检查

1. 两个场景已发布上线，提示词是上面的壳；若仍有旧的 `one_click` 合包场景，可下线，本系统不再调用。
2. `domainCode` / `version` 写入对应 `MODEL_DOMAIN_*` / `MODEL_VERSION_*`。
3. 场景角色是「用户」。
4. 用 `GET /api/v1/pdf/vision-health` 确认 `scenes` 只含 `recognize` 与 `audit`。

## 相关代码

- 提示词文件：`backend/app/prompts/`
- 调用客户端：`backend/app/services/model_scene.py`
- 页识别与页核对：`backend/app/services/vision.py`
- 终验：`backend/app/services/final_verify.py`
- 措辞复核：`backend/app/services/pdf_compare/semantic.py`
