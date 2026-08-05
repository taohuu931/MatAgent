# MatAgent

**Substance Painter AI Material Generation Plugin — 参考图风格材质助手**

> 把"参考图变成 PBR 材质"的第一步自动化。LLM 读懂参考图风格，ComfyUI 生成五通道贴图，自动质检并回填进 Substance Painter 材质槽，可直接在此基础上继续人工编辑。

```
Reference Image → LLM Style Analysis → ComfyUI PBR Generation → Auto QC → Backfill to Texture Set → Manual Edit
```

---

## 为什么做这个

材质制作最耗时的一步不是"生成"，而是反复的"生成-看-改"试错：艺术家把参考图变成可用的 PBR 基础材质，通常要来回调许多次。

MatAgent 把这部分自动化——以参考图为输入，产出五通道 PBR 贴图并回填到当前 Texture Set，让 AI 承担从"零"到"可用基础材质"的第一步，人继续做最终的艺术打磨。

## 特性

- **LLM 风格分析** — 多模态视觉模型从参考图提取材质类型、表面特征、配色、磨损程度，并产出可编辑的 PBR 生成提示词
- **ComfyUI 生成** — 本地部署 Chord PBR 工作流，产出 `base_color / normal / roughness / metallic / ambient_occlusion` 五通道贴图，资产不出本地
- **双层自动质检** — OpenCV 规则引擎检测分辨率/命名/接缝/重复纹理（客观硬伤，零成本），为视觉 LLM 主观评审预留接口
- **一键回填** — 生成结果作为图层回填到当前 SP Texture Set，保留完整编辑栈
- **SP 原生集成** — PySide2 Dock 面板，热重载，两步独立执行（分析 → 确认/编辑提示词 → 生成）
- **可解释的迭代轨迹** — 每次生成/质检/评审都记录到工作日志，美术全程可看、可中断、可接管

## 架构

```
┌─ 输入层 ────────────────────────────────┐
│  参考图 + 用户意图 (可选文字)             │
└─────────────────┬───────────────────────┘
                  ▼
┌─ 感知层 (双层) ──────────────────────────┐
│  Analyzer   视觉LLM → 风格分析 + prompt  │
│  Inspector  OpenCV 规则 → 客观硬伤       │
└─────────────────┬───────────────────────┘
                  ▼
┌─ 生成层 ────────────────────────────────┐
│  Generator  ComfyUI Chord → 5通道贴图    │
└─────────────────┬───────────────────────┘
                  ▼
┌─ 编排层 ────────────────────────────────┐
│  Orchestrator 循环决策 → 回填 Texture Set │
└─────────────────────────────────────────┘
```

```
matagent/
├── plugin.json              # SP plugin manifest
├── __init__.py              # 入口: 菜单 + Dock + 热重载
├── ui/
│   └── main_panel.py        # PySide2 Dock 面板 + 工作日志
├── agents/
│   ├── orchestrator.py      # 状态机 + 迭代循环调度
│   ├── analyzer.py          # LLM 视觉风格分析
│   ├── generator.py         # ComfyUI Chord 生成 + SP 回填
│   └── inspector.py         # OpenCV 规则质检引擎
├── services/
│   ├── llm_client.py        # OpenAI 兼容多模态客户端
│   └── comfyui_client.py    # ComfyUI API 客户端
├── comfyui_workflows/
│   └── chord_pbr.json       # Chord PBR 工作流
└── utils/
    ├── image_utils.py       # 接缝/重复纹理检测
    └── naming.py            # 命名规则校验
```

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

> `requests` 及部分依赖已 vendor 进 `matagent/vendor/`，无需额外安装。

### 2. 链接到 Substance Painter

```powershell
# 创建 junction（必要时以管理员运行）
New-Item -ItemType Junction `
  -Path "$env:USERPROFILE\Documents\Adobe\Adobe Substance 3D Painter\python\plugins\matagent" `
  -Target "path\to\your\cloned\repo\matagent"
```

代码改动在 SP 重启后生效（自带 3s 自动热重载）。

### 3. 手动热重载

SP Python Console (`Window -> Python Console`)：

```python
import matagent; matagent.reload_plugin()
```

### 4. 配置

复制 `config.template.json` 为 `config.json`，填入 LLM 与 ComfyUI 配置：

```json
{
  "llm": {
    "base_url": "https://api.siliconflow.cn/v1",
    "api_key": "YOUR_API_KEY",
    "model": "moonshotai/Kimi-K2.7-Code"
  },
  "comfyui": { "base_url": "http://localhost:8188" },
  "naming_rules": { ... }
}
```

## 使用流程

1. 打开 SP 项目，选中目标 Texture Set
2. Dock 面板选择参考图，可选填文字描述/风格参数
3. 点击「分析并生成提示词」— LLM 提取风格，提示词可人工编辑
4. 点击「生成材质」— ComfyUI 生成五通道贴图，自动质检后回填当前 Texture Set
5. 在 SP 中继续手工编辑，或导出资产

## 外部服务

| 服务 | 用途 | 说明 |
|------|------|------|
| **LLM API** | 视觉风格分析 | 任意 OpenAI 兼容端点 (GPT-4o / Kimi / vLLM / Ollama) |
| **ComfyUI** | PBR 贴图生成 | 本地或远程，需 Chord PBR 模型权重 |

## 测试

```bash
python -m pytest tests/ -v
```

覆盖状态机、分析/生成/质检 Agent、迭代循环、客户端 mock 集成测试。

## 路线图

| 阶段 | 状态 | 内容 |
|------|------|------|
| MVP 管线 | done | 分析 → 生成 → 质检 → 回填 全流程 |
| ReAct 循环 | done | LLM 决策循环 + 重试保护 |
| **Critique-Refine 闭环** | 已定稿 | 视觉 LLM 对比"参考图 vs 生成结果"产出结构化批评，重写 prompt + 调参迭代收敛（见 `docs/superpowers/specs/`） |
| 版本管理 / 资产导出 | 规划中 | 快照回滚、多槽位批量生成 |

## License

MIT
