"""
shared.py - כל מה שמשותף לשתי הגרסאות: מודל, הנחיות וכלים.
כך ההבדל היחיד בין הגרסאות הוא מי מנהל את לולאת האג'נט.
"""

import math
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# משתמשים בנתוני היעדים ובסינון הקיימים בפרויקט trips
sys.path.insert(0, str(ROOT / "trips"))
from services.destination_service import filter_destinations, load_destinations  # noqa: E402

MODEL = "gemini-3.5-flash-lite"
TEMPERATURE = 0
MAX_LLM_CALLS = 10  # הגנה מפני לולאה אינסופית

# ערכים לדוגמה בלבד, לא מחירים אמיתיים
BUS_SEATS = 50
BUS_PRICE = 2500

INSTRUCTIONS = """אתה עוזר לתכנון טיולים של בתי ספר.
- כל עובדה על יעד או מחיר חייבת להגיע מהכלים. אל תנחש ואל תחשב עלויות בעצמך.
- אם כלי מחזיר שגיאה עם הצעות, נסה שוב עם השם המתאים.
- אם אין יעד מתאים, אמור זאת בבירור ואל תמציא יעד.
- ענה בעברית, בקצרה, וציין את שם היעד המלא ואת הסכומים."""


@dataclass
class AgentResult:
    """התוצאה האחידה ששתי הגרסאות מחזירות."""

    answer: str = ""
    tool_calls: list[str] = field(default_factory=list)
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


def get_api_key() -> str:
    key = os.getenv("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("לא נמצא GOOGLE_API_KEY בקובץ .env שבתיקייה הראשית")
    return key


# ---------- הכלים ----------

def search_destinations(grade: str, region: str, max_price: float) -> dict:
    """מחפש יעדים לטיול לפי כיתה, אזור ומחיר מרבי לתלמיד.

    Args:
        grade: הכיתה, למשל "ז".
        region: צפון, מרכז, דרום, ירושלים, או "כל הארץ".
        max_price: מחיר מרבי לתלמיד בשקלים. 0 פירושו ללא הגבלה.
    """
    found = filter_destinations(grade=grade, region=region, budget=max_price)
    return {
        "count": len(found),
        "destinations": [
            {
                "name": d["name"],
                "region": d["region"],
                "price_per_student": d["estimated_cost"],
                "duration_hours": d["duration_hours"],
            }
            for d in found
        ],
    }


def calculate_trip_cost(destination_name: str, students: int) -> dict:
    """מחשב את העלות הכוללת של טיול ליעד: כניסה לכל התלמידים והסעות.

    Args:
        destination_name: השם המדויק של היעד.
        students: מספר התלמידים.
    """
    if students <= 0:
        return {"error": "מספר התלמידים חייב להיות חיובי"}
    names = {d["name"]: d for d in load_destinations()}
    dest = names.get(destination_name)
    if dest is None:
        words = destination_name.split()
        return {
            "error": f"היעד '{destination_name}' לא נמצא",
            "suggestions": [n for n in names if any(w in n for w in words)],
        }
    buses = math.ceil(students / BUS_SEATS)
    entrance = dest["estimated_cost"] * students
    return {
        "destination": dest["name"],
        "entrance_total": entrance,
        "buses": buses,
        "buses_total": buses * BUS_PRICE,
        "total": entrance + buses * BUS_PRICE,
    }
