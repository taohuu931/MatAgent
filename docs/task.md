# MatAgent 开发路线图

> 基于 `spec.txt` 策划案拆分，按依赖时序排列。每项任务标注优先级（🔴 核心路径 / 🟡 重要支撑 / 🟢 体验增强）和预计复杂度。

---

## Phase 0：基础设施搭建

> **目标**：项目可跑、可配置、可连通外部服务。后续所有 Phase 的基石。

### 0.1 项目脚手架 🔴

- [ ] 创建目录结构（按 spec 第 9 节）
- [ ] 编写 `plugin.json`（SP 插件清单，声明名称 / 版本 / 入口 / 依赖）
- [ ] 编写 `__init__.py`（注册 SP 菜单项 `Material → MatAgent`，创建 Dock Widget 空壳）
- [ ] 编写 `requirements.txt`（`requests`, `opencv-python`, `Pillow`）
- [ ] 验证：拷贝到 SP 插件目录，SP 启动后菜单栏出现 `Material → MatAgent`

### 0.2 配置系统 🟡

- [ ] 定义 `config.json` 默认结构（LLM / ComfyUI / naming_rules 三节）
- [ ] 实现 `ConfigManager`：读取 / 写入 / 默认值回退
- [ ] 配置变更热加载（或提示用户重启 SP）
- [ ] 验证：修改 `config.json` → 重启 → 新配置生效

### 0.3 LLM 服务层 🔴

- [ ] 实现 `services/llm_client.py`
  - 构造函数：从 ConfigManager 读取 `base_url` / `api_key` / `model`
  - `analyze_image(image_path, optional_description) → dict`
    - 构建 OpenAI 兼容 `/v1/chat/completions` 请求
    - 多模态消息体：`image_url` (base64) + `text` (system prompt + 可选描述)
    - 指定 `response_format: {"type": "json_schema", ...}`（分析 Agent 的 6 字段输出 schema）
    - 超时 120s，异常透传
- [ ] 单元测试：Mock API 返回 → 验证解析后的 dict 结构
- [ ] 验证：配好 API Key → 传入一张图片 → 拿到结构化 JSON

### 0.4 ComfyUI 服务层 🔴

- [ ] 实现 `services/comfyui_client.py`
  - `submit_workflow(prompt_text, reference_image_path) → str (prompt_id)`
    - 加载内嵌 `comfyui_workflows/chord_pbr.json`
    - 替换工作流中 `prompt` 文本节点和 `reference_image` 文件节点
    - POST `/prompt`
  - `get_progress(prompt_id) → float (0~1)`
    - GET `/history/{prompt_id}` → 解析当前执行进度
  - `get_result(prompt_id) → dict[str, bytes]`（5 张贴图）
    - GET `/history/{prompt_id}` → 提取输出节点图片
  - `ping() → bool`（检查 ComfyUI 是否可达）
- [ ] 单元测试：Mock ComfyUI API 返回 → 验证工作流提交、进度轮询、结果获取
- [ ] 验证：ComfyUI 运行 Chord 工作流 → 拿到 5 张临时贴图

### 0.5 工具库 🟡

- [ ] `utils/image_utils.py`
  - `resize_if_needed(image_path, max_size=4096)`（参考图缩放，Pillow）
  - `detect_seams(image_path) → list[dict]`（接缝检测，OpenCV Sobel + 梯度连续性）
  - `detect_tiling(image_path) → list[dict]`（重复纹理检测，OpenCV FFT 频域峰值）
  - `check_resolution(image_path, expected) → bool`（分辨率检测）
- [ ] `utils/naming.py`
  - `check_naming(file_path, rules: dict) → bool`（命名规则检测，比对 ConfigManager 中的命名模板）
- [ ] 验证：传入测试图 → 接缝/重复纹理返回正确标注坐标

---

## Phase 1：核心流水线 + UI

> **目标**：用户导入参考图 → 点按钮 → 在 SP 里拿到材质。这是 MVP。

### 1.1 Orchestrator 状态机 🔴

- [ ] 实现 `agents/orchestrator.py`
  - 状态枚举：`IDLE → ANALYZING → GENERATING → DONE | ERROR | CANCELLED`
  - `run(reference_image, description, style_params)`
    - 后台线程执行（`threading.Thread`），不阻塞 SP UI
    - 依次调 `analyzer.run()` → `generator.run()`
    - 每个阶段完成后通过回调通知 UI 更新进度
    - 统一的异常捕获 → 转 ERROR 状态 + 错误信息
  - `cancel()` → 设置取消标志，清理临时文件
- [ ] 单元测试（Mock Analyzer / Generator）：正常流程 / 分析失败 / 生成失败 / 中途取消
- [ ] 验证：真跑一次 End-to-End

### 1.2 风格分析 Agent 🔴

- [ ] 实现 `agents/analyzer.py`
  - `run(image_path, description, style_params) → dict`
    - 调用 `image_utils.resize_if_needed()`
    - 构建 System Prompt（要求 LLM 输出指定 6 字段 JSON）
    - 调用 `llm_client.analyze_image()`
    - 将用户 4 个前置参数（风格强度 / 颜色倾向 / 细节密度 / 粗糙度偏差）转化为自然语言，追加到 `generated_prompt` 尾部
    - 返回解析后的结构化 dict
- [ ] 验证：输入参考图 + 参数 → 拿到含融合 Prompt 的完整 JSON

### 1.3 生成 Agent 🔴

- [ ] 实现 `agents/generator.py`
  - `run(prompt_text, reference_image_path, texture_set) → dict[str, str]`（通道名 → 临时贴图路径）
    - 调用 `comfyui_client.ping()` 检查可达性 → 不可达则抛异常
    - `comfyui_client.submit_workflow(prompt, reference_image_path)`
    - 轮询进度 → 通知 Orchestrator
    - `comfyui_client.get_result(prompt_id)` → 拿到 5 张图
    - 调用 SP Python API 在目标 Texture Set 创建 5 个填充图层，挂载对应贴图
  - 进度和中间状态通过回调传出
- [ ] 验证：Chord 产出 5 张图 → SP 3D View 中可见材质预览

### 1.4 Dock Widget 主面板 🔴

- [ ] 实现 `ui/main_panel.py`（`substance_painter.ui.DockWidget`）
  - **参考图区域**：
    - 拖入 / 选择图片按钮
    - 已选图片缩略图预览
    - 补充描述输入框（可选）
  - **风格参数区域**（4 个控件）：
    - 风格强度：`QSlider` 0.0 ~ 1.0，步长 0.1
    - 颜色倾向：`QSlider` -1（冷）~ 1（暖）
    - 细节密度：3 个 `QRadioButton`（低 / 中 / 高）
    - 粗糙度偏差：`QSlider` -1.0 ~ 1.0，步长 0.1
  - **操作按钮**：
    - `▶ 分析并生成`（主按钮，点击触发 Orchestrator）
    - 生成过程中变为 `⏹ 取消`
    - `📋 历史版本`（打开版本管理面板）
    - `📊 质检报告`（打开质检报告面板，仅生成完成后可见）
    - `⚙ 配置`（打开配置面板）
  - **进度区域**：
    - 列表显示各阶段进度（✅ 完成 / ⏳ 进行中 / ⬜ 待执行）
    - 错误信息内联显示
- [ ] 验证：面板交互完整，各控件行为正确

### 1.5 后台线程 + 进度反馈 🔴

- [ ] Orchestrator 通过信号 / 回调更新 UI 进度条和阶段状态
- [ ] 生成中禁止用户再次点击"分析并生成"（按钮置灰）
- [ ] 取消按钮触发 `orchestrator.cancel()`
- [ ] 验证：生成过程中操作 SP 其他功能不卡顿


### 1.6 分析 / 生成两步分离 🟡

- [x] 将一键流水线拆分为两个独立步骤
  - **Step 1**："分析并生成提示词"按钮 → 仅调 LLM 分析参考图，产出的 `generated_prompt` 在 UI 中展示
  - **Step 2**：用户可查看并编辑 LLM 返回的提示词，确认后点击"生成材质"按钮 → 仅调 ComfyUI 生成贴图
- [x] `Orchestrator` 新增 `run_analysis()` 和 `run_generation()` 两个独立方法，替代原 `run()` 一键流程
- [x] `MainPanel` 新增提示词展示/编辑区域（`QTextEdit`），分析完成后自动填充并可手动修改
- [x] "生成材质"按钮在分析完成前处于禁用状态
- [x] 用户可在提示词区域自由编辑后再触发生成
- [x] 验证：分析 → 查看/编辑提示词 → 生成，两步可独立重试

---



## Phase 1.7：真 Agent 改造（ReAct 循环 + Tool Calling）

> **目标**：在不破坏现有 Analyzer / Generator / Inspector 代码结构的前提下，给 Orchestrator 加上 LLM 驱动的 ReAct 调度循环，使其拥有真正的 Tool Calling 能力和自适应决策回路。
>
> **核心原则**：现有 `agents/*.py` 的 `run()` 方法一个字不改，它们直接作为 Tool 的实现体。质检（Inspector）部分沿用硬编码规则引擎，不引入 LLM。
>
> **代号**：Phase 1.7（位于 Phase 1 之后、Phase 2 之前，是架构升级而非新增模块）

### 1.7.1 ReAct 调度循环 🔴

> 改动文件：`agents/orchestrator.py`

新增 **ReAct 状态循环**，替换目前固定的三步硬编码顺序。

**状态变更**：
```
class PipelineState(enum.Enum):
    IDLE = "idle"
    ANALYZING = "analyzing"
    GENERATING = "generating"
    INSPECTING = "inspect"        # 新增
    RETRYING = "retrying"         # 新增
    EVALUATING = "evaluating"     # 新增
    DONE = "done"
    ERROR = "error"
    CANCELLED = "cancelled"
```

**新增方法 `_think_and_act()`**：

```
_run_pipeline() 改为：
  1. _do_analyze()                  # 现有逻辑不变
  2. _think_and_act(context)        # 新增循环
  3. _result / 回调                 # 现有逻辑不变

_think_and_act(context) 循环：
  while True:
    if cancel: return
    # 向 LLM 发送当前上下文 + 工具列表
    # LLM 返回 tool_call：
    #   "analyze"  → 补充分析
    #   "generate" → 调 ComfyUI
    #   "inspect"  → 跑质检
    #   "retry"    → 用不同参数重跑生成
    #   "done"     → 循环终止
    #   "abort"    → 循环终止（无法完成）
    # 执行对应工具函数，更新 context
```

**上下文对象 `AgentContext`**：
```
@dataclass
class AgentContext:
    analysis: dict = None
    style_params: dict = None
    textures: dict = None
    qc_report: QCReport = None
    retry_count: int = 0
    history: list = field(default_factory=list)
    user_description: str = ""
    error_info: str = ""
    reference_image: str = ""
```

**校验条件**：
- 首次必须从 "analyze" 或 "generate" 开始
- retry_count >= 3 时强制终止
- analyze 和 generate 不可连续调用超过 1 次

### 1.7.2 Tool Registry & Tool Calling 支持 🔴

> 改动：`agents/orchestrator.py`（ToolRegistry）+ `agents/inspector.py`（补全 run()）

**LLM Tool Calling**（新增到 `services/llm_client.py`）：
```
def chat_with_tools(
    self, messages: list[dict], tools: list[dict], temperature: float = 0.0,
) -> dict:
    """发送支持 tool calling 的 Chat Completions 请求。返回 tool_call 或 content。"""
```

### 1.7.3 质检补全 + 反馈回路 🟡

> 改动：`agents/inspector.py`

补全 `Inspector.run()`（硬编码规则引擎，不引入 LLM）。

**反馈回路**：质检失败 → LLM 判断严重程度 → 轻度: done / 严重: 重试 generate / 关键: 回退 analyze

### 1.7.4 测试覆盖 🟡

> 改动：`tests/test_orchestrator.py` + 新增 `tests/test_react_loop.py`

### 1.7.5 改动总览

| 文件 | 改动类型 | 说明 |
|------|---------|------|
| `agents/orchestrator.py` | **核心改动** | ReAct 循环、ToolRegistry、AgentContext、_think_and_act() |
| `agents/inspector.py` | **补全** | 填写 run() 硬编码质检逻辑 |
| `services/llm_client.py` | **新增方法** | chat_with_tools() |
| `agents/analyzer.py` | 无改动 | 保持现有 run()，作 tool 实现体 |
| `agents/generator.py` | 无改动 | 保持现有 run()，作 tool 实现体 |
| `tests/test_orchestrator.py` | 新增测试类 | TestReActLoop |
| `tests/test_react_loop.py` | 新增文件 | 独立 ReAct & Tool Calling 测试 |

### 与现有架构的兼容性

- `run_analysis()` / `run_generation()` 两步独立接口保持不动
- `run()` 一键流水线内部改为走 `_think_and_act()`，对外接口不变
- `PipelineState.DONE` / `ERROR` / `CANCELLED` 语义不变
- 回调签名 `on_progress` / `on_complete` / `on_error` 不变

### Phase 1.7 完成标志

- [ ] Orchestrator 新增 ReAct 循环，能根据 LLM 决策调用 analyze / generate / inspect
- [ ] LLMClient 新增 chat_with_tools()，支持 Tool Calling 请求
- [ ] Inspector.run() 补全硬编码质检逻辑（分辨率/命名/接缝/重复检测）
- [ ] 质检失败后 LLM 自主决定重试、继续或中止
- [ ] retry_count >= 3 时强制终止
- [ ] 两阶段独立接口（run_analysis / run_generation）保持不动
- [ ] 所有现有测试通过，新增 ReAct 循环测试覆盖主要分支

---
## Phase 2：版本管理

> **目标**：每个关键阶段存快照，可浏览历史、对比差异、一键回滚。

### 2.1 版本快照系统 🔴

- [ ] 实现 `versioning/snapshot.py`
  - `SnapshotType` 枚举：`ANALYSIS / GENERATION / QC`
  - `create_snapshot(type, data, project_path) → str (version_id)`
    - 分析阶段：保存 `v{idx}_analysis.json`（结构化分析结果）
    - 生成阶段：保存 `v{idx}_generation/` 目录（5 张贴图 + metadata.json）
    - 质检阶段：保存 `v{idx}_qc_report.json`（检测结果）
    - 自动递增版本号
  - `load_snapshot(version_id, project_path) → Snapshot`
  - `rollback(version_id, texture_set, project_path)`
    - 加载目标快照的贴图 → 覆盖当前 Texture Set 对应通道
- [ ] 单元测试：创建 / 加载 / 回滚 各类型快照

### 2.2 版本索引管理 🟡

- [ ] 实现 `versioning/index.py`
  - `add_entry(version_id, type, timestamp, description) → None`
  - `list_entries(project_path) → list[Entry]`（按时间倒序）
  - `get_latest(project_path) → Entry | None`
  - `index.json` 结构：
    ```json
    {
      "versions": [
        {"id": "v0001", "type": "analysis", "timestamp": "2026-06-19T20:00:00", "desc": "参考图分析"},
        {"id": "v0002", "type": "generation", "timestamp": "2026-06-19T20:05:00", "desc": "材质生成"}
      ]
    }
    ```

### 2.3 历史版本 UI 🟡

- [ ] 版本列表面板（独立 Dialog 或内嵌 Dock）
  - 列表展示所有版本（类型图标 + 时间戳 + 描述）
  - 点击单条：展开详情预览（分析结果 JSON 文本 / 贴图缩略图 / 质检报告）
  - 双击或"回滚"按钮：确认弹窗 → 执行 `snapshot.rollback()`
- [ ] 集成到主面板的 `📋 历史版本` 按钮

---

## Phase 3：质检系统

> **目标**：用户手动触发 → 贴图缺陷 + 命名 + 分辨率全部自动检测 → 报告呈现。

### 3.1 质检引擎 🔴

- [ ] 实现 `agents/inspector.py`
  - `run(texture_set, project_path) → QCReport`
  - 对每张通道贴图依次执行：
    - `image_utils.check_resolution()` + `naming.check_naming()` + `image_utils.detect_seams()` + `image_utils.detect_tiling()`
  - 汇总 `QCReport`：
    ```python
    @dataclass
    class QCReport:
        results: list[QCItem]  # 每项含 {channel, check_type, passed, detail}
        passed_count: int
        failed_count: int
        warnings: list[str]
    ```
- [ ] 质检完成后自动触发版本快照（QC 类型）
- [ ] 验证：传有缺陷的贴图 → 准确检测并标注

### 3.2 质检报告 UI 🟡

- [ ] 在 `ui/main_panel.py` 中实现报告面板（或独立 Dialog）
  - 顶部摘要：✅ X 项通过 / ❌ Y 项未通过
  - 列表逐项展示（通道名 + 检测项 + ✅/❌ + 详情）
  - 缺陷项附带坐标信息（可在 SP 2D View 中定位）
- [ ] 集成到主面板的 `📊 质检报告` 按钮

---

## Phase 4：资产导出

> **目标**：一键导出所有产物，含贴图、智能材质、报告。

### 4.1 贴图导出 🟡

- [ ] 从当前 Texture Set 提取 5 张通道贴图 → 保存为 PNG/EXR 到用户指定目录
- [ ] 支持选择导出格式（PNG / EXR）
- [ ] 导出前跑一次质检确认（可选跳过）

### 4.2 智能材质导出 🟡

- [ ] 调用 SP Python API 将当前 Texture Set 图层结构导出为 `.spsm`
- [ ] 自动关联导出的贴图路径
- [ ] 验证：导出的 `.spsm` → 拖入另一个 SP 项目 → 图层结构完整可编辑

### 4.3 质检报告与元数据导出 🟡

- [ ] 导出当前版本 `QCReport` 为 JSON 文件
- [ ] 导出当前版本索引条目为版本元数据 JSON

### 4.4 导出 UI 🟡

- [ ] "导出"按钮或菜单项
- [ ] 导出配置弹窗：选择格式 / 选择导出项 / 目标路径
- [ ] 导出进度条

---

## Phase 5：后续迭代

> **目标**：高级能力扩展，Phase 1-4 完成后再考虑。

### 5.1 SP 高级图层结构生成

- [ ] `generator.py` 输出升级：不只是填充图层，构建包含生成器（Generator）、蒙版（Mask）、混合模式（Blending Mode）的复杂图层树
- [ ] 可能需要分析 Chord 输出的额外中间数据

### 5.2 批量 Texture Set 处理

- [ ] UI 支持选择多个 Texture Set
- [ ] Orchestrator 支持批量调度（串行处理每个 TS）
- [ ] 批量进度 UI

### 5.3 LLM 视觉质检

- [ ] `inspector.py` 增加 LLM 视觉检查路径
- [ ] 调用 LLM 对生成贴图进行风格一致性评估
- [ ] 结果整合到 QCReport

---

## 依赖关系图

```
Phase 0 (基础设施)
  ├── 0.1 脚手架 ← 最先做
  ├── 0.2 配置系统
  ├── 0.3 LLM Client ────→ Phase 1.2 分析 Agent
  ├── 0.4 ComfyUI Client ─→ Phase 1.3 生成 Agent
  └── 0.5 工具库 ────────→ Phase 3.1 质检引擎
                                 │
Phase 1 (核心流水线 + UI)         │
  ├── 1.1 Orchestrator ← 0.3, 0.4
  ├── 1.2 分析 Agent ← 0.3
  ├── 1.3 生成 Agent ← 0.4
  ├── 1.4 UI 主面板 ← 1.1
  └── 1.5 后台线程 ← 1.1
       │
Phase 2 (版本管理) ←── 1.1 触发快照
  ├── 2.1 快照系统
  ├── 2.2 索引管理
  └── 2.3 历史 UI
       │
Phase 3 (质检系统) ←── 0.5 工具库
  ├── 3.1 质检引擎
  └── 3.2 报告 UI
       │
Phase 4 (导出) ←── Phase 1 + Phase 2 + Phase 3 全部就绪

Phase 5 (后续迭代) ←── Phase 1-4 全完成后
```

---

## 里程碑

| 里程碑 | 完成标志 | 核心交付物 |
|--------|----------|------------|
| M0：服务连通 | LLM 和 ComfyUI 均可调通 | `llm_client.py` + `comfyui_client.py` 可独立运行 |
| M1：MVP 闭环 | 在 SP 里点按钮 → 参考图变材质 | 完整流水线 + UI 可用 |
| M2：可追溯 | 版本快照可浏览、可回滚 | 版本管理完整功能 |
| M3：质量可控 | 质检报告可读、导出一键完成 | 质检 + 导出 |
| M4：生产就绪 | 美术人员可独立完成 参考图→资产 全流程 | Phase 1-4 全部通过验收 |

---

## 工作量预估

| Phase | 核心任务数 | 预估人天 | 依赖 |
|-------|-----------|---------|------|
| 0 | 5 模块 × 1~3 子任务 | 5~8 天 | 无 |
| 1 | 5 模块 | 8~12 天 | Phase 0 |
| 2 | 3 模块 | 4~6 天 | Phase 1 |
| 3 | 2 模块 | 3~5 天 | Phase 0.5 + Phase 1 |
| 4 | 4 模块 | 3~4 天 | Phase 1-3 |
| **合计** | | **23~35 天** | |

> 注：不含 Chord 模型环境搭建时间（用户侧负责）、不含 UI 精调与美术验收迭代。

