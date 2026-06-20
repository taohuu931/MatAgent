# MatAgent 技术审评与开发排期报告

> **生成日期**：2026-06-20
> **审评范围**：MatAgent Phase 1 完整闭环（插件骨架 → 配置系统 → LLM 分析 → ComfyUI 生成 → Texture Set 回填 → 质检规则 → 版本快照 → 导出）
> **审评依据**：`spec.md` 策划案、`task.md` 开发路线图、`CONTEXT.md` 领域术语表

---

## 执行摘要

MatAgent 是一款 Substance Painter 智能材质生成插件，通过 LLM 视觉分析 + ComfyUI Chord PBR 生成 + OpenCV 质检的闭环，实现"参考图 → 材质资产"的自动化生产流程。项目整体技术方案清晰，架构分层合理（UI → Orchestrator → Agents → Services → Utils），数据流单向且可追溯。

**核心风险集中在三个领域**：

1. **SP Python API 的线程模型限制**——SP 的 `substance_painter` 模块对非 UI 线程调用 Texture Set API 的支持程度不明，这是整个生成回填链路的单点风险（🔴 高风险）
2. **ComfyUI Chord 工作流的节点可配性**——Chord 工作流 JSON 内部节点 ID 可能随模型版本变化，硬编码节点 ID 会导致工作流断裂（🔴 高风险）
3. **SP 内嵌 Python 的依赖冲突**——opencv-python 安装到 SP 内嵌 Python 时可能与其自带库产生冲突，需提前验证（🟡 中风险）

**排期结论**：Phase 1 完整闭环建议 **30 个工作日**（含 4 天 Buffer），关键路径为「插件骨架 → 配置系统 → LLM Client → Orchestrator → 生成 Agent（含 Texture Set 回填）→ UI 集成」，预计在第 18 天达成 MVP 里程碑。质检、版本快照、导出三阶段可与核心流水线部分并行，最终在第 30 天完成生产就绪验收。

---

## 一、技术可行性总览

### 1.1 风险矩阵

| # | 阶段 | 核心技术点 | 风险等级 | 风险描述 |
|---|------|-----------|---------|---------|
| R1 | 插件骨架 | SP 插件注册机制 | 🟢 低 | SP 插件开发有成熟范式，plugin.json + \_\_init\_\_.py 标准结构 |
| R2 | 配置系统 | config.json 读写 + 热加载 | 🟢 低 | 纯文件 IO，无复杂逻辑 |
| R3 | LLM 分析 | 多模态消息体 + structured output | 🟡 中 | 4096px 图片 base64 可能超 token 限制；json_schema 在不同 provider 兼容性不一 |
| R4 | LLM 分析 | System Prompt 工程稳定性 | 🟡 中 | LLM 输出 6 字段 JSON 的稳定性依赖 Prompt 质量，需多轮调优 |
| R5 | ComfyUI 生成 | Chord 工作流节点 ID 耦合 | 🔴 高 | 节点 ID 硬编码 → 工作流版本变更即断裂 |
| R6 | ComfyUI 生成 | HTTP 轮询效率 + 取消机制 | 🟡 中 | 轮询间隔影响 UX；ComfyUI 端中断需额外 API 调用 |
| R7 | Texture Set 回填 | SP API 线程模型 | 🔴 高 | 后台线程调用 SP Texture Set API 可能不被支持或行为未定义 |
| R8 | Texture Set 回填 | 填充图层创建 + 通道挂载 | 🟡 中 | SP API 的 Texture Set / Layer / Channel 操作链路较长，需验证 API 覆盖度 |
| R9 | 质检规则 | opencv-python 在 SP Python 中的安装 | 🟡 中 | SP 内嵌 Python 可能有预装库版本冲突 |
| R10 | 质检规则 | Sobel/FFT 检测阈值标定 | 🟡 中 | 阈值需要样本数据标定，属于调参工作，初期精度可能不足 |
| R11 | 版本快照 | 纯文件存储的并发安全 | 🟢 低 | 单用户单进程场景，并发风险极低 |
| R12 | 版本快照 | 回滚覆盖 Texture Set | 🟡 中 | 依赖 R7/R8 的 SP API 能力 |
| R13 | 导出 | .spsm 智能材质导出 | 🟡 中 | SP API 是否暴露 .spsm 导出接口需验证 |

### 1.2 可行性结论

- **完全可行**：插件骨架、配置系统、LLM Client、版本快照存储、质检规则引擎（逻辑层面）
- **需验证后可行**：Texture Set 回填（SP API 线程模型）、Chord 工作流节点配置化、opencv-python 安装兼容性
- **存在替代方案**：若 SP API 不支持后台线程操作，可通过信号槽机制将 API 调用切回 UI 线程执行

---

## 二、分阶段详细审评

### 阶段 1：插件骨架

#### 技术可行性与风险

**风险等级：🟢 低**

SP 插件开发有成熟范式。`plugin.json` 声明插件元信息，`__init__.py` 通过 `substance_painter.ui` 模块注册菜单项和 Dock Widget。SP 8.3.1 的 Python API 文档覆盖了插件注册的基本流程。

**潜在风险点**：
- SP Python 版本为 3.9+，需确认具体小版本以避免语法兼容问题
- 插件目录路径含空格（`%USERPROFILE%\Documents\Adobe\Adobe Substance 3D Painter\python\`），需注意路径处理

#### 子任务清单

| # | 子任务 | 工时 | 优先级 | 风险 | 备注 |
|---|--------|------|--------|------|------|
| 1.1 | 创建项目目录结构（按 spec 第 9 节） | 0.5d | 🔴 | 🟢 | 一次性创建所有目录 |
| 1.2 | 编写 `plugin.json` 插件清单 | 0.5d | 🔴 | 🟢 | 名称/版本/入口/依赖声明 |
| 1.3 | 编写 `__init__.py` 注册菜单 + Dock Widget 空壳 | 1d | 🔴 | 🟢 | `Material → MatAgent` 菜单项 + 空 DockWidget |
| 1.4 | 编写 `requirements.txt` | 0.5d | 🟡 | 🟢 | requests, opencv-python, Pillow |
| 1.5 | 部署到 SP 插件目录 + 启动验证 | 0.5d | 🔴 | 🟢 | 确认菜单出现、Dock 可固定 |

**阶段工时：3 天**

#### Input / Output

- **Input**：spec.md 第 9 节项目结构定义
- **Output**：可加载的 SP 插件骨架（菜单 + 空 Dock Widget）

#### 验收标准（Definition of Done）

- [ ] SP 启动后菜单栏出现 `Material → MatAgent`
- [ ] 点击菜单项弹出可固定的 Dock Widget（空面板即可）
- [ ] 目录结构与 spec 第 9 节完全一致
- [ ] `requirements.txt` 可成功 `pip install`

---

### 阶段 2：配置系统

#### 技术可行性与风险

**风险等级：🟢 低**

纯文件 IO 操作，无复杂逻辑。`ConfigManager` 负责读取/写入 `config.json`，提供默认值回退。配置变更热加载可通过文件修改时间检测实现，或简单提示用户重启 SP。

**潜在风险点**：
- API Key 等敏感字段不应出现在日志中（spec 明确要求）
- 配置文件路径：插件根目录 vs SP 项目目录，需明确（spec 指定插件根目录）

#### 子任务清单

| # | 子任务 | 工时 | 优先级 | 风险 | 备注 |
|---|--------|------|--------|------|------|
| 2.1 | 定义 `config.json` 默认结构（LLM/ComfyUI/naming_rules 三节） | 0.5d | 🟡 | 🟢 | 含默认值 |
| 2.2 | 实现 `ConfigManager` 类（读取/写入/默认值回退） | 1d | 🟡 | 🟢 | 含 API Key 日志脱敏 |
| 2.3 | 配置编辑 UI（插件面板内嵌） | 1d | 🟡 | 🟢 | 表单式编辑 + 保存按钮 |
| 2.4 | 配置变更通知机制（热加载 or 提示重启） | 0.5d | 🟢 | 🟢 | 简单方案：提示重启 |

**阶段工时：3 天**

#### Input / Output

- **Input**：spec 第 5 节配置结构定义
- **Output**：可读写的配置系统 + 面板内配置编辑 UI

#### 验收标准（Definition of Done）

- [ ] 修改 `config.json` → 重启 SP → 新配置生效
- [ ] 配置缺失字段时自动回退默认值
- [ ] API Key 不出现在任何日志输出中
- [ ] 面板内可编辑并保存配置

---

### 阶段 3：LLM 风格分析

#### 技术可行性与风险

**风险等级：🟡 中**

LLM 视觉多模态调用是成熟技术，OpenAI 兼容协议广泛支持。但存在两个中风险点：

1. **图片 base64 编码的 token 消耗**：4096×4096 图片 base64 后可能超出 LLM 的上下文窗口限制。需在 `image_utils.resize_if_needed()` 中增加更激进的压缩策略（如长边压缩到 1024px 用于 LLM 分析，原始尺寸保留给 ComfyUI）
2. **structured output 兼容性**：`response_format: {"type": "json_schema", ...}` 在不同 OpenAI 兼容 provider（vLLM/Ollama 等）的行为不一致。部分 provider 不支持 `json_schema`，需降级为 `json_object` + Prompt 约束

**潜在风险点**：
- System Prompt 工程：6 字段输出的稳定性需多轮测试调优
- 网络超时：spec 指定 120s 超时，但部分 LLM 推理可能更久
- 风格参数融合：4 个前置参数转化为自然语言追加到 Prompt 尾部，需设计转化模板

#### 子任务清单

| # | 子任务 | 工时 | 优先级 | 风险 | 备注 |
|---|--------|------|--------|------|------|
| 3.1 | 实现 `utils/image_utils.py` — `resize_if_needed()` | 0.5d | 🔴 | 🟢 | Pillow 缩放，LLM 分析用小图 |
| 3.2 | 实现 `services/llm_client.py` — HTTP 客户端基础 | 1d | 🔴 | 🟡 | 构造函数读 ConfigManager，超时 120s |
| 3.3 | 实现 `analyze_image()` — 多模态消息体构建 | 1d | 🔴 | 🟡 | base64 编码 + system prompt + 可选描述 |
| 3.4 | 实现 structured output 解析（json_schema + 降级方案） | 1d | 🔴 | 🟡 | 优先 json_schema，降级 json_object + 正则提取 |
| 3.5 | 实现 `agents/analyzer.py` — 风格分析 Agent | 1d | 🔴 | 🟡 | 调 llm_client + 风格参数融合到 generated_prompt |
| 3.6 | System Prompt 工程与多轮调优 | 1d | 🔴 | 🟡 | 确保 6 字段稳定输出 |
| 3.7 | 单元测试（Mock API 返回） | 1d | 🟡 | 🟢 | 验证解析后 dict 结构 |
| 3.8 | 端到端验证（真实 LLM 调用） | 0.5d | 🔴 | 🟡 | 配好 API Key → 传图 → 拿到结构化 JSON |

**阶段工时：7 天**

#### Input / Output

- **Input**：参考图（JPEG/PNG/WebP，≤4096px）+ 可选文字描述 + 4 个风格参数
- **Output**：6 字段结构化 JSON（material_type, surface_features, color_palette, wear_level, texture_pattern, generated_prompt）

#### 验收标准（Definition of Done）

- [ ] 输入参考图 + 参数 → 拿到含融合 Prompt 的完整 JSON
- [ ] 6 个字段全部正确填充，无缺失
- [ ] `generated_prompt` 尾部包含风格参数的自然语言描述
- [ ] 不支持 json_schema 的 provider 可通过降级方案正常工作
- [ ] 4096px 图片不因 token 超限而失败

---

### 阶段 4：ComfyUI 材质生成

#### 技术可行性与风险

**风险等级：🔴 高（核心风险阶段）**

ComfyUI API 调用本身是成熟的 HTTP 接口，但存在两个高风险点：

1. **Chord 工作流节点 ID 耦合（R5）**：`chord_pbr.json` 中的节点 ID 是 ComfyUI 工作流编辑器自动生成的，不同版本的 Chord 工作流节点 ID 不同。如果硬编码节点 ID 来替换 `prompt` 和 `reference_image`，一旦用户使用了不同版本的 Chord 工作流，替换会失效。
   - **对策**：设计节点 ID 的可配置化方案——在工作流 JSON 中通过节点 `class_type` 或 `title` 字段定位目标节点，而非硬编码 ID。在 `config.json` 中增加 `comfyui.node_mapping` 配置项，允许用户覆盖节点定位规则。

2. **生成耗时与取消机制（R6）**：Chord 生成 5 通道 PBR 贴图可能需要 30s~3min。HTTP 轮询效率影响 UX，取消逻辑需要调用 ComfyUI 的 `/interrupt` API。
   - **对策**：轮询间隔采用渐进策略（前 10s 间隔 1s，之后间隔 3s）；取消时先调 `/interrupt` 再清理本地状态。

**潜在风险点**：
- ComfyUI `get_progress()` 的进度计算：`/history/{prompt_id}` 在任务完成前可能不返回进度数据，需改用 `/queue` 或 websocket 获取实时进度
- 5 张贴图的输出节点定位：需解析 ComfyUI 输出结构，正确映射到 5 个 PBR 通道

#### 子任务清单

| # | 子任务 | 工时 | 优先级 | 风险 | 备注 |
|---|--------|------|--------|------|------|
| 4.1 | 实现 `services/comfyui_client.py` — `ping()` + `submit_workflow()` | 1d | 🔴 | 🟡 | 含节点 ID 可配置化定位逻辑 |
| 4.2 | 实现进度轮询 `get_progress()` — 渐进式轮询策略 | 1d | 🔴 | 🟡 | 评估 `/queue` vs `/history` vs websocket |
| 4.3 | 实现结果获取 `get_result()` — 5 通道贴图提取 | 1d | 🔴 | 🟡 | 解析输出节点，映射 PBR 通道 |
| 4.4 | 实现取消机制 — `/interrupt` API + 本地清理 | 0.5d | 🟡 | 🟡 | 中断 ComfyUI 任务 + 清理临时文件 |
| 4.5 | 设计 `config.json` 中 `comfyui.node_mapping` 配置结构 | 0.5d | 🔴 | 🔴 | 节点 ID 可配置化的核心设计 |
| 4.6 | 实现 `agents/generator.py` — 生成 Agent 主体 | 1.5d | 🔴 | 🟡 | 调 comfyui_client + 进度回调 |
| 4.7 | 内嵌 `comfyui_workflows/chord_pbr.json` + 节点映射验证 | 1d | 🔴 | 🔴 | 确保工作流 JSON 可正确替换节点 |
| 4.8 | 单元测试（Mock ComfyUI API） | 1d | 🟡 | 🟢 | 验证提交/轮询/结果/取消 |
| 4.9 | 端到端验证（真实 ComfyUI + Chord） | 1d | 🔴 | 🔴 | 产出 5 张临时贴图 |

**阶段工时：8.5 天**

#### Input / Output

- **Input**：`generated_prompt`（来自分析 Agent）+ 原始参考图 + 当前 Texture Set
- **Output**：5 张 PBR 通道贴图（Base Color, Normal, Roughness, Metallic, AO）的临时文件路径

#### 验收标准（Definition of Done）

- [ ] ComfyUI 不可达时，ping() 返回 False 并给出明确错误提示
- [ ] 提交工作流 → 轮询进度 → 获取 5 张贴图，全流程无异常
- [ ] 进度回调能实时反映生成进度（0%~100%）
- [ ] 取消操作能中断 ComfyUI 任务并清理临时文件
- [ ] 不同版本的 Chord 工作流可通过 node_mapping 配置正常工作

---

### 阶段 5：Texture Set 回填

#### 技术可行性与风险

**风险等级：🔴 高（关键路径瓶颈）**

这是整个项目技术风险最高的阶段。SP 8.3.1 的 Python API（`substance_painter` 模块）对 Texture Set 的操作能力是核心未知量：

1. **线程模型限制（R7）**：Orchestrator 在后台线程执行，但 SP 的 Qt-based API 可能要求在 UI 线程操作 Texture Set。如果后台线程直接调用 SP API 创建填充图层，可能导致崩溃或未定义行为。
   - **对策**：使用 Qt 信号槽机制将 SP API 调用切换到 UI 线程执行。Orchestrator 后台线程生成贴图后，通过信号通知 UI 线程执行 Texture Set 回填操作。

2. **API 覆盖度（R8）**：SP Python API 是否暴露了"创建填充图层 + 挂载贴图到指定通道"的完整接口需验证。SP 的图层系统包含 Fill Layer、Paint Layer、Mask 等多种类型，Fill Layer 的贴图挂载 API 需要确认。
   - **对策**：在阶段 1 完成后立即进行 SP API 调研（spike），验证关键 API 的可用性。如果 API 不足，降级为"导出贴图到文件 + 用户手动导入"的半自动模式。

**潜在风险点**：
- 5 个 PBR 通道与 SP Texture Set 通道的映射关系（SP 的通道命名与 PBR 标准命名可能不同）
- 填充图层创建后的可见性和混合模式设置

#### 子任务清单

| # | 子任务 | 工时 | 优先级 | 风险 | 备注 |
|---|--------|------|--------|------|------|
| 5.1 | SP API Spike — 验证 Texture Set / Fill Layer / Channel API | 1.5d | 🔴 | 🔴 | **关键前置验证**，决定回填方案 |
| 5.2 | 设计线程安全方案 — Qt 信号槽跨线程调用 | 1d | 🔴 | 🔴 | 后台线程 → UI 线程的安全切换 |
| 5.3 | 实现 PBR 通道 → SP 通道映射逻辑 | 0.5d | 🔴 | 🟡 | 5 通道映射表 |
| 5.4 | 实现 Texture Set 回填核心逻辑 | 1.5d | 🔴 | 🔴 | 创建 Fill Layer + 挂载贴图 |
| 5.5 | 回填错误处理与降级方案 | 0.5d | 🟡 | 🟡 | API 不足时降级为文件导出 |
| 5.6 | 端到端验证 — 生成 → 回填 → SP 3D View 可见 | 1d | 🔴 | 🔴 | 材质预览可见 |

**阶段工时：6 天**

#### Input / Output

- **Input**：5 张 PBR 通道贴图临时文件 + 当前 Texture Set 引用
- **Output**：SP 当前 Texture Set 中创建的填充图层（挂载 5 通道贴图），3D View 中可见材质预览

#### 验收标准（Definition of Done）

- [ ] 生成完成后，SP 当前 Texture Set 自动创建填充图层
- [ ] 5 个 PBR 通道贴图正确挂载到对应通道
- [ ] SP 3D View 中可见材质预览
- [ ] 回填过程不阻塞 UI 线程（通过信号槽切换）
- [ ] 回填失败时给出明确错误提示

---

### 阶段 6：质检规则引擎

#### 技术可行性与风险

**风险等级：🟡 中**

OpenCV 质检规则在技术上是成熟的图像处理算法，但存在两个中风险点：

1. **opencv-python 安装兼容性（R9）**：SP 内嵌 Python 环境可能预装了部分库（如 numpy），opencv-python 的安装可能与现有库产生版本冲突。
   - **对策**：优先尝试 `pip install opencv-python`；若冲突，尝试 `opencv-python-headless`（无 GUI 依赖）；最坏情况手动复制 cv2 模块到 SP Python 的 site-packages。

2. **检测阈值标定（R10）**：Sobel 接缝检测和 FFT 重复纹理检测的阈值需要样本数据标定。初期阈值可能过于敏感（误报多）或不够敏感（漏报多）。
   - **对策**：Phase 1 使用保守阈值（宁可漏报不误报），在 config.json 中暴露阈值参数供后续调优。收集美术反馈后迭代标定。

**潜在风险点**：
- 质检触发时机为用户手动触发（spec 明确），简化了自动质检的复杂度
- 质检报告 HTML 嵌入 Dock Widget 展示，需注意 Qt 富文本渲染能力

#### 子任务清单

| # | 子任务 | 工时 | 优先级 | 风险 | 备注 |
|---|--------|------|--------|------|------|
| 6.1 | 验证 opencv-python 在 SP Python 中的安装 | 0.5d | 🔴 | 🟡 | **前置验证**，确认依赖兼容 |
| 6.2 | 实现 `utils/image_utils.py` — `check_resolution()` | 0.5d | 🟡 | 🟢 | 读取图像元数据 |
| 6.3 | 实现 `utils/naming.py` — `check_naming()` | 0.5d | 🟡 | 🟢 | 文件名比对 ConfigManager 命名模板 |
| 6.4 | 实现 `detect_seams()` — Sobel 边缘检测 + 梯度一致性 | 1d | 🔴 | 🟡 | 含阈值参数化 |
| 6.5 | 实现 `detect_tiling()` — FFT 频域峰值检测 | 1d | 🔴 | 🟡 | 含阈值参数化 |
| 6.6 | 实现 `agents/inspector.py` — 质检引擎主体 | 1d | 🔴 | 🟡 | 汇总 QCReport + 自动触发版本快照 |
| 6.7 | 质检报告 UI — HTML 富文本面板 | 1d | 🟡 | 🟢 | ✅/❌ 列表 + 缺陷坐标 |
| 6.8 | 阈值标定与样本测试 | 1d | 🟡 | 🟡 | 保守阈值 + config.json 暴露参数 |
| 6.9 | 单元测试 | 1d | 🟡 | 🟢 | 传入有缺陷贴图 → 准确检测 |

**阶段工时：7.5 天**

#### Input / Output

- **Input**：当前 Texture Set 的 5 张通道贴图 + 项目配置（分辨率/命名规则/检测阈值）
- **Output**：QCReport（含每项检测结果 ✅/❌ + 缺陷坐标 + 汇总统计）+ HTML 报告面板

#### 验收标准（Definition of Done）

- [ ] 传入有接缝的贴图 → 准确检测并标注坐标
- [ ] 传入有重复纹理的贴图 → 准确检测并标注
- [ ] 分辨率不符合项目设置时标记未通过
- [ ] 命名不符合规则时标记未通过
- [ ] 报告面板正确展示 ✅/❌ 列表
- [ ] 质检完成后自动触发 QC 类型版本快照

---

### 阶段 7：版本快照管理

#### 技术可行性与风险

**风险等级：🟢 低（存储） / 🟡 中（回滚）**

版本快照的存储部分是纯文件 IO，风险极低。但回滚操作依赖 SP API 的 Texture Set 操作能力（与阶段 5 共享 R7/R8 风险）。

**潜在风险点**：
- 快照递增版本号的并发安全（单用户场景风险极低）
- 回滚操作的原子性（回滚中途失败的处理）
- 快照存储空间管理（5 张贴图 × 多版本可能占用较多磁盘）

#### 子任务清单

| # | 子任务 | 工时 | 优先级 | 风险 | 备注 |
|---|--------|------|--------|------|------|
| 7.1 | 实现 `versioning/index.py` — 版本索引管理 | 1d | 🟡 | 🟢 | index.json 读写 + 增删查 |
| 7.2 | 实现 `versioning/snapshot.py` — `create_snapshot()` | 1d | 🔴 | 🟢 | 三种类型快照创建 |
| 7.3 | 实现 `load_snapshot()` — 快照加载 | 0.5d | 🟡 | 🟢 | 按版本 ID 加载 |
| 7.4 | 实现 `rollback()` — 回滚覆盖 Texture Set | 1d | 🔴 | 🟡 | 依赖 SP API（复用阶段 5 方案） |
| 7.5 | Orchestrator 集成 — 各阶段自动触发快照 | 0.5d | 🔴 | 🟢 | 分析/生成/质检完成时自动创建 |
| 7.6 | 历史版本 UI — 版本列表面板 + 回滚交互 | 1.5d | 🟡 | 🟢 | 列表 + 详情预览 + 回滚确认 |
| 7.7 | 单元测试 — 创建/加载/回滚各类型快照 | 1d | 🟡 | 🟢 | 状态转换全覆盖 |

**阶段工时：6.5 天**

#### Input / Output

- **Input**：Orchestrator 各阶段产出物（分析 JSON / 生成贴图 / 质检报告）+ SP 项目路径
- **Output**：`.matagent/versions/` 目录下的版本快照文件 + index.json 索引 + 历史版本 UI

#### 验收标准（Definition of Done）

- [ ] 分析完成 → 自动创建 `v{idx}_analysis.json` 快照
- [ ] 生成完成 → 自动创建 `v{idx}_generation/` 目录（5 贴图 + metadata.json）
- [ ] 质检完成 → 自动创建 `v{idx}_qc_report.json` 快照
- [ ] 历史版本面板正确展示所有版本（类型图标 + 时间戳 + 描述）
- [ ] 选择历史版本 → 确认回滚 → Texture Set 恢复到快照状态

---

### 阶段 8：资产导出

#### 技术可行性与风险

**风险等级：🟡 中**

贴图导出（PNG/EXR）是成熟的图像格式转换，风险低。智能材质导出（.spsm）依赖 SP API 是否暴露导出接口，需验证。

**潜在风险点**：
- `.spsm` 导出 API 的可用性（R13）
- EXR 格式的色彩空间处理
- 导出目录的用户选择交互

#### 子任务清单

| # | 子任务 | 工时 | 优先级 | 风险 | 备注 |
|---|--------|------|--------|------|------|
| 8.1 | 实现贴图导出 — PNG/EXR 格式转换 | 1d | 🟡 | 🟢 | 从 Texture Set 提取 5 通道贴图 |
| 8.2 | 验证 SP API `.spsm` 导出能力 | 0.5d | 🟡 | 🟡 | **前置验证** |
| 8.3 | 实现智能材质导出 — `.spsm` | 1d | 🟡 | 🟡 | 若 API 不可用则降级标注 |
| 8.4 | 实现质检报告 + 版本元数据导出（JSON） | 0.5d | 🟢 | 🟢 | 序列化现有数据结构 |
| 8.5 | 导出 UI — 配置弹窗 + 进度条 | 1d | 🟡 | 🟢 | 格式选择 + 导出项选择 + 目标路径 |
| 8.6 | 端到端验证 — 导出产物可被其他引擎导入 | 0.5d | 🟡 | 🟡 | UE/Unity/Maya 导入验证 |

**阶段工时：4.5 天**

#### Input / Output

- **Input**：当前 Texture Set + 当前版本快照数据 + 用户导出配置
- **Output**：通道贴图（PNG/EXR）+ 智能材质（.spsm）+ 质检报告（JSON）+ 版本元数据（JSON）

#### 验收标准（Definition of Done）

- [ ] 5 通道贴图可导出为 PNG 和 EXR 格式
- [ ] 导出的贴图可被 Unreal Engine / Unity 正确导入
- [ ] 智能材质可导出为 `.spsm`（若 API 支持）
- [ ] 质检报告和版本元数据可导出为 JSON
- [ ] 导出 UI 交互完整，进度条正确显示

---

## 三、阻塞依赖关系与关键路径

### 3.1 依赖关系图

```
阶段1: 插件骨架 ──────────────────────────────────────────────────────┐
  │                                                                   │
  ├──→ 阶段2: 配置系统 ──┐                                            │
  │                      │                                            │
  │    ┌─────────────────┘                                            │
  │    │                                                              │
  │    ├──→ 阶段3: LLM分析 ──┐                                       │
  │    │                      │                                       │
  │    │    ┌─────────────────┘                                       │
  │    │    │                                                         │
  │    │    ├──→ 阶段4: ComfyUI生成 ──┐                               │
  │    │    │                          │                              │
  │    │    │    ┌─────────────────────┘                              │
  │    │    │    │                                                    │
  │    │    │    ├──→ 阶段5: Texture Set回填 ← 关键路径瓶颈           │
  │    │    │    │                    │                               │
  │    │    │    │    ┌───────────────┘                               │
  │    │    │    │    │                                               │
  │    │    │    │    ├──→ 阶段7: 版本快照 (存储部分可并行)           │
  │    │    │    │    │                    │                          │
  │    │    │    │    │                    ├──→ 阶段7: 回滚 (依赖S5)  │
  │    │    │    │    │                                               │
  │    │    │    │    └──→ 阶段6: 质检规则 (可与S5部分并行)           │
  │    │    │    │                          │                         │
  │    │    │    │                          └──→ 阶段8: 导出          │
  │    │    │    │                                                    │
  │    │    │    └──→ 阶段8: 导出 (依赖 S5+S6+S7)                     │
  │    │    │                                                         │
  │    │    └──→ (阶段4产出可独立验证)                                │
  │    │                                                              │
  │    └──→ (阶段3产出可独立验证)                                     │
  │                                                                   │
  └──→ (阶段1是所有阶段的前置)                                        │
```

### 3.2 关键路径

```
阶段1(3d) → 阶段2(3d) → 阶段3(7d) → 阶段4(8.5d) → 阶段5(6d) → UI集成(2d)
                                                                    │
                                                              MVP里程碑(第29.5d)
```

**关键路径总长：29.5 天**（不含 Buffer）

### 3.3 并行机会

| 并行任务组 | 前置条件 | 并行窗口 |
|-----------|---------|---------|
| 阶段6质检规则（6.1~6.5） | 阶段1完成 + opencv验证 | 与阶段3/4并行 |
| 阶段7版本快照存储（7.1~7.3） | 阶段1完成 | 与阶段3/4并行 |
| 阶段6质检UI（6.7）+ 阶段7版本UI（7.6） | 阶段1完成 | 与阶段5并行 |
| 阶段8导出（8.1~8.4） | 阶段5完成 | 与阶段6/7后期并行 |

### 3.4 关键瓶颈节点

| 瓶颈 | 原因 | 影响 | 对策 |
|------|------|------|------|
| **阶段5 SP API Spike** | SP API 线程模型未知 | 若不支持后台线程，需重构 Orchestrator 架构 | 阶段1完成后立即启动 Spike，不等待阶段2~4 |
| **阶段4 Chord 工作流适配** | 节点 ID 耦合 | 工作流版本变更即断裂 | 设计 node_mapping 配置化方案 |
| **阶段3 LLM Prompt 调优** | 6 字段输出稳定性 | 输出不稳定导致后续流程数据异常 | 预留 1 天多轮调优时间 |

---

## 四、甘特图排期

### 4.1 排期总览（30 个工作日，含 4 天 Buffer）

```
工作日:  1  2  3  4  5  6  7  8  9  10 11 12 13 14 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30
         ─────────────────────────────────────────────────────────────────────────────────────────────
阶段1    ██████████                                          [插件骨架 3d]
阶段2                ██████████                              [配置系统 3d]
阶段3                       ████████████████████             [LLM分析 7d]
阶段4                                          ██████████████████████      [ComfyUI生成 8.5d]
阶段Spike          ████                                      [SP API Spike 1.5d ← 提前并行]
阶段5                                                            ████████████████          [Texture Set回填 6d]
阶段6                    ████████████████████                           [质检规则 7.5d ← 并行]
阶段7                              ████████████████████                 [版本快照 6.5d ← 并行]
阶段8                                                                     ██████████████  [导出 4.5d]
UI集成                                                                        ██████      [2d]
Buffer                                                                                  ████████  [4d]
         ─────────────────────────────────────────────────────────────────────────────────────────────
里程碑:                              M0(第10d)              M1(第21d)        M2(第24d)  M3(第28d)  M4(第30d)
```

### 4.2 详细排期表

| 工作日 | 阶段 | 任务 | 并行任务 | 里程碑 |
|--------|------|------|---------|--------|
| D1-D2 | 阶段1 | 1.1~1.4 目录结构/plugin.json/requirements | — | — |
| D2-D3 | 阶段1 | 1.3~1.5 __init__.py + 部署验证 | **Spike: 5.1 SP API 调研（D2-D3.5）** | — |
| D4-D6 | 阶段2 | 2.1~2.4 配置系统全部 | **Spike: 5.1 SP API 调研（D3.5-D4）** | — |
| D7-D13 | 阶段3 | 3.1~3.8 LLM 分析全部 | — | — |
| D8-D13 | — | — | **6.1 opencv 验证（D8）** | — |
| D9-D15 | — | — | **6.2~6.5 质检工具函数（D9-D12）** | — |
| D10 | — | — | — | **M0: 服务连通（LLM Client 可调通）** |
| D14-D21.5 | 阶段4 | 4.1~4.9 ComfyUI 生成全部 | — | — |
| D13-D18.5 | — | — | **7.1~7.3 版本快照存储（D13-D15.5）** | — |
| D15.5-D18 | — | — | **6.6~6.8 质检引擎+报告UI（D15.5-D18.5）** | — |
| D16-D18 | — | — | **7.4~7.5 快照回滚+Orchestrator集成（D16-D17.5）** | — |
| D22-D27 | 阶段5 | 5.2~5.6 Texture Set 回填 | — | — |
| D22-D23.5 | — | — | **7.6~7.7 版本UI+测试（D22-D24.5）** | — |
| D21.5 | — | — | — | **M1: MVP 闭环（LLM+ComfyUI 可跑通）** |
| D24-D27 | — | — | **6.9 质检单元测试（D24-D25）** | — |
| D26-D28 | 阶段8 | 8.1~8.6 导出全部 | — | — |
| D27-D28 | — | UI集成 | — | — |
| D28 | — | — | — | **M2: 可追溯（版本快照可回滚）** |
| D28 | — | — | — | **M3: 质量可控（质检+导出完成）** |
| D29-D30 | Buffer | 集成测试 + Bug 修复 | — | — |
| D30 | — | — | — | **M4: 生产就绪** |

### 4.3 串行 vs 并行任务标注

| 类型 | 任务 | 说明 |
|------|------|------|
| **串行（关键路径）** | 阶段1→2→3→4→5 | 核心数据流依赖，不可并行 |
| **串行（关键路径）** | 阶段5→UI集成 | 回填完成后才能集成完整 UI |
| **并行** | 阶段6质检（6.1~6.5） | 仅依赖阶段1，与阶段3/4并行 |
| **并行** | 阶段7快照存储（7.1~7.3） | 仅依赖阶段1，与阶段3/4并行 |
| **并行** | 阶段6质检UI + 阶段7版本UI | 仅依赖阶段1，与阶段5并行 |
| **并行** | 阶段8导出（部分） | 依赖阶段5，与阶段6/7后期并行 |
| **提前并行** | Spike 5.1 SP API 调研 | 阶段1完成后立即启动，不等待阶段2~4 |

---

## 五、里程碑节点

| 里程碑 | 目标日期 | 验收标准 | 关键交付物 |
|--------|---------|---------|-----------|
| **M0: 服务连通** | D10 | LLM Client 可独立调通真实 API，返回结构化 JSON | `llm_client.py` + `analyzer.py` 可运行 |
| **M1: MVP 闭环** | D21.5 | ComfyUI + Chord 可跑通，产出 5 张贴图（不要求回填 SP） | `comfyui_client.py` + `generator.py` 可运行 |
| **M2: SP 内闭环** | D27 | 生成 → 回填 → SP 3D View 可见材质预览 | 完整流水线 + Texture Set 回填可用 |
| **M3: 可追溯+质量可控** | D28 | 版本快照可浏览/回滚 + 质检报告可读 + 导出一键完成 | 版本管理 + 质检 + 导出全部功能 |
| **M4: 生产就绪** | D30 | 美术人员可独立完成「参考图→资产」全流程 | Phase 1 全部通过验收 |

### 里程碑依赖关系

```
M0(服务连通) → M1(MVP闭环) → M2(SP内闭环) → M3(可追溯+质量可控) → M4(生产就绪)
     D10           D21.5           D27              D28                  D30
```

---

## 六、技术债务与扩展预留点

### 6.1 已知技术债务

| # | 技术债务 | 产生原因 | 影响 | 清偿计划 |
|---|---------|---------|------|---------|
| TD1 | Chord 工作流节点 ID 硬编码风险 | 初期 node_mapping 设计可能不完善 | 工作流版本变更时需手动适配 | Phase 2 实现自动节点检测 |
| TD2 | 质检阈值保守（倾向漏报） | 缺乏样本数据标定 | 部分缺陷可能漏检 | 收集美术反馈后迭代标定 |
| TD3 | LLM Prompt 工程未充分优化 | 初期快速实现 | 6 字段输出偶尔不稳定 | Phase 2 系统性 Prompt 优化 |
| TD4 | ComfyUI 进度轮询 vs WebSocket | Phase 1 用 HTTP 轮询 | 进度反馈有延迟 | Phase 2 迁移到 WebSocket |
| TD5 | 配置热加载未实现 | Phase 1 用提示重启方案 | 配置变更需重启 SP | Phase 2 实现文件监听热加载 |
| TD6 | .spsm 导出可能不可用 | SP API 覆盖度未知 | 智能材质导出可能降级 | 验证 API 后决定方案 |

### 6.2 扩展预留点

| # | 扩展点 | 预留位置 | Phase 2 用途 |
|---|--------|---------|-------------|
| EX1 | Orchestrator 状态机支持批量 | `orchestrator.py` 状态枚举 | 批量 Texture Set 处理 |
| EX2 | Inspector 支持额外检测项 | `inspector.py` 检测项列表 | LLM 视觉质检 |
| EX3 | Generator 支持高级图层结构 | `generator.py` 输出结构 | 生成器/蒙版/混合模式 |
| EX4 | ConfigManager 支持多 LLM Provider | `config.json` llm 节 | 多模型切换 |
| EX5 | 版本快照支持差异对比 | `snapshot.py` | 版本对比功能 |
| EX6 | node_mapping 配置化 | `config.json` comfyui 节 | 工作流版本兼容 |
| EX7 | 质检阈值参数化 | `config.json` inspection 节 | 阈值调优 |
| EX8 | 导出格式可扩展 | `exporter` 接口 | 额外导出格式 |

### 6.3 Buffer 时间分配

| Buffer 用途 | 天数 | 分配位置 |
|------------|------|---------|
| SP API Spike 结果不理想时的架构调整 | 1.5d | D29 |
| ComfyUI Chord 工作流适配调试 | 1d | D29 |
| 集成测试 + Bug 修复 | 1d | D30 |
| LLM Prompt 调优额外轮次 | 0.5d | D13（阶段3内部） |
| **合计** | **4d** | — |

---

## 七、风险与对策矩阵

| # | 风险项 | 等级 | 影响 | 对策 | Buffer 天数 |
|---|--------|------|------|------|------------|
| R1 | SP API 不支持后台线程操作 Texture Set | 🔴 高 | 回填方案需重构 | Spike 提前验证 + Qt 信号槽跨线程方案 + 降级为文件导出 | 1.5d |
| R2 | Chord 工作流节点 ID 随版本变化 | 🔴 高 | 工作流替换失效 | node_mapping 配置化 + class_type 定位 | 1d |
| R3 | opencv-python 与 SP Python 冲突 | 🟡 中 | 质检功能不可用 | 尝试 headless 版本 + 手动安装 + 降级为 Pillow-only 方案 | 0.5d |
| R4 | LLM 6 字段输出不稳定 | 🟡 中 | 后续流程数据异常 | Prompt 多轮调优 + JSON 解析容错 + 降级 json_object | 0.5d |
| R5 | 4096px 图片 base64 超 token 限制 | 🟡 中 | LLM 分析失败 | LLM 分析用压缩图（长边 1024px）+ 原图保留给 ComfyUI | 0d（设计内解决） |
| R6 | ComfyUI 生成耗时过长影响 UX | 🟡 中 | 用户等待体验差 | 渐进式轮询 + 进度条 + 取消机制 | 0d（设计内解决） |
| R7 | SP API 不暴露 .spsm 导出接口 | 🟡 中 | 智能材质导出不可用 | 降级为仅导出贴图 + 标注限制 | 0d（降级处理） |
| R8 | 质检阈值误报/漏报率高 | 🟡 中 | 质检可信度低 | 保守阈值 + 参数化 + 后续迭代标定 | 0d（设计内解决） |
| R9 | json_schema 在部分 provider 不支持 | 🟡 中 | structured output 失败 | 降级为 json_object + Prompt 约束 + 正则提取 | 0d（设计内解决） |
| R10 | SP 内嵌 Python 版本兼容问题 | 🟢 低 | 部分 Python 3.9+ 语法不可用 | 确认 SP 8.3.1 Python 具体版本 + 避免前沿语法 | 0d |

### 风险应对优先级

1. **立即行动（阶段1完成后）**：R1 SP API Spike — 这是最高优先级的风险验证
2. **阶段3启动时**：R4 LLM Prompt 调优 + R5 图片压缩策略
3. **阶段4启动时**：R2 Chord 工作流 node_mapping 设计
4. **阶段6启动时**：R3 opencv 安装验证
5. **贯穿全程**：R9 json_schema 降级方案作为防御性编程

---

## 八、总工时汇总

### 8.1 按阶段汇总

| 阶段 | 子任务数 | 工时（人天） | 风险等级 | 关键路径 |
|------|---------|-------------|---------|---------|
| 阶段1: 插件骨架 | 5 | 3.0 | 🟢 低 | ✅ |
| 阶段2: 配置系统 | 4 | 3.0 | 🟢 低 | ✅ |
| 阶段3: LLM 分析 | 8 | 7.0 | 🟡 中 | ✅ |
| 阶段4: ComfyUI 生成 | 9 | 8.5 | 🔴 高 | ✅ |
| 阶段5: Texture Set 回填 | 6 | 6.0 | 🔴 高 | ✅ |
| 阶段6: 质检规则 | 9 | 7.5 | 🟡 中 | ❌（并行） |
| 阶段7: 版本快照 | 7 | 6.5 | 🟢/🟡 | ❌（并行） |
| 阶段8: 导出 | 6 | 4.5 | 🟡 中 | ❌（并行） |
| UI 集成 | — | 2.0 | 🟡 中 | ✅ |
| SP API Spike | 1 | 1.5 | 🔴 高 | ✅（提前并行） |
| Buffer | — | 4.0 | — | — |
| **合计** | **55** | **53.5** | — | — |

### 8.2 关键路径工时

```
阶段1(3d) + 阶段2(3d) + 阶段3(7d) + 阶段4(8.5d) + 阶段5(6d) + UI集成(2d) = 29.5d
+ Buffer(4d) = 33.5d → 取整 30 个工作日（并行任务压缩了总工期）
```

### 8.3 并行压缩效果

| 指标 | 值 |
|------|-----|
| 串行总工时 | 49.5 人天（不含 Buffer） |
| 并行压缩后工期 | 26 人天（不含 Buffer） |
| 压缩比 | 47.5% |
| 含 Buffer 总工期 | 30 人天 |

### 8.4 人力建议

| 方案 | 人力 | 工期 | 说明 |
|------|------|------|------|
| 单人全栈 | 1 人 | 30 工作日 | 串行执行关键路径，并行任务延后 |
| 双人协作 | 2 人 | 22 工作日 | 1 人跟关键路径，1 人做并行任务 |
| 三人团队 | 3 人 | 18 工作日 | 关键路径 1 人 + 质检 1 人 + 版本/导出 1 人 |

> **建议**：双人协作方案性价比最高。1 人专注关键路径（阶段1→2→3→4→5→UI），另 1 人并行推进阶段6（质检）+ 阶段7（版本快照）+ 阶段8（导出），预计 22 个工作日完成。

---

## 附录 A：SP API 关键接口调研清单

> 阶段 5 Spike 需验证以下 SP Python API 接口：

| # | API 接口 | 用途 | 验证优先级 |
|---|---------|------|-----------|
| 1 | `substance_painter.textureset` | 获取当前 Texture Set | 🔴 |
| 2 | `substance_painter.textureset.TextureSet` | Texture Set 对象操作 | 🔴 |
| 3 | `substance_painter.layers` | 图层操作（创建/删除/修改） | 🔴 |
| 4 | `substance_painter.layers.create_fill_layer()` | 创建填充图层 | 🔴 |
| 5 | Fill Layer 贴图挂载 API | 将贴图挂载到指定通道 | 🔴 |
| 6 | `substance_painter.ui` | Dock Widget 注册 | 🟢 |
| 7 | SP API 线程安全文档/测试 | 确认是否支持后台线程调用 | 🔴 |
| 8 | `.spsm` 导出 API | 智能材质导出 | 🟡 |
| 9 | `substance_painter.project` | 项目路径获取 | 🟡 |
| 10 | 通道枚举/常量 | PBR 通道映射 | 🟡 |

---

## 附录 B：Chord 工作流 node_mapping 配置结构设计

```json
{
  "comfyui": {
    "base_url": "http://localhost:8188",
    "node_mapping": {
      "prompt_node": {
        "locate_by": "class_type",
        "class_type": "CLIPTextEncode",
        "field": "text",
        "fallback_title": "正向提示词"
      },
      "reference_image_node": {
        "locate_by": "class_type",
        "class_type": "LoadImage",
        "field": "image",
        "fallback_title": "参考图"
      },
      "output_nodes": {
        "base_color": {"class_type": "SaveImage", "title_contains": "base_color"},
        "normal": {"class_type": "SaveImage", "title_contains": "normal"},
        "roughness": {"class_type": "SaveImage", "title_contains": "roughness"},
        "metallic": {"class_type": "SaveImage", "title_contains": "metallic"},
        "ambient_occlusion": {"class_type": "SaveImage", "title_contains": "ao"}
      }
    }
  }
}
```

---

## 附录 C：LLM 分析 System Prompt 模板（参考）

```
你是一位专业的材质分析师。请分析提供的参考图片，输出以下 JSON 结构：

{
  "material_type": "材质类型（如：金属、木材、石材、布料、塑料等）",
  "surface_features": ["表面特征列表（如：锈蚀、划痕、凹凸、裂纹等）"],
  "color_palette": ["十六进制颜色码列表，3-5个主色"],
  "wear_level": "磨损程度（轻度/中度/重度）",
  "texture_pattern": "纹理图案（随机/规则/方向性/混合）",
  "generated_prompt": "用于 PBR 材质生成的英文描述，需包含以上所有分析结果"
}

要求：
1. 严格按照 JSON 格式输出，不要输出其他内容
2. color_palette 中的颜色使用 #RRGGBB 格式
3. generated_prompt 需详细描述材质的视觉特征，适用于 AI 图像生成
4. 生成的 prompt 末尾将追加用户风格参数，你只需输出材质本身的描述
```

---

*报告结束*
