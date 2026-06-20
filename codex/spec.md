# MatAgent 策划案

## 1. 项目概述

MatAgent 是一款面向游戏美术生产流程的 Substance Painter 智能材质生成插件。利用大语言模型（LLM）的视觉理解能力与 ComfyUI + Chord 工作流（育碧 PBR 模型）的图像生成能力，以"参考图输入 → 风格分析 → 材质生成 → 人工编辑 → 自动质检 → 版本管理 → 资产导出"闭环，提升材质制作效率，降低重复性劳动成本。

### 1.1 宿主范围

- **Phase 1 仅支持 Substance Painter**，不兼容其他 DCC。
- 目标 SP 版本：**8.3.1**（Substance 3D Painter 2023）。

---

## 2. 系统架构

### 2.1 整体拓扑

```
┌─────────────────────────────────────────────────┐
│              Substance Painter 插件               │
│                                                  │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐     │
│  │ 分析 Agent │→  │ 生成 Agent │→  │ 质检 Agent │    │
│  └────┬─────┘   └────┬─────┘   └────┬─────┘     │
│       │               │               │          │
│  ┌────┴───────────────┴───────────────┴────┐     │
│  │           Orchestrator（主控）            │     │
│  │   状态机 · 错误处理 · 版本快照触发        │     │
│  └─────────────────────────────────────────┘     │
│                                                  │
│  ┌──────────────┐   ┌──────────────────────┐     │
│  │  LLM Client  │   │  ComfyUI Client       │     │
│  │  (HTTP)      │   │  (HTTP)               │     │
│  └──────┬───────┘   └──────────┬───────────┘     │
└─────────┼──────────────────────┼─────────────────┘
          │                      │
    ┌─────┴─────┐          ┌─────┴──────┐
    │ LLM API   │          │  ComfyUI   │
    │ (OpenAI   │          │  + Chord   │
    │  兼容)    │          │  工作流     │
    └───────────┘          └────────────┘
```

- **Orchestrator** 是插件主控逻辑，驱动各 Agent 顺序执行。
- Agent 之间不直接通信，所有数据经 Orchestrator 流转。
- Agent 逻辑运行于 SP 插件进程内；LLM 推理和图像生成走远端 HTTP API。

### 2.2 通信方式

SP 插件进程内直接发送 HTTP 请求（`requests` 库）。

- 用户无需部署中间服务。
- 调用顺序执行（分析→生成→质检），不需要消息队列。

---

## 3. Agent 详细设计

### 3.1 风格分析 Agent

#### 输入

- 参考图（必填）：JPEG / PNG / WebP，最大 4096×4096，超出自动缩放。
- 文字描述（可选）：用户手动输入的材质补充说明。

#### 处理

调用 LLM（视觉多模态模型），通过 OpenAI 兼容协议发送参考图 + 可选描述，要求结构化输出。

#### 输出（JSON Schema）

```json
{
  "material_type": "金属",
  "surface_features": ["锈蚀", "划痕", "凹凸"],
  "color_palette": ["#8B4513", "#D2691E", "#A0522D"],
  "wear_level": "中度",
  "texture_pattern": "随机",
  "generated_prompt": "A worn metal surface with brown rust spots..."
}
```

- `generated_prompt` 已融合用户前置参数（风格强度、颜色倾向、细节密度、粗糙度偏差），直接作为 Chord 工作流的 Prompt 输入。
- 用户前置参数以自然语言形式附加到 Prompt 末尾，例如："风格强度 0.8，颜色偏暖，细节密度高，粗糙度偏光滑"。

### 3.2 生成 Agent

#### 输入

- 分析 Agent 产出的 `generated_prompt`
- 原始参考图
- 当前选中的 SP Texture Set

#### 处理

调用 ComfyUI API，提交 Chord 工作流（内嵌 `comfyui_workflows/chord_pbr.json`），传入 `prompt` 和 `reference_image` 两个输入节点。

#### 输出

- **Phase 1 基础模式**：5 张 PNG/EXR 通道贴图（Base Color、Normal、Roughness、Metallic、AO），自动在 SP 当前 Texture Set 创建填充图层并挂载对应通道。
- **Phase 2 高级模式（后续迭代）**：带生成器、蒙版、混合模式的复杂图层结构。

#### Chord 工作流

- 工作流 JSON 内嵌于插件 `comfyui_workflows/chord_pbr.json`。
- 用户需自行下载 Chord 模型权重并放入 ComfyUI `models/` 目录，文档提供安装指引。
- 插件启动前检查 ComfyUI 是否可访问；若模型缺失，调用时报错并提示路径。

### 3.3 质检 Agent

#### 触发时机

用户人工编辑材质后 **手动触发**，不自动执行。

#### 检测项（纯规则引擎，零 LLM 调用）

| 检测项 | 方法 | 判定标准 |
|--------|------|----------|
| 贴图分辨率规范 | 读取图像元数据 | 检查是否与项目设置一致（默认 2048×2048） |
| 命名规则 | 文件名比对 | 默认命名模板：`base_color.{png\|exr}`、`normal.{png\|exr}`、`roughness.{png\|exr}`、`metallic.{png\|exr}`、`ambient_occlusion.{png\|exr}`（用户可在 config.json 中覆盖） |
| 贴图缺陷 — 接缝 | OpenCV Sobel 边缘检测 + 邻域梯度一致性分析 | 检测到不自然的高梯度线性边界则标记 |
| 贴图缺陷 — 重复纹理 | OpenCV FFT 频域峰值检测 | 检测到周期性频域峰值则标记 |

#### 输出

检测报告以 HTML/富文本形式嵌入 DLL 面板展示（✅/❌ 列表），同时保存 JSON 到当前版本快照。

---

## 4. 用户界面

### 4.1 入口

- 菜单栏 `Material → MatAgent`
- 弹出可固定的 Dock Widget

### 4.2 面板布局

单面板分步式 UI：

```
┌─────────────────────────────────┐
│  MatAgent                       │
│                                 │
│  导入参考图                     │
│  ┌─────────────────────────┐    │
│  │      拖入或选择图片       │    │
│  └─────────────────────────┘    │
│  补充描述（可选）: [__________] │
│                                 │
│  ── 风格参数 ──                 │
│  风格强度:  [══════●══]  0.8    │
│  颜色倾向:  [暖  ● ○  冷]       │
│  细节密度:  [低  ○ ●  高]       │
│  粗糙度偏差: [════●═══]  0.3    │
│                                 │
│  [▶ 分析并生成]                  │
│                                 │
│  ── 进度 ──                     │
│  ✅ 风格分析完成                 │
│  ⏳ 材质生成中...                │
│  ⬜ 质检                        │
│                                 │
│  [📋 历史版本]  [📊 质检报告]    │
└─────────────────────────────────┘
```

### 4.3 交互规则

- 单击"分析并生成"走通全流程（分析→生成），中间失败则弹框报错并停下。
- 生成完成后人工编辑 → 手动触发质检。
- 风格参数在点击"分析并生成"之前设置（前置参数），一经确定即融入 Prompt。
- 后台线程执行 Agent 流程，UI 线程保持响应，通过进度条显示当前阶段。

### 4.4 语言

全中文界面。

---

## 5. 用户配置

### 5.1 LLM Provider

用户自定义配置，支持 OpenAI 兼容协议（`/v1/chat/completions`）。

`config.json` 字段：

```json
{
  "llm": {
    "base_url": "https://api.openai.com/v1",
    "api_key": "sk-xxxx",
    "model": "gpt-4o"
  },
  "comfyui": {
    "base_url": "http://localhost:8188"
  },
  "naming_rules": {
    "base_color": "base_color.{ext}",
    "normal": "normal.{ext}",
    "roughness": "roughness.{ext}",
    "metallic": "metallic.{ext}",
    "ambient_occlusion": "ambient_occlusion.{ext}"
  }
}
```

- 配置用户界面在插件面板中直接编辑。
- 配置保存在插件目录 `config.json`。

---

## 6. 版本管理

### 6.1 粒度

**战略节点**：每次 Agent 完成一个阶段（分析完成 / 生成完成 / 质检完成）自动创建快照。

### 6.2 存储

SP 项目目录同级的 `.matagent/versions/` 文件夹，纯文件存储：

```
MyProject.spp 同级目录/
└── .matagent/
    └── versions/
        ├── index.json                 # 版本索引
        ├── v0001_analysis.json        # 分析阶段快照
        ├── v0002_generation/          # 生成阶段快照
        │   ├── base_color.png
        │   ├── normal.png
        │   ├── roughness.png
        │   ├── metallic.png
        │   ├── ambient_occlusion.png
        │   └── metadata.json
        ├── v0003_qc_report.json       # 质检阶段快照
        └── ...
```

### 6.3 回滚

用户从历史版本列表选择目标版本，一键回滚：将对应快照的贴图覆盖回当前 Texture Set。

---

## 7. 资产导出

### 导出范围

| 产物 | 格式 | 用途 |
|------|------|------|
| 通道贴图 | PNG / EXR | Unreal / Unity / Maya 等引擎直接导入 |
| 智能材质 | .spsm | SP 其他项目复用，保留完整图层结构 |
| 质检报告 | JSON | 存档追溯 |
| 版本元数据 | JSON | 可追溯 |

---

## 8. 错误处理

| 场景 | 行为 |
|------|------|
| LLM API 调用失败 | 弹框提示错误原因，保留已填参数，用户可重试 |
| ComfyUI 不可达 / 工作流失败 | 弹框提示 ComfyUI 地址和错误信息 |
| 生成中途用户取消 | 保存当前进度，清空临时文件 |

不做自动重试（Phase 1 简洁优先）。

---

## 9. 项目结构

```
matagent/
├── plugin.json                 # SP 插件清单
├── __init__.py                 # 入口，注册菜单 / Dock
├── config.json                 # 用户配置（API 地址、Key 等）
├── requirements.txt            # pip 依赖（requests, opencv-python, Pillow）
├── ui/
│   └── main_panel.py           # Dock Widget UI
├── agents/
│   ├── orchestrator.py         # 主控调度（状态机、错误处理、版本快照触发）
│   ├── analyzer.py             # 风格分析 Agent（调 LLM）
│   ├── generator.py            # 生成 Agent（调 ComfyUI / Chord）
│   └── inspector.py            # 质检 Agent（OpenCV 规则引擎）
├── services/
│   ├── llm_client.py           # LLM API 抽象层（OpenAI 兼容协议）
│   └── comfyui_client.py       # ComfyUI API 客户端
├── versioning/
│   ├── snapshot.py             # 版本快照创建 / 读取 / 回滚
│   └── index.py                # 版本索引管理
├── comfyui_workflows/
│   └── chord_pbr.json          # 内嵌 Chord 工作流
└── utils/
    ├── image_utils.py          # 贴图缺陷检测（OpenCV）
    └── naming.py               # 命名规则检测
```

---

## 10. 依赖与环境

### 10.1 Python 依赖

`requirements.txt`：

```
requests>=2.28
opencv-python>=4.8
Pillow>=10.0
```

安装方式：`pip install -r requirements.txt` 到 SP 可访问的 Python 环境。

### 10.2 外部服务

- LLM API：用户自行配置（OpenAI 官方 / Azure OpenAI / vLLM / Ollama 等 OpenAI 兼容服务）
- ComfyUI：用户本地或远端部署，含 Chord 模型权重

### 10.3 安装路径

标准 SP Python 插件目录：

```
%USERPROFILE%\Documents\Adobe\Adobe Substance 3D Painter\python\
```

---

## 11. 版本规划

| Phase | 内容 |
|-------|------|
| Phase 1 | 完整闭环：分析→生成（基础模式）→质检（规则引擎）→版本管理→导出；单 Texture Set |
| Phase 2（后续） | SP 高级图层结构生成；批量 Texture Set 处理；LLM 视觉质检（风格一致性） |

---

## 12. 决策记录

所有关键决策已录入 `CONTEXT.md`（领域术语表）。本策划案中的技术选择均为 grill-with-docs 访谈确定，不另写 ADR。
