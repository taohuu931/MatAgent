# Repository Guidelines

MatAgent — Substance Painter 智能材质生成插件，Python 实现，SP 8.3.1 (2023) 宿主。

## Project Structure & Module Organization

```
matagent/
├── __init__.py              # SP 入口，注册菜单 / Dock Widget
├── plugin.json              # SP 插件清单（名称/版本/入口/依赖声明）
├── config.json              # 用户配置模板（LLM / ComfyUI / 命名规则）
├── requirements.txt         # pip 依赖 → pip install -r requirements.txt
├── ui/                      # SP Qt UI 层
│   └── main_panel.py        # 主面板 Dock Widget（参考图/参数/进度/按钮）
├── agents/                  # Agent 逻辑
│   ├── orchestrator.py      # 主控状态机（IDLE → ANALYZING → GENERATING → DONE）
│   ├── analyzer.py          # 风格分析 → 调 LLM，输出 6 字段结构化 JSON
│   ├── generator.py         # 材质生成 → 调 ComfyUI Chord 工作流，产 5 通道贴图
│   └── inspector.py         # 自动质检 → OpenCV 规则引擎检测
├── services/                # 外部 API 客户端
│   ├── llm_client.py        # OpenAI 兼容协议（/v1/chat/completions）
│   └── comfyui_client.py    # ComfyUI API（提交工作流 / 轮询进度 / 获取结果）
├── versioning/              # 版本快照管理
│   ├── index.py             # 版本索引（index.json 读写）
│   └── snapshot.py          # 快照 CRUD + 回滚
├── comfyui_workflows/       # 内嵌的 ComfyUI 工作流 JSON
│   └── chord_pbr.json       # 育碧 Chord PBR 生成管线
└── utils/                   # 通用工具
    ├── image_utils.py       # OpenCV 贴图缺陷检测（接缝/重复纹理/分辨率）
    └── naming.py            # 命名规则校验
```

测试与资产随功能模块就近放置。

## Build, Test, and Development Commands

本项目无编译步骤。SP 启动时自动加载插件目录。

```powershell
# 安装 Python 依赖到 SP 内嵌 Python
pip install -r requirements.txt

# 将插件部署到 SP 标准目录
# 目标: %USERPROFILE%\Documents\Adobe\Adobe Substance 3D Painter\python\matagent\
```

运行单元测试（需先在开发机安装 SP Python API stub 或 mock）：

```powershell
python -m pytest agents/ services/ versioning/ utils/ -v
```

生成阶段需本地 ComfyUI 运行 + Chord 模型就绪方可端到端验证。

## Coding Style & Naming Conventions

- **语言**：Python 3.9+（SP 8.3.1 内嵌版本）
- **缩进**：4 空格，PEP 8
- **类**：PascalCase（`ConfigManager`, `LLMClient`）
- **函数/方法**：snake_case（`create_snapshot`, `analyze_image`）
- **常量**：UPPER_SNAKE_CASE（`MAX_IMAGE_SIZE = 4096`）
- **私有方法**：前缀单下划线（`_build_prompt()`）
- **Agent 模块**：暴露单一入口 `run(*args) → result`，内部实现细节私有
- **UI 代码**：变量/注释使用中文（SP Qt API 惯例），Agent/Service 层代码使用英文
- **类型注解**：所有公开函数需标注参数和返回类型

## Testing Guidelines

- **框架**：`pytest`
- **Mock 策略**：`services/` 层全部 mock 外部 HTTP 响应；`agents/` 层 mock 下层的 service；UI 层手动验收
- **文件命名**：`test_<模块名>.py`
- **测试命名**：`test_<场景>_<预期结果>()`，例如 `test_analyzer_returns_schema_on_valid_image()`
- 覆盖率不作硬性要求，但 `orchestrator.py` 和 `snapshot.py` 的状态转换必须覆盖所有分支

## Commit & Pull Request Guidelines

- **Commit 风格**：`<模块>: <简述>`，例如 `analyzer: 实现 LLM 结构化输出解析` 或 `ui: 完成进度条回调集成`
- **PR 要求**：
  - 单 PR 对应单个功能模块（参考 `task.md` 中的模块划分）
  - 贴 SP 截图或日志证明功能在 SP 内可运行
  - 如涉及 `config.json` schema 变更，标注破坏性改动

## Architecture Overview

所有 Agent 运行于 Orchestrator 统一调度下，顺序执行。Agent 之间不直接通信，数据流经 Orchestrator。

```
用户UI → Orchestrator → Analyzer → LLM API
                      → Generator → ComfyUI (Chord)
                      → Inspector → OpenCV
                      → Snapshot  → .matagent/versions/
```

版本快照位于 SP 项目同级 `.matagent/versions/` 目录，纯文件存储，零数据库依赖。

## Configuration

`config.json` 位于插件根目录，用户通过插件面板编辑。结构：

```json
{
  "llm":       { "base_url": "...", "api_key": "...", "model": "..." },
  "comfyui":   { "base_url": "http://localhost:8188" },
  "naming_rules": { "base_color": "base_color.{ext}", ... }
}
```

API Key 敏感字段写入后不应出现在日志中。


---

## Behavioral Guidelines (from Karpathy's methodology)

## 1. Think Before Coding

**Don't assume. Don't hide confusion. Surface tradeoffs.**

Before implementing:
- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them - don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

## 2. Simplicity First

**Minimum code that solves the problem. Nothing speculative.**

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

Ask yourself: "Would a senior engineer say this is overcomplicated?" If yes, simplify.

## 3. Surgical Changes

**Touch only what you must. Clean up only your own mess.**

When editing existing code:
- Don't "improve" adjacent code, comments, or formatting.
- Don't refactor things that aren't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it - don't delete it.

When your changes create orphans:
- Remove imports/variables/functions that YOUR changes made unused.
- Don't remove pre-existing dead code unless asked.

The test: Every changed line should trace directly to the user's request.

## 4. Goal-Driven Execution

**Define success criteria. Loop until verified.**

Transform tasks into verifiable goals:
- "Add validation" 鈫?"Write tests for invalid inputs, then make them pass"
- "Fix the bug" 鈫?"Write a test that reproduces it, then make them pass"
- "Refactor X" 鈫?"Ensure tests pass before and after"

For multi-step tasks, state a brief plan:
```
1. [Step] 鈫?verify: [check]
2. [Step] 鈫?verify: [check]
3. [Step] 鈫?verify: [check]
```

Strong success criteria let you loop independently. Weak criteria ("make it work") require constant clarification.

---

**These guidelines are working if:** fewer unnecessary changes in diffs, fewer rewrites due to overcomplication, and clarifying questions come before implementation rather than after mistakes.
