from typing import AsyncIterator, Dict, Optional

from .business import BusinessService
from .confirmation import ConfirmationStore
from .knowledge import KnowledgeService
from .llm import LLMChatClient
from .workflow import AgentWorkflow, WorkflowConfigStore, WorkflowTraceStore


class ChatService:
    def __init__(
        self,
        business: BusinessService,
        knowledge: KnowledgeService,
        confirmations: ConfirmationStore,
        llm: LLMChatClient,
        workflow_config_store: WorkflowConfigStore,
        workflow_trace_store: Optional[WorkflowTraceStore] = None,
    ):
        self.business = business
        self.knowledge = knowledge
        self.confirmations = confirmations
        self.llm = llm
        self.workflow = AgentWorkflow(business, knowledge, confirmations, llm, workflow_config_store, workflow_trace_store)

    async def reply(
        self,
        device_id: str,
        text: str,
        metadata: Optional[Dict] = None,
        messages: Optional[list[Dict]] = None,
    ) -> str:
        result = await self.workflow.run(device_id, text, metadata, messages)
        return result["answer"]

    async def stream_reply(
        self,
        device_id: str,
        text: str,
        metadata: Optional[Dict] = None,
        messages: Optional[list[Dict]] = None,
    ) -> AsyncIterator[str]:
        async for piece in self.workflow.run_stream(device_id, text, metadata, messages):
            yield piece

    async def preview(
        self,
        device_id: str,
        text: str,
        metadata: Optional[Dict] = None,
        messages: Optional[list[Dict]] = None,
        execute_external: bool = False,
    ) -> Dict:
        return await self.workflow.run(
            device_id,
            text,
            metadata,
            messages,
            dry_run=True,
            execute_external=execute_external,
        )

    async def confirm(self, device_id: str, answer: str) -> str:
        return await self.workflow.confirm(device_id, answer)
