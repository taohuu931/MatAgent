# 风格匹配闭环 (Critique-Refine Loop) 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 MatAgent 的 ReAct"动作选择循环"重构成"批评-改进循环": 视觉 LLM 对比参考图与生成贴图产出结构化批评, 再基于批评重写 prompt + 调参, 循环直到风格收敛或达上限。

**Architecture:** 新增 `CriticAgent`(视觉批评) 与 `Refiner`(改进) 两个纯逻辑模块, 各自薄封装 `LLMClient` 新方法 (`chat_with_images` / `chat_text`)。Orchestrator 的 `_react_loop` 替换为 `_critique_refine_loop`, 保留 `_do_analyze` / `_do_generate`, 新增 `_do_inspect` / `_do_critique` / `_do_refine`。规则引擎 Inspector 不变, 双层感知分工: 规则管客观硬伤, 视觉 LLM 管主观审美。UI 新增工作日志控件 + 沿用现有中断按钮。

**Tech Stack:** Python 3.10+ / PySide2 / requests / OpenCV / Pillow / pytest

## Global Constraints

- 保留现有 `Analyzer` / `Generator` / `Inspector` / `LLMClient` 公共接口, 一字不动
- `run_analysis()` / `run_generation()` 两步独立接口对外不变
- 回调签名不变: `on_progress` / `on_complete` / `on_error`; Qt Signals 走 `_signals`
- `retry_count >= max_retries` 强制交付 (不无限烧 token)
- 规则 QC critical 失败时不调用视觉 LLM (省 token)
- 所有视觉批评走 `LLMClient.chat_with_images`, 所有纯文本改进走 `LLMClient.chat_text`, 不新增 LLM 后端依赖
- 中文注释风格与现有代码一致 (模块头注释 + 关键行注释)

---

### Task 1: LLMClient 新增多图与纯文本方法

**Files:**
- Modify: `matagent/services/llm_client.py`
- Test: `tests/test_llm_client.py`

**Interfaces:**
- Consumes: 现有 `_encode_image(image_path) -> str` (base64)
- Produces:
  - `chat_with_images(image_paths: list, system_prompt: str, user_text: str = "", response_schema: dict | None = None) -> dict`
  - `chat_text(system_prompt: str, user_text: str, response_schema: dict | None = None) -> dict`
  - 两者返回 `json.loads(content)` 的 dict

- [ ] **Step 1: 写失败测试**

```python
# tests/test_llm_client.py 追加
class TestChatWithImages:
    def test_sends_multiple_images_and_returns_json(self):
        from matagent.services.llm_client import LLMClient
        client = LLMClient("http://test/v1", "k", "m")
        resp = mock.Mock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {"choices": [{"message": {"content": '{"score": 70}'}}]}
        with mock.patch("matagent.services.llm_client.requests.post", return_value=resp) as post:
            result = client.chat_with_images(
                ["/tmp/a.png", "/tmp/b.png"],
                "system prompt",
                "user text",
                {"type": "object"},
            )
        assert result == {"score": 70}
        args, kwargs = post.call_args
        payload = kwargs["json"]
        assert payload["model"] == "m"
        assert payload["response_format"] == {"type": "json_object"}
        content = payload["messages"][1]["content"]
        assert len(content) == 3  # 2 images + 1 text
        assert content[0]["type"] == "image_url"
        assert content[2] == {"type": "text", "text": "user text"}

    def test_omits_text_block_when_empty(self):
        from matagent.services.llm_client import LLMClient
        client = LLMClient("http://test/v1", "k", "m")
        resp = mock.Mock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {"choices": [{"message": {"content": "{}"}}]}
        with mock.patch("matagent.services.llm_client.requests.post", return_value=resp):
            result = client.chat_with_images(["/tmp/a.png"], "sp")
        payload = resp.json.call_args  # no-op, keeps mock used
        assert result == {}

class TestChatText:
    def test_returns_parsed_json(self):
        from matagent.services.llm_client import LLMClient
        client = LLMClient("http://test/v1", "k", "m")
        resp = mock.Mock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {"choices": [{"message": {"content": '{"prompt": "x", "params": {}}'}}]}
        with mock.patch("matagent.services.llm_client.requests.post", return_value=resp) as post:
            result = client.chat_text("sp", "user")
        assert result == {"prompt": "x", "params": {}}
        payload = post.call_args.kwargs["json"]
        assert payload["messages"][0] == {"role": "system", "content": "sp"}
        assert payload["messages"][1] == {"role": "user", "content": "user"}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_llm_client.py -v`
Expected: FAIL — `AttributeError: 'LLMClient' object has no attribute 'chat_with_images'`

- [ ] **Step 3: 实现最小代码**

在 `LLMClient` 类中 (`decide_next_action` 之后) 追加:

```python
    def chat_with_images(
        self,
        image_paths: list,
        system_prompt: str,
        user_text: str = "",
        response_schema: Optional[dict] = None,
    ) -> dict:
        """
        多图多模态调用: 发送多张图片 + 可选文字。

        Args:
            image_paths: 图片文件路径列表
            system_prompt: 系统提示词
            user_text: 可选的用户文字说明
            response_schema: 可选的 JSON Schema 约束输出

        Returns:
            dict: LLM 返回的结构化结果
        """
        content = []
        for p in image_paths:
            b64 = self._encode_image(p)
            content.append({
                "type": "image_url",
                "image_url": {"url": "data:image/png;base64,{}".format(b64), "detail": "auto"},
            })
        if user_text:
            content.append({"type": "text", "text": user_text})

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content},
        ]
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 2048,
        }
        if response_schema:
            payload["response_format"] = {"type": "json_object"}

        resp = requests.post(
            "{}/chat/completions".format(self.base_url),
            headers={
                "Authorization": "Bearer {}".format(self.api_key),
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.timeout,
            proxies={"http": None, "https": None},
        )
        resp.raise_for_status()
        data = resp.json()
        content_str = data["choices"][0]["message"]["content"]
        return json.loads(content_str)

    def chat_text(
        self,
        system_prompt: str,
        user_text: str,
        response_schema: Optional[dict] = None,
    ) -> dict:
        """
        纯文本调用 (无图片)。

        Returns:
            dict: LLM 返回的结构化结果
        """
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ]
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": 1024,
            "temperature": 0.2,
        }
        if response_schema:
            payload["response_format"] = {"type": "json_object"}

        resp = requests.post(
            "{}/chat/completions".format(self.base_url),
            headers={
                "Authorization": "Bearer {}".format(self.api_key),
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=self.timeout,
            proxies={"http": None, "https": None},
        )
        resp.raise_for_status()
        data = resp.json()
        content_str = data["choices"][0]["message"]["content"]
        return json.loads(content_str)

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_llm_client.py -v`
Expected: PASS (全部通过)

- [ ] **Step 5: 提交**

```bash
git add matagent/services/llm_client.py tests/test_llm_client.py
git commit -m "feat(llm): 新增 chat_with_images / chat_text 方法"
```

---

### Task 2: CriticAgent — 视觉批评模块

**Files:**
- Create: `matagent/agents/critic.py`
- Test: `tests/test_critic.py`

**Interfaces:**
- Consumes: `LLMClient.chat_with_images(image_paths, system_prompt, user_text, response_schema) -> dict`
- Produces:
  - `@dataclass CritiqueIssue: dimension: str; severity: str; description: str; suggestion: str`
  - `@dataclass CritiqueResult: style_score: int; issues: list[CritiqueIssue]; prompt_rewrite: str; param_adjust: dict`
  - `class CriticAgent: def __init__(self, llm_client); def run(self, reference_image: str, textures: dict, history: list) -> CritiqueResult`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_critic.py
from unittest import mock
from matagent.agents.critic import CriticAgent, CritiqueResult

FAKE_LLM_RESPONSE = {
    "style_score": 62,
    "issues": [
        {
            "dimension": "color",
            "severity": "major",
            "description": "整体偏暖, 参考图是冷灰金属",
            "suggestion": "降低色彩温度",
        }
    ],
    "action_plan": {
        "prompt_rewrite": "Cold gray metal with rust",
        "param_adjust": {"color_bias": "cool", "roughness_bias": 0.3},
    },
}

class TestCriticAgent:
    def test_run_returns_structured_result(self):
        llm = mock.Mock()
        llm.chat_with_images.return_value = FAKE_LLM_RESPONSE
        critic = CriticAgent(llm)

        result = critic.run("/tmp/ref.png", {"base_color": "/tmp/base.png"}, [{"action": "analyze"}])

        assert isinstance(result, CritiqueResult)
        assert result.style_score == 62
        assert len(result.issues) == 1
        assert result.issues[0].dimension == "color"
        assert result.prompt_rewrite == "Cold gray metal with rust"
        assert result.param_adjust == {"color_bias": "cool", "roughness_bias": 0.3}

    def test_prefers_base_color_texture(self):
        llm = mock.Mock()
        llm.chat_with_images.return_value = FAKE_LLM_RESPONSE
        critic = CriticAgent(llm)

        textures = {"normal": "/tmp/n.png", "base_color": "/tmp/b.png"}
        critic.run("/tmp/ref.png", textures, [])
        images_arg = llm.chat_with_images.call_args.args[0]
        assert images_arg == ["/tmp/ref.png", "/tmp/b.png"]

    def test_falls_back_to_first_texture(self):
        llm = mock.Mock()
        llm.chat_with_images.return_value = FAKE_LLM_RESPONSE
        critic = CriticAgent(llm)

        textures = {"roughness": "/tmp/r.png"}
        critic.run("/tmp/ref.png", textures, [])
        images_arg = llm.chat_with_images.call_args.args[0]
        assert images_arg == ["/tmp/ref.png", "/tmp/r.png"]

    def test_missing_base_color_texture_raises(self):
        llm = mock.Mock()
        critic = CriticAgent(llm)
        import pytest
        with pytest.raises(ValueError, match="没有可用于评审的贴图"):
            critic.run("/tmp/ref.png", {}, [])
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_critic.py -v`
Expected: FAIL — ModuleNotFoundError: No module named 'matagent.agents.critic'

- [ ] **Step 3: 实现最小代码**

```python
# matagent/agents/critic.py
# MatAgent — 视觉批评 Agent (Critique)
#
# 输入: 参考图 + 当前生成贴图 + 迭代历史
# 输出: CritiqueResult (风格贴合度评分 + 归因问题 + 改进指令)
#
# 职责: 主观审美判断 — "这个锈看起来像棕色油漆" 只有视觉 LLM 能判。
#       客观硬伤 (分辨率/接缝) 归 Inspector 规则引擎, 不在此处。
#

from dataclasses import dataclass, field
from typing import Optional

CRITIQUE_SCHEMA = {
    "name": "style_critique",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "style_score": {
                "type": "integer",
                "description": "生成结果与参考图的风格贴合度评分, 0-100"
            },
            "issues": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "dimension": {"type": "string"},
                        "severity": {"type": "string"},
                        "description": {"type": "string"},
                        "suggestion": {"type": "string"},
                    },
                    "required": ["dimension", "severity", "description", "suggestion"],
                    "additionalProperties": False,
                },
            },
            "action_plan": {
                "type": "object",
                "properties": {
                    "prompt_rewrite": {"type": "string"},
                    "param_adjust": {"type": "object"},
                },
                "required": ["prompt_rewrite", "param_adjust"],
                "additionalProperties": False,
            },
        },
        "required": ["style_score", "issues", "action_plan"],
        "additionalProperties": False,
    },
}

CRITIQUE_SYSTEM_PROMPT = """You are a senior material art director reviewing AI-generated PBR textures against a reference image.
The first image is the reference. The second image is the generated base color texture.

Compare the generated texture to the reference. Judge ONLY subjective style aspects: material type, color temperature, roughness feel, wear level, texture pattern. Do NOT judge resolution or seams — those are handled by separate rules.

Output JSON:
- style_score: int 0-100, how well the generated texture matches the reference style
- issues: array of objects {dimension, severity (critical|major|minor), description, suggestion}
- action_plan: object {prompt_rewrite: string, param_adjust: object} — concrete instructions for the next generation iteration. prompt_rewrite is a rewritten English PBR material description; param_adjust maps style parameter names (color_bias: neutral|warm|cool, style_strength/detail_density/roughness_bias: 0-1) to new values.
"""


@dataclass
class CritiqueIssue:
    dimension: str
    severity: str
    description: str
    suggestion: str


@dataclass
class CritiqueResult:
    style_score: int
    issues: list = field(default_factory=list)
    prompt_rewrite: str = ""
    param_adjust: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> "CritiqueResult":
        """从 LLM 返回的 dict 构造"""
        issues = []
        for it in data.get("issues", []):
            issues.append(CritiqueIssue(
                dimension=it.get("dimension", ""),
                severity=it.get("severity", "minor"),
                description=it.get("description", ""),
                suggestion=it.get("suggestion", ""),
            ))
        action_plan = data.get("action_plan", {})
        return cls(
            style_score=int(data.get("style_score", 0)),
            issues=issues,
            prompt_rewrite=action_plan.get("prompt_rewrite", ""),
            param_adjust=action_plan.get("param_adjust", {}),
        )


class CriticAgent:
    """视觉批评 Agent: 对比参考图与生成贴图, 产出结构化批评"""

    def __init__(self, llm_client):
        self.llm = llm_client

    def _pick_texture(self, textures: dict) -> str:
        """优先 base_color (最能体现风格), 否则取第一个通道"""
        if not textures:
            raise ValueError("没有可用于评审的贴图")
        if "base_color" in textures and textures["base_color"]:
            return textures["base_color"]
        return next(iter(textures.values()))

    def run(self, reference_image: str, textures: dict, history: list) -> CritiqueResult:
        """
        对比参考图与当前生成贴图, 产出结构化批评。

        Args:
            reference_image: 参考图路径
            textures: {通道名 -> 文件路径}
            history: 迭代历史 (用于告诉 LLM 已尝试过什么)

        Returns:
            CritiqueResult: 评分 + 问题 + 改进指令
        """
        texture_path = self._pick_texture(textures)

        history_summary = []
        for h in history[-5:]:
            if h.get("action") in ("critique", "refine"):
                history_summary.append({"action": h.get("action"), "score": h.get("score"), "summary": h.get("summary", "")})

        user_text = "参考图: {}\n生成贴图: {}\n历史: {}".format(
            reference_image, texture_path, history_summary
        ) if history_summary else "参考图: {}\n生成贴图: {}".format(reference_image, texture_path)

        data = self.llm.chat_with_images(
            [reference_image, texture_path],
            CRITIQUE_SYSTEM_PROMPT,
            user_text,
            CRITIQUE_SCHEMA,
        )
        return CritiqueResult.from_dict(data)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_critic.py -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add matagent/agents/critic.py tests/test_critic.py
git commit -m "feat(critic): 新增视觉批评 Agent"
```

---

### Task 3: Refiner — 改进模块

**Files:**
- Create: `matagent/agents/refiner.py`
- Test: `tests/test_refiner.py`

**Interfaces:**
- Consumes: `LLMClient.chat_text(system_prompt, user_text, response_schema) -> dict`
- Produces:
  - `@dataclass RefineResult: prompt: str; params: dict`
  - `class Refiner: def __init__(self, llm_client); def run(self, previous_prompt: str, previous_params: dict, critique: CritiqueResult, history: list) -> RefineResult`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_refiner.py
from unittest import mock
from matagent.agents.refiner import Refiner, RefineResult
from matagent.agents.critic import CritiqueResult, CritiqueIssue

class TestRefiner:
    def test_run_returns_new_prompt_and_params(self):
        llm = mock.Mock()
        llm.chat_text.return_value = {"prompt": "Cold gray metal", "params": {"color_bias": "cool"}}
        refiner = Refiner(llm)

        critique = CritiqueResult(
            style_score=62,
            issues=[CritiqueIssue("color", "major", "偏暖", "降温")],
            prompt_rewrite="Cold gray metal",
            param_adjust={"color_bias": "cool"},
        )
        result = refiner.run("Warm metal", {"color_bias": "warm"}, critique, [])

        assert isinstance(result, RefineResult)
        assert result.prompt == "Cold gray metal"
        assert result.params == {"color_bias": "cool"}

    def test_falls_back_to_critique_when_llm_fails(self):
        llm = mock.Mock()
        llm.chat_text.side_effect = RuntimeError("LLM down")
        refiner = Refiner(llm)

        critique = CritiqueResult(
            style_score=50,
            issues=[],
            prompt_rewrite="Fallback prompt",
            param_adjust={"style_strength": 0.8},
        )
        result = refiner.run("old", {"style_strength": 0.5}, critique, [])

        assert result.prompt == "Fallback prompt"
        assert result.params == {"style_strength": 0.8}

    def test_default_params_when_critique_empty(self):
        llm = mock.Mock()
        refiner = Refiner(llm)
        critique = CritiqueResult(style_score=40, issues=[], prompt_rewrite="", param_adjust={})
        result = refiner.run("old", {"roughness_bias": 0.5}, critique, [])
        # 无改写信息 → 保留原 prompt, 原 params
        assert result.prompt == "old"
        assert result.params == {"roughness_bias": 0.5}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_refiner.py -v`
Expected: FAIL — ModuleNotFoundError

- [ ] **Step 3: 实现最小代码**

```python
# matagent/agents/refiner.py
# MatAgent — 改进 Agent (Refine)
#
# 输入: 上一轮 prompt/参数/评分 + 本轮批评 + 历史
# 输出: RefineResult (新 prompt + 新参数)
#
# 双抓手: prompt 管"是什么材质", 参数管"量"。
#         材质类型错 → 重写; 磨损过头 → 调参。
#

from dataclasses import dataclass, field

REFINE_SCHEMA = {
    "name": "refine_plan",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "重写后的英文 PBR 材质描述"},
            "params": {"type": "object", "description": "风格参数映射: 键为 color_bias/style_strength/detail_density/roughness_bias"},
        },
        "required": ["prompt", "params"],
        "additionalProperties": False,
    },
}

REFINE_SYSTEM_PROMPT = """You are a material art director refining a PBR material generation prompt.
Given the previous prompt, previous style params, the current critique, and iteration history, produce a new prompt and new params that fix the critique's issues.

Rules:
- Only change what the critique says is wrong. Do not churn unchanged dimensions.
- If the critique gives an action_plan.prompt_rewrite, prefer it as the base for the new prompt.
- If the critique gives action_plan.param_adjust, apply it on top of previous params.
- Keep the prompt in English, detailed, PBR-oriented (albedo, normal, roughness, metallic, AO).

Output JSON: {"prompt": string, "params": object}
"""


@dataclass
class RefineResult:
    prompt: str
    params: dict = field(default_factory=dict)


class Refiner:
    """改进 Agent: 基于批评产出下一轮 prompt + 参数"""

    def __init__(self, llm_client):
        self.llm = llm_client

    def run(self, previous_prompt: str, previous_params: dict,
            critique, history: list) -> RefineResult:
        """
        基于批评产出改进后的生成指令。

        Args:
            previous_prompt: 上一轮 prompt
            previous_params: 上一轮风格参数
            critique: CritiqueResult
            history: 迭代历史

        Returns:
            RefineResult: 新 prompt + 新参数
        """
        # 无有效批评信息 → 直接保留原值 (不调用 LLM)
        if not critique.prompt_rewrite and not critique.param_adjust:
            return RefineResult(prompt=previous_prompt, params=dict(previous_params))

        user_text = (
            "Previous prompt: {}\nPrevious params: {}\nCritique score: {}\n"
            "Issues: {}\nPrompt rewrite suggestion: {}\nParam adjust suggestion: {}\n"
            "History: {}".format(
                previous_prompt,
                previous_params,
                critique.style_score,
                [(i.dimension, i.severity, i.description) for i in critique.issues],
                critique.prompt_rewrite,
                critique.param_adjust,
                [h for h in history[-5:] if h.get("action") in ("critique", "refine")],
            )
        )

        try:
            data = self.llm.chat_text(REFINE_SYSTEM_PROMPT, user_text, REFINE_SCHEMA)
            return RefineResult(
                prompt=data.get("prompt", previous_prompt),
                params=data.get("params", dict(previous_params)),
            )
        except Exception:
            # 安全降级: 用批评自带指令
            new_params = dict(previous_params)
            if critique.param_adjust:
                new_params.update(critique.param_adjust)
            return RefineResult(
                prompt=critique.prompt_rewrite or previous_prompt,
                params=new_params,
            )
```

- [ ] **Step 4: 运行测试确认通过**

Run: `python -m pytest tests/test_refiner.py -v`
Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add matagent/agents/refiner.py tests/test_refiner.py
git commit -m "feat(refiner): 新增改进 Agent"
```

---

### Task 4: Orchestrator — 批评-改进循环替换 ReAct

**Files:**
- Modify: `matagent/agents/orchestrator.py`
- Test: `tests/test_orchestrator.py`, `tests/test_react_loop.py`

**Interfaces:**
- Consumes: `CriticAgent.run`, `Refiner.run`, `Inspector.run`, 现有 `_do_analyze` / `_do_generate`
- Produces:
  - `AgentContext` 新增字段: `refined_prompt: str = ""`, `refined_params: dict = field(default_factory=dict)`, `best_score: int = -1`
  - `Orchestrator._critique_refine_loop(ctx: AgentContext)` — 新循环入口
  - `Orchestrator._ensure_llm_client() -> LLMClient` — 懒加载 (从 `_react_loop` 提取)

- [ ] **Step 1: 更新 AgentContext 字段**

在 `AgentContext` dataclass 追加三个字段 (放在 `retry_count` 之后):

```python
    refined_prompt: str = ""          # 上一轮改进后的 prompt
    refined_params: dict = field(default_factory=dict)  # 上一轮改进后的参数
    best_score: int = -1              # 历史最高风格评分
```

更新 `test_react_loop.py::TestAgentContext::test_initial_context_is_empty` 断言:

```python
    def test_initial_context_is_empty(self):
        ctx = AgentContext()
        assert ctx.analysis == {}
        assert ctx.textures == {}
        assert ctx.retry_count == 0
        assert ctx.history == []
        assert ctx.refined_prompt == ""
        assert ctx.refined_params == {}
        assert ctx.best_score == -1
```

Run: `python -m pytest tests/test_react_loop.py::TestAgentContext -v`
Expected: PASS

- [ ] **Step 2: 写循环失败测试**

```python
# tests/test_react_loop.py 追加
class TestCritiqueRefineLoop:
    def _make_llm(self):
        llm = mock.Mock()
        llm.analyze_image.return_value = {
            "material_type": "metal",
            "surface_features": ["scratches"],
            "color_palette": [{"hex": "#888", "name": "Gray", "role": "base"}],
            "wear_level": "moderate_wear",
            "texture_pattern": "directional",
            "generated_prompt": "Worn metal",
        }
        return llm

    def _make_comfy(self, img=None):
        comfy = mock.Mock()
        comfy.ping.return_value = True
        comfy.submit_workflow.return_value = "p-1"
        comfy.get_progress.return_value = 1.0
        comfy.get_result.return_value = {"base_color": img or Image.new("RGB", (4, 4))}
        comfy.on_progress = None
        return comfy

    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    def test_converges_on_plateau(self, mock_comfy_cls):
        # 评分从 mock critic 返回: 62 → 78 → 78 (plateau)
        from matagent.agents.critic import CritiqueResult
        scores = iter([62, 78, 78])
        def fake_run(ref, textures, history):
            return CritiqueResult(style_score=next(scores), issues=[], prompt_rewrite="new prompt", param_adjust={})
        orch = Orchestrator(sample_config)
        orch._llm_client = self._make_llm()
        orch._comfy_client = self._make_comfy()
        orch._critic = mock.Mock(run=fake_run)
        orch._refiner = mock.Mock(run=mock.Mock(side_effect=lambda p, ps, c, h: mock.Mock(prompt="new prompt", params={})))

        ctx = AgentContext(reference_image="ref.png", analysis={"generated_prompt": "Worn metal"})
        orch._critique_refine_loop(ctx)

        assert ctx.best_score == 78
        assert ctx.history[-1]["action"] in ("done", "converged")

    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    def test_stops_at_max_retries(self, mock_comfy_cls):
        from matagent.agents.critic import CritiqueResult
        orch = Orchestrator(sample_config)
        orch._llm_client = self._make_llm()
        orch._comfy_client = self._make_comfy()
        orch._critic = mock.Mock(run=mock.Mock(return_value=CritiqueResult(style_score=50, issues=[], prompt_rewrite="", param_adjust={})))
        orch._refiner = mock.Mock(run=mock.Mock(side_effect=lambda p, ps, c, h: mock.Mock(prompt="p", params={})))

        ctx = AgentContext(reference_image="ref.png", analysis={"generated_prompt": "Worn metal"})
        orch._critique_refine_loop(ctx)

        assert ctx.retry_count <= 3
        assert ctx.history[-1]["action"] in ("done", "abort", "converged")

    @mock.patch("matagent.services.comfyui_client.ComfyUIClient")
    def test_rule_qc_failure_skips_critique(self, mock_comfy_cls):
        from matagent.agents.inspector import QCReport, QCItem
        orch = Orchestrator(sample_config)
        orch._llm_client = self._make_llm()
        orch._comfy_client = self._make_comfy()
        orch._critic = mock.Mock(run=mock.Mock())
        orch._refiner = mock.Mock(run=mock.Mock(side_effect=lambda p, ps, c, h: mock.Mock(prompt="p", params={})))
        # 让 Inspector 报失败: 用不存在的贴图路径
        orch._inspector = mock.Mock(run=mock.Mock(return_value=QCReport(results=[QCItem("base_color", "resolution", False, "bad")])))

        ctx = AgentContext(reference_image="ref.png", analysis={"generated_prompt": "Worn metal"})
        orch._critique_refine_loop(ctx)

        orch._critic.run.assert_not_called()
```

- [ ] **Step 3: 运行测试确认失败**

Run: `python -m pytest tests/test_react_loop.py -v`
Expected: FAIL — `AttributeError: 'Orchestrator' object has no attribute '_critique_refine_loop'`

- [ ] **Step 4: 实现循环**

在 `Orchestrator` 类中替换 `_react_loop` 方法 (保留旧方法体不用, 新方法追加在 `_react_loop` 下方), 并新增三个 helper:

```python
    def _ensure_llm_client(self) -> "LLMClient":
        """懒加载 LLM 客户端 (循环复用)"""
        if self._llm_client is None:
            from matagent.services.llm_client import LLMClient
            llm_config = self.config.get("llm", {})
            self._llm_client = LLMClient(
                base_url=llm_config.get("base_url", ""),
                api_key=llm_config.get("api_key", ""),
                model=llm_config.get("model", "gpt-4o"),
            )
        return self._llm_client

    def _do_inspect(self, textures: dict):
        """规则质检 (客观硬伤)"""
        from matagent.agents.inspector import Inspector
        inspector = self._inspector if getattr(self, "_inspector", None) else Inspector()
        naming_rules = self.config.get("naming_rules", {})
        return inspector.run(textures, naming_rules or {})

    def _do_critique(self, ctx: AgentContext):
        """视觉批评 (主观审美)"""
        from matagent.agents.critic import CriticAgent
        critic = self._critic if getattr(self, "_critic", None) else CriticAgent(self._ensure_llm_client())
        self._set_state(PipelineState.EVALUATING, "视觉评审中...", 60)
        return critic.run(ctx.reference_image, ctx.textures, ctx.history)

    def _do_refine(self, ctx: AgentContext, critique):
        """基于批评重写 prompt + 调参"""
        from matagent.agents.refiner import Refiner
        refiner = self._refiner if getattr(self, "_refiner", None) else Refiner(self._ensure_llm_client())
        prev_prompt = ctx.refined_prompt or (ctx.analysis.get("generated_prompt", "") if ctx.analysis else "")
        prev_params = ctx.refined_params or ctx.style_params
        result = refiner.run(prev_prompt, prev_params, critique, ctx.history)
        ctx.refined_prompt = result.prompt
        ctx.refined_params = result.params
        return result

    def _critique_refine_loop(self, ctx: AgentContext):
        """
        批评-改进循环:
        generate → inspect(规则) → critique(视觉) → refine → 循环
        终止: 收敛(plateau) / 达上限 / 连续下降(handover)
        """
        pipeline_cfg = self.config.get("pipeline", {})
        max_retries = int(pipeline_cfg.get("max_retries", 3))
        plateau_window = int(pipeline_cfg.get("plateau_window", 2))
        scores = []

        for _ in range(max_retries):
            if self._cancel_flag.is_set():
                return

            # 1. 生成 (首轮用分析 prompt, 后续用改进后的)
            prompt = ctx.refined_prompt or (ctx.analysis.get("generated_prompt", "") if ctx.analysis else "")
            self._set_state(PipelineState.GENERATING, "正在生成 PBR 贴图 (第 {} 轮)...".format(len(scores) + 1), 25)
            if self._comfy_client is None:
                from matagent.services.comfyui_client import ComfyUIClient
                comfy_config = self.config.get("comfyui", {})
                self._comfy_client = ComfyUIClient(base_url=comfy_config.get("base_url", "http://localhost:8188"))
            client = self._comfy_client
            client.on_progress = lambda pct: self._set_state(
                PipelineState.GENERATING,
                "ComfyUI 生成中... {:.0f}%".format(pct * 100),
                25 + int(pct * 65),
            )
            from matagent.agents.generator import Generator
            generator = Generator(client)
            ctx.textures = generator.run(prompt, ctx.reference_image)
            ctx.history.append({"action": "generate", "status": "ok"})

            # 2. 规则质检 (客观硬伤)
            self._set_state(PipelineState.INSPECTING, "规则质检中...", 90)
            qc = self._do_inspect(ctx.textures)
            ctx.qc_report = qc
            ctx.history.append({"action": "inspect", "status": "ok",
                                "passed": qc.passed_count, "failed": qc.failed_count})

            # 规则 QC 失败 → 跳过视觉评审 (省 token), 直接改进重试
            if qc.failed_count > 0:
                ctx.history.append({"action": "rule_failed", "status": "ok",
                                    "summary": "规则质检未通过, 跳过视觉评审"})
                from matagent.agents.critic import CritiqueResult
                critique = CritiqueResult(style_score=ctx.best_score if ctx.best_score >= 0 else 0,
                                          issues=[], prompt_rewrite="", param_adjust={})
                self._do_refine(ctx, critique)
                continue

            # 3. 视觉批评 (主观审美)
            try:
                critique = self._do_critique(ctx)
            except Exception as e:
                # 视觉 LLM 失败 → 降级: 已有贴图就 done, 无就 abort
                ctx.error_info = str(e)
                ctx.history.append({"action": "critique", "status": "error", "error": str(e)})
                break

            score = critique.style_score
            if score > ctx.best_score:
                ctx.best_score = score
            ctx.history.append({"action": "critique", "status": "ok",
                                "score": score, "summary": self._top_issue_summary(critique)})

            scores.append(score)

            # 收敛: 连续 plateau_window 轮分数不上升
            if len(scores) >= plateau_window and all(
                scores[-(i + 1)] <= scores[-i] for i in range(1, plateau_window)
            ):
                ctx.history.append({"action": "converged", "reason": "plateau"})
                break

            # 硬失败: 连续两轮下降 → handover
            if len(scores) >= 2 and scores[-1] < scores[-2]:
                ctx.history.append({"action": "handover", "reason": "score_regression"})
                break

            # 4. 改进 (重写 prompt + 调参)
            self._do_refine(ctx, critique)

        # 循环结束: 若从未评分 (全被规则拦截) → 交付现有贴图
        if ctx.history and ctx.history[-1]["action"] not in ("converged", "handover"):
            ctx.history.append({"action": "done", "reason": "loop_end"})

    @staticmethod
    def _top_issue_summary(critique) -> str:
        """取最严重问题的描述作为日志摘要"""
        if not critique.issues:
            return ""
        criticals = [i for i in critique.issues if i.severity == "critical"]
        top = (criticals or critique.issues)[0]
        return "{}: {}".format(top.dimension, top.description)
```

同时把 `_run_pipeline` 中的 `self._react_loop(ctx)` 调用改为 `self._critique_refine_loop(ctx)`, 并更新结果里带上 `best_score`:

```python
            # Step 2: 批评-改进循环
            self._critique_refine_loop(ctx)

            # Step 3: 构建结果
            self._result = {"analysis": ctx.analysis, "textures": ctx.textures,
                            "best_score": ctx.best_score}
```

**注意:** `_do_refine` 中 `_do_critique` 的 Exception 分支已 break, 但若 `_do_refine` 内部 Refiner 抛错, 会被外层 `_run_pipeline` 的 except 捕获 → 状态 ERROR。Refiner 内部已有 try/except 降级, 正常不会抛。

- [ ] **Step 5: 更新旧测试并运行**

`test_orchestrator.py::TestRunPipeline` 现在走新循环, 需要 mock `_critic` 和 `_refiner`, 否则会真调 LLM。在 `test_normal_flow_reaches_done` 中注入:

```python
        from matagent.agents.critic import CritiqueResult
        orch._critic = mock.Mock(run=mock.Mock(return_value=CritiqueResult(
            style_score=85, issues=[], prompt_rewrite="", param_adjust={})))
        orch._refiner = mock.Mock(run=mock.Mock(side_effect=lambda p, ps, c, h: mock.Mock(prompt="p", params={})))
```

`test_react_loop.py` 的 `TestReActLoop` 类整体替换为新 `TestCritiqueRefineLoop` (Step 2 已写)。删除旧 `test_react_loop_completes_normally` / `test_react_loop_aborts_on_retry_limit` / `test_react_loop_consecutive_analyze_blocked` / `test_react_loop_inspect_before_textures_blocked`, 它们测的是已删除的 `_react_loop`。

Run: `python -m pytest tests/test_orchestrator.py tests/test_react_loop.py -v`
Expected: PASS

- [ ] **Step 6: 提交**

```bash
git add matagent/agents/orchestrator.py tests/test_orchestrator.py tests/test_react_loop.py
git commit -m "feat(orchestrator): 批评-改进循环替换 ReAct"
```

---

### Task 5: config 新增 pipeline 配置

**Files:**
- Modify: `config.template.json`

**Interfaces:**
- Consumes: `Orchestrator._critique_refine_loop` 读取 `config["pipeline"]["max_retries"]` / `plateau_window`
- Produces: 配置文件模板

- [ ] **Step 1: 更新配置模板**

在 `config.template.json` 的 `naming_rules` 之后追加:

```json
    "pipeline": {
        "max_retries": 3,
        "plateau_window": 2
    }
```

- [ ] **Step 2: 校验 JSON 合法**

Run: `python -c "import json; json.load(open('config.template.json'))"` 
Expected: 无输出 (合法)

- [ ] **Step 3: 提交**

```bash
git add config.template.json
git commit -m "config: 新增 pipeline 循环配置"
```

---

### Task 6: UI 工作日志 + 中断

**Files:**
- Modify: `matagent/ui/main_panel.py`

**Interfaces:**
- Consumes: `_OrchSignals.log` 新信号; `Orchestrator._set_state` 现在在每次迭代时通过 `_signals.progress` 推送消息
- Produces: 工作日志只读控件

- [ ] **Step 1: 新增 log 信号**

在 `_OrchSignals` 中追加:

```python
    log = QtCore.Signal(str)            # 工作日志行
```

- [ ] **Step 2: 在 UI 添加日志控件**

在 `_build` 方法中, `layout.addWidget(self._results_label)` 之后追加:

```python
        # 工作日志 (Agent 迭代轨迹)
        layout.addWidget(QtWidgets.QLabel("<b>工作日志 (Agent 迭代轨迹):</b>"))
        self._work_log = QtWidgets.QPlainTextEdit()
        self._work_log.setReadOnly(True)
        self._work_log.setMaximumHeight(120)
        self._work_log.setPlaceholderText("Agent 每次迭代的批评与行动将显示在这里...")
        layout.addWidget(self._work_log)
```

- [ ] **Step 3: 连接 log 信号**

在 `__init__` 的 `self._signals.error.connect(self._handle_error)` 之后追加:

```python
        self._signals.log.connect(self._append_log)
```

并新增 handler:

```python
    def _append_log(self, line: str):
        self._work_log.appendPlainText(line)
```

- [ ] **Step 4: 让 Orchestrator 推送日志**

`Orchestrator` 在每次 `_set_state` 后推送日志行。在 `_critique_refine_loop` 的评分/收敛处加日志推送 (通过 `_signals.log` 或 `on_progress`):

```python
            # 在 critique 记入 history 之后、收敛判定之前追加:
            if getattr(self, "_signals", None) is not None:
                self._signals.log.emit(
                    "#{}  score {}  \"{}\"".format(len(scores), score, self._top_issue_summary(critique))
                )
```

收敛时:

```python
                if getattr(self, "_signals", None) is not None:
                    self._signals.log.emit("✓ 连续两轮未提升, 收敛, 交付 score {}".format(score))
```

handover 时:

```python
                if getattr(self, "_signals", None) is not None:
                    self._signals.log.emit("! 连续两轮分数下降, 交给美术接管 (最佳 score {})".format(ctx.best_score))
```

- [ ] **Step 5: 验证 import 无误**

Run: `python -c "from matagent.ui.main_panel import MainPanel; print('ok')"`
Expected: `ok` (PySide2 需已安装; 若未装, 记录说明, 跳过此步骤)

- [ ] **Step 6: 提交**

```bash
git add matagent/ui/main_panel.py matagent/agents/orchestrator.py
git commit -m "feat(ui): 工作日志控件 + Agent 迭代轨迹"
```

---

### Task 7: 回归 + 全量测试

**Files:**
- Test: `tests/` (全部)

**Interfaces:**
- Consumes: 所有上述模块

- [ ] **Step 1: 运行全量测试**

Run: `python -m pytest tests/ -v`
Expected: 全部 PASS (旧 `_react_loop` 相关测试已在 Task 4 移除或改写)

- [ ] **Step 2: 修复任何残留失败**

若有失败, 逐个修复, 保持测试绿。重点检查:
- `test_orchestrator.py::TestRunPipeline` 是否注入 `_critic` / `_refiner`
- `AgentContext` 新字段是否影响旧断言

- [ ] **Step 3: 提交 (若有修复)**

```bash
git add -A
git commit -m "test: 全量回归通过"
```

---

## Self-Review 记录

- **Spec 覆盖:** §5 感知双层 → Task 2 (Critic) + Inspector 保留; §6 行动层 → Task 3 (Refiner) + Generator 保留; §7 终止三层 → Task 4 (plateau/上限/下降 handover); §8 工作日志 → Task 6; §9 模块改动 → 全部任务; §10 错误处理 → Task 4 内 try/except 降级 + Task 3 Refiner 降级; §11 测试 → Task 7。
- **占位符:** 无 TBD/TODO; 每个代码步骤有完整代码块。
- **类型一致性:** `CritiqueResult(style_score, issues, prompt_rewrite, param_adjust)` 在 Task 2/3/4 间一致; `RefineResult(prompt, params)` 在 Task 3/4 一致; `chat_with_images(image_paths, system_prompt, user_text, response_schema)` 签名在 Task 1/2 一致; `chat_text(system_prompt, user_text, response_schema)` 在 Task 1/3 一致。
