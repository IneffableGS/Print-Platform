# Print-Platform Design System

唯一的前端视觉规范。模式是 **Operate**：保险电子保单新旧平台双版本比对工作台。

最后更新：2026-11-24（v2）。在完整保留四字体族栈与冷白纯蓝 `@theme` 色板的前提下，吸收 Nectarline Studio 细节工艺，完成全站动效入场（遮罩文字滑升 + `.is-scrolled` 滚动响应顶导航 + `.wb-reveal`）、4 列发丝边框统计带（`.wb-stats-strip`）、带生长高亮顶线的 3 步流程条（`.wb-steps-strip`）、SVG 立方平滑迷你折线与 `1.75fr / 1fr` 双序列趋势图（`StudioAnalytics`）、`.wb-studio-frame` 顶部镜面高光线与多栏结构化页脚升级；同步移除 `DirectoryPrimitives.tsx` 中已退役的死代码导出。

视觉系统以 `src/index.css` 的冷白与纯蓝 `@theme` 色板为核心（品牌强调色 `#2563eb` / `--color-brand-600`），通过背景光学网格与低对比冰蓝光晕提供真实折射层次，避免“纯白叠纯白”造成的玻璃质感缺失。

## Design Philosophy

复核人要在一屏里完成登录、上传、双版比对、定位和归档。界面保持明亮、安静、可扫读。

- 冰白底（`#f1f6fe`–`#fbfdff` + 冷蓝柔光网）承担全局折射衬底，纯蓝（`#2563eb`）只承担品牌标记、主按钮、当前步骤、焦点与链接。
- 旧平台与新平台信息统一使用默认文本色（`ink-900` / `ink-700`）与中性玻璃底色，不再用绿色/红色区分新旧平台；绿、琥珀、红只表达通过、警告/印章页、以及真实存在的差异或错误。
- 玻璃表面靠校准透明度、1px 顶部镜面高光、冷蓝细发丝边框与柔化冷色调投影建立层级，而非厚重实线框。
- 悬浮步骤导航为磨砂胶囊；当前项是深色文字加 6px 蓝点。
- 不把作品集窄栏带进 PDF 双屏和表格；数据区保持紧凑可读，区块之间留出清晰呼吸间距。

## Visual Direction

场景：质检人员在办公室显示器前长时间扫差异。环境光是普通室内光，所以界面采用高明度亮色玻璃质感，不使用深色控制台。

| 测量对象 | 实测 / Token 值 | 工作台用法 |
|---|---|---|
| 页面折射衬底 | `#f1f6fe` 渐变 + 多点冰蓝径向光晕 + `44px` 极淡冷蓝建筑网格（`body::before`） | 为全站 `backdrop-filter` 提供真实光学折射介质 |
| 正文色 | `#334155` / `#475569` | 正文与 14px 以下次要文字，对比度满足 WCAG AA ≥ 4.5:1 |
| 强文字 | `#0b1220` | 标题、当前导航、主数据 |
| 输入 / 井 | `rgba(235, 243, 254, 0.62)` + 白高光边，高 40px，圆角 8px | `.wb-input` |
| 次级玻璃井 | `rgba(232, 241, 253, 0.48)` + `blur(12px)`，圆角 10px | `.wb-glass-well`、工具条、设置分区 |
| 强调色 | `#2563eb` | 主按钮、蓝点、焦点环 |
| 焦点 | `0 0 0 2px color-mix(in srgb, #2563eb 35%, transparent)` | 全局 `:focus-visible` |
| 卡片阴影 | `--glass-shadow-sm`（`--glass-inset` 顶部白高光 + 冷蓝外描边 + 柔投影） | `.wb-card` / `.wb-glass-card` / `.wb-glass-kpi` / `.dir-sheet` |
| 抬起阴影 | `--glass-shadow-md` / `--glass-shadow-lg` | `.wb-glass-panel` / `.wb-glass-nav` / `.wb-glass-modal` |
| 列表行 | 14px / 500，内边距 10px 12px，间距 12px，圆角 8px | `.wb-row` |
| 行内名字悬停变强调色 | 150ms | 选中缺陷名使用 `--color-brand-600` / `--color-brand-700` |
| 筛选按钮 | 高 30–36px，13–14px（`--text-control`）/ 500，圆角 6–8px | `.wb-chip`、`.wb-btn-*` |
| 数字与指标 | `Inter` `--font-num` 11–34px，`tabular-nums lining-nums` | `.wb-stat-value`、`.wb-kpi-value`、`.wb-count`、`.wb-num`、`.wb-data`、SVG 图表 |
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
| `--color-brand-200` | `#bfdbfe` | 浅色伴随与冷蓝玻璃外发丝边 |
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

旧平台与新平台信息统一使用中性文本色（`ink-900` / `ink-700`）与中性底色，不以绿/红区分新旧版本。禁止引入紫色/紫罗兰色板、Three.js 3D 物体或 WebGL 特效。

## Glassmorphism Surface System

为解决高不透明度白卡叠白底“看不出毛玻璃”的问题，全局通过 **「冷蓝环境光网底 + 校准半透表面（46%–82%）+ 镜面白色顶边与发丝蓝框」** 形成清晰可读的光学玻璃层次：

- **光学折射底层（`body` & `body::before`）**：在 `#f1f6fe` 渐变底色之上叠加 4 组径向柔光与 `body::before` 固定蓝调光晕球 + `44px` 极细建筑网格（`rgba(37, 99, 235, 0.032)`）。`< 640px` 移动端改为 `background-attachment: scroll` 并适度收敛模糊半径（`8 / 12 / 16px`）以保持流畅滑动。
- **模糊与高光 Token**：`--glass-blur-sm`（`blur(12px) saturate(165%)`）、`--glass-blur-md`（`blur(18px) saturate(175%)`）、`--glass-blur-lg`（`blur(24px) saturate(190%)`），搭配 `1px solid var(--glass-border)`（`rgba(255, 255, 255, 0.88–0.95)`）与 `--glass-inset`（顶部 `1px` 高光 + 底部微冷反光），外圈辅以 `0.5px` `--glass-ring-blue`。
- **五大可复用玻璃表面变体 + 玻璃井 + Studio 镜面框**：
  1. **标准玻璃卡（`.wb-glass-card` / `.wb-card` / `.wb-feature-card`）**：`--glass-bg-card`（76%→52% 渐变透明）+ `--glass-blur-md` + `--glass-shadow-sm`；`.wb-feature-card` 悬停轻抬 `translateY(-4px)`（450ms `--ease-nectar`）并点亮冷蓝边框。
  2. **抬起玻璃面板（`.wb-glass-panel` / `.wb-card-lifted`）**：`--glass-bg-elevated`（82%→60%）+ `--glass-blur-lg` + `--glass-shadow-md`，用于**登录右侧表单卡片**、首屏扇形卡、AI 语义审查报告、保存验证记录抽屉与批量单合同详情。
  3. **玻璃导航胶囊（`.wb-glass-nav` + `.is-scrolled`）**：`--glass-bg-nav`（68%→50%）+ `--glass-blur-lg` + `--glass-shadow-md`，用于顶部悬浮导航 `DirectoryFloatingPillNav`（圆角 `12px` 外框 + `8px` 标签项）；页面滚动超过 `44px` 时自动附加 `.is-scrolled`，加深磨砂背板至 `88%→76%` 并增强冷蓝边缘光晕。
  4. **玻璃 KPI 指标卡（`.wb-glass-kpi`）**：160° 半透梯度底（78%→46%）+ `--glass-blur-md`，悬停轻抬 `translateY(-2px)`；上传两槽采用中性玻璃 KPI 卡，偏差清单 / 批量统计支持 `-brand` / `-success` / `-warning` / `-danger` 语义微调并内置 `StudioSparkline` 立方平滑迷你曲线。
  5. **玻璃遮罩与弹窗（`.wb-glass-backdrop` + `.wb-glass-modal`）**：`z-50` 弹窗使用柔焦半透遮罩（`blur(10px)`）与高可读磨砂面板（90%→84%），配合 `wb-fade-in` / `wb-modal-in` 动效。
  6. **托盘 `.dir-tray`、纸面 `.dir-sheet`、`.wb-studio-frame` 与内凹井 `.wb-glass-well`**：`.dir-tray` 使用 `42%` 冰蓝透光托盘；`.dir-sheet` 与 `.wb-studio-frame` 在顶部 `10%–90%` 区间绘制 `1px` 镜面渐变高光条（`::before`），`.wb-studio-frame` 额外附加 `5px` 极浅品牌光环；`.wb-glass-well` 使用 `48%` 凹陷浅蓝磨砂井（用于工具条、页码索引、右上角账号栏、设置分区与页脚 CST 时钟）。

## Typography

整体排版定位：**极简现代、专业理性、精致克制，兼具衬线字体的编辑式美感**。全站统一采用「汇文明朝体 + 思源宋体 SC + 思源黑体 SC + Inter」四字体系统（`JetBrains Mono` 仅保留给源码与字段 Key）。

### 字体组合与适用场景

| 字体 | 适用场景 | 对应 Token / 类名 | 约束 |
|---|---|---|---|
| **汇文明朝体 (`Huiwen-mincho`)** | 仅用于 Hero / 登录品牌展示名与品牌标语 | `--font-display` / `.wb-display`、`.wb-tagline` | `font-weight: 400; font-synthesis: none`，禁止合成假粗体；不得用于导航、按钮、表格或表单 |
| **思源宋体 SC (`Source Han Serif SC` / `Noto Serif SC`)** | 页面一级主标题、重要章节标题与弹窗标题 | `--font-serif` / `.wb-title`、`.wb-subtitle` | 统一用于标题与层级锚点，不铺设到常规控件 |
| **思源黑体 SC (`Source Han Sans SC` / `Noto Sans SC`)** | 正文、顶部导航、卡片文案、表格内容、表单控件及所有常规 UI | `--font-sans` / `.wb-body`、`.wb-card-title`、`.wb-meta`、全局 `body` | 位于 `Inter` 之后作为中文主力字体，兼顾清晰度与长句可读性 |
| **Inter** | 英文标识、数字、金融指标、KPI 数值、百分比、图表刻度与核对值 | `--font-num` / `.wb-kpi-value`、`.wb-num`、`.wb-data`、`.wb-count`、`.wb-matrix-value` | 置于 `--font-sans` 首位承接西文与数字；全局启用 `tabular-nums lining-nums` 与 `"tnum" 1, "cv05" 1, "cv11" 1` |
| **JetBrains Mono** | 仅用于代码 `<pre><code>`、字段标识 `.wb-matrix-xpath`、错误堆栈与快捷键徽章 | `--font-mono` / `.wb-code`、`.wb-matrix-xpath`、`.wb-kbd` | 不用于业务数值、页码或 KPI 统计 |

### 字号、字重、行高与字间距规范

| 角色 / 类名 | 桌面端 (`≥ 640px`) | 平板 / 移动端 (`≤ 820px` / `< 640px`) | 字重 | 行高 | 字间距 | 字体与用途 |
|---|---|---|---|---|---|---|
| `.wb-display` | `1.875rem` (30px) | `1.5rem` (24px) `< 640px` | `400` | `1.22` | `0.025em` | 汇文明朝体；Hero 与登录品牌展示名 |
| `.wb-tagline` | `0.9375rem` (15px) | `0.875rem` (14px) `< 640px` | `400` | `1.5` | `0.035em` | 汇文明朝体；Hero 品牌标语 |
| `.wb-stat-value` | `2.125rem` (34px) | `1.625rem` (26px) `≤ 820px` | `500` | `1` | `-0.03em` | Inter (`--font-num`)；`.wb-stats-strip` 核心指标 |
| `.wb-kpi-value` | `1.625rem` (26px) | `1.3125rem` (21px) `≤ 820px` / `1.25rem` (20px) `< 640px` | `600` | `1.1` | `-0.025em` | Inter (`--font-num`)；KPI 卡片主数值 |
| `.wb-title` | `1.375rem` (22px) | `1.1875rem` (19px) `< 640px` | `600` | `1.34` | `0.005em` | 思源宋体 SC；页面与主要分区标题（`h2`） |
| `.wb-subtitle` | `1.0625rem` (17px) | `1rem` (16px) `< 640px` | `600` | `1.42` | `0.008em` | 思源宋体 SC；子区块、弹窗与面板标题（`h3`） |
| `.wb-card-title` | `0.9375rem` (15px) | `0.9375rem` (15px) | `600` | `1.45` | `-0.005em` | Inter + 思源黑体 SC；卡片与清单分组标题 |
| `.wb-body` / `body` | `0.9375rem` (15px) | `0.875rem` (14px) `< 640px` | `400` | `1.65` | `0.005em` | Inter + 思源黑体 SC；正文与引导说明 |
| `--text-control` | `0.875rem` (14px) | `0.875rem` (14px) | `500` | `1` / `1.5` | `normal` | 按钮、输入框、分段控件、表格正文 |
| `.wb-meta` | `0.8125rem` (13px) | `0.75rem` (12px) `< 640px` | `400` | `1.5` | `0.01em` | 次要说明、KPI 标签、表单提示（表头 `600`，`0.02em`） |
| `.wb-data` | `0.8125rem` (13px) | `0.8125rem` (13px) | `500` | `1.5` | `-0.005em` | Inter (`--font-num`)；保单号、日期时间、核对值 |
| `.wb-eyebrow` | `0.6875rem` (11px) | `0.6875rem` (11px) | `600` | `1.2` | `0.08em` | Inter (`--font-num`) 大写裸标签（无背景/无边框），用于步骤与卡片编号 |
| `.wb-badge` / `.wb-count` | `0.75rem` (12px) | `0.75rem` (12px) | `500` | `18px` | `normal` | 状态徽章、计数、图表刻度（最小可读 12px） |

### 字体加载与跨平台回退策略

1. **Preconnect 预连接**：`index.html` 预连接 `https://fonts.googleapis.com`、`https://fonts.gstatic.com`、`https://cdn.jsdelivr.net`。
2. **异步非阻塞加载**：Google Fonts（`display=swap`）引入 `Inter`、`Noto Sans SC`、`Noto Serif SC`、`JetBrains Mono`；汇文明朝体通过 jsDelivr `@chinese-fonts/hwmct/dist/%E6%B1%87%E6%96%87%E6%98%8E%E6%9C%9D%E4%BD%93/result.css` WOFF2 unicode-range 动态分片加载。
3. **跨平台系统字体栈**：
   - `--font-display`：`Huiwen-mincho` -> `Source Han Serif SC` -> `Noto Serif SC` -> `Songti SC` / `STSong` (macOS) -> `SimSun` (Windows) -> `serif`
   - `--font-serif`：`Source Han Serif SC` -> `Noto Serif SC` -> `Songti SC` / `STSong` -> `SimSun` -> `Georgia` -> `serif`
   - `--font-sans`：`Inter` 优先（保证拉丁字母与数字先命中）-> `Source Han Sans SC` -> `Noto Sans SC` -> `PingFang SC` / `Hiragino Sans GB` (macOS) -> `Microsoft YaHei` (Windows) -> `sans-serif`
   - `--font-num`：`Inter` -> `Source Han Sans SC` -> `Noto Sans SC` -> system sans-serif
   - `--font-mono`：`JetBrains Mono` -> `Inter` -> `SFMono-Regular` / `Menlo` / `Consolas` -> `monospace`
4. **抗锯齿渲染**：`html` 开启 `-webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale`；`body` 开启 `font-kerning: normal; text-rendering: optimizeLegibility`。

## Spacing System & Layout

| Token / 位置 | 桌面端 (`≥ 1024px`) | 平板 (`640–1023px`) | 移动端 (`< 640px`) | 用途 |
|---|---|---|---|---|
| `--layout-max-w` | `1160px` | `100%` | `100%` | 主内容柱最大宽度 |
| `--space-section` | `3rem` (48px) | `3rem` (48px) | `2.25rem` (36px) | 区块纵向间距（`space-y-9 sm:space-y-12`） |
| `--space-block` | `1.5rem` (24px) | `1.5rem` (24px) | `1.25rem` (20px) | 区块内子模块间距 |
| `--space-card-pad` | `1.25rem` (20px) | `1.25rem` (20px) | `0.9375rem` (15px) | 标准卡片内边距 |
| `--space-sheet-pad` (`.wb-sheet-pad`) | `1.75rem` (28px) | `1.375rem` (22px) | `1rem` (16px) | `.dir-sheet` 统一业务内边距 |
| `<main>` 外边距 | `px-10 pt-28 pb-24` | `px-8 pt-28 pb-24` | `px-4 pt-24 pb-24` | 适配悬浮顶导航与页脚呼吸 |
| `.dir-tray` | `12px` | `12px` | `8px` | 浅蓝玻璃外框 |
| `.wb-glass-kpi` | `16px 18px` | `16px 18px` | `14px` | 指标卡片内部留白 |
| `.wb-table` / `.wb-matrix` | `13px 16px` / `14px 16px` | `13px 16px` | `10px 12px`（table） | 表格与矩阵单元格内边距 |

布局约定：
- 顶部导航：`DirectoryFloatingPillNav` 居中悬浮磨砂胶囊（`z-40`），不显示菜单右侧计数，不使用宽屏后台 sticky 顶栏与左侧筛选轨。
- 顶部边缘氛围：`DirectoryEdgeScrims`（`z-30`），不遮挡 `z-40` 导航与 `z-50` 弹窗。
- 不使用页面底部悬浮 `DirectoryStickyCta`；「保存为验证记录」入口置于核心字段矩阵标题右侧，批量导出置于「偏差清单」工具区。
- 业务视图覆盖：对比验证 / 上传合同 / 偏差清单 / 验收看板 / 批量任务 / 设置 / 实施指南，双屏 PDF 在内容柱内横向滚动，画布尺寸契约不变。

## Component Design

### 壳层、统计带与页脚（`DirectoryPrimitives.tsx`、`OperatorIdentityBar.tsx`）
- 品牌锁区 `.wb-brand-lockup`：瑞众保险 Logo（高 `52px`）+ 桌面端竖线分隔 + `.wb-line-mask` 遮罩滑升入场的汇文明朝体 `.wb-display`「保险电子保单比对」与 `.wb-tagline`「双版比对 · 智能核验 · 归档溯源」；右侧放置 `LiveStatusChip`（`AI 基座已就绪 / 视觉引擎已就绪 / 本地核验就绪`）与轻量复核人身份组件 `OperatorIdentityBar`（`.wb-glass-well` 包裹的桌面胶囊与弹层：维护复核人姓名/工号并写入 `localStorage`，请求头自动携带 `X-Operator-Name`；仅当后端开启 `ADMIN_ACCESS_TOKEN` 时在弹层显式呈现管理口令输入，当启用 `VITE_REQUIRE_LOGIN=true` 时才显示「退出登录」）。
- 4 列发丝边框统计带 `WorkbenchStatsStrip`（`.wb-stats-strip` + `.wb-stats-cell`）：紧接 5 张 `DirectoryCollage` 扇形卡下方，绑定实时的已归档保单数、验收通过率、当前载入页数与默认关注字段数。
- 3 步编号流程条 `WorkbenchStepsStrip`（`.wb-steps-strip`）：进入视口时顶部 `1.5px` 蓝色渐变高光线从 `0` 延展至 `62%`（1.4s），用于「对比验证」空态引导及「实施指南」上线路线图。
- 数据源上传仅保留「旧平台 PDF」与「新平台 PDF」**两列**中性玻璃 KPI 卡片（搭配裸标签 `.wb-eyebrow` 与 `1.4px` 细线图标），支持「单边预核对」与「双版本比对」两种状态，不涉及 XML 上传与三方对比。
- 多栏工作室页脚 `DirectoryFooter`：左侧展示工作台简介与脉冲状态徽章 `LiveStatusChip`（「系统运行正常」），右侧提供工作台模块、批处理与配置快速跳转及核验体系摘要，底栏展示模板链接与 CST 实时时钟，末行饰以低透明渐变裁剪水印字标 `.wb-footer-wordmark`（「电子保单双版比对」，`aria-hidden="true"`）。

### 可选登录门禁 `LoginPage.tsx`（`.wb-login-stage` + `.wb-login-topbar` + `.wb-login-card`）
- 默认单机模式（方案 A）免登录直入工作台，同时在工作台顶栏 `OperatorIdentityBar` 提供一键「登录 / 退出登录」入口（或通过 `?login=1` / `#login` 及 `VITE_REQUIRE_LOGIN=true` 门禁触发）。
- 全屏背景层 `.wb-login-stage`：使用瑞众主题壁纸 `/assets/RUI_wallpaper.jpg`（`background-size: cover; background-position: center bottom`）铺满视口，叠加亮色冰蓝柔光渐变面纱（`::before`），在完整呈现底部群山云海画面的同时确保顶栏与居中卡片具备高可读对比度。
- 顶部通栏悬浮玻璃导航 `.wb-login-topbar`（`.wb-enter-nav`）：左侧为 `← Back` 返回按钮（`.wb-btn-ghost`），居中为瑞众保险 Logo + 汇文明朝体 `.wb-display`「保险电子保单比对」，右侧为 `Contact support` 技术支持弹窗触发按钮。
- 居中核心玻璃拟态登录卡片 `.wb-studio-frame.wb-login-card`（最大宽度 `420px`，响应式自适应）：
  - 头部：左对齐思源宋体 `.wb-title` 主标题 `Log in to 保险电子保单比对` 与 `.wb-meta` 副标题。
  - 第三方 / 快捷登录区：3 个等宽并排的玻璃态图标按钮（`.wb-btn-raised`，`grid-cols-3 gap-2.5`）。
  - 分割线：居中的 `or` 文本 + 两侧半透明细线（`bg-border-strong/80`）。
  - 表单区：`工号` 标签与玻璃态输入框（`.wb-input wb-num`）、`密码` 标签与支持显隐切换的玻璃态密码输入框（`.wb-input`），聚焦时边框高亮为主题蓝（`--wb-focus`）。
  - 主操作按钮：全站统一的主题蓝渐变 `.wb-btn-primary`「登录」按钮。不含任何注册入口或文案。

### 对比展示与双版本核心字段矩阵 `.wb-matrix`（`RealPdfDualViewer.tsx`、`QuickExemptControl.tsx`）
- 页内控制精简为两个按钮：「本页核对」（`.wb-btn-secondary`）与「全部页核对」（`.wb-btn-primary`）；附 `44×44` 全合同文字可读率环形仪表（`.wb-ring-draw`）与全合同页态分布条（`.wb-bar-grow-x`）。
- 逐页章节索引宽屏 `lg:grid-cols-8`；图片页自动 OCR 识别；印章页使用非蓝色琥珀语义色（`warning` / `warning-soft`）；含引擎逐页差异明细与画布坐标框选/热力图切换。
- 引擎逐页差异与 `.wb-matrix` 非一致字段均集成共享控件 `QuickExemptControl`（「加入豁免白名单」）：支持就地提交字段级/归一化坐标区域容差规则至 `/api/v1/ignore-rules`，命中白名单的差异移除红框与高风险告警并折叠收入「本页已豁免差异（不计入阻断结论）」审计抽屉。
- `.wb-matrix` 仅包含 **4 列**：核对字段、旧平台 PDF 抽取值、新平台 PDF 抽取值、比对结论；`wb-matrix-col-old` 与 `wb-matrix-col-new` 统一采用中性表头，不以绿/红区分通道；新旧均未检出时标为「均未检出」（`warning`），不判为一致。

### 台账、验收看板、批量任务、审计与设置（`AcceptanceDashboardPanel.tsx`、`StudioAnalytics.tsx`、`AuditLogsModal.tsx`）
- **偏差清单（`VerificationRecordsPanel`）**：顶部包含 4 张语义玻璃 KPI 卡（累计归档 / 通过 / 差异 / 待复测）与 `1.75fr / 1fr` Studio 图表行；数据工具条上方嵌套高信息密度「上线质量评估概览条」（`.wb-glass-well`：实时展示已验证合同数、最新一轮通过率、致命待清零合同数及可点选筛选的高频缺陷 Top 5）；列表支持「最新轮次 / 全部归档」视图切换、来源筛选（`全部来源 / 手工 / 批量S3`）、风险等级筛选（`全部等级 / 通过 / 严禁上线(致命) / 严重 / 轻微`）、终验引擎筛选、`第 N 轮` 复测徽章、多轮合同行内 `历史(N)` 折叠时间线、「正常台账 / 回收站 (`trashedCount`)」视图切换与回收站「恢复记录」、勾选导出「图文 ZIP / HTML 报告」及顶部「操作审计」按钮；每行与详情弹窗均显式标注终验引擎来源徽章（`AI 终验` / `规则降级终验` / `本地 OCR 预览`），对 `local_ocr_preview` 呈现语义化琥珀警告横幅；详情弹窗（`z-50` `.wb-glass-modal`）额外承载同合同多轮演化对比（「已复测关闭 / 仍未修复 / 本轮新增」）、缺陷现场双版局部对比截图（点击开启 `z-50` 放大预览灯箱）、快捷白名单豁免与已豁免审计折叠条，不含 XML 列。
- **验收看板（`AcceptanceDashboardPanel`）**：顶栏提供「最新合同口径（去重）/ 全部流水口径」与「近 7 天 / 近 30 天 / 全部历史」分段筛选（`.wb-seg`）及手动刷新按钮；首层为 4 张紧凑玻璃 KPI 指标卡（总验证量、综合通过率、待清零「严禁上线」阻断项、严重/轻微缺陷数）；主视图采用 `1:1` 左右双栏对照卡片（左栏「手工上传轨道」、右栏「批量 S3 轨道」），各自内置原生 CSS 验收通过率进度条（`.wb-bar-fill`）、4 格结论风险等级矩阵（通过 / 严禁上线·致命 / 严重 / 轻微）、终验引擎占比条与最近 5 条验证动态；底层采用 `1.15fr / 1fr` 双栏展示高频缺陷字段 Top 8 双轨横向条形对比、每日双轨验收率原生 SVG 趋势图与 `batch_jobs` 任务及配对自愈汇总。看板所有状态数字与缺陷字段均设为可点击下钻控件，点击后自动切换至「偏差清单」并同步预填过滤条件。
- **操作审计弹窗（`AuditLogsModal`）**：独立 `z-50` 玻璃弹窗，查询 `/api/v1/audit-logs`，提供全部/新增台账/编辑台账/软删除/恢复台账/批量导出/触发批量/取消批量/修改设置/清理文件等 `.wb-chip` 筛选与关键字过滤，展示操作人、行为、目标 ID 与摘要上下文。
- **批量任务（`BatchJobsPanel`）**：顶部展示 4 张带 `StudioSparkline` 的玻璃 KPI 统计卡 + `1.75fr / 1fr` 批次合同处理趋势图与状态分布条 + `LiveStatusChip` 与双端源状态徽章（`本地目录` / `青云 S3`） + 内嵌 `.wb-glass-well` 定时调度设置栏；列表与详情头对 `INTERRUPTED` / `FAILED` / `COMPLETED_WITH_ERRORS` 任务呈现「断点续跑 / 重试失败项」操作；明细行标注 `S3旧件` 与「待补齐配对 / 已重配」徽章；异常汇总支持识别 `exempted` 白名单豁免状态。
- **设置（`WorkbenchSettingsPanel`）**：统一使用 `.wb-glass-well` 包裹「默认关注字段（AI 重点核对字段）」「批量任务（定时开关 + 每天时刻 + 新合同前缀 + 旧合同本地/青云 S3 双模切换与前缀）」「容差与忽略白名单（`ignore_rules` 新增/启停/删除管理区）」「本地保单原件保留与 TTL 清理（天数配置 + `0/3/7/30` 快捷芯片 +「立即清理过期文件」与清理统计回执）」「告警与推送（自动告警开关 + STARTTLS + SMTP 参数 + 值班收件人 + 测试邮件）」五大分区及顶部「查看操作审计日志」入口；异步读取/保存全链路具备 `try / catch / finally` 兜底。
- **实施指南（`MethodologyGuide`）**：顶部采用 4 列 `.wb-feature-card` 悬浮升起卡片，第 3 节嵌入 `WorkbenchStepsStrip` 展示上线割接三阶段路线图。

### 通用控件与数据可视化
- 按钮 `.wb-btn-*`：高 36px，圆角 8px，`14px` / `500`；主按钮采用微渐变品牌蓝 + 顶高光，悬停轻抬 `-1px`。
- 输入 `.wb-input`：高 40px，半透浅蓝玻璃底 + 白高光边，搜索框内部不叠加放大镜图标或角标；错误态 `.wb-input-error`。
- 分段与徽章 `.wb-seg` / `.wb-chip` / `.wb-badge` / `.wb-chip-live` / `.wb-arrow-link`：磨砂轨道 + 抬起白芯片；脉冲 `live` 徽章用 `6px` 绿色微光点标识健康运行；链接箭头 `.wb-arrow-link` 悬停右移 `4px`。
- 弹窗：`.wb-glass-backdrop`（`blur(10px)`）+ `.wb-glass-modal`（`z-50`，圆角 16px，`--glass-shadow-lg`）。
- 动效与无障碍：`ScrollReveal`（`.wb-reveal.is-visible { opacity: 1; transform: none; }` 防止阻断 `fixed` 弹窗定位）、`.wb-svg-draw`（`stroke-dashoffset: 1 -> 0`）、`.wb-bar-fill`、`.wb-enter-*`；`@media (prefers-reduced-motion: reduce)` 强制所有文字滑升、折线绘制、步骤高光线与脉动点直接呈现终态并禁用位移过渡。

## Responsive Design

| 宽度 | 行为 |
|---|---|
| `< 640px` | 启动移动端缩阶排版（`.wb-display` 24px、`.wb-kpi-value` 20px、`.wb-title` 19px、`.wb-body` 14px）与收敛间距（`--space-section` 36px、`--space-sheet-pad` 16px、`.dir-tray` 8px、`.wb-glass-kpi` 14px、表格 `10px 12px`），切换 `background-attachment: scroll` 与降阶玻璃模糊（`8 / 12 / 16px`） |
| `≤ 820px` | `.wb-stats-strip` 由 4 列自动切换为 `2×2`（第 3 格去除左发丝边框并补上顶边框），`.wb-stat-value` 收敛至 `26px`，`.wb-kpi-value` 收敛至 `21px`，`.wb-steps-strip` 折叠为单列，`StudioDualTrendChart` 高度收敛至 `140px`，页脚链接网格切换 2 列且保持 `0px` 横向溢出 |
| `640px–1023px` | `.wb-sheet-pad` 自动收敛至 `22px`；Hero 竖线与标语横向排布 |
| `≥ 1024px` | 上传区 2 列；登录页 1:1 左右分栏；内容柱 `max-w-[1160px]`；`.wb-sheet-pad` `28px`；图表行 `1.75fr / 1fr` 并排 |
| 任意宽度 | 悬浮 pill 顶导航保留；双屏 PDF 在 tray/sheet 内横向滚动 |

## Implementation Guidelines

| 规范 | 代码 |
|---|---|
| Token | `src/index.css` `@theme` 与 `:root`（`--font-*`、`--text-*`、`--space-*`、`--layout-max-w`、`--glass-*`、`--ease-nectar`、`--ease-entrance`） |
| 字体 | `index.html`（Google Fonts `Inter` / `Noto Sans SC` / `Noto Serif SC` / `JetBrains Mono` + jsDelivr `汇文明朝体`） |
| 壳层与原语 | `src/App.tsx` + `src/components/DirectoryPrimitives.tsx` + `src/components/OperatorIdentityBar.tsx`（已移除未使用的 `DirectoryMark` / `DirectoryFilterRail` / `DirectorySubmitPopover` / `DirectorySearchField` / `DirectoryViewToggle` / `DirectoryHoverPreview` / `DirectoryStickyCta` / `DirectoryActionLink`） |
| 图表组件 | `src/components/StudioAnalytics.tsx`（`StudioSparkline` / `StudioDualTrendChart` / `StudioDistributionBars`） |
| 治理与门禁 | `src/components/AuditLogsModal.tsx`（审计弹窗）+ `src/components/QuickExemptControl.tsx`（白名单快捷豁免）+ `src/components/LoginPage.tsx`（默认方案 A 直入，仅 `VITE_REQUIRE_LOGIN=true` 时启用） |
| 结构类 | `.dir-tray` `.dir-sheet` `.wb-studio-frame` `.wb-sheet-pad` `.dir-divider` `.wb-row` `.wb-stats-strip` `.wb-steps-strip` |
| 玻璃与动效类 | `.wb-glass-card` `.wb-feature-card` `.wb-glass-panel` `.wb-glass-nav` `.wb-glass-kpi` `.wb-glass-well` `.wb-glass-backdrop` `.wb-glass-modal` `.wb-chip-live` `.wb-arrow-link` `.wb-reveal` `.wb-svg-draw` `.wb-bar-fill` `.wb-enter-*` |
| 字体类 | `.wb-display` `.wb-tagline` `.wb-title` `.wb-subtitle` `.wb-card-title` `.wb-body` `.wb-meta` `.wb-eyebrow` `.wb-kpi-value` `.wb-stat-value` `.wb-num` `.wb-data` `.wb-count` `.wb-brand-lockup` `.wb-brand-logo` `.wb-footer-wordmark` |
| 控件类 | `.wb-card` `.wb-btn-*` `.wb-chip` `.wb-seg` `.wb-input` `.wb-input-error` `.wb-badge*` `.wb-code` `.wb-table` `.wb-matrix` `.wb-drop` |
| 面板 | `src/components/*.tsx` |

以下交互与功能契约不可破坏：
- `pdfBrowser` / `RealPdfDualViewer` 的画布尺寸与缩放公式
- `ThreeWayUploadPanel` 里文件输入的绝对定位遮罩
- `ContractViewer` 的 `transform: scale(...)`
- 点击差异框或明细后定位到对应页码并选中诊断项
- 详情弹窗的 `z-50` 层次（高于 `z-30` scrim 与 `z-40` 导航）

## Change Log

### 2026-11-25 (Login Page Redesign — Full-Screen RUI Wallpaper × Centered Glassmorphism Card)

- **全屏壁纸与居中玻璃卡片布局（`LoginPage.tsx`、`src/index.css`）**：退役旧版 `1:1` 左右分栏 `.wb-login-brand`，改为以 `/assets/RUI_wallpaper.jpg`（`cover` + `center bottom`）为全屏背景的 `.wb-login-stage`、通栏悬浮极简玻璃顶栏 `.wb-login-topbar`（左 `← Back`、中瑞众 Logo + 品牌名、右 `Contact support`）以及居中 `.wb-studio-frame.wb-login-card` 核心玻璃面板（3 等宽 `.wb-btn-raised` 快捷认证按钮、`or` 分割线、`工号`/`密码` `.wb-input` 与主题蓝 `.wb-btn-primary`「登录」按钮），并在顶栏 `OperatorIdentityBar` 提供一键打开登录页与返回工作台的闭环交互。

### 2026-11-24 (Acceptance Dashboard — Dual-Track Quality Analytics & Ledger Drill-Down)

- **7 项主导航与「验收看板」（`AcceptanceDashboardPanel.tsx`、`App.tsx`）**：主导航扩展为 7 项（在「偏差清单」与「批量任务」之间新增「验收看板」），严格沿用冷白纯蓝玻璃卡片与四字体规范，采用原生 SVG 与 CSS 进度条呈现全局汇总、左「手工上传轨道」× 右「批量 S3 轨道」对照、Top 8 高频缺陷字段双轨分布、按日趋势及批量配对汇总，无记录时展示 `0` / `—` 空态。
- **看板与「偏差清单」一键联动下钻（`VerificationRecordsPanel.tsx`、`contract.ts`）**：在「偏差清单」增补来源（手工/批量S3）、风险等级（通过/严禁上线/严重/轻微）及终验引擎过滤芯片，支持从「验收看板」点击任意状态数字或缺陷字段直达对应合同列表。

### 2026-11-24 (Stage 2 Enhancement — False Positive Suppression, Evidence Persistence, Decision Strip & Batch Recovery)

- **误报治理与差异白名单（`QuickExemptControl.tsx`、`WorkbenchSettingsPanel.tsx`、`ignoreRules.ts`）**：新增共享内联控件 `QuickExemptControl` 及设置页「容差与忽略白名单」管理区；在「对比验证」与「偏差清单」详情实时识别并折叠 `exempted` 合理差异，移除其阻断裁定计数但完整保留审计线索。
- **BBox 缺陷截图固化与带图导出（`VerificationRecordsPanel.tsx`、`api.ts`）**：在台账详情字段表与引擎差异区并排嵌入 `.data/evidence/{record_id}/` 局部截图缩略图与 `z-50` 放大灯箱，并在列表批量区及弹窗头部接入图文 ZIP 与离线 HTML 报告导出。
- **上线质量评估概览条与多轮复测串联（`VerificationRecordsPanel.tsx`）**：新增紧凑型评估概览区（总合同数、最新通过率、致命待清零合同与高频缺陷 Top 5 筛选芯片），新增「最新轮次 / 全部归档」切换、行内 `历史(N)` 折叠展开与详情弹窗多轮复测对比（复测关闭 / 仍未修复 / 本轮新增）。
- **批量双端 S3 对齐与中断续跑交互（`BatchJobsPanel.tsx`、`WorkbenchSettingsPanel.tsx`）**：增加旧合同本地目录 / 青云 S3 前缀双模配置（严格保持凭证仅读环境变量）、任务「断点续跑 / 重试失败项」按钮，以及合同明细的 `S3旧件` / `待补齐配对` / `已重配` 状态标识。

### 2026-11-24 (Stage 1 P0 Base & Compliance Governance Hardening)

- **方案 A 免登录直入与轻量复核人治理（`OperatorIdentityBar.tsx`）**：恢复单机桌面免登录直接进入工作台（保留 `LoginPage.tsx` 置于 `VITE_REQUIRE_LOGIN=true` 可选开关之后）；在顶栏右侧引入 `OperatorIdentityBar`，维护复核人姓名与工号并通过 `X-Operator-Name` 随请求头上报，当服务端启用 `ADMIN_ACCESS_TOKEN` 时自动弹出管理口令录入态。
- **台账软删除回收站、终验引擎来源与本地 OCR 风险提示（`VerificationRecordsPanel.tsx`）**：新增「正常台账 / 回收站」切换、`恢复记录`、顶栏「操作审计」入口、`批量导出` 交互绑定；每条台账持久化并渲染 `verifyEngine` 来源徽章（`AI 终验` / `规则降级终验` / `本地 OCR 预览`），并对 `local_ocr_preview` 增加语义化琥珀警告条提示其不作双版本一致结论。
- **操作审计与本地保单原件 TTL 清理（`AuditLogsModal.tsx`、`WorkbenchSettingsPanel.tsx`）**：在 `z-50` 弹窗层级新增操作审计日志查看器，并在「设置」新增「本地保单原件保留与 TTL 清理」分区（支持 `fileRetentionDays` 配置、快捷预设与「立即清理过期文件」触发回执），全程保持既有白色/冷蓝配色与四字体规范。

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
