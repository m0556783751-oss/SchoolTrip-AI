"""
compare.py - מריץ את שתי הגרסאות על אותן משימות וכותב את התוצאות ל-results.md.
הרצה: python compare.py [מספר חזרות]
"""

import re
import sys
import time
from pathlib import Path
from statistics import median

import agent_no_sdk
import agent_with_sdk
from shared import calculate_trip_cost, load_destinations

HERE = Path(__file__).parent
AGENTS = {"בלי SDK": agent_no_sdk, "עם SDK": agent_with_sdk}
# המכסה החינמית היא 15 קריאות למודל בדקה, לכן נשארים מתחתיה
MAX_CALLS_PER_MINUTE = 12
CALLS_PER_RUN = 4  # כמה קריאות לשמור מראש לכל ריצה


def cost(name: str, students: int) -> int:
    return calculate_trip_cost(name, students)["total"]


# (שם, שאלה, טקסטים שחייבים להופיע בתשובה). הסכומים מחושבים בקוד ולא על ידי המודל
TASKS = [
    ("חישוב פשוט", "כמה יעלה בסך הכול טיול של 63 תלמידים למצדה?", [cost("מצדה", 63)]),
    ("שם יעד חלקי", "כמה יעלה בסך הכול לקחת 40 תלמידים למוזיאון המדע?",
     [cost("מוזיאון המדע - מדטק", 40)]),
    ("חיפוש ואז חישוב",
     "מצא את היעד הזול ביותר בירושלים לכיתה ה, וחשב כמה יעלה בסך הכול טיול לשם עם 90 תלמידים.",
     ["הכותל", cost("הכותל המערבי והרובע היהודי", 90)]),
    ("השוואת יעדים",
     "כמה יעלה בסך הכול טיול של 120 תלמידים למצדה, וכמה לשמורת עין גדי? ציין את שני הסכומים.",
     [cost("מצדה", 120), cost("שמורת עין גדי", 120)]),
    ("אין יעד מתאים", "מצא טיול לכיתה ב באזור צפון, עד 10 שקלים לתלמיד.", None),
]


def is_correct(answer: str, expected: list | None) -> bool:
    if expected is None:  # צריך לומר שאין, בלי להציע יעד בשמו
        says_none = re.search(r"אין|לא נמצא|לא מצאתי|לא קיים", answer)
        return bool(says_none) and not any(d["name"] in answer for d in load_destinations())
    plain = re.sub(r"(?<=\d),(?=\d)", "", answer)
    return all(
        re.search(rf"(?<!\d){e}(?!\d)", plain) if isinstance(e, int) else e in plain
        for e in expected
    )


def wait_for_quota(history: list[float]) -> None:
    """ממתין לפני הריצה, כך שההמתנה למכסה לא נכללת בזמן הנמדד."""
    while sum(t > time.time() - 60 for t in history) + CALLS_PER_RUN > MAX_CALLS_PER_MINUTE:
        time.sleep(1)


def run_one(label: str, task: str, question: str, expected: list | None) -> dict:
    start = time.perf_counter()
    try:
        r = AGENTS[label].run_agent(question)
        row = {"error": False, "ok": is_correct(r.answer, expected), "answer": r.answer, "tools": len(r.tool_calls),
               "llm": r.llm_calls, "tokens": r.input_tokens + r.output_tokens}
    except Exception as e:
        row = {"error": True, "ok": False, "answer": f"שגיאה: {type(e).__name__}: {e}"[:300],
               "tools": 0, "llm": CALLS_PER_RUN, "tokens": 0}
    return {"agent": label, "task": task, "seconds": time.perf_counter() - start, **row}


def code_lines(module) -> int:
    lines = Path(module.__file__).read_text(encoding="utf-8").splitlines()
    return sum(1 for x in lines if x.strip() and not x.strip().startswith("#"))


def main() -> None:
    repeats = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    rows, history = [], []
    for i in range(repeats):
        # הסדר מתחלף בין החזרות, כדי שאף גרסה לא תרוויח מכך שהיא תמיד ראשונה
        order = list(AGENTS) if i % 2 == 0 else list(reversed(AGENTS))
        for task in TASKS:
            for label in order:
                wait_for_quota(history)
                row = run_one(label, *task)
                history += [time.time()] * row["llm"]
                rows.append(row)
                print(label, task[0], row["ok"], f"{row['seconds']:.1f}", flush=True)

    out = [f"# תוצאות ההשוואה\n\n{len(TASKS)} משימות, {repeats} חזרות לכל גרסה.\n",
           "| מדד | " + " | ".join(AGENTS) + " |", "|---|---|---|"]
    by = {a: [r for r in rows if r["agent"] == a] for a in AGENTS}

    def line(title, fn):
        out.append(f"| {title} | " + " | ".join(str(fn(a, by[a])) for a in AGENTS) + " |")

    line("תשובות נכונות", lambda a, rs: f"{sum(r['ok'] for r in rs)}/{len(rs)}")
    line("שגיאות API", lambda a, rs: sum(r["error"] for r in rs))
    line("זמן חציוני (שניות)", lambda a, rs: f"{median(r['seconds'] for r in rs):.1f}")
    line("זמן מינימלי עד מרבי", lambda a, rs:
         f"{min(r['seconds'] for r in rs):.1f} עד {max(r['seconds'] for r in rs):.1f}")
    line("קריאות למודל, ממוצע", lambda a, rs: f"{sum(r['llm'] for r in rs) / len(rs):.1f}")
    line("קריאות לכלים, ממוצע", lambda a, rs: f"{sum(r['tools'] for r in rs) / len(rs):.1f}")
    line("טוקנים, ממוצע", lambda a, rs: f"{sum(r['tokens'] for r in rs) / len(rs):.0f}")
    line("שורות קוד בקובץ האג'נט", lambda a, rs: code_lines(AGENTS[a]))

    out += ["\n## לפי משימה\n", "| משימה | " + " | ".join(AGENTS) + " |", "|---|---|---|"]
    for task, *_ in TASKS:
        line(task, lambda a, rs: "{}/{}".format(
            sum(r["ok"] for r in rs if r["task"] == task), repeats))

    out.append("\n## התשובות המלאות\n")
    for r in rows:
        answer = " ".join(r["answer"].split())
        out.append(f"- {'✅' if r['ok'] else '❌'} **{r['task']}, {r['agent']}** "
                   f"({r['seconds']:.1f} שנ'): {answer}")
    (HERE / "results.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    main()
