"""LangGraph 意图路由图定义"""

from langgraph.graph import StateGraph, END

from .state import RouterState
from .nodes import (
    classify_intent,
    transport_router,
    yard_router,
    direct_answer_node,
    execute_tool_node,
    route_decision,
)


def create_intent_router():
    """创建意图路由图"""
    workflow = StateGraph(RouterState)

    # 添加节点
    workflow.add_node("classify", classify_intent)
    workflow.add_node("transport_router", transport_router)
    workflow.add_node("yard_router", yard_router)
    workflow.add_node("direct_answer", direct_answer_node)
    workflow.add_node("execute_tool", execute_tool_node)

    # 添加边：入口 -> 分类
    workflow.set_entry_point("classify")

    # 添加边：分类 -> 路由决策
    workflow.add_conditional_edges(
        "classify",
        route_decision,
        {
            "transport_router": "transport_router",
            "yard_router": "yard_router",
            "direct_answer_node": "direct_answer",
        },
    )

    # 添加边：路由节点 -> 执行工具
    workflow.add_edge("transport_router", "execute_tool")
    workflow.add_edge("yard_router", "execute_tool")

    # 添加边：直接回答 -> 结束
    workflow.add_edge("direct_answer", END)

    # 添加边：执行工具 -> 结束
    workflow.add_edge("execute_tool", END)

    return workflow.compile()
