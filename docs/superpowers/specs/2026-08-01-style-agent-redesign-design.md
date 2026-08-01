# MatAgent Agent 重构设计 — 风格匹配闭环 (Critique-Refine Loop)

> 日期: 2026-08-01
> 状态: 已确认 (brainstorming 产物)
> 定位: 参考图风格材质助手

---

## 1. 背景与问题

MatAgent 现为 Substance Painter AI 材质生成插件: 参考图 → LLM 分析 → ComfyUI 生成 → 人工编辑 → 自动质检 → 版本管理 → 导出。

当前 ReAct Agent 的问题:

1. **没有解决实际问题** — LLM 只在 4 个固定动作 (analyze/generate/inspect/done/abort) 中"选择", 安全靠硬编码 guard (不能连调同动作 / retry>=3 停止)。决策点本质是 if/else, LLM 每轮多烧 API 调用, 信息增益 ≈ 0。
2. **无感知** — LLM 看不到生成结果 vs 参考图差在哪, "选动作"没有信息支撑。
3. **无改进抓手** — 没有"改 prompt"工具, QC 失败后只能重跑相同 prompt。
4. **多 Agent / 框架 / Reflexion 均属过设计** — 管线短, 复杂度不值得 (见 `docs/agent-architecture-notes.md`)。

**产品定位:** 参考图风格材质助手。解决材质制作最耗时的第一步 — "生成结果不像参考图, 反复手动调整"。

## 2. 设计原则

- **AI 用在规则给不了答案的地方** — 客观硬伤 (分辨率/接缝/PBR 非法值) 归规则引擎, 主观审美判断 ("这个锈看起来像棕色油漆") 归视觉 LLM。
- **Agent = 有观察、有思考、有记忆、有行动** — 不是动作选择器。
- **美术保留控制权** — 每轮日志可见、可中断、可接管。
- **每次迭代实质不同** — 批评驱动重写, 防止循环空转。

## 3. 架构总览

```
┌─ 输入层 ─────────────────────────────────────────────┐
│  参考图 + 用户意图(可选文字)                            │
└────────────────────────┬─────────────────────────────┘
                         ▼
┌─ 感知层 (双层) ───────────────────────────────────────┐
│  [Analyze]  视觉LLM → 初始风格 prompt + 参数           │
│  [Inspect]  规则引擎(OpenCV) → 客观硬伤 (快, 零成本)   │
│  [Critique] 视觉LLM → 主观审美评分 + 归因问题 + 指令    │
└────────────────────────┬─────────────────────────────┘
                         ▼
┌─ 行动层 ─────────────────────────────────────────────┐
│  [Generate] ComfyUI → 5通道贴图                       │
│  [Refine]   重写 prompt + 调参 (带迭代历史记忆)        │
└────────────────────────┬─────────────────────────────┘
                         ▼
┌─ 终止层 ─────────────────────────────────────────────┐
│  收敛(plateau) / 上限 / 硬失败 → Done / Handover       │
│  输出: 最佳贴图 + 工作日志                             │
└──────────────────────────────────────────────────────┘
```

## 4. 循环流程

```
参考图 + 用户意图(可选文字)
      │
      ▼
[Analyze] 视觉LLM: 提取风格 → 初始 prompt + 风格参数
      │
      ▼
  ┌── 迭代循环 ──────────────────────┐
  │  [Generate] ComfyUI → 5通道贴图   │
  │  [Inspect] 规则引擎客观QC         │
  │  [Critique] 视觉LLM 主观评分      │
  │  [Refine] 重写prompt + 调参       │
  └─────────────────────────────────┘
      │ 直到收敛 / 上限 / 硬失败
      ▼
[Done] 交付最佳结果 + 工作日志
[Handover] 未收敛 → 交给美术 + 失败原因
```

## 5. 感知层

### 双层分工

| 层 | 工具 | 职责 | 成本 |
|---|---|---|---|
| 客观 | Inspector (OpenCV 规则引擎, 现有) | 分辨率 / 命名 / 接缝 / PBR 合理性 | 零, 快 |
| 主观 | Critique 视觉 LLM | 风格贴合度 / 材质质感 / 磨损程度 / 色彩偏差 | 一次 LLM 调用 |

规则引擎先过滤硬伤 (critical 级直接判失败), 视觉 LLM 只处理规则判不了的主观问题 — 省 token。

### Critique 结构化输出

```
输入: 参考图 + 当前生成贴图 + 上一轮历史
输出: JSON (response_format 约束, 可机器解析)
```

```json
{
  "style_score": 62,
  "issues": [
    {
      "dimension": "color",
      "severity": "critical",
      "description": "整体偏暖, 参考图是冷灰金属",
      "suggestion": "降低色彩温度, 增加金属度"
    }
  ],
  "action_plan": {
    "prompt_rewrite": "改写后的材质描述",
    "param_adjust": {"color_bias": "cool", "roughness_bias": 0.3}
  }
}
```

要点:
- **结构化约束** — 直接驱动 Refine, 不做自由文本解析。
- **维度拆分** — color / roughness / normal / wear / pattern / overall, 批评可归因到具体通道。
- **action_plan 由 LLM 直接产出** — 批评与改法一体, 不另起推理轮。

## 6. 行动层

### Generate (现有, 保留)

ComfyUI Chord 工作流 → 5 通道 PBR 贴图 (base_color/normal/roughness/metallic/ambient_occlusion)。

### Refine (新增)

```
输入: 上一轮 prompt / 参数 / 评分 + 本轮 Critique (issues + action_plan) + 历史摘要
输出: 新 prompt (重写材质描述) + 新参数集 (style_strength/color_bias/roughness_bias...)
```

- **双抓手:** prompt 管"是什么材质", 参数管"量"。材质类型错 → 重写; 磨损过头 → 调参。
- **记忆 = 迭代历史:** 上下文带前几轮 prompt/批评/评分, 防止反复改同一维度 (震荡) 与丢失方向 (趋势为准)。
- **每次迭代实质不同** — 修掉老 ReAct"重跑同 prompt"的缺陷。

## 7. 终止层

三层退出:

1. **收敛 (正常完成):** 连续两轮 style_score 不再上升 (plateau 检测) → Done, 交付最佳一轮 + 工作日志。上升期不截断, 只看"不涨"而非"下降"。
2. **达上限 (强制交付):** retry_count >= 3 (可配) → 交付历史中 score 最高结果, 标注"未完全收敛"。
3. **硬失败 (交还美术):** ComfyUI 挂 / 规则 QC 连续不过 / 连续两轮 score 下降 → Handover, 保留中间结果 + 失败原因。

retry guard 保留 (防烧 token), 语义升级为"交还最佳结果 + 说明为什么"。

## 8. UI 呈现 — "美术指导工作日志"

每次迭代追加一行, 美术一眼看懂 AI 在干什么:

```
#1  score 62  "整体偏暖" → 改 color_bias
#2  score 71  "粗糙度偏高" → 调 roughness
#3  score 78  "接缝轻微" → 规则引擎通过
✓ 连续两轮未提升, 收敛, 交付 score 78
```

- 每轮日志 = `{iteration, score, top issue, action taken}`。
- **中断按钮** — 任意时刻可停, 保留当前最佳结果。
- 全程可接管 = "AI 是助手"的产品承诺。

## 9. 模块改动面 (实现视角)

- **新增:** `CriticAgent` (Critique) + `Refiner` (Refine) + 迭代历史记忆
- **改造:** Orchestrator 从"动作选择循环"→"批评-改进循环"
- **保留:** Analyzer / Generator / Inspector / LLMClient / ComfyUIClient
- **新增 UI:** 工作日志控件 + 中断按钮
- **配置新增:** `retry_count` 上限 (默认 3), plateau 轮数 (默认 2)

## 10. 错误处理

| 场景 | 处理 |
|---|---|
| ComfyUI 不可达 | 立即 Handover, 提示启动 ComfyUI |
| LLM 调用失败 | 降级: 已有贴图 → 交付; 无 → abort (沿用现有策略) |
| Critique 输出解析失败 | 重试一次; 仍失败 → 跳过本轮批评, 以规则 QC 为准 |
| 规则 QC critical 失败 | 直接重生成 (不烧视觉 LLM) |
| 连续两轮 score 下降 | 触发 Handover, 保留最佳结果 |

## 11. 测试

- 单元: Critique JSON Schema 校验 / Refine 输入输出 / plateau 收敛判定 / 参数合并
- 集成: 模拟 LLM 返回固定批评 → 断言 Refine 产出新 prompt
- 回归: 现有 Analyzer / Generator / Inspector 测试不动

## 12. 面试叙事 (一句话版)

> "Agent 替代美术最耗时的'生成-看-改'试错闭环。规则管客观硬伤, AI 管主观审美判断 — 把 LLM 用在规则给不了答案的'看'和'改'上, 每次迭代有记忆、可解释、可接管, 而不是为了 AI 而 AI。"
