# MatAgent

Substance Painter 智能材质生成插件

**参考图 → LLM 风格分析 → ComfyUI 材质生成 → 人工编辑 → 自动质检 → 版本管理 → 资产导出**

## 架构

```
用户导入参考图
    │
    ▼
┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│ 分析 Agent   │ →  │ 生成 Agent   │ →  │ 质检 Agent   │
│ (LLM Vision) │    │ (ComfyUI)   │    │ (OpenCV)    │
└──────┬──────┘    └──────┬──────┘    └──────┬──────┘
       │                  │                  │
       └──────────────────┼──────────────────┘
                          │
                   ┌──────┴──────┐
                   │ Orchestrator │
                   │ (状态机调度)  │
                   └─────────────┘
```

## 项目结构

```
matagent/
├── plugin.json              # SP 插件清单
├── __init__.py              # 入口，注册菜单 / Dock
├── config.json              # 用户配置
├── ui/
│   └── main_panel.py        # Dock Widget UI
├── agents/
│   ├── orchestrator.py      # 主控调度
│   ├── analyzer.py          # 风格分析 Agent
│   ├── generator.py         # 生成 Agent
│   └── inspector.py         # 质检 Agent
├── services/
│   ├── llm_client.py        # LLM API 客户端
│   └── comfyui_client.py    # ComfyUI API 客户端
├── versioning/
│   ├── snapshot.py          # 版本快照
│   └── index.py             # 版本索引
├── comfyui_workflows/
│   └── chord_pbr.json       # Chord 工作流
└── utils/
    ├── image_utils.py       # 贴图缺陷检测
    └── naming.py            # 命名规则检测
```

## 安装

```bash
pip install -r requirements.txt
```

然后将 `matagent/` 目录复制或软链接到 SP 插件目录：
```
%USERPROFILE%\Documents\Adobe\Adobe Substance 3D Painter\python\
```

## 依赖

- Python >= 3.10
- requests >= 2.28
- opencv-python >= 4.8
- Pillow >= 10.0
- PySide6 >= 6.5

## 外部服务

- **LLM API**：OpenAI 兼容协议（gpt-4o / Azure OpenAI / vLLM / Ollama）
- **ComfyUI**：本地或远端部署，含 Chord PBR 模型

## 开发阶段

| Phase | 内容 |
|-------|------|
| Phase 0 | 基础设施搭建（配置、LLM/ComfyUI 服务层） |
| Phase 1 | 核心流水线 + UI（MVP 闭环） |
| Phase 2 | 版本管理 |
| Phase 3 | 质检系统 |
| Phase 4 | 资产导出 |
| Phase 5 | 高级能力扩展 |

## 许可证

MIT
