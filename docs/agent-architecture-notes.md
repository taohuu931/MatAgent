# Agent 架构知识笔记

> 基于 MatAgent 项目的 ReAct 改造讨论整理。覆盖 Agent 框架分层、ReAct 模式、Tool Calling 实现、Context 管理、框架选型。

---

## 一、Agent 框架分层体系

按复杂度从低到高排列，每层建立在下层之上：

### 1. Simple Chain / Pipeline
- 固定顺序：A -> B -> C -> D，路径完全硬编码
- 适用：确定性流程，每个步骤只有唯一选项（批量 ETL、数据处理管线）
- 代表：LangChain LCEL、Haystack Pipeline
- MatAgent Phase 1.6 之前的架构：Orchestrator 硬编码 `_do_analyze` -> `_do_generate`

### 2. Router / Tool-calling Agent
- LLM 从多个工具中选一个执行，仍保留单步决策
- 适用：有分支逻辑但不值得用 if/else 硬编码的场景
- 代表：OpenAI Function Calling、Claude Tool Use
- Phase 1.7 目标架构

### 3. ReAct Agent（完整版）
- 在 Router 基础上增加自由文本推理。每轮：Thought（推理过程）-> Action（工具调用）-> Observation（执行结果）
- 适用：多步推理任务（数学证明、代码 Debug、多步搜索）
- 代表：LangChain ReAct Agent、AutoGPT

### 4. Multi-Agent Orchestration
- 多个 Agent 各司其职，通过消息或共享内存协作
- 适用：角色分离场景（写作管线：大纲 Agent -> 写作 Agent -> 审校 Agent）
- 代表：AutoGen、CrewAI、Magentic-One

### 5. Agent with Memory
- 持久化存储跨会话的经验（向量数据库或结构化日志），非 context window 短期记忆
- 适用：需要从历史中学习的场景

### 6. Reflexion / Self-Refine Agent
- ReAct 基础上增加自我反思阶段：完成任务后让 LLM 评价自己的输出质量，提炼经验
- 适用：代码生成、翻译等质量敏感任务
- 与规则引擎质检的区别：Reflexion 是 LLM 自己判断，质检是外部确定性校验

### 7. Plan-then-Execute
- 先让 LLM 制定完整计划，再逐步执行。计划一次性生成，不依赖中间观测
- 适用：长周期任务（网页自动化、多步骤 API 编排）

### 各层对 MatAgent 的价值评估

| 层级 | 价值 | 建议 |
|------|------|------|
| 1. Chain | 已有，质检部分保留 | 保持 |
| 2. Router | Phase 1.7 目标 | 做 |
| 3. ReAct+Thought | 锦上添花 | Phase 1.7 完成后再加 |
| 4. Multi-Agent | 管线太短，过设计 | 不急 |
| 5. Memory | 版本快照系统已解决 | 不需要 |
| 6. Reflexion | 可放到后续迭代 | 可选 |
| 7. Plan-then-Execute | 场景复杂度不够 | 不急 |

---

## 二、ReAct 框架详解

### 核心循环

```
Loop:
  1. Reason: LLM 观察当前状态 + 历史，推理当前情况
  2. Act: LLM 调用一个工具（或输出最终答案）
  3. Observe: 工具执行结果追加到上下文
  4. Repeat: 直到 LLM 输出 Finished / 达到上限
```

### ReAct vs Chain

| 维度 | Chain（硬编码） | ReAct（LLM 决策） |
|------|----------------|-------------------|
| 流程 | 固定路径 | LLM 自主选择分支 |
| 容错 | 任一环节失败导致整体失败 | 质检不过可自动重试 / 调整策略 |
| 灵活性 | 新增步骤需改代码 | 新增步骤 = 注册新 Tool |
| 可解释性 | 无中间推理 | LLM 可输出选择理由 |

### 关键实现细节

- **Single-step tool calling**：每次只让 LLM 返回一个 tool call（非多个并行），因为步骤是顺序依赖的
- **Temperature = 0**：决策阶段要确定性高，不要随机性
- **Retry guard**：`retry_count >= 3` 强制终止，防止无限循环消耗 Token
- **上下文窗口管理**：每次循环追加 `{action, result}`，需控制历史长度避免超限

---

## 三、Context Window 管理策略

### 行业主流做法

**1. Sliding Window 截断（最常用）**
- 保留最近 N 条历史，丢弃最早的
- LangChain 默认保留最近 20 步
- 适用于 MatAgent：正常流程 4-5 步 + 3 次重试约等于 10 步内

**2. 摘要压缩（中等复杂度）**
- 不是简单丢弃，而是让 LLM 把旧历史压缩成一句话
- 优势是保留全局上下文，代价是每次多一次 LLM 调用

**3. 结构化记忆（高级）**
- 设计精简的 summary 结构，不全量序列化 Python dataclass
- 只传递 LLM 决策所需的摘要字段（material_type、pass_count 等），而非完整数据

### 对 MatAgent 的建议
Phase 1.7 使用 Sliding Window 即可。在设计上预留 `AgentContext.summarize_for_llm()` 方法，以便未来升级。

---

## 四、Agent 框架选型分析

### 主流框架对比

| 框架 | 定位 | 适合场景 | 对 MatAgent 的问题 |
|------|------|---------|-------------------|
| **LangChain** | 通用 LLM 应用框架 | 原型快速搭建 | 太重，引入 LCEL / Runnable 整套体系 |
| **LangGraph** | 有向图状态机 | 复杂分支/循环 | 对 3 个工具的流程杀鸡用牛刀 |
| **CrewAI** | 多 Agent 协作 | 角色分离 | MatAgent 不需要多 Agent |
| **AutoGen** | 多 Agent 对话 | Agent 间自由对话 | 同 CrewAI |
| **Semantic Kernel** | 企业级 AI 编排 | .NET/Azure 生态 | Python 支持弱 |
| **OpenAI Assistants API** | 托管 Agent | 不想管基础设施 | SP 插件是本地环境，不能依赖云端 |

### 不建议引入框架的理由

1. **依赖侵入**：LangChain 一装几十个子包，vendor 进 SP 内嵌 Python 环境困难
2. **调试困难**：框架的 Callback 链、Runnable 序列化等“魔法”让问题追查困难
3. **学习成本大于实现成本**：LangGraph 的状态机概念要学半天，ReAct 循环 60 行 Python 能写完
4. **Agent 编排代码占比极低**：在 MatAgent 中不到 5%，不需要引入 2000 行的 vendor 依赖

### 正确策略

- **核心路由逻辑自己写**：60 行 ReAct 循环
- **复用对的抽象层**：`LLMClient.chat_with_tools()` 薄封装、Tool Registry 的 `Tool` dataclass、已有的 `services/` 层
- **未来扩展场景**：如需多 LLM 后端切换（ComfyUI 内置 LLM vs 外部 API），到那时再加 LangChain

---

## 五、Tool Calling 实现模式

### 核心结构

**Tool Registry**：
```python
class Tool:
    name: str
    description: str
    parameters: dict      # JSON Schema
    execute: callable      # (context) -> result

TOOLS = {
    "analyze": Tool(name="analyze", description="...", ...,
                     execute=lambda ctx: Analyzer(...).run(...)),
    "generate": Tool(name="generate", description="...", ...,
                      execute=lambda ctx: Generator(...).run(...)),
    "inspect": Tool(name="inspect", description="...", ...,
                     execute=lambda ctx: Inspector().run(...)),
}
```

**执行与容错**：
```python
def _execute_tool(self, tool_name, context):
    try:
        result = TOOLS[tool_name].execute(context)
        context.history.append({"action": tool_name, "status": "ok"})
        return result
    except Exception as e:
        context.history.append({"action": tool_name, "status": "error", "error": str(e)})
        context.error_info = str(e)
        raise
```

### 质检反馈回路

```
质检报告 -> LLM 判断严重程度
  + 轻度问题（微量接缝）-> 标记 done
  + 严重问题（明显纹理异常）-> 修改 prompt 重试 generate
  + 关键问题（生成完全错误）-> 回退到分析阶段 analyze

重试次数 >= 3 -> 强制 abort / 导出最佳结果
```

质检逻辑本身用硬编码规则引擎（OpenCV），不引入 LLM。
LLM 只在“是否可接受”这一决策点上介入。

---

## 六、适用性判断：什么时候该用 Agent

### 适合用硬编码的场景（Inspector 的案例）
- 质检规则（分辨率、命名、接缝检测、重复纹理）
- 有明确的通过/不通过判定标准
- 确定性逻辑，不需要 LLM 参与判断

### 适合用 Agent 的场景（Orchestrator 的案例）
- 需要根据上下文自适应选择下一步
- 存在多种可能的失败恢复路径
- 错误处理策略不固定，需要根据严重程度区别对待
- 多步骤之间存在依赖关系但非唯一路径

---

## 七、Phase 1.7 架构设计要点

### 七个 PipelineState
```
IDLE -> ANALYZING -> GENERATING -> INSPECTING -> RETRYING -> EVALUATING -> DONE
                                                                       -> ERROR
                                                                       -> CANCELLED
```
新增三个状态拆开质检和自我纠错阶段。

### AgentContext（上下文对象）
```python
@dataclass
class AgentContext:
    analysis: dict
    style_params: dict
    textures: dict
    qc_report: QCReport
    retry_count: int
    history: list         # [{action, status, summary}]
    user_description: str
    error_info: str
    reference_image: str
```

### ReAct 循环伪代码
```
_run_pipeline():
  1. _do_analyze()                    # 现有逻辑不变
  2. _think_and_act(context)          # 新增循环
  3. 触发 on_complete 回调            # 现有逻辑不变

_think_and_act(context):
  while True:
    if cancel_flag: return
    if context.retry_count >= 3:
      强制 done 或 abort

    # 向 LLM 发送当前上下文 + 工具列表
    # LLM 返回 tool_call:
    #   analyze  -> 补充分析（信息不足）
    #   generate -> 调 ComfyUI 生成
    #   inspect  -> 执行质检
    #   retry    -> 修改参数重试生成
    #   done     -> 循环终止
    #   abort    -> 循环终止（判定无法完成）

    执行对应工具函数
    更新 context（追加 history、更新字段）
    继续循环
```

### 兼容性约束
- `run_analysis()` / `run_generation()` 两步独立接口保持不动
- `run()` 一键流水线内部改为走 `_think_and_act()`，对外接口不变
- 回调签名不变：`on_progress` / `on_complete` / `on_error`
- 改动集中在 3 个文件：`orchestrator.py`（核心）+ `inspector.py`（补全）+ `llm_client.py`（新增 chat_with_tools）
- Analyzer 和 Generator 的 `run()` 方法一字不动，直接作 Tool 实现体

---

## 参考资料

- [LangChain ReAct Agent](https://python.langchain.com/docs/modules/agents/agent_types/react)
- [OpenAI Function Calling](https://platform.openai.com/docs/guides/function-calling)
- Yao et al., “ReAct: Synergizing Reasoning and Acting in Language Models” (2022)
- MatAgent `docs/task.md` Phase 1.7 完整方案
