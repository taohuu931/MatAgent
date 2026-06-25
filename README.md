# MatAgent

Substance Painter AI Material Generation Plugin

**Reference Image -> LLM Analysis -> ComfyUI Generation -> Manual Edit -> Auto QC -> Versioning -> Export**

## Quick Start

### 1. Install dependencies

> requests are vendored in `matagent/vendor/`, no pip install needed.
> Other dependencies:

```bash
pip install -r requirements.txt
```

### 2. Link to Substance Painter

```powershell
# Create junction (run as Admin if needed)
New-Item -ItemType Junction `
  -Path "$env:USERPROFILE\Documents\Adobe\Adobe Substance 3D Painter\python\plugins\matagent" `
  -Target "path\to\your\cloned\repo\matagent"
```

Now code changes take effect on SP restart (auto hot-reload after 3s).

### 3. Manual hot reload

In SP Python Console (`Window -> Python Console`):

```python
import matagent; matagent.reload_plugin()
```

## Architecture

```
matagent/
├── plugin.json              # SP plugin manifest
├── __init__.py              # Entry: menu + dock + hot reload + file watcher
├── config.json              # LLM / ComfyUI / naming config
├── ui/
│   └── main_panel.py        # Dock Widget (PySide2)
├── agents/
│   ├── orchestrator.py      # State machine dispatcher
│   ├── analyzer.py          # LLM vision analysis
│   ├── generator.py         # ComfyUI Chord PBR generation
│   └── inspector.py         # OpenCV QC engine
├── services/
│   ├── llm_client.py        # OpenAI-compatible HTTP client
│   └── comfyui_client.py    # ComfyUI API client
├── versioning/
│   ├── snapshot.py          # Snapshot create/read/rollback
│   └── index.py             # Version index
├── comfyui_workflows/
│   └── chord_pbr.json       # Embedded Chord workflow
└── utils/
    ├── image_utils.py       # Seam/tiling/resolution detection
    └── naming.py            # Naming rule checker
```

## Dependencies

- Python >= 3.10
- PySide2 (bundled with SP 8.3.1)
- requests (vendored in matagent/vendor/)
- opencv-python >= 4.8
- Pillow >= 10.0

## External Services

- **LLM**: OpenAI-compatible API (gpt-4o / Azure / vLLM / Ollama)
- **ComfyUI**: Local or remote, with Chord PBR model weights

## Phases

| Phase | Status | Content |
|-------|--------|---------|
| Phase 0 | done | Project scaffold, config, LLM/ComfyUI stubs, hot reload |
| Phase 1 | pending | Core pipeline + UI (MVP) |
| Phase 2 | pending | Version management |
| Phase 3 | pending | QC system |
| Phase 4 | pending | Asset export |
| Phase 5 | future | Advanced features |

## License

MIT
