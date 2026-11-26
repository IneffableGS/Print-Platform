# Print-Platform Design System

唯一的前端视觉规范。模式是 **Operate**：瑞智核芯•电子保单核验工作台（打印服务商 PDF × 打印平台 PDF）。

最后更新：2026-11-25。全站升级为「思源黑体 + Inter + 源云明体 + 汇文明朝体 + Adobe Jenson Pro + Geist Mono」六字体体系，同时完整保留冷白纯蓝 `@theme` 色板与单层高通透玻璃表面（外层面板 25%、嵌套子卡片 20%、玻璃按钮 30%）。品牌色与语义色未改值。

视觉系统以 `src/index.css` 的冷白与纯蓝 `@theme` 色板为核心（品牌强调色 `#2563eb` / `--color-brand-600`）。页面底用 11% 品牌蓝网格和两处品牌色弥散光斑给玻璃提供折射，玻璃本身只降透明度，不换色相。

## Design Philosophy

复核人要在一屏里完成登录、上传、双版比对、定位和归档。界面保持明亮、安静、可扫读。

- 冰白底（`#f1f6fe`–`#fbfdff` + 冷蓝柔光网）承担全局折射衬底，纯蓝（`#2563eb`）只承担品牌标记、主按钮、当前步骤、焦点与链接。
- 打印服务商与打印平台信息统一使用默认文本色（`ink-900` / `ink-700`）与中性玻璃底色，不再用绿色/红色区分打印服务商与打印平台；绿、琥珀、红只表达通过、警告/印章页、以及真实存在的差异或错误。
- 玻璃表面靠三层透明度（面板 25% / 子卡片 20% / 按钮 30%）建立层级。主容器有漫反射外阴影和顶部内高光，常态没有描边。拖拽进入与输入焦点仍用品牌蓝 `#2563eb`。
- 悬浮步骤导航为磨砂胶囊；当前项是深色文字加 6px 蓝点。
- 不把作品集窄栏带进 PDF 双屏和表格；数据区保持紧凑可读，区块之间留出清晰呼吸间距。

## Visual Direction

场景：质检人员在办公室显示器前长时间扫差异。环境光是普通室内光，所以界面采用高明度亮色玻璃质感，不使用深色控制台。

| 测量对象 | 实测 / Token 值 | 工作台用法 |
|---|---|---|
| 页面折射衬底 | `#f1f6fe` 渐变 + 两处品牌色径向光斑（品牌蓝 16%、品牌亮蓝 14%，`blur(100px)`）+ `44px` 网格（`color-mix(brand-600 11%)`，`body::before` / `body::after`） | 为全站 `backdrop-filter` 提供可被磨砂的折射介质 |
| 正文色 | `#334155` / `#475569` | 正文与 14px 以下次要文字，对比度满足 WCAG AA ≥ 4.5:1 |
| 强文字 | `#0b1220` | 标题、当前导航、主数据 |
| 输入 / 井 | `rgba(235, 243, 254, 0.62)`，高 40px，圆角 8px，无描边；顶部内高光 + 轻外阴影；聚焦为品牌蓝焦点环 | `.wb-input` |
| 次级玻璃井 | `rgba(255, 255, 255, 0.20)` + `blur(12px) saturate(150%)`，圆角 10px，无描边、无外阴影 | `.wb-glass-well`、工具条、设置分区 |
| 强调色 | `#2563eb` | 主按钮、蓝点、焦点环 |
| 焦点 | `0 0 0 2px color-mix(in srgb, #2563eb 35%, transparent)` | 全局 `:focus-visible` |
| 玻璃外阴影与内高光 | `--glass-shadow-panel`：`0 8px 32px rgba(11, 18, 32, 0.05)` + `inset 0 1px 1px rgba(255, 255, 255, 0.8)` | `.glass-panel` / `.dir-sheet` / `.wb-glass-panel` / 导航 |
| 玻璃描边 | 常态 `border: none` | 面板、子卡片、玻璃按钮、输入框、导航、弹窗、登录卡 |
| 拖拽 / 焦点 | 拖拽 `.is-hot` 为 `1px solid #2563eb`；输入聚焦为 `--wb-focus` | 上传区与 `.wb-input:focus` |
| 列表行 | 14px / 500，内边距 10px 12px，间距 12px，圆角 8px | `.wb-row` |
| 行内名字悬停变强调色 | 150ms | 选中缺陷名使用 `--color-brand-600` / `--color-brand-700` |
| 筛选按钮 | 高 30–36px，13–14px（`--text-control`）/ 500，圆角 6–8px | `.wb-chip`、`.wb-btn-*` |
| 数字与指标 | `Inter` `--font-num` 11–26px，`tabular-nums lining-nums` | `.wb-kpi-value`、`.wb-count`、`.wb-num`、`.wb-data`、SVG 图表 |
| 缓动 | `cubic-bezier(.2,.7,.2,1)` / `cubic-bezier(.2,.75,.2,1)` / `cubic-bezier(.22,1,.36,1)` | 滚动显隐、入场滑升、曲线绘制、弹性悬停 |

不带走：居中 540px 作品集窄栏、左侧悬浮分类、紫色/紫罗兰色板、3D 模型或 WebGL/GLSL 着色器特效。

## Color System

全部定义在 `src/index.css` 的 `@theme`。Tailwind 用法是去掉 `--color-` 前缀，例如 `bg-surface-1`、`text-ink-900`、`bg-brand-600`。

### 表面与边框基色

| Token | HEX | 用途 |
|---|---|---|
| `--color-surface-0` | `#ffffff` | 高光基底与焦点输入框白底 |
| `--color-surface-1` | `#fbfdff` | 浅白基调 |
| `--color-surface-2` | `#f1f5fb` | 输入、代码区底、中性矩阵列头 |
| `--color-surface-3` | `#e6eef9` | 徽章基底、次级按钮悬停、进度条轨道 |
| `--color-border-subtle` | `#e2e9f3` | 表格分隔线与内边推导 |
| `--color-border-strong` | `#d5e0ef` | 表头下划线、页脚分隔、1px 分割 |

### 文字

| Token | HEX | 用途 |
|---|---|---|
| `--color-ink-900` | `#0b1220` | 标题、当前步骤、主数据 |
| `--color-ink-800` | `#182235` | 接近纯黑的正文强调与数字 |
| `--color-ink-700` | `#334155` | 正文与列表说明 |
| `--color-ink-600` | `#475569` | 14px 以下次要文字、占位符（对比度 ≥ 4.5:1） |
| `--color-ink-500` | `#475569` | 与 ink-600 相同，兼容旧类名 |
| `--color-ink-400` | `#5c687a` | 更弱但仍可读的提示与刻度文字 |

不要用 `#a3a3a3` 做可读文字。

### 蓝色与语义色

| Token | HEX | 用途 |
|---|---|---|
| `--color-brand-50` | `#eff6ff` | 极浅选中底、矩阵偶行 |
| `--color-brand-100` | `#dbeafe` | 品牌徽章底、矩阵默认表头 |
| `--color-brand-200` | `#bfdbfe` | 浅色伴随、矩阵表头分隔 |
| `--color-brand-400` | `#3b82f6` | 主按钮高光起色、焦点线 |
| `--color-brand-600` | `#2563eb` | 主按钮、品牌蓝标记、当前蓝点 |
| `--color-brand-700` | `#1d4ed8` | 主按钮悬停、选中名称 |
| `--color-brand-800` | `#1e40af` | 主按钮按下、品牌徽章字 |
| `--color-brand-900` | `#1e3a8a` | 少量深色品牌字与登录深色渐变底 |

| 语义 Token | HEX | 软底 | 分隔 | 用途 |
|---|---|---|---|---|
| `--color-success` | `#0a7d32` | `#eef8f2` | `#c5e4d0` | 通过、一致 |
| `--color-warning` | `#9a3412` | `#fbf6ee` | `#ead4b4` | 严重、待复测、印章页（非蓝色） |
| `--color-danger` | `#c42323` | `#fdf2f2` | `#f0c8c8` | 失败、致命、实际比对差异与不一致 |
| `--color-orange-bright` | `#f97316` | — | — | 路线图「架构调整」分类标题亮橙强调色 |
| `--color-roadmap-ui` | `#0d9488` | — | — | 路线图「界面与交互」分类标题明亮冷青绿 |
| `--color-roadmap-engine` | `#0ea5e9` | — | — | 路线图「比对引擎」分类标题明亮天蓝 |
| `--color-roadmap-fix` | `#ef4444` | — | — | 路线图「Bug 修复」分类标题明亮柔红 |

打印服务商与打印平台信息统一使用中性文本色（`ink-900` / `ink-700`）与中性底色，不以绿/红区分新旧版本。禁止引入紫色/紫罗兰色板、Three.js 3D 物体或 WebGL 特效。

## Glassmorphism Surface System

高通透玻璃只调透明度和模糊，色相全部来自既有 `--color-brand-*`、`--color-ink-*` 与语义色。常态玻璃没有描边。主容器保留外阴影和顶部内高光；子卡片与上传进度条没有外阴影。工作台卡片不再使用「外层托盘 + 内层实心白卡」双框。

- **光学折射底层**：`body` 保持 `#f1f6fe` 冷白渐变。`body::before` 是 `80px` 网格，线条仍为 `color-mix(in srgb, var(--color-brand-600) 11%, transparent)`。网格用多层径向 `mask-image` 叠一张 22% 的均匀蒙版，`mask-composite: add`，让同一色调在不同区域渐深、渐浅或近乎隐去。`body::after` 叠加两处径向光斑：品牌蓝 16%（左上）与 `--color-brand-400` 14%（右上），`filter: blur(100px)`。两层都是 `pointer-events: none`、`z-index: -1`。`< 640px` 时 `background-attachment: scroll`，面板模糊降为 `14px`，光斑模糊降为 `72px`。
- **模糊 Token**：`--glass-blur-sm` 为 `blur(12px) saturate(150%)`，`--glass-blur-md` 为 `blur(16px) saturate(150%)`，`--glass-blur-panel` / `--glass-blur-lg` 为 `blur(20px) saturate(150%)`。`< 640px` 降为 `8px / 12px / 14px`。
- **三层可复用表面**（上传区直接使用，全站同类卡片共用同一套参数）：
  1. **外层玻璃面板（`.glass-panel`，并同步 `.dir-sheet` / `.wb-glass-panel` / `.wb-card-lifted` / `.wb-glass-nav` / `.wb-glass-modal` / `.wb-login-card` / `.wb-collage-card`）**：底 `rgba(255, 255, 255, 0.25)`（导航、弹窗、扇形卡和登录卡保持各自原有透明度与模糊），圆角 `16px`。常态 `border: none`，阴影为 `--glass-shadow-panel`（外阴影 `0 8px 32px rgba(11, 18, 32, 0.05)` 与顶部内高光 `inset 0 1px 1px rgba(255, 255, 255, 0.8)`）。弹窗用 `--glass-shadow-lg`。`.dir-tray` 不再绘制第二层框。
  2. **嵌套玻璃子卡片（`.glass-subcard`，并同步 `.wb-glass-card` / `.wb-card` / `.wb-glass-kpi` / `.wb-glass-well` / `.wb-matrix-wrap`）**：常态底 `rgba(255, 255, 255, 0.20)`，圆角 `12px`（井为 `10px`），`border: none; box-shadow: none`。悬停底升至 `rgba(255, 255, 255, 0.30)`，`200ms`，不位移。拖拽进入（`.is-hot`）时才出现 `1px solid var(--color-brand-600)`。语义变体 `-brand` / `-success` / `-warning` / `-danger` 只把对应 soft token 混入同一白玻璃，不新增色相，也不加描边。
  3. **玻璃按钮（`.glass-button`，并同步 `.wb-drop` / `.wb-btn-secondary` / `.wb-btn-raised`）**：底 `rgba(255, 255, 255, 0.30)`，悬停 `0.50`，按下 `0.60`，`blur(12px) saturate(150%)`，常态 `border: none`，阴影 `0 2px 8px rgba(11, 18, 32, 0.03)`。悬停文字转为 `--color-brand-700`。拖拽悬停（`.is-hot`）才使用 `--color-brand-600` 描边并叠 `--wb-focus`。主按钮 `.wb-btn-primary` 仍是 `#3b82f6 → #2563eb`，不改色。
  4. **输入框 `.wb-input`**：底色、高度和圆角不变，常态 `border: none`，带顶部内高光和轻外阴影。`:focus` 使用 `--wb-focus` 品牌蓝焦点环；错误态使用危险色环。悬停只提亮底色。
- **状态徽章**：未上传 / 中性 `.wb-badge` 为 `rgba(255, 255, 255, 0.35)` 底、`rgba(255, 255, 255, 0.50)` 边、文字 `--color-ink-600`。成功 / 警告 / 错误 / 品牌徽章沿用原语义字色，底改为对应 soft token 约 70% 透明度。
- **保持更高不透明度的表面**（否则文字会掉到复杂背景上）：
  - 导航 `.wb-glass-nav` 静息约 42%→28%，滚动 `.is-scrolled` 后约 56%→40%，无描边，带面板外阴影和顶部内高光。
  - 弹窗 `.wb-glass-modal` 维持 90%→84%，遮罩 `.wb-glass-backdrop` 不变。弹窗无描边，阴影为 `--glass-shadow-lg`。
  - 登录卡 `.wb-login-card` 底为白 25%（落在 22%–28%），`blur(40px) saturate(160%)`，无描边，外阴影 `0 8px 32px rgba(11, 18, 32, 0.05)`，顶部 `1px` 内高光。`< 640px` 时模糊降为 `24px`、饱和度 `150%`。
  - 首屏扇形卡 `.wb-collage-card` 不走 25% 面板。它保持原先抬起玻璃的底色与模糊（白 82%→冷蓝 60%，`blur(24px) saturate(190%)`，圆角 14px），无描边，有顶部内高光和外阴影。内页是 `surface-0` 72% 的圆角纸面，无白边。悬停时卡片转正、上移 16px、扇面撑开，阴影加深，并在下方浮出 `.wb-collage-caption`（承载目的地提示，如「打开双屏核对」）。
  - 扇形卡内容契约（`buildCollageCards`）：每张卡只展示状态快照——短标题、状态徽章、最多 2 行事实（首行 `.wb-data`，次行 `.wb-meta`），**不写**「点击前往…」类教程文案；底栏进度按真实就绪度（未传 / 单端 / 双端可核 / 有差异 / 已归档）映射 0–100，语义色随 `accent`。术语统一为「打印服务商 / 打印平台」，禁用「旧版 / 新版」。

## Typography

整体排版定位：**人文编辑气质与金融级理性克制并存**。全站统一采用「**汇文明朝体 + Adobe Jenson Pro + 源云明体 + 思源黑体 + Inter + Geist Mono**」六字体协同体系：每款字体承担单一、不可替代的语义职责，禁止无序混用或装饰性堆叠。

### 六字体角色分工与边界

| 字体 | 核心定位与适用场景 | 对应 Token / 类名 | 严格约束与禁用范围 |
|---|---|---|---|
| **汇文明朝体 (`Huiwen-mincho`)** | 品牌视觉表达与文化质感主标题：Hero 品牌展示名、登录页主品牌标题、页脚品牌名 | `--font-display` / `.wb-display` | `font-weight: 400; font-synthesis: none`，禁止合成假粗体；严禁用于导航、按钮、正文、表单或表格 |
| **Adobe Jenson Pro**（未本机安装时由光学近亲 WebFont **`EB Garamond`** 无缝承接） | 英文衬线标题、品牌标语、双语卡片眉标与重点编辑展示（如 `01 · Stack`、`01 · Baseline PDF`、`or`、更新日志 L1 日期 `2026-11-25`） | `--font-serif-en` / `.wb-serif-en`、`.wb-tagline`、`.wb-filetree-date`；并置于 `--font-display` 与 `--font-serif` 首位承接其中的拉丁字母 | 仅用于英文标题、标语、更新日志日期及轻克制强调，不用于表格数据、KPI 数值或常规控件 |
| **源云明体 (`GenWanMin2`)** | 全站中文标题与重点文字：页面主标题（`h2`）、子分区与弹窗标题（`h3`）、重点强调语句、更新日志 L2 分类标题 | `--font-serif` / `.wb-title`、`.wb-subtitle`、`.wb-emphasis`、`.wb-filetree-category` | 与正文黑体形成明确温润的衬线层级锚点；不铺设到常规按钮、输入框、表格单元或长段说明 |
| **思源黑体 (`Source Han Sans SC` / `Noto Sans SC`)** | 中文界面、正文段落、顶部导航、卡片常规标题、表单控件、表格内容及次要元信息 | `--font-sans` / `.wb-body`、`.wb-card-title`、`.wb-meta`、全局 `body` | 排在 `Inter` 之后作为全站中文主力阅读字，优先保障长时间高密度审阅的可读性与低视觉疲劳 |
| **Inter** | 英文正文、数字、核心 KPI 指标、百分比、图表刻度、保单号、日期时间及核对值 | `--font-num` / `.wb-kpi-value`、`.wb-num`、`.wb-data`、`.wb-count`、`.wb-matrix-value`；并置于 `--font-sans` 首位承接常规 UI 中的英文与数字 | 全局启用 `tabular-nums lining-nums` 及 `"tnum" 1, "cv05" 1, "cv11" 1`（清晰区分 `l / I / 1` 与单层 `a`） |
| **Geist Mono** | 代码块、字段路径/XPath、任务与记录 ID、SHA256 哈希、对象存储前缀、规则/执行版本号、系统状态徽章与实时轮询芯片 | `--font-mono` / `.wb-mono`、`.wb-code`、`.wb-eyebrow`、`.wb-badge`、`.wb-chip-live`、`.wb-matrix-xpath`、`.wb-kbd` | 排在思源黑体之前使徽章/状态条中的代码、编号与数值呈现精致等宽质感，中文仍清晰回落至思源黑体；不用于大号 KPI 指标卡片 |

### 字号、字重、行高与字间距规范

| 角色 / 类名 | 桌面端 (`≥ 640px`) | 平板 / 移动端 (`≤ 820px` / `< 640px`) | 字重 | 行高 | 字间距 | 字体与用途 |
|---|---|---|---|---|---|---|
| `.wb-display` | `2.125rem` (34px) | `1.6875rem` (27px) `< 640px` | `400` | `1.15` | `0.025em` | Adobe Jenson Pro + 汇文明朝体；Hero 品牌展示名（与 Logo 高度齐平略微溢出；登录页 `27–29px`、页脚 `19px`） |
| `.wb-tagline` | `0.9375rem` (15px) | `0.875rem` (14px) `< 640px` | `400` | `1.5` | `0.02em` | Adobe Jenson Pro + 源云明体；品牌标语与编辑副题 |
| `.wb-serif-en` | 随上下文 (`12–16px`) | 随上下文 | `500` | 继承 | `0.015em` | Adobe Jenson Pro；英文衬线标语、双语眉标（`Baseline PDF` / `Stack`）与登录分隔 `or`（正体） |
| `.wb-kpi-value` | `1.625rem` (26px) | `1.3125rem` (21px) `≤ 820px` / `1.25rem` (20px) `< 640px` | `600` | `1.1` | `-0.025em` | Inter (`--font-num`)；KPI 卡片主数值（等宽数字） |
| `.wb-title` | `1.375rem` (22px) | `1.1875rem` (19px) `< 640px` | `600` | `1.36` | `0.015em` | Adobe Jenson Pro + 源云明体；页面与主要分区标题（`h2`，启用 `text-wrap: balance`） |
| `.wb-subtitle` | `1.0625rem` (17px) | `1rem` (16px) `< 640px` | `600` | `1.44` | `0.012em` | Adobe Jenson Pro + 源云明体；子区块、弹窗与面板标题（`h3`） |
| `.wb-emphasis` | 随上下文 | 随上下文 | `500` | 继承 | `0.015em` | Adobe Jenson Pro + 源云明体；行内中文重点强调词句（较标题略轻，不抢主标题层级） |
| `.wb-card-title` | `0.9375rem` (15px) | `0.9375rem` (15px) | `600` | `1.45` | `-0.005em` | Inter + 思源黑体；卡片、控件组与清单分组标题 |
| `.wb-body` / `body` | `0.9375rem` (15px) | `0.875rem` (14px) `< 640px` | `400` | `1.65` | `0.005em` | Inter + 思源黑体；正文段落、导航与引导说明 |
| `--text-control` | `0.875rem` (14px) | `0.875rem` (14px) | `500` | `1` / `1.5` | `normal` | Inter + 思源黑体；按钮、输入框、分段控件、表格正文 |
| `.wb-meta` | `0.8125rem` (13px) | `0.75rem` (12px) `< 640px` | `400` | `1.5` | `0.01em` | Inter + 思源黑体；次要说明、KPI 标签、表单提示（表头 `600`，`0.02em`） |
| `.wb-data` | `0.8125rem` (13px) | `0.8125rem` (13px) | `500` | `1.5` | `-0.005em` | Inter (`--font-num`)；保单号、日期时间、核对值与常规业务数据 |
| `.wb-mono` | `0.78125rem` (12.5px) | `0.78125rem` (12.5px) | `400` | `1.5` | `-0.01em` | Geist Mono；任务 ID、记录 UUID、SHA256 哈希、对象存储前缀、版本号、目录路径与技术标识 |
| `.wb-eyebrow` | `0.75rem` (12px) | `0.75rem` (12px) | `500` | `1.25` | `0.04em` | Geist Mono；步骤序号与技术眉标（`01 ·` 可与 `.wb-serif-en` 英文衬线组合） |
| `.wb-badge` / `.wb-chip-live` | `0.75rem` (12px) | `0.75rem` (12px) | `500` | `18px` | `0.01em` | Geist Mono + 思源黑体；状态徽章、系统状态与实时轮询提示（最小可读 12px） |
| `.wb-count` | `0.75rem` (12px) | `0.75rem` (12px) | `500` | `18px` | `normal` | Inter (`--font-num`)；轻量计数与图表刻度 |

### 中英文混排与光学协调规则

1. **西文优先栈序**：同一语义族内始终将拉丁字体置于中文字体之前（`Adobe Jenson Pro` → `汇文明朝体 / 源云明体`；`Inter` → `思源黑体`；`Geist Mono` → `思源黑体`），确保混排句中的英文、数字与标点自动落入对应拉丁字形，避免中文字体自带西文导致的字宽不均。
2. **衬线字重克制**：汇文明朝体保持 `400` + `font-synthesis: none`；源云明体（常规分片）在标题级采用 `600`、行内重点 `.wb-emphasis` 采用 `500`，并略放宽字间距（`0.012em`–`0.015em`）与行高（`1.36`–`1.44`），避免笔划粘连。
3. **双语组合层次**：步骤眉标与卡片顶标允许「Geist Mono 编号 (`01 ·`) + Adobe Jenson Pro 英文衬线词 (`Baseline PDF` / `Stack`)」组合；正文内嵌技术参数（如 ID、哈希、路径）统一包裹 `.wb-mono`，数值指标统一使用 `.wb-num` / `.wb-data`。
4. **标题平衡换行**：主标题 `.wb-title` 启用 `text-wrap: balance`，防止宽屏或窄屏断行出现孤字。

### 字体加载与跨平台回退策略

1. **Preconnect 预连接**：`index.html` 预连接 `https://fonts.googleapis.com`、`https://fonts.gstatic.com`、`https://cdn.jsdelivr.net`、`https://fontsapi.zeoseven.com`。
2. **异步非阻塞分片加载（`display=swap`）**：
   - **Google Fonts**：加载 `Inter`（400/500/600/700）、`Noto Sans SC`（400/500/600/700）、`Geist Mono`（400/500/600）、`EB Garamond`（400/500/600 及斜体 400/500，作为 `Adobe Jenson Pro` 的文艺复兴旧体光学 WebFont 伴侣）以及 `Noto Serif SC`（400/500/600/700，作为离线/兜底中文衬线）。
   - **汇文明朝体**：通过 jsDelivr `@chinese-fonts/hwmct/dist/%E6%B1%87%E6%96%87%E6%98%8E%E6%9C%9D%E4%BD%93/result.css` WOFF2 unicode-range 动态按需分片加载。
   - **源云明体**：通过 ZeoSeven FontsAPI `https://fontsapi.zeoseven.com/301/main/result.css`（`GenWanMin2 TC R`，覆盖 35,348 码位，含全量常用简体汉字）WOFF2 unicode-range 动态按需分片加载。
   - **Adobe Jenson Pro**：商业版权字体无开放公共 CDN，字体栈优先匹配本机/企业授权安装的 `"Adobe Jenson Pro"` / `"Adobe Jenson Pro Display"` / `"Adobe Jenson Pro Subhead"`；未安装设备自动无缝衔接结构高度接近的 `EB Garamond`（WebFont）。
3. **跨平台系统字体栈**：
   - `--font-display`：`"Adobe Jenson Pro"` -> `"EB Garamond"` -> `"Huiwen-mincho"` -> `"GenWanMin2 TC R"` -> `"Source Han Serif SC"` / `"Noto Serif SC"` -> `Songti SC` / `STSong` -> `SimSun` -> `serif`
   - `--font-serif`：`"Adobe Jenson Pro"` -> `"EB Garamond"` -> `"GenWanMin2 TC R"` / `"GenWanMin2 TW"` -> `"Source Han Serif SC"` / `"Noto Serif SC"` -> `Songti SC` / `STSong` -> `SimSun` -> `Georgia` -> `serif`
   - `--font-serif-en`：`"Adobe Jenson Pro"` -> `"EB Garamond"` -> `"Iowan Old Style"` -> `Georgia` -> `"GenWanMin2 TC R"` -> `serif`
   - `--font-sans`：`"Inter"` -> `"Source Han Sans SC"` / `"Noto Sans SC"` -> `PingFang SC` / `Hiragino Sans GB` -> `Microsoft YaHei` -> `sans-serif`
   - `--font-num`：`"Inter"` -> `"Source Han Sans SC"` / `"Noto Sans SC"` -> system sans-serif
   - `--font-mono`：`"Geist Mono"` -> `"Inter"` -> `"Source Han Sans SC"` / `"Noto Sans SC"` -> `SFMono-Regular` / `Menlo` / `Consolas` -> `monospace`
4. **抗锯齿渲染**：`html` 开启 `-webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale`；`body` 开启 `font-kerning: normal; text-rendering: optimizeLegibility; font-feature-settings: "cv05" 1, "cv11" 1`。

## Spacing System & Layout

| Token / 位置 | 桌面端 (`≥ 1024px`) | 平板 (`640–1023px`) | 移动端 (`< 640px`) | 用途 |
|---|---|---|---|---|
| `--layout-max-w` | `1160px` | `100%` | `100%` | 主内容柱最大宽度 |
| `--space-section` | `3rem` (48px) | `3rem` (48px) | `2.25rem` (36px) | 区块纵向间距（`space-y-9 sm:space-y-12`） |
| `--space-block` | `1.5rem` (24px) | `1.5rem` (24px) | `1.25rem` (20px) | 区块内子模块间距 |
| `--space-card-pad` | `1.25rem` (20px) | `1.25rem` (20px) | `0.9375rem` (15px) | 标准卡片内边距 |
| `--space-sheet-pad` (`.wb-sheet-pad`) | `1.75rem` (28px) | `1.375rem` (22px) | `1rem` (16px) | `.dir-sheet` 统一业务内边距 |
| `<main>` 外边距 | `px-10 pt-36 pb-24`（宽屏 `pt-40`） | `px-8 pt-36 pb-24` | `px-4 pt-40 pb-24` | 适配下移后的悬浮顶导航与页脚呼吸 |
| `.dir-tray` | `0` | `0` | `0` | 已退役的外框，不再占视觉层级 |
| `.wb-glass-kpi` | `16px 18px` | `16px 18px` | `14px` | 指标卡片内部留白 |
| `.wb-table` / `.wb-matrix` | `13px 16px` / `14px 16px` | `13px 16px` | `10px 12px`（table） | 表格与矩阵单元格内边距 |

布局约定：
- 顶部导航：`DirectoryFloatingPillNav` 在固定顶栏内水平居中（`z-40`，桌面距顶 `top-16` / `4rem`，移动端 `top-10` / `2.5rem`），右上角只放账号入口，不显示菜单计数，也不再显示 CST 时钟。导航项桌面 `14px` / 高 `36px`，移动端 `13px` / 高 `32px`。`sm` 以上导航最大宽度为 `calc(100% - 22rem)`，给右侧账号胶囊留出空位。
- 顶部边缘氛围：`DirectoryEdgeScrims`（`z-30`），不遮挡 `z-40` 导航与 `z-50` 弹窗。主内容上边距桌面 `pt-36`、宽屏 `pt-40`，避免与下移后的导航重叠。
- 不使用页面底部悬浮 `DirectoryStickyCta`；「保存为验证记录」入口置于核心字段矩阵标题右侧，批量导出置于「验收台账」工具区。
- 业务视图覆盖：对比验证 / 合同文件 / 批量任务 / 验收台账 / 系统设置 / 实施指南 / 更新日志（共 7 项主导航，「批量任务」位于「验收台账」之前以契合“执行跑批 → 质量验收与裁定”工作流；`/analytics` 保留为「验收台账」并自动展开深度分析区的兼容别名），双屏 PDF 在内容柱内横向滚动，画布尺寸契约不变。

## Component Design

### 壳层与页脚（`DirectoryPrimitives.tsx`、`OperatorIdentityBar.tsx`）
- 品牌锁区 `.wb-brand-lockup`：瑞众保险 Logo（桌面端高 `86px`、移动端 `74px`，配合负外边距补偿素材透明留白使可视主体高约 `31px`、左对齐并贴近竖线）+ 桌面端 `32px` 竖线分隔 + `.wb-line-mask` 遮罩滑升入场的汇文明朝体 `.wb-display`「瑞智核芯•电子保单核验」。Logo 与标题间距收紧为 `gap: 6px 10px`。页头不再放品牌标语、就绪状态芯片和核心运行统计带。
- 账号入口：`OperatorIdentityBar` 固定在页面右上角，与居中导航同一水平线（`top-16`，账号胶囊高 `40px`）。未登录时只显示一枚 `.wb-btn-primary`「登录」，打开 `LoginPage`。登录后该按钮消失，改为 `.wb-account-chip`（品牌色圆形用户标 + 姓名，姓名过长截断）。点击芯片从右侧向下展开账号菜单，可改复核人姓名/工号，并提供「退出登录」。退出会清除本地会话并回到登录页。复核人姓名/工号写入 `localStorage`，请求头携带 `X-Operator-Name`；仅当后端开启 `ADMIN_ACCESS_TOKEN` 或用户主动配置时，菜单才呈现访问口令。页面下滚超过 `44px`（与导航 `.is-scrolled` 同阈值）时，账号宿主 `.wb-account-chip-host` 以 `280ms` 淡出并上移 `10px`（`.is-away`，`pointer-events: none`，并关闭已打开菜单）；回到顶部自然恢复。`prefers-reduced-motion` 时取消位移过渡。`< 640px` 时导航单独一行，账号落到导航下方右侧，主内容上边距增至 `160px`。
- 3 步编号流程条 `WorkbenchStepsStrip`（`.wb-steps-strip`）：进入视口时顶部 `1.5px` 蓝色渐变高光线从 `0` 延展至 `62%`（1.4s），用于「对比验证」空态引导及「实施指南」上线路线图。
- 数据源上传是单层 `.glass-panel`。标题旁不再放「已就绪 n / 2」胶囊。其内「打印服务商 PDF」与「打印平台 PDF」两列是 `.glass-subcard`，眉题只留文字，不放文件图标；上传控件是 `.glass-button`。选择文件后，每列在按钮上方显示 `.wb-upload-track` 进度条：轨道为白 20%、`blur(12px)`、无描边、无阴影，填充为 `--color-brand-600`，右侧用 `.wb-num` 显示实时百分比。进度来自文件读取字节和 PDF 页解析，覆盖上传中、上传完成和失败重试。比对进行中不展示「后端正在解析两份 PDF」提示。支持「单边预核对」与「双版本比对」两种状态，不涉及 XML 上传与三方对比。拖拽进入时子卡片与按钮边框变为 `--color-brand-600`。
- 多栏工作室页脚 `DirectoryFooter`：左侧展示工作台简介，右侧提供工作台模块、批处理与配置快速跳转及核验体系摘要。页脚不再展示「电子保单双版比对」水印及底部模板说明条，页面也不再展示 CST 时钟。

### 登录页 `LoginPage.tsx`（`.wb-login-stage` + `.wb-login-topbar` + `.wb-login-card`）
- 默认入口是 `/login`。未登录访问 `/` 或其他业务路径时替换到 `/login`。登录成功进入 `/`。右上角在已登录后只显示账号芯片；退出登录调用 `DELETE /api/v1/sessions/current`，清除本地会话并回到 `/login`。
- 全屏背景层 `.wb-login-stage`：使用瑞众主题壁纸 `/assets/RUI_wallpaper.jpg`（山水标语画面；`background-size: cover; background-position: center center`）铺满视口，叠加亮色冰蓝柔光渐变面纱（`::before`），确保顶栏与居中卡片具备高可读对比度。
- 登录页顶栏 `.wb-login-topbar` 不再铺玻璃底和底边。不放 `Back`、Logo 与产品名；右侧仅保留 `Contact support`（`14px`）。
- 居中核心玻璃拟态登录卡片 `.wb-studio-frame.wb-login-card`（最大宽度 `420px`，响应式自适应）：
  - 头部：居中汇文明朝体 `.wb-display`（`27px` / `29px`）「瑞智核芯•电子保单核验」，无副标题。
  - 统一认证：一枚通栏 `.wb-btn-raised`「统一认证平台登录」（`15px` / 高 `44px`）。已配置 `VITE_SSO_AUTH_URL` 时跳转该地址，未配置时提示改用工号密码。
  - 分割线：居中的正体 Adobe Jenson Pro（`.wb-serif-en`，`15px`，非斜体）`or` 文本 + 两侧半透明细线（`bg-border-strong/80`）。
  - 表单区：`工号` / `密码` 标签 `14px`，玻璃态输入框 `.wb-input` 为 `15px`（密码框支持显隐切换）；提示与错误文案 `13px`；聚焦时边框高亮为主题蓝（`--wb-focus`）。
  - 主操作按钮：全站统一的主题蓝渐变 `.wb-btn-primary`「登录」按钮（`15px` / 高 `44px`）。不含任何注册入口或文案。

### 对比展示与双版本核心字段矩阵 `.wb-matrix`（`RealPdfDualViewer.tsx`、`QuickExemptControl.tsx`）
- 页内控制精简为两个按钮：「本页核对」（`.wb-btn-secondary`）与「全部页核对」（`.wb-btn-primary`）；附 `44×44` 全合同文字可读率环形仪表（`.wb-ring-draw`）与全合同页态分布条（`.wb-bar-grow-x`）。
- 原件画面预览的标题、收起按钮和双屏画布在同一块 `.wb-glass-card` 里，标题行不另铺实心底，也不加分隔线。要素分组不再提供「完整识别文本与段落」，概览里也不再展示实际识别引擎说明。
- 逐页章节索引宽屏 `lg:grid-cols-8`；图片页自动 OCR 识别；印章页使用非蓝色琥珀语义色（`warning` / `warning-soft`）；含引擎逐页差异明细与画布坐标框选/热力图切换。
- 引擎逐页差异与 `.wb-matrix` 非一致字段均集成共享控件 `QuickExemptControl`（「加入豁免白名单」）：支持就地提交字段级/归一化坐标区域容差规则至 `/api/v1/ignore-rules`，命中白名单的差异移除红框与高风险告警并折叠收入「本页已豁免差异（不计入阻断结论）」审计抽屉。
- `.wb-matrix` 仅包含 **4 列**：核对字段、打印服务商 PDF 抽取值、打印平台 PDF 抽取值、比对结论；`wb-matrix-col-old` 与 `wb-matrix-col-new` 统一采用中性表头，不以绿/红区分通道；新旧均未检出时标为「均未检出」（`warning`），不判为一致。

### 验收台账、批量任务、审计与设置（`VerificationRecordsPanel.tsx`、`AcceptanceAnalyticsSection.tsx`、`StudioAnalytics.tsx`、`AuditLogsModal.tsx`）
- **批量任务（`BatchJobsPanel` — 跑批执行调度与异常定位中心）**：顶部展示 4 张带 `StudioSparkline` 的玻璃 KPI 统计卡 + `1.75fr / 1fr` 批次合同处理趋势图与状态分布条（轮询时附 `LiveStatusChip`） + 内嵌 `.wb-glass-well` 定时调度设置栏；列表与详情头对 `INTERRUPTED` / `FAILED` / `COMPLETED_WITH_ERRORS` 任务呈现「断点续跑 / 重试失败项」操作；明细区提供「仅看异常/差异」快捷筛选芯片，明细行标注 `对象存储旧件` 与「待补齐配对 / 已重配」徽章；已归档合同提供一键「验收台账详情」直达验收台账完整裁定弹窗，页内「单份合同问题速览与执行诊断」不再重复渲染 4 列核心字段矩阵，仅保留轻量问题速览、双端文件哈希、执行异常原因、原始引擎报告链接与单合同执行事件；本批次异常与问题汇总同样支持一键跳转「验收台账」或定位合同诊断，并识别 `exempted` 白名单豁免状态。
- **验收台账（`VerificationRecordsPanel` + `AcceptanceAnalyticsSection` — 质量验收与缺陷治理中心）**：合并原「偏差清单」与「验收看板」，采用方案 A 同页分层结构，由顶栏统一的「最新合同口径（去重）/ 全部流水」与「近 7 天 / 近 30 天 / 全部」分段控件（`.wb-seg`）同步驱动上方统计与下方台账明细，彻底消除口径不一致与重复卡片：
  1. **顶层 4 张放行 KPI 卡（常驻）**：已验证总合同（含手工/批量计数）、综合验收通过率（含双轨通过率）、严禁上线（致命阻断合同数与阻断项数）、严重/轻微缺陷与待复测计数；点击任意卡片或数值就地筛选下方台账并高亮当前激活态。
  2. **双轨健康摘要条与可折叠深度分析区**：常驻 `.wb-glass-well` 紧凑条并排展示「手工上传轨道」与「批量对象存储轨道」通过率进度条、致命/待配对摘要及「展开深度分析 / 收起深度分析」开关（持久化于 `localStorage`，经 `/analytics` 兼容路径进入时自动展开）。展开后呈现 `1:1` 双轨拆解卡片（通过率进度条、4 格可点击风险等级矩阵、终验引擎构成）与 `1.15fr / 1fr` 高频缺陷字段 Top 8 分轨排行、每日双轨通过率趋势及新增致命分布，并以轻量跳转条链接至「批量任务」（不再重复渲染 `batch_jobs` 运行统计卡）；所有统计数字与字段芯片均支持就地过滤下方列表。
  3. **核心保单明细台账与权威裁定弹窗（常驻）**：完整保留归档表单抽屉、关键字检索、「正常台账 / 回收站 (`trashedCount`)」切换与恢复、来源/风险等级/结论过滤及可逐项清除的生效筛选条、复选框批量导出「图文 ZIP / HTML 报告」、`第 N 轮` 徽章与多轮合同行内 `历史(N)` 折叠时间线、终验引擎徽章（`AI 终验` / `规则降级终验` / `本地 OCR 预览` 及琥珀警告横幅）、权威合同详情弹窗（`z-50` `.wb-glass-modal`：4 列核心字段矩阵、多轮演化对比、缺陷现场局部对比截图与 `z-[60]` 放大灯箱、快捷白名单豁免与已豁免审计抽屉、结论/复核人/备注编辑及图文导出）及顶部「操作审计」入口。
- **操作审计弹窗（`AuditLogsModal`）**：独立 `z-50` 玻璃弹窗，查询 `/api/v1/audit-logs`，提供全部/新增台账/编辑台账/软删除/恢复台账/批量导出/触发批量/取消批量/修改设置/清理文件等 `.wb-chip` 筛选与关键字过滤，展示操作人、行为、目标 ID 与摘要上下文。
- **系统设置（`WorkbenchSettingsPanel`）**：统一使用 `.wb-glass-well` 包裹「默认关注字段（AI 重点核对字段）」「批量任务（定时开关 + 每天时刻 + 新合同前缀 + 旧合同本地/青云对象存储双模切换与前缀）」「容差与忽略白名单（`ignore_rules` 新增/启停/删除管理区）」「告警与推送（自动告警开关 + STARTTLS + SMTP 参数 + 值班收件人 + 待配对积压阈值 + P1/P2/P3 场景说明 + 测试邮件 + 最近发送结果）」四大分区及顶部「查看操作审计日志」入口；不提供本地保单原件 TTL 清理配置界面。异步读取/保存全链路具备 `try / catch / finally` 兜底。
- **实施指南（`MethodologyGuide`）**：顶部采用 4 列 `.wb-feature-card` 高通透玻璃卡，悬停只把底色提到 30%，第 3 节嵌入 `WorkbenchStepsStrip` 展示上线割接三阶段路线图。
- **更新日志（`RoadmapPanel` + `RoadmapFileTree`）**：主导航第 7 项（`/roadmap`），纯只读轻量化展示页（无任何点击、展开、折叠、筛选或编辑交互）。页面直接置于冰白折射背景画布上，移除外层 `.dir-sheet` 及所有玻璃态（`backdrop-filter` / 阴影 / 子图层），仅展示已完成并实际交付的系统变更，不展示规划中、待开发、进行中事项，也不展示任何代码片段、文件名或文件路径。目录树采用真实多层级嵌套结构（`.wb-filetree-level` / `.wb-filetree-node`）：L1 日期 `0px` → L2 开发类别 `32px` → L3 具体开发事项 `64px` → L4 细分内容 `96px` → L5 更细分内容 `128px`（每级固定递增 `32px`，作用于完整节点及子树）；采用 `1px` 细黑线（`color-mix(in srgb, var(--color-ink-900) 54%, transparent)`）绘制连续纵向主线与独立短横线分支（`::after`），行距宽松易扫读，不使用任何文件夹或文件图标。文字色阶与字体严格复用本规范 `@theme`：全部 L1 日期统一采用黑色 `--color-ink-900` 与 Adobe Jenson Pro（`--font-serif-en`），基线右侧并排呈现 `15px`（移动端 `14px`）正体 Inter（`--font-sans`）无边框相对时间小字（如 `today`、`yesterday`、`2 days ago`、`last week`、`2 weeks ago`、`last month` 等；当日 `today` 使用 `--color-brand-400`，过往日期使用 `--color-ink-400`）；L2 开发类别使用源云明体（`--font-serif`）并采用与主题蓝协调的明亮简约色阶（功能迭代 `--color-brand-400` `#3b82f6`、界面与交互 `--color-roadmap-ui` `#0d9488`、比对引擎 `--color-roadmap-engine` `#0ea5e9`、架构调整 `--color-orange-bright` `#f97316`、Bug 修复 `--color-roadmap-fix` `#ef4444`）；L3 事项标题 `--color-ink-900`、摘要 `--color-ink-700`、L4 细分 `--color-ink-600`、L5 更细分 `--color-ink-400`，逐级降阶清晰可读。

### 通用控件与数据可视化
- 按钮 `.wb-btn-*`：高 36px，圆角 8px，`14px` / `500`。主按钮仍是品牌蓝渐变 `#3b82f6 → #2563eb`，悬停轻抬 `-1px`。次级 `.wb-btn-secondary` 与 `.wb-btn-raised` 使用 `.glass-button` 的 30% / 50% / 60% 白玻璃，不改字号。
- 输入 `.wb-input`：高 40px，半透浅蓝玻璃底，常态无描边，带顶部内高光和轻外阴影。聚焦显示品牌蓝焦点环，错误态显示危险色环。搜索框内部不叠加放大镜图标或角标。
- 分段与徽章 `.wb-seg` / `.wb-chip` / `.wb-badge` / `.wb-chip-live` / `.wb-arrow-link`：磨砂轨道 + 抬起白芯片。中性徽章底为白 35%、边为白 50%、字为 `--color-ink-600`；语义徽章只降低对应 soft 底的不透明度。脉冲 `live` 徽章用 `6px` 绿色微光点标识健康运行；链接箭头 `.wb-arrow-link` 悬停右移 `4px`。
- 弹窗：`.wb-glass-backdrop`（`blur(10px)`）+ `.wb-glass-modal`（`z-50`，圆角 16px，无描边，`--glass-shadow-lg`）。
- 动效与无障碍：`ScrollReveal`（`.wb-reveal.is-visible { opacity: 1; transform: none; }` 防止阻断 `fixed` 弹窗定位）、`.wb-svg-draw`（`stroke-dashoffset: 1 -> 0`）、`.wb-bar-fill`、`.wb-enter-*`；`@media (prefers-reduced-motion: reduce)` 强制所有文字滑升、折线绘制、步骤高光线与脉动点直接呈现终态并禁用位移过渡。

## Responsive Design

| 宽度 | 行为 |
|---|---|
| `< 640px` | 启动移动端缩阶排版（`.wb-display` 27px、`.wb-kpi-value` 20px、`.wb-title` 19px、`.wb-body` 14px）与收敛间距（`--space-section` 36px、`--space-sheet-pad` 16px、`.wb-glass-kpi` 14px、表格 `10px 12px`），切换 `background-attachment: scroll` 与降阶玻璃模糊（`8 / 12 / 14px`，光斑 `72px`） |
| `≤ 820px` | `.wb-kpi-value` 收敛至 `21px`，`.wb-steps-strip` 折叠为单列，`StudioDualTrendChart` 高度收敛至 `140px`，页脚链接网格切换 2 列且保持 `0px` 横向溢出 |
| `640px–1023px` | `.wb-sheet-pad` 自动收敛至 `22px`；Hero 竖线与标语横向排布 |
| `≥ 1024px` | 上传区 2 列；登录页 1:1 左右分栏；内容柱 `max-w-[1160px]`；`.wb-sheet-pad` `28px`；图表行 `1.75fr / 1fr` 并排 |
| 任意宽度 | 悬浮 pill 顶导航保留；双屏 PDF 在 tray/sheet 内横向滚动 |

## Implementation Guidelines

| 规范 | 代码 |
|---|---|
| Token | `src/index.css` `@theme` 与 `:root`（`--font-*`、`--text-*`、`--space-*`、`--layout-max-w`、`--glass-*`、`--ease-nectar`、`--ease-entrance`） |
| 字体 | `index.html`（Google Fonts `Inter` / `Noto Sans SC` / `Geist Mono` / `EB Garamond` / `Noto Serif SC` + jsDelivr `汇文明朝体` + ZeoSeven FontsAPI `源云明体`；本机优先匹配 `Adobe Jenson Pro`） |
| 壳层与原语 | `src/App.tsx` + `src/components/DirectoryPrimitives.tsx` + `src/components/OperatorIdentityBar.tsx`（已移除未使用的 `DirectoryMark` / `DirectoryFilterRail` / `DirectorySubmitPopover` / `DirectorySearchField` / `DirectoryViewToggle` / `DirectoryHoverPreview` / `DirectoryStickyCta` / `DirectoryActionLink`） |
| 图表组件 | `src/components/StudioAnalytics.tsx`（`StudioSparkline` / `StudioDualTrendChart` / `StudioDistributionBars`） |
| 治理与门禁 | `src/components/AuditLogsModal.tsx`（审计弹窗）+ `src/components/QuickExemptControl.tsx`（白名单快捷豁免）+ `src/components/LoginPage.tsx`（默认入口 `/login`，未登录不可进入业务路由）+ `src/workbenchRoutes.ts` |
| 结构类 | `.dir-tray` `.dir-sheet` `.wb-studio-frame` `.wb-sheet-pad` `.dir-divider` `.wb-row` `.wb-steps-strip` `.wb-account-chip` |
| 玻璃与动效类 | `.glass-panel` `.glass-subcard` `.glass-button` `.wb-glass-card` `.wb-feature-card` `.wb-glass-panel` `.wb-glass-nav` `.wb-glass-kpi` `.wb-glass-well` `.wb-glass-backdrop` `.wb-glass-modal` `.wb-chip-live` `.wb-arrow-link` `.wb-reveal` `.wb-svg-draw` `.wb-bar-fill` `.wb-enter-*` |
| 字体类 | `.wb-display` `.wb-tagline` `.wb-serif-en` `.wb-title` `.wb-subtitle` `.wb-emphasis` `.wb-card-title` `.wb-body` `.wb-meta` `.wb-eyebrow` `.wb-kpi-value` `.wb-num` `.wb-data` `.wb-mono` `.wb-count` `.wb-brand-lockup` `.wb-brand-logo` |
| 控件类 | `.wb-card` `.wb-btn-*` `.wb-chip` `.wb-seg` `.wb-input` `.wb-input-error` `.wb-badge*` `.wb-code` `.wb-table` `.wb-matrix` `.wb-drop` `.wb-filetree*` |
| 面板 | `src/components/*.tsx`（含 `RoadmapFileTree.tsx`） |

以下交互与功能契约不可破坏：
- `pdfBrowser` / `RealPdfDualViewer` 的画布尺寸与缩放公式
- `ThreeWayUploadPanel` 里文件输入的绝对定位遮罩
- `ContractViewer` 的 `transform: scale(...)`
- 点击差异框或明细后定位到对应页码并选中诊断项
- 详情弹窗的 `z-50` 层次（高于 `z-30` scrim 与 `z-40` 导航）

## Change Log

### 2026-11-25 (Six-Font Typography System & Editorial Pairing)

- 全站字体体系升级为六字体协同规范，明确单一职责边界并同步更新 `index.html`、`src/index.css`、全站业务组件与 `DESIGN.md`：
  - **汇文明朝体（`--font-display` / `.wb-display`）**：统一用于 Hero 品牌标题、登录页卡片品牌主标与页脚品牌名，`400` 字重禁止假粗体。
  - **Adobe Jenson Pro（`--font-serif-en` / `.wb-serif-en`、`EB Garamond` WebFont 光学伴侣）**：承接英文衬线标题、标语、上传卡片/指南双语眉标、登录分隔 `or`、更新日志 L1 日期及衬线标题中的拉丁字母。
  - **源云明体（`--font-serif` / `.wb-title`、`.wb-subtitle`、`.wb-emphasis`、`GenWanMin2` WOFF2 动态分片）**：全面接管页面主标题、子标题、重点强调文字与更新日志 L2 分类标题，配 `text-wrap: balance` 与舒展行高字距。
  - **思源黑体（`--font-sans`）**：承接全站中文正文、导航、表格与常规 UI，位于 `Inter` 之后保障中英文自然混排。
  - **Inter（`--font-num`）**：承接英文正文、KPI 指标、计数、百分比、保单号与核对值，全局启用 `tabular-nums lining-nums` 与 `cv05 / cv11`。
  - **Geist Mono（`--font-mono` / `.wb-mono`）**：全面替换 `JetBrains Mono`，统一用于代码、字段 XPath、任务/台账/审计 ID、SHA256 哈希、对象存储前缀、版本号、技术眉标及系统状态徽章/实时轮询芯片。

### 2026-11-25 (Batch Jobs vs Acceptance Ledger Responsibility Split & Nav Reorder)

- 顶部主导航与页脚将「批量任务」调整至「验收台账」之前（`对比验证 / 合同文件 / 批量任务 / 验收台账 / 系统设置 / 实施指南 / 更新日志`），契合先执行跑批、再复核验收的业务流程。
- 彻底消除「批量任务」与「验收台账」的双向功能重叠：
  - `BatchJobsPanel.tsx` 移除页内重复渲染的 4 列核心字段对照矩阵，改为轻量「单份合同问题速览与执行诊断」+ 一键「验收台账详情」直达裁定弹窗；合同明细新增「仅看异常/差异」快捷筛选芯片，本批次问题汇总新增直达「验收台账」入口，并将旧标签「偏差台账」统一为「验收台账」。
  - `AcceptanceAnalyticsSection.tsx` 移除深度分析区重复的「批量任务与新旧配对汇总（batch_jobs）」指标卡，保留轻量「前往批量任务 →」跳转条及待配对/待续跑提示。
  - `VerificationRecordsPanel.tsx` 与 `App.tsx` 支持关闭详情弹窗时重置聚焦 ID，确保从「批量任务」反复跳转同一合同详情始终稳定弹出。

### 2026-11-25 (Roadmap Transparent Glass-Free Delivered Directory Tree & Development Log)

- 将「路线图」（`/roadmap`）精简为仅保留 `roadmap/` 主体展示区域的透明无玻璃态视图：移除外层 `.dir-sheet` 玻璃面板、顶部独立标题与 4 张 KPI 子图层，直接呈现于轻量通透的冰白网格画布上。
- 严格仅展示已完成并实际交付的系统变更（不展示规划中、待开发或进行中事项），彻底移除代码片段、接口/文件路径及技术标识符展示；目录树通过四级递增首段缩进（`.wb-filetree-l1`–`l4`）与 `1px` 无图标连接线逐级清晰呈现日期、开发类别与易读事项描述。
- 新增根目录 `development-log.md` Markdown 开发文档，按日期沉淀系统每日开发内容与变更记录。

### 2026-11-25 (Unified Acceptance Ledger — Merge 偏差清单 & 验收看板)

- 按方案 A 将原「偏差清单」与「验收看板」合并为单一主导航页 **「验收台账」**（`/verification-records`，主导航收敛为 7 项；保留 `/analytics` 路由别名并自动展开深度分析区）。
- 新增模块化子组件 `AcceptanceAnalyticsSection.tsx` 并移除旧 `AcceptanceDashboardPanel.tsx`：顶栏统一「最新合同口径（去重）/ 全部流水」与「近 7 天 / 近 30 天 / 全部」联动控制上方统计与下方台账；退役原偏差清单重复的 4 枚 sparkline KPI 卡、16 条旧趋势/分布图及 Top 5 评估条，保留 4 枚放行 KPI 卡 + 双轨健康摘要条 + 可折叠深度分析区（双轨 4 格矩阵、引擎占比、Top 8 缺陷分轨排行、每日双轨通过率趋势、`batch_jobs` 配对汇总），点击任意指标就地筛选下方明细列表。

### 2026-11-25 (Daily Development Roadmap & System Changelog)

- 主导航新增第 8 项「路线图」（`/roadmap`）及页脚入口，引入 `RoadmapPanel.tsx` 按日时间轴展示系统演进与每日开发内容，支持按状态/分类/日期/关键字筛选、在线增删改、状态快捷流转与 Markdown 导出，并配套 `/api/v1/roadmap-entries` 持久化接口与审计留痕。

### 2026-11-25 (Terminology, brand, settings)

- 「旧平台」统一为「打印服务商」，「新平台」统一为「打印平台」。产品名改为「瑞智核芯•电子保单核验」，Logo 与标题间距收紧。
- 设置页移除「本地保单原件保留与 TTL 清理」分区及相关前端状态。

### 2026-11-25 (Upload and preview chrome)

- 上传区去掉「已就绪」胶囊、比对进行中的后端提示，以及两侧眉题上的文件图标。
- 原件画面标题与双屏画布合成同一块玻璃卡。要素页去掉「完整识别文本与段落」和识别引擎说明。

### 2026-11-25 (Login gate, grid, upload progress)

- 未登录默认进入 `/login`，业务路由在登录后使用资源路径。接口 `401` 清除会话并回到登录页。
- 背景网格改为 `80px`，并用多层径向蒙版做出同一色调的虚实变化。
- 打印服务商与打印平台 PDF 上传位增加无描边、无阴影的玻璃进度条，绑定文件读取和页面解析进度。

### 2026-11-25 (Footer wordmark and glass shadow)

- 页脚去掉「电子保单双版比对」水印。玻璃主容器、导航、弹窗、登录卡、扇形卡、玻璃按钮和输入框恢复外阴影与顶部内高光，描边仍为无。

### 2026-11-25 (Glass chrome)

- 玻璃主容器、子卡片、玻璃按钮和输入框的常态去掉描边、外阴影和顶部内高光。底色、透明度、模糊和主题色不变。输入聚焦与文件拖拽仍保留品牌色提示。

### 2026-11-25 (Login card)

- 登录顶栏去掉玻璃底、Logo 和产品名，只留 Back 与 Contact support。卡片标题改为「瑞智核芯•电子保单核验」，快捷入口收成「统一认证平台登录」。登录卡改为白 25% 底、`blur(40px) saturate(160%)`、1px 白边和顶部内高光。

### 2026-11-25 (Account menu)

- 对比验证页移除核心运行统计带与 CST 时钟。右上角账号入口改为未登录只显示「登录」、登录后显示用户芯片；点击芯片可退出并回到登录页。

### 2026-11-25 (High-Transparency Glass)

- **单层高通透玻璃（`src/index.css`、`ThreeWayUploadPanel.tsx`、`UploadedContractsPanel.tsx`）**：退役 `.dir-tray` 外框。面板 25%、子卡片 20%、上传/次级按钮 30%，模糊 `saturate(150%)`，只保留 1px 白边与克制内高光。拖拽悬停边框仍为 `#2563eb`。品牌色、语义色和字体 Token 未改。
- **折射底**：网格透明度提到品牌蓝 11%，并增加两处品牌色弥散光斑。导航、弹窗和登录卡保持更高不透明度，避免字落到滚动内容或壁纸上。

### 2026-11-25 (Login Page Redesign — Full-Screen RUI Wallpaper × Centered Glassmorphism Card)

- **全屏壁纸与居中玻璃卡片布局（`LoginPage.tsx`、`src/index.css`）**：退役旧版 `1:1` 左右分栏 `.wb-login-brand`，改为以 `/assets/RUI_wallpaper.jpg`（`cover` + `center bottom`）为全屏背景的 `.wb-login-stage`、通栏悬浮极简玻璃顶栏 `.wb-login-topbar`（无 `Back`、无 Logo；右 `Contact support`）以及居中 `.wb-studio-frame.wb-login-card` 核心玻璃面板（通栏 `.wb-btn-raised` 统一认证、正体 `or` 分割线、`工号`/`密码` `.wb-input` 与主题蓝 `.wb-btn-primary`「登录」按钮；登录页字号整体大一号）。

### 2026-11-24 (Acceptance Dashboard — Dual-Track Quality Analytics & Ledger Drill-Down)

- **7 项主导航与「验收看板」（`AcceptanceDashboardPanel.tsx`、`App.tsx`）**：主导航扩展为 7 项（在「偏差清单」与「批量任务」之间新增「验收看板」），严格沿用冷白纯蓝玻璃卡片与四字体规范，采用原生 SVG 与 CSS 进度条呈现全局汇总、左「手工上传轨道」× 右「批量对象存储轨道」对照、Top 8 高频缺陷字段双轨分布、按日趋势及批量配对汇总，无记录时展示 `0` / `—` 空态。
- **看板与「偏差清单」一键联动下钻（`VerificationRecordsPanel.tsx`、`contract.ts`）**：在「偏差清单」增补来源（手工/批量对象存储）、风险等级（通过/严禁上线/严重/轻微）及终验引擎过滤芯片，支持从「验收看板」点击任意状态数字或缺陷字段直达对应合同列表。

### 2026-11-24 (Stage 2 Enhancement — False Positive Suppression, Evidence Persistence, Decision Strip & Batch Recovery)

- **误报治理与差异白名单（`QuickExemptControl.tsx`、`WorkbenchSettingsPanel.tsx`、`ignoreRules.ts`）**：新增共享内联控件 `QuickExemptControl` 及设置页「容差与忽略白名单」管理区；在「对比验证」与「偏差清单」详情实时识别并折叠 `exempted` 合理差异，移除其阻断裁定计数但完整保留审计线索。
- **BBox 缺陷截图固化与带图导出（`VerificationRecordsPanel.tsx`、`api.ts`）**：在台账详情字段表与引擎差异区并排嵌入 `.data/evidence/{record_id}/` 局部截图缩略图与 `z-50` 放大灯箱，并在列表批量区及弹窗头部接入图文 ZIP 与离线 HTML 报告导出。
- **上线质量评估概览条与多轮复测串联（`VerificationRecordsPanel.tsx`）**：新增紧凑型评估概览区（总合同数、最新通过率、致命待清零合同与高频缺陷 Top 5 筛选芯片），新增「最新轮次 / 全部归档」切换、行内 `历史(N)` 折叠展开与详情弹窗多轮复测对比（复测关闭 / 仍未修复 / 本轮新增）。
- **批量双端对象存储对齐与中断续跑交互（`BatchJobsPanel.tsx`、`WorkbenchSettingsPanel.tsx`）**：增加旧合同本地目录 / 青云对象存储前缀双模配置（严格保持凭证仅读环境变量）、任务「断点续跑 / 重试失败项」按钮，以及合同明细的 `对象存储旧件` / `待补齐配对` / `已重配` 状态标识。

### 2026-11-24 (Stage 1 P0 Base & Compliance Governance Hardening)

- **方案 A 免登录直入与轻量复核人治理（`OperatorIdentityBar.tsx`）**：恢复单机桌面免登录直接进入工作台（保留 `LoginPage.tsx` 置于 `VITE_REQUIRE_LOGIN=true` 可选开关之后）；在顶栏右侧引入 `OperatorIdentityBar`，维护复核人姓名与工号并通过 `X-Operator-Name` 随请求头上报，当服务端启用 `ADMIN_ACCESS_TOKEN` 时自动弹出管理口令录入态。
- **台账软删除回收站、终验引擎来源与本地 OCR 风险提示（`VerificationRecordsPanel.tsx`）**：新增「正常台账 / 回收站」切换、`恢复记录`、顶栏「操作审计」入口、`批量导出` 交互绑定；每条台账持久化并渲染 `verifyEngine` 来源徽章（`AI 终验` / `规则降级终验` / `本地 OCR 预览`），并对 `local_ocr_preview` 增加语义化琥珀警告条提示其不作双版本一致结论。
- **操作审计（`AuditLogsModal.tsx`）**：在 `z-50` 弹窗层级新增操作审计日志查看器，全程保持既有白色/冷蓝配色与四字体规范。设置页的本地保单原件 TTL 清理分区已退役。

### 2026-11-24 (v2 — Nectarline Studio craft × preserved fonts & cool-blue/white palette)

- **严格锁定现有字体族与配色 Token**：完整保留 `src/index.css` 中 `@theme` 定义的全部 5 组 `--font-*` 字体族栈及 `--color-*` 品牌与语义色值，未引入紫色调、`Three.js` 3D 物体或 WebGL 着色器特效。
- **引入 Nectarline Studio 视觉工艺与微交互**：新增导航滚动深化状态 `.is-scrolled`、Hero/登录页文字 `.wb-line-mask` 滑升入场、`.dir-sheet` 与 `.wb-studio-frame` 顶部 `1px` 镜面高光线、4 列发丝边框统计带 `WorkbenchStatsStrip`（`≤ 820px` 自动 `2×2`）、带生长高光线的 3 步流程条 `WorkbenchStepsStrip`、脉冲 `LiveStatusChip` 与箭头微移 `ArrowActionLink`。
- **升级台账与批量分析图表（`StudioAnalytics.tsx`）**：基于真实台账与批量历史数据构建零依赖立方平滑 SVG `StudioSparkline`、`1.75fr / 1fr` `StudioDualTrendChart` 面积趋势图与 `StudioDistributionBars` 分布条，并全面支持 `prefers-reduced-motion: reduce`。
- **清理死代码与升级结构化页脚**：重构 `DirectoryFooter` 为多栏工作台导航页脚并附低不透明水印字标 `.wb-footer-wordmark`，移除 `DirectoryPrimitives.tsx` 中已退役的无用旧导出。

### 2026-11-24 (restore latest business baseline + calibrated glassmorphism + 4-font typography)

- 基于 `stash@{0}` 完整恢复登录页（`LoginPage.tsx` 与会话门禁）、纯双版本 PDF（移除 XML 上传与核对列）、内嵌定时调度与页内审计的 `BatchJobsPanel` 以及邮件告警设置。
- 加固 `WorkbenchSettingsPanel.tsx` 异步读取/保存/测试邮件的 `try / catch / finally` 与默认关注字段初始化，避免服务异常时停留在“正在读取设置…”。
- 重构亮色光学玻璃拟态系统：通过 `#f1f6fe` 冰蓝径向光晕与 `body::before` 极细冷蓝网格作为折射介质，搭配 46%–82% 校准透光层与镜面内高光边，为登录右卡、上传卡片、双屏对比、KPI 看板、设置分区与详情弹窗提供真实可读的磨砂层次。
- 全站应用「汇文明朝体 + 思源宋体 SC + 思源黑体 SC + Inter」四字体体系、响应式字号/间距 Token（`1160px` 内容柱、`.wb-sheet-pad`、`@media (max-width: 639px)`），并修复 `<main>` `z-10` 与 `.wb-reveal.is-visible` 的层叠/定位陷阱。
