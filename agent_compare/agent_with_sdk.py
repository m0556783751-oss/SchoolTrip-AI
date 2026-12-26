"""
agent_with_sdk.py - אותו אג'נט עם Google ADK (Agent Development Kit).
ה-SDK בונה את תיאורי הכלים, מנהל את הלולאה ואת ההיסטוריה ומבצע ניסיונות חוזרים.
"""

import asyncio

from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig
from google.adk.models import Gemini
from google.adk.runners import InMemoryRunner
from google.genai import types

from shared import (
    INSTRUCTIONS, MAX_LLM_CALLS, MODEL, TEMPERATURE,
    AgentResult, calculate_trip_cost, get_api_key, search_destinations,
)

get_api_key()  # שגיאה ברורה אם המפתח חסר. ה-SDK קורא אותו ממשתני הסביבה


def on_tool_error(tool, args, tool_context, error) -> dict:
    """כברירת מחדל, חריגה בכלי מפילה את כל הריצה. כאן מחזירים אותה למודל כשגיאה."""
    return {"error": f"{type(error).__name__}: {error}"}


agent = LlmAgent(
    name="trip_agent",
    model=Gemini(model=MODEL, retry_options=types.HttpRetryOptions(attempts=5, initial_delay=2)),
    instruction=INSTRUCTIONS,
    tools=[search_destinations, calculate_trip_cost],  # הסכמות נבנות מהפונקציות
    on_tool_error_callback=on_tool_error,
    generate_content_config=types.GenerateContentConfig(temperature=TEMPERATURE),
)


async def run_agent_async(question: str) -> AgentResult:
    result = AgentResult()
    runner = InMemoryRunner(agent=agent, app_name="trips")
    session = await runner.session_service.create_session(app_name="trips", user_id="user")

    async for event in runner.run_async(
        user_id="user",
        session_id=session.id,
        new_message=types.UserContent(question),
        run_config=RunConfig(max_llm_calls=MAX_LLM_CALLS),
    ):
        result.tool_calls += [c.name for c in event.get_function_calls()]
        if event.usage_metadata:
            result.llm_calls += 1
            result.input_tokens += event.usage_metadata.prompt_token_count or 0
            result.output_tokens += event.usage_metadata.candidates_token_count or 0
        if event.is_final_response() and event.content:
            result.answer = "".join(
                p.text or "" for p in event.content.parts or [] if not p.thought
            )
    if not result.answer:
        raise RuntimeError("האג'נט סיים בלי תשובה")
    return result


def run_agent(question: str) -> AgentResult:
    return asyncio.run(run_agent_async(question))


if __name__ == "__main__":
    print(run_agent(input("שאלה: ")).answer)
