"""
agent_no_sdk.py - אג'נט ללא SDK: קריאות HTTP ישירות ולולאה שכתובה ביד.
"""

import time

import requests

from shared import (
    INSTRUCTIONS, MAX_LLM_CALLS, MODEL, TEMPERATURE,
    AgentResult, calculate_trip_cost, get_api_key, search_destinations,
)

URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
RETRY_STATUSES = {429, 500, 502, 503, 504}

# 1. בלי SDK צריך לתאר כל כלי למודל ידנית
TOOLS = {
    "search_destinations": search_destinations,
    "calculate_trip_cost": calculate_trip_cost,
}
TOOL_SCHEMAS = [
    {
        "name": "search_destinations",
        "description": "מחפש יעדים לטיול לפי כיתה, אזור ומחיר מרבי לתלמיד.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "grade": {"type": "STRING", "description": 'הכיתה, למשל "ז"'},
                "region": {
                    "type": "STRING",
                    "description": 'צפון, מרכז, דרום, ירושלים, או "כל הארץ"',
                },
                "max_price": {
                    "type": "NUMBER",
                    "description": "מחיר מרבי לתלמיד בשקלים. 0 פירושו ללא הגבלה",
                },
            },
            "required": ["grade", "region", "max_price"],
        },
    },
    {
        "name": "calculate_trip_cost",
        "description": "מחשב את העלות הכוללת של טיול ליעד: כניסה לכל התלמידים והסעות.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "destination_name": {"type": "STRING", "description": "השם המדויק של היעד"},
                "students": {"type": "INTEGER", "description": "מספר התלמידים"},
            },
            "required": ["destination_name", "students"],
        },
    },
]


def call_model(contents: list[dict]) -> dict:
    """2. קריאה אחת למודל, עם ניסיונות חוזרים בעומס או בחריגה ממכסה."""
    body = {
        "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
        "contents": contents,
        "tools": [{"functionDeclarations": TOOL_SCHEMAS}],
        "generationConfig": {"temperature": TEMPERATURE},
    }
    for attempt in range(5):
        response = requests.post(
            URL, headers={"x-goog-api-key": get_api_key()}, json=body, timeout=60
        )
        if response.status_code not in RETRY_STATUSES or attempt == 4:
            break
        time.sleep(2 ** (attempt + 1))
    if not response.ok:
        raise RuntimeError(f"שגיאת API {response.status_code}: {response.text[:300]}")
    return response.json()


def run_tool(name: str, args: dict) -> dict:
    """3. הרצת כלי. שגיאה חוזרת למודל כדי שיוכל לתקן, ולא מפילה את האג'נט."""
    if name not in TOOLS:
        return {"error": f"הכלי {name} לא קיים"}
    try:
        return TOOLS[name](**args)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}


def run_agent(question: str) -> AgentResult:
    """4. לולאת האג'נט: מודל -> כלים -> מודל, עד שיש תשובה סופית."""
    result = AgentResult()
    contents = [{"role": "user", "parts": [{"text": question}]}]

    while result.llm_calls < MAX_LLM_CALLS:
        data = call_model(contents)
        result.llm_calls += 1
        usage = data.get("usageMetadata", {})
        result.input_tokens += usage.get("promptTokenCount", 0)
        result.output_tokens += usage.get("candidatesTokenCount", 0)

        candidates = data.get("candidates") or [{}]
        message = candidates[0].get("content", {})
        parts = message.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]

        if not calls:
            result.answer = "".join(p.get("text", "") for p in parts if not p.get("thought"))
            if not result.answer:
                raise RuntimeError(f"תשובה ריקה: {candidates[0].get('finishReason')}")
            return result

        # מחזירים את הודעת המודל כמו שהיא, כולל thoughtSignature שהמודל דורש
        contents.append(message)
        responses = []
        for call in calls:
            result.tool_calls.append(call["name"])
            reply = {"name": call["name"], "response": run_tool(call["name"], call.get("args", {}))}
            if "id" in call:
                reply["id"] = call["id"]
            responses.append({"functionResponse": reply})
        contents.append({"role": "user", "parts": responses})

    raise RuntimeError(f"האג'נט לא סיים אחרי {MAX_LLM_CALLS} קריאות למודל")


if __name__ == "__main__":
    print(run_agent(input("שאלה: ")).answer)
