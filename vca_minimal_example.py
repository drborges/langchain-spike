"""
VCA (Agent Confirmation Agent) - Minimal Working Example

This is a simplified version of the VCA agent for SMS appointment confirmations.
Run locally with: langgraph dev

Requirements:
- langgraph
- langchain-openai
- langchain-core
"""

import re
from typing import Annotated, Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph

# ============================================================================
# STATE DEFINITION
# ============================================================================


class VCAState(MessagesState):
    """Extended state for VCA agent with appointment context"""

    intent: str = None  # confirm, cancel, reschedule, unclear
    confidence: float = 0.0
    appointment_id: str = None
    customer_phone: str = None
    action_taken: str = None


# ============================================================================
# TOOLS
# ============================================================================


@tool
def confirm_appointment(appointment_id: str) -> dict:
    """
    Confirm an appointment.

    Args:
        appointment_id: The appointment ID to confirm

    Returns:
        Confirmation result
    """
    print(f"[TOOL] Confirming appointment {appointment_id}")
    return {
        "success": True,
        "appointment_id": appointment_id,
        "status": "confirmed",
        "message": f"Appointment {appointment_id} confirmed",
    }


@tool
def cancel_appointment(appointment_id: str, reason: str = None) -> dict:
    """
    Cancel an appointment.

    Args:
        appointment_id: The appointment ID to cancel
        reason: Optional cancellation reason

    Returns:
        Cancellation result
    """
    print(f"[TOOL] Cancelling appointment {appointment_id}, reason: {reason}")
    return {
        "success": True,
        "appointment_id": appointment_id,
        "status": "cancelled",
        "reason": reason or "Not specified",
        "message": f"Appointment {appointment_id} cancelled",
    }


@tool
def request_human_help(issue: str) -> dict:
    """
    Request human agent assistance when unclear.

    Args:
        issue: Description of why human help is needed

    Returns:
        Escalation confirmation
    """
    print(f"[TOOL] Escalating to human: {issue}")
    return {
        "success": True,
        "escalated": True,
        "message": "Human agent will assist shortly",
    }


# ============================================================================
# AGENT CONFIGURATION
# ============================================================================

# Available tools
tools = [confirm_appointment, cancel_appointment, request_human_help]

# LLM with tools
llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)
llm_with_tools = llm.bind_tools(tools)

# System prompt
SYSTEM_PROMPT = """You are a helpful SMS appointment assistant for a service company.

Your job is to:
1. Understand customer intent from their SMS message
2. Confirm or cancel appointments based on their request
3. Keep responses SHORT and SMS-friendly (under 160 chars when possible)
4. Be professional but conversational

Guidelines:
- If customer clearly wants to CONFIRM: Use confirm_appointment tool
- If customer clearly wants to CANCEL: Use cancel_appointment tool
- If unclear: Ask a clarifying question (keep it simple!)
- If confused after clarification: Use request_human_help tool

Examples of clear confirmation:
- "Yes", "Confirm", "OK", "Sounds good", "Perfect", "See you then"

Examples of clear cancellation:
- "No", "Cancel", "Can't make it", "Need to cancel", "Won't be able to"

When you take an action, respond with a friendly confirmation message.
"""


# ============================================================================
# AGENT NODES
# ============================================================================


def classify_intent(state: VCAState) -> dict:
    """
    Simple rule-based intent classification.
    In production, you might use the LLM for this too.
    """
    messages = state["messages"]

    # Get last user message
    user_messages = [m for m in messages if isinstance(m, HumanMessage)]
    if not user_messages:
        return {"intent": "unclear", "confidence": 0.0}

    last_message = user_messages[-1].content.lower()

    # Simple keyword matching
    confirm_keywords = [
        r"\byes\b",
        r"\bconfirm\b",
        r"\bok\b",
        r"\bcorrect\b",
        r"\bsounds good\b",
        r"\bperfect\b",
        r"\bsee you\b",
    ]
    cancel_keywords = [
        r"\bno\b",
        r"\bcancel\b",
        r"can't make it",
        r"\bneed to cancel\b",
        r"won't be able",
        r"\bsorry\b.*\bcan\'t\b",
    ]

    # Check for confirmation
    for pattern in confirm_keywords:
        if re.search(pattern, last_message):
            return {"intent": "confirm", "confidence": 0.9}

    # Check for cancellation
    for pattern in cancel_keywords:
        if re.search(pattern, last_message):
            return {"intent": "cancel", "confidence": 0.85}

    # Check for reschedule
    if "reschedule" in last_message or "different time" in last_message:
        return {"intent": "reschedule", "confidence": 0.8}

    return {"intent": "unclear", "confidence": 0.2}


def agent_node(state: VCAState) -> dict:
    """
    Main agent reasoning node using LLM with tools.
    """
    messages = state["messages"]

    # Build message list with system prompt
    full_messages = [SystemMessage(content=SYSTEM_PROMPT)]

    # Add appointment context if available
    if state.get("appointment_id"):
        context = f"""
Current Appointment Context:
- Appointment ID: {state.get("appointment_id", "Unknown")}
- Customer Phone: {state.get("customer_phone", "Unknown")}
- Intent Detected: {state.get("intent", "unclear")} (confidence: {state.get("confidence", 0):.2f})
"""
        full_messages.append(SystemMessage(content=context))

    # Add conversation messages
    full_messages.extend(messages)

    # Get LLM response
    response = llm_with_tools.invoke(full_messages)

    print(f"[AGENT] Response: {response.content[:100]}...")
    if hasattr(response, "tool_calls") and response.tool_calls:
        print(f"[AGENT] Tool calls: {[tc['name'] for tc in response.tool_calls]}")

    return {"messages": [response]}


def should_continue(state: VCAState) -> Literal["tools", "end"]:
    """
    Routing logic: decide if we should call tools or end.
    """
    messages = state["messages"]
    last_message = messages[-1]

    # Check if there are tool calls
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        print(f"[ROUTER] Routing to tools")
        return "tools"

    print(f"[ROUTER] Ending conversation")
    return "end"


# ============================================================================
# TOOL NODE (handles tool execution)
# ============================================================================


def tool_node(state: VCAState) -> dict:
    """
    Execute tools and return results.
    """
    from langgraph.prebuilt import ToolNode

    # Create tool executor
    tool_executor = ToolNode(tools)

    # Execute tools
    result = tool_executor.invoke(state)

    # Track action taken
    messages = state["messages"]
    last_message = messages[-1]

    action = None
    if hasattr(last_message, "tool_calls") and last_message.tool_calls:
        tool_name = last_message.tool_calls[0]["name"]
        if tool_name == "confirm_appointment":
            action = "confirmed"
        elif tool_name == "cancel_appointment":
            action = "cancelled"
        elif tool_name == "request_human_help":
            action = "escalated"

    return {**result, "action_taken": action}


# ============================================================================
# BUILD GRAPH
# ============================================================================


def create_vca_graph():
    """
    Build the VCA agent graph.
    """
    workflow = StateGraph(VCAState)

    # Add nodes
    workflow.add_node("classify", classify_intent)
    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", tool_node)

    # Add edges
    workflow.add_edge(START, "classify")
    workflow.add_edge("classify", "agent")
    workflow.add_conditional_edges(
        "agent", should_continue, {"tools": "tools", "end": END}
    )
    workflow.add_edge("tools", "agent")  # Loop back after tools

    # Compile with checkpointer (in-memory for local dev)
    checkpointer = MemorySaver()

    return workflow.compile(checkpointer=checkpointer)


# Create the graph
graph = create_vca_graph()


# ============================================================================
# TESTING / USAGE EXAMPLES
# ============================================================================

if __name__ == "__main__":
    """
    Run this directly to test the agent locally.

    Or use `langgraph dev` to run as API server.
    """

    print("=" * 70)
    print("VCA Agent - Local Test")
    print("=" * 70)

    # Test conversation 1: Clear confirmation
    print("\n--- Test 1: Clear Confirmation ---")
    thread_config = {"configurable": {"thread_id": "test-123"}}

    state = {
        "messages": [HumanMessage(content="Yes, confirm my appointment")],
        "appointment_id": "APT-001",
        "customer_phone": "+15555551234",
    }

    result = graph.invoke(state, config=thread_config)
    print(f"Final Response: {result['messages'][-1].content}")
    print(f"Intent: {result.get('intent')}")
    print(f"Action: {result.get('action_taken')}")

    # Test conversation 2: Unclear intent
    print("\n--- Test 2: Unclear Intent ---")
    thread_config2 = {"configurable": {"thread_id": "test-456"}}

    state2 = {
        "messages": [HumanMessage(content="Maybe")],
        "appointment_id": "APT-002",
        "customer_phone": "+15555555678",
    }

    result2 = graph.invoke(state2, config=thread_config2)
    print(f"Final Response: {result2['messages'][-1].content}")
    print(f"Intent: {result2.get('intent')}")

    # Follow-up message
    print("\n--- Follow-up: Clarification ---")
    state2_followup = {
        "messages": result2["messages"]
        + [HumanMessage(content="Actually yes, confirm it")],
        "appointment_id": "APT-002",
        "customer_phone": "+15555555678",
    }

    result2_final = graph.invoke(state2_followup, config=thread_config2)
    print(f"Final Response: {result2_final['messages'][-1].content}")
    print(f"Action: {result2_final.get('action_taken')}")

    # Test conversation 3: Cancellation
    print("\n--- Test 3: Cancellation ---")
    thread_config3 = {"configurable": {"thread_id": "test-789"}}

    state3 = {
        "messages": [HumanMessage(content="Need to cancel, something came up")],
        "appointment_id": "APT-003",
        "customer_phone": "+15555559999",
    }

    result3 = graph.invoke(state3, config=thread_config3)
    print(f"Final Response: {result3['messages'][-1].content}")
    print(f"Intent: {result3.get('intent')}")
    print(f"Action: {result3.get('action_taken')}")

    print("\n" + "=" * 70)
    print("Tests complete!")
    print("=" * 70)
    print("\nTo run as API server:")
    print("  1. Install: pip install -U 'langgraph-cli[inmem]'")
    print("  2. Run: langgraph dev")
    print("  3. Access: http://localhost:2024")
    print("  4. Studio: http://localhost:2024/studio")
    print("=" * 70)
