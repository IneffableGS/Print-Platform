# Print-Platform Design System

唯一的前端视觉规范。模式是 **Operate**：瑞智核芯•电子保单核验工作台（打印服务商 PDF × 打印平台 PDF）。

最后更新：2026-11-27。在保留 **Kobra Systems**（微浮雕光影、发丝外环、焦点光晕与留白节奏）与 **Nucleo Glass**（四层光学磨砂、顶部镜面高光、磨砂玻璃图标容器 `GlassIconBadge`）设计准则及冷白纯蓝品牌色板的前提下，全站完成**高通透玻璃拟态升级**，统一接入源自 Uiverse `june7011/kind-donkey-56`（MIT）的高通透水平滑块单选组件 `GlassRadioGroup`，移除登录与账号入口中的「复核人姓名」交互并仅为工号+密码认证，同时为「系统设置 → 告警与推送」提供默认展开的平滑折叠面板。

视觉系统以 `src/index.css` 的冷白与纯蓝 `@theme` 色板为核心（品牌强调色 `#2563eb` / `--color-brand-600`）。页面底采用 `#f2f7fe` 冷白柔光渐变、11.5% 品牌蓝多径向蒙版发丝网格与两处弥散光斑作为光学折射衬底；各层玻璃表面通过大幅降低不透明度（`14%–44%` 主/子/井/按钮、`58%–72%` 高对比弹窗）与 `@supports not (backdrop-filter)` 优雅降级，使底层背景与网格透出，构建轻盈通透的空间层次。

## Design Philosophy

复核人要在一屏里完成登录、上传、双版比对、定位和归档。界面保持明亮、通透、有触感、可长时间无疲劳扫读。

- **冷白纯蓝与克制语义**：冰白底（`#f2f7fe`–`#fbfdff` + 冷蓝柔光网）承担全局折射衬底，纯蓝（`#2563eb`）只承担品牌标记、主按钮、当前步骤、焦点环与链接。
- **中性双端对比原则**：打印服务商与打印平台信息统一使用默认文本色（`ink-900` / `ink-700`）与中性玻璃底色，不以绿/红区分新旧渠道；绿、琥珀、红仅表达通过、警告/印章页、以及真实存在的差异或错误。
- **光学玻璃与微浮雕层级（Kobra Systems × Nucleo Glass）**：玻璃表面摒弃扁平无界面的“贴纸感”，改用四层校准磨砂表面（主面板 / 嵌套子卡 / 凹陷井 / 悬浮导航与弹窗）配合 `rgba(15, 23, 42, 0.065–0.095)` 发丝外环、`inset 0 1px 0 rgba(255, 255, 255, 0.92–0.98)` 顶部镜面高光与多段物理漫反射阴影建立明确景深。
- **磨砂玻璃图标原语**：引入 `GlassIconBadge`（`.wb-glass-icon`），以淡色背光 + 磨砂前景 + 顶部高光渐变 + 轻阴影复刻 Nucleo Glass 的四层光学质感，统一应用于上传卡、区块标题、空态引导、方法论卡片、弹窗页头与视觉元素标签。
- **舒展排版与留白节奏**：全站清除 `< 12px` 极小字号，全面放大正文、元信息、数据值与表格字号并拉宽行高（正文 `15.5px / 1.72`，元信息 `13.5px / 1.62`，表格 `14px / 1.6`），同时适度加宽主内容柱至 `1220px` 并拉大卡片内边距与区块纵向留白，保持专业工作台的信息密度与呼吸感平衡。

## Visual Direction

场景：质检人员在办公室显示器前长时间扫差异。环境光是普通室内光，界面坚持高明度亮色光学玻璃体系，不使用深色控制台，也不引入紫色/紫罗兰色板或 3D/WebGL 装饰特效。

| 测量对象 | 实测 / Token 值 | 工作台用法 |
|---|---|---|
| 页面折射衬底 | `#f2f7fe` 冷白柔光渐变 + 两处品牌色径向光斑 + `80px` 多径向蒙版发丝网格（`color-mix(brand-600 11.5%)`，基准不透明度 `0.28`） | 为全站高通透 `backdrop-filter` 提供清晰的光学折射介质 |
| 正文色 | `#334155`（`ink-700`） / `#475569`（`ink-600`） | 正文段落与次要元信息，对比度满足 WCAG AA ≥ 4.5:1 |
| 强文字 | `#0b1220`（`ink-900`） / `#182235`（`ink-800`） | 标题、当前导航、主业务数据 |
| 输入 / 下拉控件 | `rgba(255, 255, 255, 0.34)` + `blur(10px) saturate(150%)`，高 `42px`，圆角 `10px`，发丝外环 + 轻内凹阴影；`select.wb-input` 采用 `appearance: none` 自定义居中下拉箭头 | `.wb-input`、搜索框、筛选下拉与表单域 |
| 凹陷玻璃井 | `rgba(226,238,255,0.24) → rgba(244,249,255,0.14)` + `blur(10px) saturate(150%)`，圆角 `14px`，轻内凹阴影 + 白色内环 + 发丝外边 | `.wb-glass-well`、工具条、筛选区、设置分区 |
| 强调色 | `#2563eb`（`--color-brand-600`） | 主按钮、当前蓝点、焦点环与交互链接 |
| 焦点环 | `0 0 0 1px #2563eb, 0 0 0 4px color-mix(in srgb, #2563eb 18%, transparent)` | 全局 `:focus-visible` 与 `.wb-input:focus`（Kobra 风格双层清晰焦点环） |
| 主面板玻璃阴影 | `--glass-shadow-panel`：顶部 `1px` 镜面高光 + 白色内边 + `rgba(15,23,42,0.085)` 发丝外环 + 三段轻柔漫反射阴影 | `.glass-panel` / `.dir-sheet` / `.wb-glass-panel` / `.wb-card-lifted` |
| 子卡片玻璃阴影 | `--glass-shadow-card`：顶部 `1px` 镜面高光 + `rgba(15,23,42,0.072)` 发丝外环 + 二段轻阴影；悬停升至 `--glass-shadow-card-hover` | `.glass-subcard` / `.wb-glass-card` / `.wb-card` / `.wb-glass-kpi` |
| 微浮雕按钮阴影 | 主按钮 `--glass-shadow-primary`（内高光 + 顶光晕 + 底部轻压边 + 蓝光漫反射）；次级按钮 `--glass-shadow-button`（高通透 `0.42 → 0.24` 触感） | `.wb-btn-primary`、`.wb-btn-secondary`、`.wb-btn-raised`、`.glass-button` |
| 列表行 | `14–15px / 500`，行高 `1.55`，内边距 `13px 16px`（`.wb-row`）/ `12px 14px`（`.dir-list-row`），圆角 `11–12px` | `.wb-row`、`.dir-list-row` |
| 分段、芯片与折叠 | `.wb-seg`（`rgba(232,241,254,0.28)` + `--glass-blur-xs`，仅用于页码/缩放步进器）；`.wb-chip` 高 `32px`、`rgba(255,255,255,0.28)`；`.wb-collapse-panel` 使用 CSS Grid `0fr → 1fr` 平滑折叠 | 页码/缩放步进器、独立状态芯片、可折叠设置区块 |
| 高通透滑块单选组 | 外框 `rgba(255,255,255,0.24) → rgba(239,246,255,0.12)` + `blur(8px) saturate(145%)`，圆角 `10px`，`rgba(15,23,42,0.07)` 发丝环；底部 `2px` `--color-brand-600` 发光滑条 + 向上渐隐品牌蓝柔光束（`cubic-bezier(0.22, 1.08, 0.36, 1)` 水平位移，克制无邻格碰撞） | `GlassRadioGroup`（`.wb-radio-group` / `.wb-glider`），统一全站全部单选筛选与视图切换组 |
| 数字与指标 | `Inter` `--font-num` `12.5–28px`，`tabular-nums lining-nums` | `.wb-kpi-value`、`.wb-count`、`.wb-num`、`.wb-data`、SVG 图表 |
| 缓动 | `cubic-bezier(.2,.7,.2,1)` / `cubic-bezier(.2,.75,.2,1)` / `cubic-bezier(.22,1,.36,1)` | 显隐过渡、入场滑升、曲线绘制、弹性悬停 |

不带走：居中 540px 作品集窄栏、暗黑控制台主调、紫色/紫罗兰色板、3D 模型或 WebGL/GLSL 着色器特效、底部重度雾化遮罩。

## Color System

全部定义在 `src/index.css` 的 `@theme`。Tailwind 用法是去掉 `--color-` 前缀，例如 `bg-surface-1`、`text-ink-900`、`bg-brand-600`。

### 表面与边框基色

| Token | HEX | 用途 |
|---|---|---|
| `--color-surface-0` | `#ffffff` | 高光基底、激活态芯片与焦点输入框白底 |
| `--color-surface-1` | `#fbfdff` | 浅白基调 |
| `--color-surface-2` | `#f1f5fb` | 代码区底、中性矩阵列头、次级底色 |
| `--color-surface-3` | `#e6eef9` | 进度条轨道、按钮轻悬停底 |
| `--color-border-subtle` | `#e2e9f3` | 表格分隔线与内部分隔 |
| `--color-border-strong` | `#d5e0ef` | 表头下划线、页脚分隔、区块分割线 |

### 文字

| Token | HEX | 用途 |
|---|---|---|
| `--color-ink-900` | `#0b1220` | 标题、当前步骤、主数据 |
| `--color-ink-800` | `#182235` | 接近纯黑的正文强调与业务数值 |
| `--color-ink-700` | `#334155` | 正文与列表说明 |
| `--color-ink-600` | `#475569` | 次要说明、表单占位符（对比度 ≥ 4.5:1） |
| `--color-ink-500` | `#475569` | 与 ink-600 相同，兼容旧类名 |
| `--color-ink-400` | `#5c687a` | 眉标、刻度文字与最弱可读提示 |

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
| `--color-brand-900` | `#1e3a8a` | 少量深色品牌字 |

| 语义 Token | HEX | 软底 | 分隔 | 用途 |
|---|---|---|---|---|
| `--color-success` | `#0a7d32` | `#eef8f2` | `#c5e4d0` | 通过、一致 |
| `--color-warning` | `#9a3412` | `#fbf6ee` | `#ead4b4` | 严重、待复测、印章页（非蓝色） |
| `--color-danger` | `#c42323` | `#fdf2f2` | `#f0c8c8` | 失败、致命、实际比对差异与不一致 |
| `--color-orange-bright` | `#f97316` | — | — | 更新日志「架构调整」分类标题亮橙强调色 |
| `--color-roadmap-ui` | `#0d9488` | — | — | 更新日志「界面与交互」分类标题明亮冷青绿 |
| `--color-roadmap-engine` | `#0ea5e9` | — | — | 更新日志「比对引擎」分类标题明亮天蓝 |
| `--color-roadmap-fix` | `#ef4444` | — | — | 更新日志「Bug 修复」分类标题明亮柔红 |

打印服务商与打印平台信息统一使用中性文本色（`ink-900` / `ink-700`）与中性底色，不以绿/红区分新旧版本。禁止引入紫色/紫罗兰色板、Three.js 3D 物体或 WebGL 特效。

## Glassmorphism Surface System

光学玻璃体系严格基于既有冷白与纯蓝色相，通过**四级磨砂透明度 + 发丝外环 + 顶部镜面内高光 + 多段漫反射阴影**构建清晰、克制、高可读的空间层次。工作台继续保持单层主容器，不使用退役的 `.dir-tray` 双重外框。

- **光学折射底层**：`body` 为 `#f2f7fe` 冷白柔光渐变。`body::before` 是 `80px` 发丝网格，线条为 `color-mix(in srgb, var(--color-brand-600) 11.5%, transparent)`，配合多层径向 `mask-image` 与 `0.28` 基底蒙版产生轻盈的虚实韵律，清晰穿透高通透玻璃。`body::after` 叠加两处品牌色弥散光斑（`filter: blur(100px)`）。`< 640px` 切换 `background-attachment: scroll`，模糊自动降阶以保障流畅度。
- **模糊与圆角 Token**：
  - 模糊：`--glass-blur-xs` `blur(8px) saturate(145%)`、`--glass-blur-sm` `blur(10px) saturate(150%)`、`--glass-blur-md` `blur(14px) saturate(160%)`、`--glass-blur-lg` `blur(20px) saturate(175%)`、`--glass-blur-panel` `blur(18px) saturate(165%)`；`< 640px` 收敛为 `8px / 12px / 16px`；不支持 `backdrop-filter` 时自动降级至 `0.88–0.96` 清晰浅底（`@supports not (backdrop-filter: blur(1px))`）。
  - 圆角：`--radius-sm: 7px`（徽章）、`--radius-md: 10px`（按钮/输入/图标容器）、`--radius-lg: 14px`（子卡片/井）、`--radius-xl: 18px`（主面板）；弹窗为 `20px`，登录卡为 `22px`。
- **四级可复用高通透玻璃表面**：
  1. **Layer 1 主玻璃面板（`.glass-panel` / `.dir-sheet` / `.wb-glass-panel` / `.wb-card-lifted`）**：高通透线性磨砂底 `rgba(255,255,255,0.36) → rgba(240,247,255,0.22)`，`--glass-blur-panel`，圆角 `18px`，阴影 `--glass-shadow-panel`（顶部 `1px` 镜面高光 + `rgba(255,255,255,0.44)` 内边 + `rgba(15,23,42,0.085)` 发丝外环 + 轻盈漫反射阴影）。
  2. **Layer 2 嵌套子卡片与 KPI 瓦片（`.glass-subcard` / `.wb-glass-card` / `.wb-card` / `.wb-glass-kpi` / `.wb-matrix-wrap`）**：高通透磨砂底 `rgba(255,255,255,0.30) → rgba(244,249,255,0.18)`，`--glass-blur-md`，圆角 `14px`，阴影 `--glass-shadow-card`。悬停平滑提亮至 `0.46 → 0.30` 并转为带轻品牌蓝外晕的 `--glass-shadow-card-hover`；拖拽进入（`.is-hot`）呈现 `1.5px` 品牌蓝环与柔光晕。语义 KPI 变体（`-brand` / `-success` / `-warning` / `-danger`）将对应 soft 色温和混入通透磨砂渐变并匹配轻语义发丝环。
  3. **Layer 3 凹陷玻璃井（`.wb-glass-well`）**：冰蓝低不透明度微凹底 `rgba(226,238,255,0.24) → rgba(244,249,255,0.14)`，`--glass-blur-sm`，圆角 `14px`，阴影 `--glass-shadow-well`（顶部 `1px` 轻内凹影 + 白色内环 + `rgba(15,23,42,0.065)` 发丝边），与抬起的子卡片形成通透的凹凸节奏。
  4. **Layer 4 悬浮导航、弹窗与登录卡**：
     - 顶部悬浮导航 `.wb-glass-nav`：静息 `rgba(255,255,255,0.44) → rgba(240,247,255,0.28)`，滚动 `.is-scrolled` 适度提实至 `0.66 → 0.50` 以防止滚入内容穿透干扰标题文字，`--glass-blur-lg`，阴影 `--glass-shadow-nav`。
     - 弹窗与悬浮菜单 `.wb-glass-modal`（含 `AuditLogsModal`、台账详情弹窗、账号下拉菜单、快捷白名单浮层）：清晰磨砂底 `rgba(255,255,255,0.72) → rgba(242,248,255,0.58)`，圆角 `20px`，阴影 `--glass-shadow-lg`；背景遮罩 `.wb-glass-backdrop` 为 `blur(12px) saturate(150%)`。
     - 登录卡 `.wb-login-card`：`rgba(255,255,255,0.34) → rgba(240,247,255,0.20)`，`blur(26px) saturate(175%)`，圆角 `22px`，发丝外环 + 顶部镜面高光 + 轻柔漫反射阴影，保留全屏壁纸清晰透景感。
     - 首屏扇形卡 `.wb-collage-card`：`rgba(255,255,255,0.44) → rgba(238,245,255,0.26)`，`blur(18px) saturate(175%)`，圆角 `16px`，内页为 `surface-0/36` `backdrop-blur-md` 磨砂纸面；悬停升至 `0.58 → 0.36` 转正上移并浮出高对比 `.wb-collage-caption`。
- **Nucleo 风格磨砂玻璃图标容器（`GlassIconBadge` / `.wb-glass-icon`）**：
  - 尺寸：`sm`（`30px`，圆角 `9px`）、`md`（`36px`，圆角 `10px`）、`lg`（`44px`，圆角 `12px`）。
  - 语义变体：`-brand` / `-success` / `-warning` / `-danger` / `-neutral`。
  - 光学结构：微渐变磨砂底 + `blur(10px) saturate(170%)` + `::before` 顶部向下渐隐白光高光层 + 顶部 `1px` 镜面亮边与底部轻压边 + 发丝语义外环。
- **顶部边缘氛围（`DirectoryEdgeScrims`）**：仅保留顶部 `h-14`（移动端 `h-8`）轻柔渐隐衬垫（`backdrop-blur-[1.5px]`），移除旧版底部 `128px` 重度雾化遮罩，确保页面底部卡片与操作按钮始终清晰锐利。

## Typography

整体排版定位：**人文编辑气质与金融级理性克制并存**。全站统一采用「**汇文明朝体 + Adobe Jenson Pro + 源云明体 + 思源黑体 + Inter + Geist Mono**」六字体协同体系，并将全站可读字号底线严格锁定在 `12px`（彻底清零 `9px / 10px / 11px` 极小字号），全面放大正文、次要元信息与表格行高。

### 六字体角色分工与边界

| 字体 | 核心定位与适用场景 | 对应 Token / 类名 | 严格约束与禁用范围 |
|---|---|---|---|
| **汇文明朝体 (`Huiwen-mincho`)** | 品牌视觉表达与文化质感主标题：Hero 品牌展示名、登录页主品牌标题、页脚品牌名 | `--font-display` / `.wb-display` | `font-weight: 400; font-synthesis: none`，禁止合成假粗体；严禁用于导航、按钮、正文、表单或表格 |
| **Adobe Jenson Pro**（未本机安装时由 **`EB Garamond`** 无缝承接） | 英文衬线标题、品牌标语、双语卡片眉标与重点编辑展示（如 `01 · Stack`、`01 · Baseline PDF`、`or`、更新日志 L1 日期） | `--font-serif-en` / `.wb-serif-en`、`.wb-tagline`、`.wb-filetree-date`；并置于 `--font-display` 与 `--font-serif` 首位 | 仅用于英文标题、标语、更新日志日期及克制强调，不用于表格数据、KPI 数值或常规控件 |
| **源云明体 (`GenWanMin2`)** | 全站中文标题与重点文字：页面主标题（`h2`）、子分区与弹窗标题（`h3`）、重点强调语句、更新日志 L2 分类标题 | `--font-serif` / `.wb-title`、`.wb-subtitle`、`.wb-emphasis`、`.wb-filetree-category` | 与正文黑体形成明确温润的衬线层级锚点；不铺设到常规按钮、输入框或长段说明 |
| **思源黑体 (`Source Han Sans SC` / `Noto Sans SC`)** | 中文界面、正文段落、顶部导航、卡片常规标题、表单控件、表格内容及次要元信息 | `--font-sans` / `.wb-body`、`.wb-card-title`、`.wb-meta`、全局 `body` | 排在 `Inter` 之后作为全站中文主力阅读字，优先保障长时间高密度审阅的可读性与低视觉疲劳 |
| **Inter** | 英文正文、数字、核心 KPI 指标、百分比、图表刻度、保单号、日期时间及核对值 | `--font-num` / `.wb-kpi-value`、`.wb-num`、`.wb-data`、`.wb-count`、`.wb-matrix-value`；并置于 `--font-sans` 首位 | 全局启用 `tabular-nums lining-nums` 及 `"tnum" 1, "cv05" 1, "cv11" 1` |
| **Geist Mono** | 代码块、字段路径/XPath、任务与记录 ID、SHA256 哈希、对象存储前缀、规则/执行版本号、系统状态徽章与实时轮询芯片 | `--font-mono` / `.wb-mono`、`.wb-code`、`.wb-eyebrow`、`.wb-badge`、`.wb-chip-live`、`.wb-matrix-xpath`、`.wb-kbd` | 排在思源黑体之前使徽章/状态条中的代码、编号与数值呈现精致等宽质感；不用于大号 KPI 数值 |

### 字号、字重、行高与字间距规范（2026-11-26 升级后）

| 角色 / 类名 | 桌面端 (`≥ 640px`) | 平板 / 移动端 (`≤ 820px` / `< 640px`) | 字重 | 行高 | 字间距 | 字体与用途 |
|---|---|---|---|---|---|---|
| `.wb-display` | `2.25rem` (36px) | `1.75rem` (28px) `< 640px` | `400` | `1.2` | `0.025em` | Adobe Jenson Pro + 汇文明朝体；Hero 品牌展示名（登录页 `28–31px`、页脚 `21px`） |
| `.wb-tagline` | `1rem` (16px) | `0.9375rem` (15px) `< 640px` | `400` | `1.6` | `0.02em` | Adobe Jenson Pro + 源云明体；品牌标语与编辑副题 |
| `.wb-serif-en` | 随上下文 (`14–16px`) | 随上下文 | `500` | 继承 | `0.015em` | Adobe Jenson Pro；双语眉标（`Baseline PDF` / `Stack`）与登录分隔 `or` |
| `.wb-kpi-value` | `1.75rem` (28px) | `1.5rem` (24px) `≤ 820px` / `1.375rem` (22px) `< 640px` | `600` | `1.15` | `-0.028em` | Inter (`--font-num`)；KPI 卡片主数值（等宽数字） |
| `.wb-title` | `1.5rem` (24px) | `1.25rem` (20px) `< 640px` | `600` | `1.38` | `0.015em` | Adobe Jenson Pro + 源云明体；页面与主要分区标题（`h2`，`text-wrap: balance`） |
| `.wb-subtitle` | `1.125rem` (18px) | `1.0625rem` (17px) `< 640px` | `600` | `1.48` | `0.012em` | Adobe Jenson Pro + 源云明体；子区块、弹窗与面板标题（`h3`） |
| `.wb-emphasis` | 随上下文 | 随上下文 | `500` | 继承 | `0.015em` | Adobe Jenson Pro + 源云明体；行内中文重点强调词句 |
| `.wb-card-title` | `1rem` (16px) | `0.9375rem` (15px) `< 640px` | `600` | `1.5` | `-0.008em` | Inter + 思源黑体；卡片、控件组与清单分组标题 |
| `.wb-body` / `body` | `0.96875rem` (15.5px) | `0.9375rem` (15px) `< 640px` | `400` | `1.72` | `0.005em` | Inter + 思源黑体；正文段落与引导说明 |
| `--text-control` | `0.875rem` (14px) | `0.875rem` (14px) | `500` | `1` / `1.6` | `normal` | Inter + 思源黑体；按钮、输入框、分段控件、表格正文 |
| `.wb-meta` | `0.84375rem` (13.5px) | `0.8125rem` (13px) `< 640px` | `400` | `1.62` | `0.008em` | Inter + 思源黑体；次要说明、KPI 标签、表单提示（表头 `13px / 600`） |
| `.wb-data` | `0.875rem` (14px) | `0.84375rem` (13.5px) `< 640px` | `500` | `1.58` | `-0.006em` | Inter (`--font-num`)；保单号、日期时间、核对值与常规业务数据 |
| `.wb-mono` | `0.8125rem` (13px) | `0.8125rem` (13px) | `400` | `1.6` | `-0.01em` | Geist Mono；任务 ID、记录 UUID、SHA256 哈希、对象存储前缀、版本号与技术标识 |
| `.wb-eyebrow` | `0.78125rem` (12.5px) | `0.78125rem` (12.5px) | `500` | `1.4` | `0.05em` | Geist Mono；页脚分组标、排行序号与技术眉标 |
| `.wb-badge` / `.wb-chip-live` | `0.75rem` (12px) | `0.75rem` (12px) | `500` | `1.4` | `-0.005em` | Geist Mono + 思源黑体；状态徽章与实时轮询芯片（全站最小可读底线 `12px`） |
| `.wb-count` | `0.78125rem` (12.5px) | `0.78125rem` (12.5px) | `500` | `1.4` | `normal` | Inter (`--font-num`)；轻量计数与图表刻度 |

### 中英文混排与字体加载规则

1. **西文优先栈序**：拉丁字体始终置于中文字体之前（`Adobe Jenson Pro` → `汇文明朝体 / 源云明体`；`Inter` → `思源黑体`；`Geist Mono` → `思源黑体`）。
2. **Preconnect 与异步分片加载（`display=swap`）**：`index.html` 预连接 Google Fonts、jsDelivr 与 ZeoSeven FontsAPI，加载 `Inter`、`Noto Sans SC`、`Geist Mono`、`EB Garamond`、`Noto Serif SC`、`汇文明朝体` 与 `源云明体` WOFF2 分片；本机优先匹配 `"Adobe Jenson Pro"`。
3. **抗锯齿渲染**：`html` 开启 `-webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale`；`body` 开启 `font-kerning: normal; text-rendering: optimizeLegibility; font-feature-settings: "cv05" 1, "cv11" 1`。

## Spacing System & Layout

| Token / 位置 | 桌面端 (`≥ 1024px`) | 平板 (`640–1023px`) | 移动端 (`< 640px`) | 用途 |
|---|---|---|---|---|
| `--layout-max-w` | `1220px` | `100%` | `100%` | 主内容柱最大宽度 |
| `--space-section` | `3.5rem` (56px) | `3.5rem` (56px) | `2.5rem` (40px) | 区块纵向间距（`space-y-11 sm:space-y-14`） |
| `--space-block` | `1.75rem` (28px) | `1.75rem` (28px) | `1.375rem` (22px) | 区块内子模块间距 |
| `--space-card-pad` | `1.5rem` (24px) | `1.25rem` (20px) | `1.125rem` (18px) | 标准卡片内边距 |
| `--space-sheet-pad` (`.wb-sheet-pad`) | `2rem` (32px) | `1.5rem` (24px) | `1.125rem` (18px) | `.dir-sheet` / `.glass-panel` 统一业务内边距 |
| `<main>` 外边距 | `px-10 pt-36 pb-28` | `px-8 pt-36 pb-28` | `px-4 pt-32 pb-28` | 适配悬浮顶导航、账号芯片与页脚呼吸 |
| `.wb-glass-kpi` | `20px 22px` | `20px 22px` | `16px` | 指标卡片内部留白 |
| `.wb-table` / `.wb-matrix` | `15px 18px` / `16px 18px` | `15px 18px` | `12px 14px`（table） | 表格与核心字段矩阵单元格内边距 |

布局约定：
- **顶部导航（5 项主导航）**：`DirectoryFloatingPillNav` 居中悬浮于 `z-40` 顶栏（桌面 `top-14`，移动端 `top-4`），呈现 5 个核心入口：`对比验证`（`/`）、`批量任务`（`/batch-jobs`）、`验收台账`（`/verification-records`，含 `/analytics` 自动展开深度分析与 `/contracts` 自动切入归档文件视图兼容别名）、`系统设置`（`/settings`）、`更新日志`（`/roadmap`）；`实施指南`（`/guides`）通过页脚快捷进入。桌面端导航项高 `40px`、`14px`、圆角 `11px`；移动端（`< 640px`）自动切换 5 列等分网格（`grid-cols-5`，高 `36px`、`12px`），确保在 `390px` 视口内 5 项全部完整可见、零裁切。
- **路由切换回顶与防遮挡**：通过 SPA `go()` 切换路由时自动滚动至顶部（`window.scrollTo({ top: 0, behavior: 'auto' })`），确保新视图立刻完整呈现且账号芯片处于顶部初始态。`ScrollReveal` 采用 `threshold: 0` + `120px` 预加载视口边界 + 首屏立显判断与 `360ms` 安全兜底，彻底杜绝超高容器在切换路由时停留在透明态。
- **双屏 PDF 契约不变**：双屏 PDF 在内容柱内横向滚动，画布缩放与坐标公式保持不变。

## Component Design

### 壳层与页脚（`DirectoryPrimitives.tsx`、`OperatorIdentityBar.tsx`、`App.tsx`）
- **品牌锁区 `.wb-brand-lockup`**：瑞众保险 Logo（桌面 `86px`、移动 `74px`，负边距补偿透明留白）+ 桌面端 `32px` 竖线分隔 + `.wb-line-mask` 滑升入场的汇文明朝体 `.wb-display`「瑞智核芯•电子保单核验」。
- **账号入口 `OperatorIdentityBar`**：固定在顶栏右侧，高 `44px` 的高通透磨砂胶囊 `.wb-account-chip`（渐变纯蓝用户圆标 + 当前登录工号/账号 + 下拉箭头）。点击展开 `w-[316px] sm:w-[336px]` 的 `.wb-glass-modal` 账号菜单（展示当前登录工号、角色标签、按需录入访问口令、退出登录；不再采集或编辑「复核人姓名」）。滚动超过阈值（桌面 `44px`、移动端 `20px`）时以 `280ms` 淡出上移（`.is-away`，且菜单展开态不触发隐藏），防止移动端滚动时遮挡正文内容。
- **首屏 5 卡扇形状态览 `DirectoryCollage`**：卡片宽度 `228px`，容器高 `214px`（移动端 `154px`、`--scale: 0.56` 防左右裁切），内层为 `surface-0/36` `backdrop-blur-md` 磨砂纸面、`p-3` 内边距、`14px` 标题、`12.5px / 18px` 双行快照事实与 `3px` 进度条；鼠标移入或键盘聚焦即时浮出 `.wb-collage-caption` 目的地提示。
- **3 步编号流程条 `WorkbenchStepsStrip`**：`gap: 24px`，顶部 `1.5px` 蓝色渐变高光线延展至 `62%`，步骤序号采用高通透浅蓝发丝编号胶囊（`bg-brand-50/48`）配 `16px` 标题与 `1.68` 行高说明。
- **数据源上传 `ThreeWayUploadPanel`**：单层 `.glass-panel`（`wb-sheet-pad space-y-7`），内含两列 `.glass-subcard.wb-glass-kpi`（`min-h-[188px]`、`gap-6`），每列左侧配 `GlassIconBadge`（`sm`，未传 `neutral` / 已传 `brand`）、双语眉标（`01 · Baseline PDF` / `02 · Candidate PDF`）、`h-2` 高通透玻璃进度条 `.wb-upload-track`（`rgba(226,238,255,0.34)`）与 `min-h-[44px]` 触感玻璃上传按钮 `.wb-drop`（保留绝对定位 `<input type="file">` 遮罩）。
- **多栏页脚 `DirectoryFooter`**：`mt-20 sm:mt-24 pt-10 pb-6`，`gap-10`，左侧 `21px` 汇文明朝体品牌名与 `1.72` 行高简介，右侧 3 列提供工作台模块、配置与文档（含「实施指南」入口）及核验体系摘要。

### 登录页 `LoginPage.tsx`（`.wb-login-stage` + `.wb-login-topbar` + `.wb-login-card`）
- 默认入口 `/login`，全屏瑞众山水主题壁纸叠加轻柔冰蓝透景面纱（`::before`，降不透明度以凸显背景山水纹理）；顶栏右侧仅保留 `Contact support`（`.wb-btn-secondary`）与 `.wb-glass-modal` 技术支持浮层。
- 居中高通透磨砂登录卡 `.wb-login-card`：最大宽度 `448px`，圆角 `22px`，内边距 `p-7 sm:p-9`，模块间距 `space-y-6`，`480ms / 40ms delay` 轻快入场；标题 `28–31px` 汇文明朝体，通栏 `48px`（`h-12`）微浮雕玻璃按钮「统一认证平台登录」、正体 `or` 分割线、**仅保留「工号」与「密码」**两个 `h-12` 磨砂输入框及 `h-12` 品牌蓝主登录按钮（不展示「复核人姓名」输入项，且登录认证请求与后端 API 契约保持 100% 兼容）。

### 对比展示、逐页要素与双版本核心字段矩阵（`RealPdfDualViewer.tsx`、`PageElementsInspector.tsx`、`QuickExemptControl.tsx`）
- **双屏工具栏与页码索引**：工具栏仅在翻页与缩放步进器保留 `.wb-seg`，并将「视图模式切换」、「画布叠加对比模式（含受支持状态控制的差异热力图禁用项）」与「页码状态筛选」全部升级为 `GlassRadioGroup`（支持 `tall` 40px 等高布局与禁用项样式）；逐页章节索引卡升级至 `surface-0/36–54` 与语义 `/56` 高通透玻璃瓦片。
- **逐页要素检查器 `PageElementsInspector`**：顶部要素分类切换升级为 `GlassRadioGroup`，表格容器、差异卡与 AI 建议区均切入 `/32–/56` 高通透玻璃底，继续复用 `.wb-badge`、`GlassIconBadge` 与 `.wb-table`。
- **双版本 4 列核心字段矩阵 `.wb-matrix`**：表头 `rgba(226,238,255,0.28)` 高通透玻璃底，单元格内边距 `16px 18px`，行高 `1.62`；右侧集成 `QuickExemptControl`（`.wb-glass-modal` `w-[340px]` 白名单配置浮层，规则类型切换升级为通栏 `fullWidth` `GlassRadioGroup`）。

### 验收台账、批量任务、审计弹窗、设置、实施指南与更新日志
- **验收台账（`VerificationRecordsPanel.tsx` + `AcceptanceAnalyticsSection.tsx` + `GlassRadioGroup.tsx`）**：
  - 标题配 `GlassIconBadge`（`md`）；4 张顶层放行 KPI 卡采用 `grid-cols-1 sm:grid-cols-2 lg:grid-cols-4`（移动端单列防窄屏标题纵折）与 `gap-4 sm:gap-5`；双轨健康摘要条配 `h-2` 进度条与 `13px` 可读指标；展开后的双轨拆解卡采用 `flex items-start justify-between` 防长副题挤换行，Top 8 缺陷排行与每日新增致命芯片全部升至 `12px` 以上。
  - 页内全部 7 处单选切换与筛选组（去重口径、时间范围、台账/回收站、来源轨道、风险等级、结论筛选、主工作区切换）统一采用高通透横向玻璃滑块单选组 `GlassRadioGroup`（源自 Uiverse `june7011/kind-donkey-56` MIT 适配：保留原生 `<input type="radio">` 键盘可访问语义，极高通透 `12%–24%` 玻璃底让网格背景清晰透出，选中态通过 `ResizeObserver` 动态对齐真实项宽并以 `cubic-bezier(0.22, 1.08, 0.36, 1)` 水平平滑滑动底部 `2px` 品牌蓝发光细条与上扬柔光束）。
  - 主工作区「核验明细」与「归档文件」行距与表头全面放宽，详情弹窗与放大灯箱采用 `rounded-[20px]` `.wb-glass-modal` 及 `px-6 sm:px-7 py-5` / `p-6 sm:p-7` 宽裕留白。
- **批量任务（`BatchJobsPanel.tsx` + `StudioAnalytics.tsx`）**：4 枚带 `StudioSparkline` 的高通透语义玻璃 KPI 瓦片 + `1.75fr / 1fr` 趋势与状态分布图（`p-5 sm:p-6`，批次任务层移除易与定时规则混淆的「等待」文案，统一展示为 `执行中`；单批次内部合同队列展示为 `排队中`）+ 定时调度与执行底座信息井（展示定时状态、下次自动触发时间徽章 `下次自动触发 · 今日/明日 HH:MM（到点生成任务）`、主库方言徽章 `MySQL`/`SQLite` 与 `独立子进程池` 并发/超时隔离徽章）+ `GlassRadioGroup` 任务状态筛选组及自定义居中 `<select class="wb-input">` + 高通透任务与合同明细卡片列表（`.wb-glass-card` / `bg-surface-0/30–44`）。
- **操作审计弹窗（`AuditLogsModal.tsx`）**：`z-50` 高通透 `.wb-glass-modal`，页头采用 `GlassIconBadge` + 固定右侧按钮组防移动端关闭按钮折行，筛选区接入 `GlassRadioGroup` 操作类型单选组。
- **系统设置（`WorkbenchSettingsPanel.tsx`）**：四大高通透 `.wb-glass-well` 分区统一 `p-5 sm:p-6`；定时调度开关、旧合同来源模式、忽略规则类型及告警开关均接入 `GlassRadioGroup`；「容差与忽略白名单」标题附 `GlassIconBadge`。「告警与推送」区块头部支持原生 `<button aria-expanded aria-controls="settings-alerts-panel">` 点击折叠/展开（默认展开），收起时保留 `Bell` 玻璃图标徽标、标题说明、自动告警状态、收件人数及最近发送状态徽章，内容区通过 `.wb-collapse-panel` 实现流畅的 CSS Grid 行高与透明度过渡（`240ms cubic-bezier(.22,1,.36,1)`）。
- **实施指南（`MethodologyGuide.tsx`）**：4 列 `.wb-feature-card` 与正误对比卡（`bg-danger-soft/52`、`bg-success-soft/52` + `backdrop-blur-md`）及三阶段上线路线图均统一高通透玻璃材质与 `1.72` 行高。
- **更新日志（`RoadmapPanel.tsx` + `RoadmapFileTree.tsx`）**：维持纯粹透明无玻璃态只读目录树定位，顶栏切换升级为 `GlassRadioGroup`（默认 `已交付变更` | `后续待办提醒`），继续隐藏代码片段、接口路径与技术标识符，同步保持舒展字阶与行距（L1 日期 `24px`、L2 类别 `18px`、L3 标题 `16px`、摘要 `15px / 1.72`、L4 细分 `14.5px / 1.7`、L5 `13.5px / 1.65`，节点间距 `--wb-tree-row-gap: 18px`）。

### 通用控件与数据可视化
- **按钮 `.wb-btn-*`**：高 `38px`，圆角 `10px`，`14px / 500`，`gap: 7px`。主按钮使用品牌蓝微浮雕 `--glass-shadow-primary`；次级 `.wb-btn-secondary` / `.wb-btn-raised` 使用磨砂触感 `--glass-shadow-button`；危险按钮增加轻内高光与微浮雕质感。
- **输入框与下拉 `.wb-input`**：高 `42px`，圆角 `10px`，发丝外环 + 轻内凹影；`select.wb-input` 使用 `appearance: none` + 内嵌 SVG 箭头确保全平台文字垂直居中。
- **分段、芯片与高通透滑块单选组 `.wb-seg` / `.wb-chip` / `.wb-radio-group`**：常规分段轨道 `.wb-seg` 为 `p-1`、圆角 `11px`；独立芯片带磨砂底与发丝边；高通透滑块单选组 `GlassRadioGroup`（`.wb-radio-group`）采用 `padding: 3px 4px`、圆角 `10px`、`rgba(255,255,255,0.24→0.12)` 极高通透玻璃底、`blur(8px) saturate(145%)`、未选 `ink-600` / 悬停 `ink-900` / 选中 `brand-700 (600)`、键盘 `:focus-visible` 复用 `--wb-focus`，底部 `.wb-glider` 以 `translate3d` 水平弹性滑动呈现 `2px` `--color-brand-600` 发光条与向上渐隐柔光束（`< 640px` 收敛为 `30px` 高、`13px` 字号并支持单行无滚动条平滑横滑，`prefers-reduced-motion: reduce` 关闭位移动画）。
- **徽章 `.wb-badge` / `.wb-chip-live`**：最小高度 `24px`，圆角 `7px`，`12px / 500`，带顶部 `1px` 内高光与语义发丝边。
- **动效与无障碍**：`ScrollReveal`、`wb-enter-*`（入场收敛至 `320–480ms` 更轻快）、`wb-svg-draw`、`wb-bar-fill`、`wb-ring-draw`；`@media (prefers-reduced-motion: reduce)` 强制直达终态并关闭所有位移过渡。

## Responsive Design

| 宽度 | 行为 |
|---|---|
| `< 640px` | 移动端缩阶排版（`.wb-display` 28px、`.wb-kpi-value` 22px、`.wb-title` 20px、`.wb-body` 15px、最小可读 `12px`）与收敛间距（`--space-section` 40px、`--space-sheet-pad` 18px、`.wb-glass-kpi` 16px、表格 `12px 14px`）；顶导航切换 5 列等分网格（`grid-cols-5`）实现 `390px` 零裁切；扇形卡缩至 `--scale: 0.56` 防左右溢出；验收台账 4 枚 KPI 切换单列防窄屏纵折；账号芯片滚动 `20px` 即淡出防遮挡；模糊降阶为 `8 / 12 / 16px` |
| `≤ 820px` | `.wb-kpi-value` 收敛至 `24px`，`.wb-steps-strip` 折叠为单列，`StudioDualTrendChart` 高度收敛至 `140px`，页脚链接网格切换 2 列且保持 `0px` 横向溢出 |
| `640px–1023px` | `.wb-sheet-pad` 自动收敛至 `24px`，`.wb-card-pad` 收敛至 `20px`；验收台账 KPI 为 2×2 网格 |
| `≥ 1024px` | 上传区 2 列；内容柱 `max-w-[1220px]`；`.wb-sheet-pad` `32px`；KPI 4 列；图表行 `1.75fr / 1fr` 并排 |
| 任意宽度 | 悬浮 pill 顶导航保留；双屏 PDF 在 sheet 内横向滚动 |

## Implementation Guidelines

| 规范 | 代码 |
|---|---|
| Token 与玻璃/排版样式 | `src/index.css` `@theme` 与 `:root`（`--font-*`、`--text-*`、`--space-*`、`--layout-max-w`、`--radius-*`、`--glass-*`、`--wb-focus`、`--ease-*`） |
| 字体 | `index.html`（Google Fonts `Inter` / `Noto Sans SC` / `Geist Mono` / `EB Garamond` / `Noto Serif SC` + jsDelivr `汇文明朝体` + ZeoSeven FontsAPI `源云明体`；本机优先匹配 `Adobe Jenson Pro`） |
| 壳层与原语 | `src/App.tsx` + `src/components/DirectoryPrimitives.tsx`（含 `GlassIconBadge`、`ScrollReveal`、`DirectoryEdgeScrims`、`DirectoryFloatingPillNav`、`DirectoryCollage`、`WorkbenchStepsStrip`、`DirectoryFooter`）+ `src/components/OperatorIdentityBar.tsx` + `src/components/ErrorBoundary.tsx` |
| 图表组件 | `src/components/StudioAnalytics.tsx`（`StudioSparkline` / `StudioDualTrendChart` / `StudioDistributionBars`） |
| 核验与上传 | `src/components/ThreeWayUploadPanel.tsx` + `src/components/RealPdfDualViewer.tsx` + `src/components/PageElementsInspector.tsx` + `src/components/QuickExemptControl.tsx` |
| 台账、批量、设置与文档 | `src/components/VerificationRecordsPanel.tsx` + `src/components/AcceptanceAnalyticsSection.tsx` + `src/components/GlassRadioGroup.tsx` + `src/components/BatchJobsPanel.tsx` + `src/components/WorkbenchSettingsPanel.tsx` + `src/components/AuditLogsModal.tsx` + `src/components/LoginPage.tsx` + `src/components/MethodologyGuide.tsx` + `src/components/RoadmapPanel.tsx` + `src/components/RoadmapFileTree.tsx` |
| 玻璃与图标类 | `.glass-panel` `.glass-subcard` `.glass-button` `.wb-glass-icon` `.wb-glass-icon-{sm,md,lg}` `.wb-glass-icon-{brand,success,warning,danger,neutral}` `.wb-glass-card` `.wb-feature-card` `.wb-glass-panel` `.wb-glass-nav` `.wb-glass-kpi` `.wb-glass-well` `.wb-glass-backdrop` `.wb-glass-modal` `.wb-account-chip` `.wb-chip-live` `.wb-arrow-link` `.wb-reveal` `.wb-svg-draw` `.wb-bar-fill` `.wb-enter-*` |
| 字体类 | `.wb-display` `.wb-tagline` `.wb-serif-en` `.wb-title` `.wb-subtitle` `.wb-emphasis` `.wb-card-title` `.wb-body` `.wb-meta` `.wb-eyebrow` `.wb-kpi-value` `.wb-num` `.wb-data` `.wb-mono` `.wb-count` `.wb-brand-lockup` `.wb-brand-logo` |
| 控件类 | `.wb-card` `.wb-btn-*` `.wb-chip` `.wb-chip-active` `.wb-seg` `.wb-radio-group` `.wb-radio-group-full` `.wb-radio-group-tall` `.wb-radio-input` `.wb-radio-label` `.wb-glider-track` `.wb-glider` `.wb-collapse-panel` `.wb-collapse-inner` `.wb-input` `.wb-input-error` `.wb-badge*` `.wb-code` `.wb-table` `.wb-matrix` `.wb-drop` `.wb-filetree*` |

以下交互与功能契约不可破坏：
- `pdfBrowser` / `RealPdfDualViewer` 的画布尺寸与缩放公式
- `ThreeWayUploadPanel` 里文件输入的绝对定位遮罩
- `ContractViewer` 的 `transform: scale(...)`
- 点击差异框或明细后定位到对应页码并选中诊断项
- 详情弹窗的 `z-50` 层次（高于 `z-30` scrim 与 `z-40` 导航）与放大灯箱的 `z-[60]` 层次

## Change Log

### 2026-11-27 (Batch Job Status Clarity, Next Scheduled Trigger Badge & Read-Only PDF Storage)

- **批量任务状态语义澄清与下次触发提示（`src/components/BatchJobsPanel.tsx`、`src/types/batch.ts`）**：
  - 批次任务层移除「等待」文案（分布图由 `执行中 / 等待` 收敛为 `执行中`，批次徽章统一映射为 `执行中`），消除“定时未到点会预生成等待任务”的误解；单批次内部并发队列中的待执行合同统一表述为 `排队中`。
  - 在「定时调度与执行底座」`.wb-glass-well` 新增 `.wb-badge-brand` 下次触发时间展示（`下次自动触发 · 今日/明日 HH:MM（到点生成任务）`），并优化空列表引导说明。
- **批量比对源 PDF 原位只读与 `/pdf-verify` 结果输出**：批量任务不再移动或删除 Linux 本地与青云对象存储中的源 PDF，比对结果仅以 JSON 写入青云 `pdf-verify/{yyyy}/{mm}/{dd}/{policyNo}/result.json`（失败写 `error.json`），并在后续跑批时自动跳过未变更的已核对合同。

### 2026-11-27 (Global High-Transparency Glassmorphism Upgrade, Login Simplification & Collapsible Alerts)

- **全站高通透玻璃拟态系统重构（`src/index.css` 及全部业务页面/组件）**：
  - 大幅降低四级光学玻璃表面不透明度：主面板 `0.36→0.22`、嵌套子卡片/KPI `0.30→0.18`（悬停 `0.46→0.30`）、凹陷玻璃井 `0.24→0.14`、玻璃按钮 `0.42→0.24`、悬浮顶导航 `0.44→0.28`（滚动态 `0.66→0.50`）、高清晰弹窗 `0.72→0.58`、登录卡 `0.34→0.20`、输入框 `0.34`、首屏扇形卡 `0.44→0.26`；背景网格提升至 `11.5%` / `0.28` 蒙版并增加 `@supports not (backdrop-filter)` 优雅降级。
  - 全面清理各业务组件内残留的 `bg-surface-0/65–95` 实色/高不透明遮挡块，统一为 `/24–/56` 通透磨砂玻璃与轻语义高光（保留 PDF 双屏 `<canvas>` 与放大灯箱图像画布的清晰衬底边界）。
- **全站统一 `GlassRadioGroup` 覆盖（`src/components/GlassRadioGroup.tsx` + 各工作区）**：
  - 扩展 `GlassRadioGroup` 支持 `disabled` 单项、通栏 `fullWidth` 与高条 `tall`（`40px`）模式；保留 Uiverse `june7011/kind-donkey-56` MIT 许可证署名与水平品牌蓝发光 `.wb-glider`。
  - 在「批量任务」（状态筛选）、「对比验证 → 双屏比对/要素检查/快速豁免」（视图切换、画布模式、页码筛选、要素分类、白名单类型）、「操作审计弹窗」（操作类型筛选）、「系统设置」（定时开关、旧合同来源、忽略规则类型、自动告警/STARTTLS）、「更新日志」（已交付变更/后续待办提醒）全量接入 `GlassRadioGroup`；仅保留翻页器与缩放步进器使用 `.wb-seg`。
- **登录页面及顶部账号简化（`src/components/LoginPage.tsx`、`src/components/OperatorIdentityBar.tsx`、`src/utils/api.ts`、`src/App.tsx`）**：
  - 去除登录及账号下拉中的「复核人姓名」输入与依赖，登录保留「工号」与「密码」两个字段，严格保持后端认证 API 契约不变。
- **「系统设置 → 告警与推送」平滑折叠交互（`src/components/WorkbenchSettingsPanel.tsx`、`src/index.css`）**：
  - 默认保持展开，支持点击标题区一键折叠/展开（通过 `.wb-collapse-panel` CSS Grid `0fr → 1fr` 过渡且适配 `prefers-reduced-motion`）；收起态持续呈现 `Bell` 玻璃图标徽标、功能说明与自动告警/收件人/最近发送状态徽章，内部原有 SMTP 与测试邮件能力全部完整保留。

### 2026-11-27 (High-Transparency Glassmorphism Glider Radio Group on Acceptance Ledger)

- **新增高通透横向玻璃滑块单选组件（`src/components/GlassRadioGroup.tsx`、`src/index.css`）**：
  - 基于 Uiverse `june7011/kind-donkey-56`（MIT License, Copyright Smit-Prajapati & june7011）重构为单行水平排布的高通透玻璃拟态单选组（`.wb-radio-group`），保留完整许可证署名注释与原生 `<input type="radio">` 语义及键盘方向键/焦点环（`--wb-focus`）可访问性。
  - 彻底移除原版硬编码紫色 `#9f3dff` 与纵向排布，改用工作台 `--color-brand-600`（`#2563eb`）/ `--color-brand-700`（`#1d4ed8`）品牌蓝体系；容器采用 `rgba(255,255,255,0.24→0.12)` 极高通透磨砂底、`blur(8px) saturate(145%)`、`rgba(15,23,42,0.07)` 细腻发丝环与顶部内高光，使底层冰白蓝网格清晰透现。
  - `.wb-glider` 由纵向 `translateY` 改造为水平 `translate3d`（结合 CSS `--wb-radio-count` / `--wb-radio-index` 等分兜底与 `ResizeObserver` 动态实测选中标签宽度/偏移，天然支持任意数量与不等宽文案选项），呈现底部 `2px` 品牌蓝渐变发光滑条与向上渐隐柔光束，保留 `cubic-bezier(0.37, 1.95, 0.67, 1)` 灵动过渡并兼容 `prefers-reduced-motion: reduce` 与窄屏单行自适应。
- **统一升级验收台账页内单选筛选与切换控件（`src/components/VerificationRecordsPanel.tsx`）**：将去重口径、时间范围、台账/回收站、来源轨道、风险等级、结论筛选及主工作区（核验明细/归档文件）共 7 处单选分段条统一替换为 `GlassRadioGroup`，消除同栏混用两套单选样式的割裂感，原有筛选联动与业务逻辑完全不变。

### 2026-11-27 (Batch Runtime Badges & Roadmap Follow-up Reminders Toggle)

- **批量任务执行底座状态徽章（`src/components/BatchJobsPanel.tsx`、`src/types/batch.ts`）**：在「定时调度与执行底座」`.wb-glass-well` 内复用现有 `.wb-badge` / `.wb-badge-brand` 展示当前主库方言（`MySQL` / `SQLite`）与跑批隔离模式（`独立子进程池 · N 并发 · Ts 超时隔离`）。
- **更新日志「已交付变更 / 后续待办提醒」分段切换（`src/components/RoadmapPanel.tsx`、`src/components/RoadmapFileTree.tsx`、`src/data/roadmapSeed.ts`）**：在透明目录树顶部新增 `.wb-seg` 双段开关（默认展示 `已交付变更`，可一键切至 `后续待办提醒` 查看已登记的潜在风险与后续演进计划，标题旁配 `.wb-badge-brand` 状态标），全程保持纯自然语言可读表述、零代码文件名暴露。

### 2026-11-26 (Systemic Aesthetic & UI/UX Upgrade — Kobra Systems × Nucleo Glass)

- **全局 Design System 光学玻璃与微浮雕重构（`src/index.css`）**：
  - 保留冷白纯蓝品牌色板与六字体协同体系，升级为四级校准光学磨砂表面（主面板 `0.64→0.48`、子卡片 `0.74→0.58`、凹陷井 `0.46→0.36`、悬浮导航 `0.74→0.90`、弹窗 `0.95→0.90`），全面引入 Kobra 风格发丝外环（`rgba(15,23,42,0.065–0.095)`）、顶部 `1px` 镜面内高光与多段物理漫反射阴影。
  - 新增 Nucleo Glass 风格四层光学磨砂图标容器 `.wb-glass-icon`（`sm / md / lg` 及 5 组语义色调）与 React 原语 `GlassIconBadge`。
  - 升级全站排版字阶与行高节奏：主标题 `24px / 1.38`、副标题 `18px / 1.48`、卡片标题 `16px / 1.5`、正文 `15.5px / 1.72`、元信息 `13.5px / 1.62`、业务数据 `14px / 1.58`、等宽代码 `13px / 1.6`、KPI 主值 `28px / 1.15`；清零全站活跃组件中所有 `< 12px`（`9px / 10px / 11px`）极小字号。
  - 放宽布局与组件空间节奏：主内容柱扩至 `1220px`，区块间距 `56px`，面板内边距 `32px`，KPI 内边距 `20px 22px`，表格单元格 `15–16px × 18px`，按钮高 `38px`（圆角 `10px`）、输入框高 `42px`（圆角 `10px`），`select.wb-input` 统一自定义垂直居中下拉箭头；独立 `.wb-chip` 增加清晰磨砂底与发丝外边，与激活态蓝框白卡区分明确。
  - 同步升级 `RoadmapFileTree` 只读目录树字号（`13.5px–24px`）、行高（`1.65–1.72`）与节点间距（`18px`），保持无玻璃态轻盈质感。
- **壳层、导航、扇形卡与交互稳定性修复（`src/App.tsx`、`src/components/DirectoryPrimitives.tsx`、`src/components/OperatorIdentityBar.tsx`、`src/components/ErrorBoundary.tsx`）**：
  - `DirectoryFloatingPillNav` 升级为 `rounded-2xl` 悬浮磨砂胶囊，桌面项高 `40px`，移动端切换 `grid-cols-5` 实现 `390px` 视口 5 项全览零裁切；`DirectoryEdgeScrims` 移除底部 `128px` 重度雾化遮罩，仅保留顶部轻柔渐隐衬垫。
  - 修复 `ScrollReveal` 在 SPA 切页至超高面板或滚动后停滞于 `opacity: 0` 的问题（改为 `threshold: 0` + `120px` 预视口判定 + `360ms` 兜底），并在 `App.tsx` 路由切换 `go()` 时自动回顶。
  - `OperatorIdentityBar` 账号菜单升级为高清晰 `.wb-glass-modal`（`316–336px`），展开态免疫 `.is-away` 隐藏，移动端滚动 `20px` 即自动淡出避免遮挡正文；`DirectoryCollage` 卡片增宽至 `228px`、移动端缩至 `--scale: 0.56` 防左右裁切并稳定触发悬浮目的地标签。
- **全站业务页面与弹窗系统性升级**：
  - `src/components/LoginPage.tsx`：居中磨砂登录卡加宽至 `448px`（圆角 `22px`、`p-7 sm:p-9`），按钮与输入统一 `48px`（`h-12`），技术支持浮层升级为 `.wb-glass-modal`，入场动效收紧至 `480ms / 40ms delay`。
  - `src/components/ThreeWayUploadPanel.tsx`：两侧 PDF 子卡嵌入 `GlassIconBadge`、增高至 `188px`、`h-2` 玻璃进度条与 `44px` 触感上传区，保留绝对定位文件输入契约。
  - `src/components/RealPdfDualViewer.tsx`、`src/components/PageElementsInspector.tsx`、`src/components/QuickExemptControl.tsx`：统一工具条 `h-10` 高度与页码索引卡片 `12px+` 字号；彻底改造 `PageElementsInspector` 的微字徽章与紧缩键值/表格/视觉要素区，全面对齐 `.wb-table`、`.wb-badge` 与 `GlassIconBadge`；白名单浮层升级为 `340px` `.wb-glass-modal`。
  - `src/components/VerificationRecordsPanel.tsx`、`src/components/AcceptanceAnalyticsSection.tsx`、`src/components/StudioAnalytics.tsx`：验收台账 4 枚放行 KPI 移动端切换单列防纵折，双轨拆解卡锁定右侧按钮防挤换行，Top 8 缺陷与每日致命芯片全面 ≥ `12px`，归档表单、明细行与详情/灯箱弹窗留白与字号系统升级。
  - `src/components/BatchJobsPanel.tsx`、`src/components/WorkbenchSettingsPanel.tsx`、`src/components/AuditLogsModal.tsx`、`src/components/MethodologyGuide.tsx`：统一各模块卡片与井内边距（`p-5 sm:p-6`）、`GlassIconBadge` 标题点缀、`AuditLogsModal` 移动端页头防折行、以及方法论页 4 卡片升级与阶段三文案术语修正。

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
