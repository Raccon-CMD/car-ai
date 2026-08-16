"""Tool-calling orchestration for emergency disposal card knowledge base.

Provides an OpenAI-compatible tool-calling layer that lets the LLM decide
when and which knowledge-base tool to invoke, rather than relying on
hardcoded keyword matching.
"""

import json
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Dict, List, Optional, Protocol

from .http_client import ApiNotConfigured, ApiRequestError
from .knowledge import DEFAULT_PATHS, KnowledgeService, infer_event_type

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

RAG_MAX_CONTEXT_CHARS = 3600


@dataclass
class ToolDefinition:
    """OpenAI-compatible tool definition."""

    name: str
    description: str
    parameters: Dict[str, Any]

    def to_openai_spec(self) -> Dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


@dataclass
class ToolCallRecord:
    """Record of a single tool invocation."""

    tool_name: str
    arguments: Dict[str, Any]
    result: str
    success: bool


@dataclass
class ToolCallingResult:
    """Final result after the tool-calling loop."""

    answer: str
    tool_calls: List[ToolCallRecord] = field(default_factory=list)
    rounds: int = 0


class ToolExecutor(Protocol):
    """Protocol for tool execution."""

    async def __call__(self, tool_name: str, arguments: Dict[str, Any]) -> str: ...


# ---------------------------------------------------------------------------
# System prompt for tool-calling mode
# ---------------------------------------------------------------------------

TOOL_CALLING_SYSTEM_PROMPT = (
    "你是AI押运员小助手，负责危化品应急处置知识查询。"
    "你有工具可以查询应急处置卡片、CAS信息、火灾/泄漏通用处置、SDS和ERG指南。"
    "当用户的问题涉及危险化学品应急处置时，使用工具查询知识库。"
    "如果能从用户输入中提取UN编号或CAS号，优先使用具体编号查询。"
    "如果用户没有提供UN编号但描述了事件类型（火灾/泄漏），可调用通用处置工具。"
    "只根据工具返回的知识库内容回答，不编造处置方案、电话号码或法规条款。"
    "如果问题不涉及应急处置，不调用任何工具。"
    "回答要简短，2到4句，适合车载语音播报，先说最关键动作。"
)


# ---------------------------------------------------------------------------
# Tool definitions factory
# ---------------------------------------------------------------------------

def build_emergency_tools() -> List[ToolDefinition]:
    """Return the 6 emergency knowledge-base tool definitions."""
    return [
        ToolDefinition(
            name="query_disposal_card",
            description=(
                "查询危险化学品UN编号对应的应急处置卡片，包含泄漏、火灾、急救等处置措施。"
                "当用户提到UN编号、具体化学品名称或需要获取完整应急处置方案时调用。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "un_number": {
                        "type": "string",
                        "description": "UN编号，如1203、3082",
                    },
                    "event_type": {
                        "type": "string",
                        "enum": ["fire", "leakage", "first_aid", ""],
                        "description": (
                            "事件类型：fire(火灾)、leakage(泄漏)、first_aid(急救)，"
                            "留空表示查询通用卡片"
                        ),
                    },
                },
                "required": ["un_number"],
            },
        ),
        ToolDefinition(
            name="query_cas_info",
            description=(
                "通过CAS号查询化学品的物理化学性质、危险性等信息。"
                "当用户提到CAS号时调用。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "cas_number": {
                        "type": "string",
                        "description": "CAS号，如71-43-2",
                    },
                    "un_number": {
                        "type": "string",
                        "description": "UN编号（可选，辅助查询）",
                    },
                },
                "required": ["cas_number"],
            },
        ),
        ToolDefinition(
            name="query_fire_response",
            description=(
                "查询火灾应急通用处置措施。"
                "当用户询问火灾如何处置、用什么灭火剂、如何冷却容器时调用。"
                "不需要UN编号即可查询。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "detail_level": {
                        "type": "string",
                        "enum": ["brief", "detailed"],
                        "default": "brief",
                        "description": "返回详细程度：brief(简要)、detailed(详细)",
                    },
                },
            },
        ),
        ToolDefinition(
            name="query_leakage_response",
            description=(
                "查询泄漏应急通用处置措施。"
                "当用户询问泄漏如何处理、如何围堵、如何清理时调用。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "location": {
                        "type": "string",
                        "enum": ["deck", "below_deck", "unknown"],
                        "description": "泄漏位置：deck(甲板)、below_deck(舱内)、unknown(未知)",
                    },
                },
            },
        ),
        ToolDefinition(
            name="query_sds",
            description=(
                "查询化学品安全数据表(SDS)信息，包括理化特性、防护要求、急救措施等。"
                "当用户询问SDS、安全数据表或需要详细化学品安全信息时调用。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "un_number": {
                        "type": "string",
                        "description": "UN编号",
                    },
                    "cas_number": {
                        "type": "string",
                        "description": "CAS号",
                    },
                },
            },
        ),
        ToolDefinition(
            name="query_erg",
            description=(
                "查询应急响应指南(ERG)信息。"
                "当用户提到ERG或需要通用应急响应指南时调用。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "un_number": {
                        "type": "string",
                        "description": "UN编号",
                    },
                },
            },
        ),
        ToolDefinition(
            name="query_ragflow",
            description=(
                "查询危险化学品应急处置知识，包括泄漏处置、火灾扑救、人员急救、疏散隔离等综合信息。"
                "当用户提到UN编号、化学品名称或询问应急处置措施时调用。"
                "直接传入用户的完整问题即可，知识库会自动匹配最合适的答案。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "用户的完整问题，如'UN1090泄漏怎么处理'或'丙酮着火了怎么办'",
                    },
                },
                "required": ["question"],
            },
        ),
    ]


# ---------------------------------------------------------------------------
# KnowledgeToolExecutor — adapts tool calls to KnowledgeService
# ---------------------------------------------------------------------------

class KnowledgeToolExecutor:
    """Translate tool calls into KnowledgeService query invocations."""

    # Map tool name → (query_type, fixed_params)
    TOOL_QUERY_MAP: Dict[str, tuple] = {
        "query_disposal_card": ("ai_card", {}),
        "query_cas_info": ("cas_info", {}),
        "query_fire_response": ("fire", {}),
        "query_leakage_response": ("leakage", {}),
        "query_sds": ("sds", {}),
        "query_erg": ("erg", {}),
        "query_ragflow": ("ragflow", {}),
    }

    def __init__(self, knowledge: KnowledgeService):
        self.knowledge = knowledge
        self._user_text: str = ""

    async def __call__(self, tool_name: str, arguments: Dict[str, Any], *, user_text: str = "") -> str:
        self._user_text = user_text or self._user_text
        if tool_name not in self.TOOL_QUERY_MAP:
            return f"工具 '{tool_name}' 不存在。可用工具：{', '.join(self.TOOL_QUERY_MAP.keys())}"

        query_type, _ = self.TOOL_QUERY_MAP[tool_name]

        # RAGFlow: direct query, no need for RAG formatting
        if query_type == "ragflow":
            question = (arguments.get("question") or "").strip()
            if not question:
                return "请提供要查询的问题。"
            try:
                raw = await self.knowledge.query_ragflow(question)
            except Exception as exc:
                return f"RAGFlow 查询失败：{exc}"
            data = raw.get("data", {})
            return data.get("answer") or raw.get("msg", "RAGFlow 未返回有效内容。")

        # Disposal card tools: use existing query + RAG formatting
        try:
            query_params = self._build_query_params(tool_name, arguments)
            raw = await self.knowledge.query(query_params)
        except ApiNotConfigured:
            return "应急知识库接口未配置，无法查询处置建议。"
        except ApiRequestError as exc:
            return f"应急知识库查询失败：{exc}"

        # Format as RAG context for the LLM
        query = arguments.get("un_number") or arguments.get("cas_number") or ""
        event_type = (arguments.get("event_type") or "").strip()
        if not event_type:
            # LLM 未传 event_type，从原始用户问题中自动推断
            event_type = infer_event_type(self._user_text or query)
        rag_text = self.knowledge.to_rag_context(raw, str(query), event_type)
        if not rag_text:
            return self.knowledge.to_voice_answer(raw, str(query), event_type)
        return rag_text

    def _build_query_params(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        query_type, fixed = self.TOOL_QUERY_MAP[tool_name]
        params: Dict[str, Any] = {"query_type": query_type, **fixed}

        un_number = (arguments.get("un_number") or "").strip()
        cas_number = (arguments.get("cas_number") or "").strip()
        event_type = (arguments.get("event_type") or "").strip()

        if un_number:
            params["un_number"] = un_number
        if cas_number:
            params["cas_number"] = cas_number
        if event_type:
            params["event_type"] = event_type

        # 核心逻辑：有 UN 号时永远用 ai_card（查专属处置卡）
        # event_type 只用于 RAG 字段排序，不改变 API 接口
        if tool_name == "query_disposal_card":
            if un_number:
                # 有 UN 号 → 用 ai_card 接口，传 unNumber
                # event_type 保留用于 to_rag_context 的字段优先级排序
                params["query_type"] = "ai_card"
            elif event_type:
                # 无 UN 号但有 event_type → 用通用处置接口
                if event_type == "fire":
                    params["query_type"] = "fire"
                elif event_type == "leakage":
                    params["query_type"] = "leakage"

        # For generic tools, infer event_type from query context
        if tool_name == "query_fire_response":
            params["query_type"] = "fire"
            params["event_type"] = "fire"
        elif tool_name == "query_leakage_response":
            params["query_type"] = "leakage"
            params["event_type"] = "leakage"
        elif tool_name == "query_sds":
            params["event_type"] = "sds"
        elif tool_name == "query_erg":
            pass  # erg query type is already set
        elif tool_name == "query_ragflow":
            # RAGFlow: pass the question directly, no other params needed
            question = (arguments.get("question") or "").strip()
            if question:
                params["question"] = question

        return params


# ---------------------------------------------------------------------------
# ToolCallingOrchestrator
# ---------------------------------------------------------------------------

class ToolCallingOrchestrator:
    """Orchestrate the LLM tool-calling loop.

    Flow:
        1. Send user message + tool definitions to LLM
        2. If LLM returns tool_calls → execute each tool → append results → loop
        3. If LLM returns content without tool_calls → done
        4. Safety: MAX_ROUNDS prevents infinite loops
    """

    MAX_ROUNDS = 2

    def __init__(
        self,
        llm: Any,  # LLMChatClient — duck-typed to avoid circular import
        tool_executor: ToolExecutor,
        tools: List[ToolDefinition],
        system_prompt: str = TOOL_CALLING_SYSTEM_PROMPT,
        max_rounds: int = MAX_ROUNDS,
    ):
        self.llm = llm
        self.tool_executor = tool_executor
        self.tools = tools
        self.system_prompt = system_prompt
        self.max_rounds = max_rounds

    async def execute(
        self,
        user_text: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ToolCallingResult:
        """Non-streaming tool-calling execution.

        Returns ToolCallingResult with the final answer and all tool call records.
        """
        if not getattr(self.llm, "configured", True):
            return ToolCallingResult(
                answer="押运Agent模型未配置，请先配置 LLM API Key。",
                rounds=0,
            )

        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_text},
        ]

        tool_specs = [t.to_openai_spec() for t in self.tools]
        all_records: List[ToolCallRecord] = []

        for round_num in range(1, self.max_rounds + 1):
            response = await self.llm.complete_with_tools(messages, tool_specs)
            content = response.get("content") or ""
            tool_calls = response.get("tool_calls") or []
            finish_reason = response.get("finish_reason", "")

            if not tool_calls:
                # LLM decided no tool call is needed
                if content:
                    return ToolCallingResult(
                        answer=content,
                        tool_calls=all_records,
                        rounds=round_num,
                    )
                # No content and no tool calls — fall through (caller decides)
                return ToolCallingResult(
                    answer="",
                    tool_calls=all_records,
                    rounds=round_num,
                )

            # Execute each tool call
            round_records = []
            for tc in tool_calls:
                tc_id = tc.get("id", "")
                func_info = tc.get("function", {})
                tc_name = func_info.get("name", "")
                tc_args_str = func_info.get("arguments", "{}")

                try:
                    tc_args = json.loads(tc_args_str) if isinstance(tc_args_str, str) else tc_args_str
                except (json.JSONDecodeError, TypeError):
                    tc_args = {}

                result = await self.tool_executor(tc_name, tc_args, user_text=user_text)
                record = ToolCallRecord(
                    tool_name=tc_name,
                    arguments=tc_args,
                    result=result,
                    success=bool(result),
                )
                round_records.append(record)

                # Append tool result to messages
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "name": tc_name,
                    "content": result,
                })

            all_records.extend(round_records)

            # Append assistant message with tool calls for context
            messages.append({
                "role": "assistant",
                "content": None,
                "tool_calls": tool_calls,
            })

            if finish_reason == "stop":
                # LLM produced final answer alongside tool calls (unlikely but handle)
                if content:
                    return ToolCallingResult(
                        answer=content,
                        tool_calls=all_records,
                        rounds=round_num,
                    )

        # Max rounds reached without a content-only response
        fallback = "应急知识库查询完成，但模型未能生成最终播报话术，请联系调度确认。"
        return ToolCallingResult(
            answer=fallback,
            tool_calls=all_records,
            rounds=self.max_rounds,
        )

    async def execute_stream(
        self,
        user_text: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> AsyncIterator[str]:
        """Streaming tool-calling execution.

        Yields text chunks from the final LLM response after tool execution.
        """
        if not getattr(self.llm, "configured", True):
            yield "押运Agent模型未配置，请先配置 LLM API Key。"
            return

        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": user_text},
        ]

        tool_specs = [t.to_openai_spec() for t in self.tools]

        for round_num in range(1, self.max_rounds + 1):
            response = await self.llm.complete_with_tools(messages, tool_specs)
            content = response.get("content") or ""
            tool_calls = response.get("tool_calls") or []
            finish_reason = response.get("finish_reason", "")
            import sys
            print(f"[TOOL_CALL] round={round_num} content_len={len(content)} tool_calls={len(tool_calls)} finish={finish_reason}", file=sys.stderr, flush=True)
            if content:
                print(f"[TOOL_CALL] yielding content[:60]={content[:60]!r}", file=sys.stderr, flush=True)

            # If LLM produced content, yield it and done
            if content:
                yield content
                return

            # If no content and no tool_calls, also done (edge case)
            if not tool_calls:
                return

            # Execute tools and continue
            for tc in tool_calls:
                tc_id = tc.get("id", "")
                func_info = tc.get("function", {})
                tc_name = func_info.get("name", "")
                tc_args_str = func_info.get("arguments", "{}")

                try:
                    tc_args = json.loads(tc_args_str) if isinstance(tc_args_str, str) else tc_args_str
                except (json.JSONDecodeError, TypeError):
                    tc_args = {}

                result = await self.tool_executor(tc_name, tc_args, user_text=user_text)

                messages.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "name": tc_name,
                    "content": result,
                })

            messages.append({
                "role": "assistant",
                "content": None,
                "tool_calls": tool_calls,
            })

        # Max rounds reached without content
        yield "应急知识库查询完成，但模型未能生成最终播报话术，请联系调度确认。"
