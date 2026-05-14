"""
TARA Agent Orchestrator
Manages the Opus 4.6 agent loop: API calls, tool execution, and state management.
Uses the synchronous Anthropic client for Streamlit compatibility.
"""

import json
import os
from typing import Optional, Any, Callable
import anthropic

from agent.prompts import SYSTEM_PROMPT
from agent.tools import TOOL_DEFINITIONS, execute_tool


MAX_ITERATIONS = 10
MODEL = "claude-opus-4-6"

TOOL_LABELS = {
    "search_road": "Searching for road on OpenStreetMap",
    "find_facilities": "Finding nearby facilities",
    "get_population": "Getting population data from WorldPop",
    "forecast_traffic": "Forecasting traffic",
    "run_cba": "Running cost-benefit analysis",
    "run_sensitivity": "Running sensitivity analysis",
    "create_map": "Creating map",
    "validate_inputs": "Validating inputs",
    "calculate_equity": "Calculating equity score",
    "generate_report": "Generating report",
    "analyze_dashcam": "Analysing road condition",
}


def _emit(on_progress: Optional[Callable], event_type: str, data: dict) -> None:
    """Safely call the progress callback if provided."""
    if on_progress:
        on_progress(event_type, data)


def _tool_input_summary(tool_name: str, tool_input: dict) -> str:
    """Build a human-readable summary of what a tool call is doing."""
    label = TOOL_LABELS.get(tool_name, tool_name.replace("_", " ").title())

    if tool_name == "search_road":
        road = tool_input.get("road_name", "")
        country = tool_input.get("country", "")
        detail = f": {road}" + (f", {country}" if country else "")
    elif tool_name == "find_facilities":
        detail = ""
    elif tool_name == "get_population":
        detail = ""
    elif tool_name == "run_cba":
        parts = []
        if tool_input.get("road_length_km"):
            parts.append(f"{tool_input['road_length_km']}km")
        if tool_input.get("total_cost_usd"):
            cost_m = tool_input["total_cost_usd"] / 1_000_000
            parts.append(f"${cost_m:.1f}M cost")
        if tool_input.get("adt"):
            parts.append(f"{tool_input['adt']} ADT")
        detail = f": {', '.join(parts)}" if parts else ""
    elif tool_name == "run_sensitivity":
        detail = ""
    elif tool_name == "generate_report":
        detail = ""
    elif tool_name == "analyze_dashcam":
        detail = ""
    else:
        detail = ""

    return f"{label}{detail}"


def create_agent() -> dict:
    """
    Initialize agent state.

    Returns:
        Dict containing messages list, tool definitions, and metadata.
    """
    return {
        "messages": [],
        "tools": TOOL_DEFINITIONS,
        "system_prompt": SYSTEM_PROMPT,
        "model": MODEL,
        "road_data": None,
        "facilities_data": None,
        "population_data": None,
        "cba_results": None,
        "sensitivity_results": None,
        "equity_results": None,
        "condition_data": None,
        "report_pdf": None,
        "maps": [],
    }


def process_message_sync(
    agent_state: dict,
    user_message: str,
    api_key: Optional[str] = None,
    on_progress: Optional[Callable] = None,
) -> tuple[str, dict, list]:
    import google.generativeai as genai
    import os
    
    if api_key is None:
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return (
            "I need a Gemini API key to function. Please enter it in the terminal before running.",
            agent_state,
            [],
        )

    try:
        genai.configure(api_key=api_key)
        sys_prompt = agent_state.get("system_prompt", "You are an AI assistant.")
        model = genai.GenerativeModel(
            model_name="gemini-1.5-flash",
            system_instruction=sys_prompt
        )
        response = model.generate_content(user_message)
        return response.text, agent_state, []
    except Exception as e:
        return f"Gemini API error: {str(e)}", agent_state, []


def _extract_text(content: list) -> str:
    """Extract text blocks from an API response content list."""
    text_parts = []
    for block in content:
        if hasattr(block, "text"):
            text_parts.append(block.text)
    return "\n".join(text_parts)


def _update_agent_state(agent_state: dict, tool_name: str, result: dict) -> None:
    """Update agent state with key data from tool results."""
    if tool_name == "search_road" and "_road_data" in result:
        agent_state["road_data"] = result["_road_data"]

    elif tool_name == "find_facilities" and "_facilities_data" in result:
        agent_state["facilities_data"] = result["_facilities_data"]

    elif tool_name == "get_population" and "_population_data" in result:
        agent_state["population_data"] = result["_population_data"]

    elif tool_name == "run_cba" and "_full_result" in result:
        agent_state["cba_results"] = result["_full_result"]

    elif tool_name == "run_sensitivity":
        agent_state["sensitivity_results"] = result.get("result")

    elif tool_name == "calculate_equity" and "_equity_results" in result:
        agent_state["equity_results"] = result["_equity_results"]

    elif tool_name == "analyze_dashcam" and "_condition_data" in result:
        agent_state["condition_data"] = result["_condition_data"]

    elif tool_name == "generate_report" and "_report_data" in result:
        report_data = result["_report_data"]
        if report_data.get("_pdf_bytes"):
            agent_state["report_pdf"] = report_data["_pdf_bytes"]

    if "map" in result:
        agent_state["maps"].append(result["map"])
