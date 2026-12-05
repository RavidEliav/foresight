"""Phase 9: the presentation (12 slides, 16:9) in the Foresight look, in English and Hebrew.

Each slide is an HTML page in the app's style (its CSS, the wordmark, the README's art and
screenshots), rendered by Chrome. For each language the script writes:

- docs/Presentation/Foresight slides[ (Hebrew)].pdf: the deck, for the submission and to present
- docs/Presentation/Foresight slides[ (Hebrew)].pptx: the same slides as pictures, with the
  speaker notes, to present from PowerPoint
- docs/Presentation/Speaker notes.md: what to say on each slide, in both languages

    python scripts/make_slides.py [--lang en|he] [--png]   (--png: also keep runs/slides/*.png)
"""

from __future__ import annotations

import argparse
import base64
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

import segno  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.enum.text import PP_ALIGN  # noqa: E402
from pptx.util import Emu  # noqa: E402

from app import ui  # noqa: E402

W, H = 1920, 1080
OUT = ROOT / "docs" / "Presentation"
APP_URL = "https://foresight-ai.up.railway.app"
CODE_URL = "https://github.com/RavidEliav/foresight"
VIDEO_URL = {"en": "https://youtu.be/lTaBJutycHg",  # the demo video on YouTube (unlisted)
             "he": "https://youtu.be/Otx33dST_yw"}
FONTS = ("https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&"
         "family=Space+Grotesk:wght@500;600;700&family=Heebo:wght@400;500;600;700;800&"
         "display=swap")
CYAN, VIOLET, AMBER, GREEN = "#22D3EE", "#A78BFA", "#FBBF24", "#34D399"
SUFFIX = {"en": "", "he": " (Hebrew)"}


def img(name: str) -> str:
    data = (ROOT / "docs" / "images" / f"{name}.webp").read_bytes()
    return "data:image/webp;base64," + base64.b64encode(data).decode()


def qr(url: str) -> str:
    return segno.make(url, error="m").svg_data_uri(dark="#E2E8F0", light=None, scale=10,
                                                   border=0)


def wordmark(size: int) -> str:
    return (f'<div class="fs-wordmark wm" style="font-size:{size}px">F'
            f'<img class="fs-o" style="width:{size * 1.42:.0f}px;height:{size * 1.42:.0f}px" '
            f'src="{ui._logo_uri()}">resight</div>')


# --- the slides: text in both languages, and what to say ---------------------------------------
# Numbers come from the reference analysis (README "Results") and the raw SECOM files.

SLIDES = [
    {"layout": "title",
     "tag": {"en": "Semiconductor yield intelligence", "he": "בינה לתפוקת ייצור שבבים"},
     "sub": {"en": "Multi-agent AI that finds failing production runs early, and explains why.",
             "he": "בינה מלאכותית מרובת סוכנים שמזהה מוקדם ריצות ייצור שנכשלות, ומסבירה למה."},
     "by": {"en": "Ravid Eliav · AI Developers course · December 2026",
            "he": "רביד אליאב · קורס AI Developers · דצמבר 2026"},
     "notes": {
         "en": "Hi, I'm Ravid Eliav. This is Foresight: a multi-agent AI system that helps a "
               "chip fab find failing production runs early, and explains why they fail. In the "
               "next few minutes I'll show the problem, how Foresight works, and what it "
               "achieved on real fab data.",
         "he": "היי, אני רביד אליאב. זה Foresight: מערכת בינה מלאכותית מרובת סוכנים שעוזרת "
               "למפעל שבבים לזהות מוקדם ריצות ייצור שנכשלות, ולהסביר למה. בדקות הקרובות אציג "
               "את הבעיה, איך Foresight עובד, ומה הוא השיג על נתונים אמיתיים ממפעל."}},
    {"layout": "problem",
     "kicker": {"en": "The business problem", "he": "הבעיה העסקית"},
     "title": {"en": "Failing runs are found too late", "he": "ריצות כושלות מתגלות מאוחר מדי"},
     "points": {
         "en": ["A failure shows up only at the final test, after the run has used tool time "
                "and material.",
                "Every run logs hundreds of sensor signals: far too many to check by hand.",
                "Engineers need to know which runs are at risk, and why, while there is still "
                "time to act."],
         "he": ["כישלון מתגלה רק בבדיקה הסופית, אחרי שהריצה כבר צרכה זמן מכונה וחומר.",
                "כל ריצה רושמת מאות אותות חיישנים: הרבה יותר מדי לבדיקה ידנית.",
                "מהנדסים צריכים לדעת אילו ריצות בסיכון, ולמה, כשעוד יש זמן לפעול."]},
     "steps": {"en": ["Process", "hundreds of sensor signals", "Final test",
                      "Failure found: too late", "Foresight flags the risk here"],
               "he": ["תהליך", "מאות אותות חיישנים", "בדיקה סופית",
                      "הכישלון מתגלה: מאוחר מדי", "Foresight מסמן את הסיכון כאן"]},
     "notes": {
         "en": "In a fab, a failing run is usually discovered only at the final test. By then "
               "the wafers have already used hours of tool time and material. Each run logs "
               "hundreds of sensor signals, so finding the cause by hand is slow. What "
               "engineers need is an early warning: which runs are at risk, and which sensors "
               "explain it.",
         "he": "במפעל שבבים, ריצה כושלת מתגלה בדרך כלל רק בבדיקה הסופית. עד אז הפרוסות כבר "
               "צרכו שעות של זמן מכונה וחומר. כל ריצה רושמת מאות אותות חיישנים, ולכן איתור "
               "הסיבה באופן ידני הוא איטי. מה שמהנדסים צריכים זו התרעה מוקדמת: אילו ריצות "
               "בסיכון, ואילו חיישנים מסבירים את זה."}},
    {"layout": "data",
     "kicker": {"en": "The data", "he": "הנתונים"},
     "title": {"en": "SECOM: real fab data, hard to learn from",
               "he": "SECOM: נתוני ייצור אמיתיים, שקשה ללמוד מהם"},
     "stats": [("1,567", {"en": "production runs", "he": "ריצות ייצור"}),
               ("590", {"en": "sensor signals per run", "he": "אותות חיישנים בכל ריצה"}),
               ("6.6%", {"en": "of runs fail (104)", "he": "מהריצות נכשלות (104)"})],
     "chips": {"en": ["Sensors have no names", "4.5% of values missing",
                      "116 sensors never change", "Few failures to learn from",
                      "Three months, in time order"],
               "he": ["לחיישנים אין שמות", "4.5% מהערכים חסרים", "116 חיישנים שלא משתנים",
                      "מעט כישלונות ללמוד מהם", "שלושה חודשים, לפי סדר הזמן"]},
     "notes": {
         "en": "The data is SECOM, a public data set from a real semiconductor line: 1,567 "
               "runs, 590 sensor signals each, and only 104 failures, 6.6 percent. It's hard: "
               "the sensors have no names, values are missing, many sensors never change, and "
               "there are very few failures to learn from. The runs are in time order, so I "
               "test on the most recent period, like a real line would.",
         "he": "הנתונים הם SECOM, מאגר ציבורי מקו ייצור אמיתי של שבבים: 1,567 ריצות, 590 "
               "אותות חיישנים בכל אחת, ורק 104 כישלונות, 6.6 אחוז. זה מאגר קשה: לחיישנים אין "
               "שמות, יש ערכים חסרים, הרבה חיישנים לא משתנים בכלל, ויש מעט מאוד כישלונות ללמוד "
               "מהם. הריצות מסודרות לפי זמן, ולכן אני בודק על התקופה האחרונה, כמו בקו אמיתי."}},
    {"layout": "split", "image": "new-analysis",
     "kicker": {"en": "The solution", "he": "הפתרון"},
     "title": {"en": "From sensor data to a cited report, in one click",
               "he": "מנתוני חיישנים לדוח עם מקורות, בלחיצה אחת"},
     "points": {"en": ["Checks the data against a contract",
                       "Ranks the riskiest runs and flags anomalies",
                       "Explains them in a cited engineering report",
                       "Answers questions, with sources"],
                "he": ["בודק את הנתונים מול חוזה נתונים",
                       "מדרג את הריצות המסוכנות ומסמן חריגות",
                       "מסביר אותן בדוח הנדסי עם מקורות",
                       "עונה על שאלות, עם מקורות"]},
     "foot": {"en": "About 2.5 minutes and under 1 US cent per analysis",
              "he": "כ-2.5 דקות ופחות מסנט אחד לניתוח"},
     "notes": {
         "en": "Foresight turns that raw sensor data into answers. With one click it checks "
               "the data, ranks the riskiest runs, flags anomalies, and writes an engineering "
               "report where every claim cites its evidence. You can then ask it questions in "
               "plain English. A full analysis takes about two and a half minutes and costs "
               "less than a cent.",
         "he": "Foresight הופך את נתוני החיישנים הגולמיים לתשובות. בלחיצה אחת הוא בודק את "
               "הנתונים, מדרג את הריצות המסוכנות, מסמן חריגות, וכותב דוח הנדסי שבו כל טענה "
               "מפנה לראיה שלה. אחר כך אפשר לשאול אותו שאלות בשפה פשוטה. ניתוח מלא לוקח "
               "כשתיים וחצי דקות ועולה פחות מסנט."}},
    {"layout": "diagram", "image": "deployment", "width": 1480,
     "kicker": {"en": "Architecture", "he": "ארכיטקטורה"},
     "title": {"en": "Built and run like a product", "he": "נבנה ומופעל כמו מוצר"},
     "chips": {"en": ["CrewAI Flow · OpenAI gpt-4o-mini", "Streamlit app, also on a phone",
                      "Supabase Postgres + pgvector", "Railway: dev and main",
                      "CI, browser and deployed tests"],
               "he": ["CrewAI Flow · OpenAI gpt-4o-mini", "אפליקציית Streamlit, גם בטלפון",
                      "Supabase Postgres + pgvector", "Railway: סביבות dev ו-main",
                      "CI, בדיקות דפדפן ובדיקות אחרי פריסה"]},
     "notes": {
         "en": "Under the hood, a CrewAI Flow runs the analysis with OpenAI's gpt-4o-mini. The "
               "app is built with Streamlit and works on a phone too. Results and the search "
               "index live in Supabase Postgres with pgvector. It's deployed on Railway with "
               "separate dev and main environments, and every change passes CI, browser tests, "
               "and tests against the live app after each deploy.",
         "he": "מאחורי הקלעים, CrewAI Flow מריץ את הניתוח עם gpt-4o-mini של OpenAI. "
               "האפליקציה בנויה ב-Streamlit ועובדת גם בטלפון. התוצאות ואינדקס החיפוש נשמרים "
               "ב-Supabase Postgres עם pgvector. המערכת פרוסה ב-Railway עם סביבות dev ו-main "
               "נפרדות, וכל שינוי עובר CI, בדיקות דפדפן, ובדיקות מול האפליקציה החיה אחרי כל "
               "פריסה."}},
    {"layout": "diagram", "image": "pipeline", "width": 1560,
     "kicker": {"en": "Workflow", "he": "תהליך העבודה"},
     "title": {"en": "Five stages, four AI agents, checks in between",
               "he": "חמישה שלבים, ארבעה סוכני AI, ובדיקות ביניהם"},
     "line": {"en": "Python computes every number; the agents interpret them.",
              "he": "פייתון מחשב את כל המספרים; הסוכנים מפרשים אותם."},
     "notes": {
         "en": "The analysis runs in five stages with four AI agents: a data analyst, a data "
               "scientist, an investigator and a report writer. One rule shapes the design: "
               "Python computes every number, and the agents only interpret them, through "
               "read-only tools. Between the stages, automatic checks decide whether the work "
               "can move on.",
         "he": "הניתוח רץ בחמישה שלבים עם ארבעה סוכני בינה מלאכותית: אנליסט נתונים, מדען "
               "נתונים, חוקר וכותב דוחות. כלל אחד מעצב את כל המערכת: פייתון מחשב את כל "
               "המספרים, והסוכנים רק מפרשים אותם, דרך כלים לקריאה בלבד. בין השלבים, בדיקות "
               "אוטומטיות מחליטות אם אפשר להמשיך."}},
    {"layout": "columns", "icons": ["contract", "shield", "cite"],
     "kicker": {"en": "Trust by design", "he": "אמינות כעיקרון"},
     "title": {"en": "An AI report you can check", "he": "דוח AI שאפשר לבדוק"},
     "columns": [
         ({"en": "Data Contract", "he": "חוזה נתונים"}, CYAN,
          {"en": ["Every column is checked before any AI sees the data."],
           "he": ["כל עמודה נבדקת לפני שבינה מלאכותית רואה את הנתונים."]}),
         ({"en": "26 safety checks", "he": "26 בדיקות בטיחות"}, VIOLET,
          {"en": ["A report that invents a number, a sensor or a cause is rejected."],
           "he": ["דוח שממציא מספר, חיישן או סיבה נדחה."]}),
         ({"en": "Cited evidence", "he": "ראיות עם מקורות"}, GREEN,
          {"en": ["Every finding links to the data or chart behind it."],
           "he": ["כל ממצא מקושר לנתונים או לגרף שמאחוריו."]})],
     "foot": {"en": "Tests run on a deterministic mock LLM: the same agents and checks, without "
                    "spending a token.",
              "he": "הבדיקות רצות על מודל שפה מדומה ודטרמיניסטי: אותם סוכנים ובדיקות, בלי לבזבז "
                    "טוקן."},
     "notes": {
         "en": "Trust was a design goal from day one. A Data Contract checks every column "
               "before any AI sees the data. After the report is written, 26 automatic checks "
               "reject any report that invents a number, a sensor or a cause. And every finding "
               "cites the evidence behind it, so an engineer can verify it in seconds.",
         "he": "אמינות הייתה מטרה מהיום הראשון. חוזה נתונים בודק כל עמודה לפני שבינה "
               "מלאכותית רואה את הנתונים. אחרי שהדוח נכתב, 26 בדיקות אוטומטיות דוחות כל דוח "
               "שממציא מספר, חיישן או סיבה. וכל ממצא מפנה לראיה שמאחוריו, כך שמהנדס יכול לאמת "
               "אותו תוך שניות."}},
    {"layout": "split", "image": "insights",
     "kicker": {"en": "Data insights", "he": "תובנות מהנתונים"},
     "title": {"en": "Which sensors separate failing runs",
               "he": "אילו חיישנים מבדילים ריצות כושלות"},
     "points": {"en": ["Python cleans the data: sensors over half empty, or constant, are dropped",
                       "The AI data analyst explores the sensors and engineers features",
                       "It ranks the sensors that differ most between failing and passing runs"],
                "he": ["פייתון מנקה את הנתונים: חיישנים ריקים ביותר ממחצית, או קבועים, מוסרים",
                       "אנליסט הנתונים חוקר את החיישנים ובונה מאפיינים",
                       "הוא מדרג את החיישנים השונים ביותר בין ריצות שנכשלו לריצות שעברו"]},
     "notes": {
         "en": "First, Python cleans the data: sensors that are more than half empty, or never "
               "change, are dropped. The data analyst agent then explores the sensors and ranks "
               "the ones that differ most between failing and passing runs. These rankings feed "
               "both the model and the investigation, and an engineer sees them directly in the "
               "app.",
         "he": "קודם, פייתון מנקה את הנתונים: חיישנים שריקים ביותר ממחצית, או שלא משתנים, "
               "מוסרים. אחר כך סוכן אנליסט הנתונים חוקר את החיישנים ומדרג את אלה השונים ביותר "
               "בין ריצות שנכשלו לריצות שעברו. הדירוגים האלה מזינים גם את המודל וגם את החקירה, "
               "ומהנדס רואה אותם ישירות באפליקציה."}},
    {"layout": "kpis", "image": "model",
     "kicker": {"en": "Model results", "he": "תוצאות המודל"},
     "title": {"en": "A useful lift on a hard problem", "he": "שיפור משמעותי בבעיה קשה"},
     "kpis": [({"en": "Failing runs caught", "he": "ריצות כושלות שנתפסו"},
               {"en": "5 of 24", "he": "5 מתוך 24"},
               {"en": "with 40 alarms", "he": "עם 40 התראות"}, CYAN),
              ({"en": "Alarm precision", "he": "דיוק ההתראות"}, {"en": "12.5%", "he": "12.5%"},
               {"en": "2× the 6.1% fail rate", "he": "פי 2 משיעור הכישלון (6.1%)"}, CYAN),
              ({"en": "Model PR-AUC", "he": "PR-AUC של המודל"}, {"en": "0.085", "he": "0.085"},
               {"en": "random: 0.061", "he": "אקראי: 0.061"}, VIOLET),
              ({"en": "Report checks", "he": "בדיקות הדוח"}, {"en": "26 / 26", "he": "26 / 26"},
               {"en": "passed", "he": "עברו"}, GREEN)],
     "line": {"en": "Alarms go to the riskiest 10% of runs, a load the line can handle. "
                    "Measured on the most recent period of the reference analysis.",
              "he": "ההתראות ניתנות ל-10% הריצות המסוכנות ביותר, עומס שהקו יכול לעמוד בו. "
                    "נמדד על התקופה האחרונה בניתוח הייחוס."},
     "notes": {
         "en": "Here are the results on the most recent period. The model ranks every run by "
               "risk, and alarms go only to the riskiest ten percent, a load a real line can "
               "handle. Those 40 alarms caught 5 of the 24 failing runs: 12.5 percent "
               "precision, twice the base fail rate. It's an honest result on a hard data set: "
               "a real lift, not magic. And the report passed all 26 of its checks.",
         "he": "אלה התוצאות על התקופה האחרונה. המודל מדרג כל ריצה לפי סיכון, וההתראות ניתנות "
               "רק ל-10 האחוזים המסוכנים ביותר, עומס שקו אמיתי יכול לעמוד בו. 40 ההתראות האלה "
               "תפסו 5 מתוך 24 הריצות שנכשלו: דיוק של 12.5 אחוז, פי שניים משיעור הכישלון "
               "הבסיסי. זו תוצאה כנה על מאגר קשה: שיפור אמיתי, לא קסם. והדוח עבר את כל 26 "
               "הבדיקות שלו."}},
    {"layout": "split2", "images": ["findings", "ask"],
     "kicker": {"en": "Investigation and Ask", "he": "חקירה ושאלות"},
     "title": {"en": "From findings to answers, with sources",
               "he": "מממצאים לתשובות, עם מקורות"},
     "points": {"en": ["The AI investigator flags unusual runs and tests hypotheses",
                       "Similar runs sit close together on the run map",
                       "Ask Foresight answers from the analysis (RAG) and shows its sources"],
                "he": ["סוכן החוקר מסמן ריצות חריגות ובודק השערות",
                       "ריצות דומות מופיעות קרוב זו לזו במפת הריצות",
                       "Ask Foresight עונה מתוך הניתוח (RAG) ומציג את המקורות"]},
     "foot": {"en": "On 28 test questions: the right source first 86% of the time, and every "
                    "out-of-scope question refused",
              "he": "ב-28 שאלות מבחן: המקור הנכון ראשון ב-86% מהמקרים, וכל שאלה מחוץ לתחום "
                    "נדחתה"},
     "notes": {
         "en": "The investigator agent flags unusual runs, maps runs with similar sensor "
               "profiles, and tests hypotheses about the causes. Then you can simply ask. Ask "
               "Foresight answers from the analysis's own reports and data, using retrieval, "
               "and shows its sources. On 28 test questions it found the right source first 86 "
               "percent of the time, and it refused every out-of-scope question.",
         "he": "סוכן החוקר מסמן ריצות חריגות, ממפה ריצות עם פרופיל חיישנים דומה, ובודק "
               "השערות לגבי הסיבות. ואז פשוט שואלים. Ask Foresight עונה מתוך הדוחות והנתונים "
               "של הניתוח עצמו, בעזרת שליפה, ומציג את המקורות. ב-28 שאלות מבחן הוא מצא את "
               "המקור הנכון ראשון ב-86 אחוז מהמקרים, וסירב לכל שאלה שמחוץ לתחום."}},
    {"layout": "columns", "icons": ["alert", "scale", "arrow"],
     "kicker": {"en": "Limitations, ethics, next steps", "he": "מגבלות, אתיקה וצעדים הבאים"},
     "title": {"en": "What it is, and what it isn't", "he": "מה זה כן, ומה זה לא"},
     "columns": [
         ({"en": "Limitations", "he": "מגבלות"}, AMBER,
          {"en": ["Sensors without names: causes stay statistical",
                  "Few failures: wide confidence intervals",
                  "The wafer view is a simulation"],
           "he": ["חיישנים בלי שמות: הסיבות נשארות סטטיסטיות",
                  "מעט כישלונות: רווחי סמך רחבים",
                  "תצוגת הפרוסה היא הדמיה"]}),
         ({"en": "Ethics", "he": "אתיקה"}, CYAN,
          {"en": ["Decision support, not an autopilot",
                  "Every claim cited and checked",
                  "Sign-in, and an approved account for each user"],
           "he": ["תמיכה בהחלטות, לא טייס אוטומטי",
                  "כל טענה עם מקור ונבדקת",
                  "כניסה מאובטחת וחשבון מאושר לכל משתמש"]}),
         ({"en": "Next steps", "he": "הצעדים הבאים"}, VIOLET,
          {"en": ["Real fab data with named sensors",
                  "Ask by voice",
                  "An MCP server for other AI tools"],
           "he": ["נתוני מפעל אמיתיים עם חיישנים מזוהים",
                  "שאלות בקול",
                  "שרת MCP לכלי AI אחרים"]})],
     "notes": {
         "en": "Some honest limits: the sensors have no names, so causes stay statistical; with "
               "so few failures the confidence intervals are wide; and the wafer view is a "
               "simulation. Ethically, Foresight supports decisions, it doesn't make them, and "
               "every claim is cited and checked. Next, I'd like to try real fab data with "
               "named sensors, add voice, and expose Foresight's tools as an MCP server.",
         "he": "כמה מגבלות כנות: לחיישנים אין שמות, ולכן הסיבות נשארות סטטיסטיות; עם כל כך "
               "מעט כישלונות, רווחי הסמך רחבים; ותצוגת הפרוסה היא הדמיה. מבחינה אתית, "
               "Foresight תומך בהחלטות, הוא לא מקבל אותן, וכל טענה מגיעה עם מקור ונבדקת. "
               "בהמשך אני רוצה לנסות נתוני מפעל אמיתיים עם חיישנים מזוהים, להוסיף שאלות בקול, "
               "ולחשוף את הכלים של Foresight כשרת MCP."}},
    {"layout": "demo", "image": "new-analysis",
     "kicker": {"en": "Demo", "he": "הדגמה"},
     "title": {"en": "See it in action", "he": "בואו נראה את זה בפעולה"},
     "video": {"en": "Demo video · 4 minutes", "he": "סרטון הדגמה · 4 דקות"},
     "links": [({"en": "Live app", "he": "האפליקציה"}, APP_URL),
               ({"en": "Code", "he": "הקוד"}, CODE_URL),
               ({"en": "Demo video", "he": "סרטון ההדגמה"}, VIDEO_URL)],
     "thanks": {"en": "Thank you", "he": "תודה"},
     "notes": {
         "en": "Now let's see it in action. [Play the demo video.] The app is live at "
               "foresight-ai.up.railway.app, the code is on GitHub and the video is on YouTube: "
               "scan the codes to try it yourself. Thank you, I'm happy to take questions.",
         "he": "עכשיו בואו נראה את זה בפעולה. [מפעילים את סרטון ההדגמה.] האפליקציה זמינה "
               "ב-foresight-ai.up.railway.app, הקוד נמצא ב-GitHub והסרטון ב-YouTube: אפשר "
               "לסרוק את הקודים ולנסות בעצמכם. תודה, אשמח לשאלות."}},
]


# line icons (24x24, stroked), in the style of the app's Material icons
ICONS = {
    "contract": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 3v2h6V3"/>'
                '<path d="m9 13 2 2 4-4"/>',
    "shield": '<path d="M12 3 5 6v6c0 4.5 3 7.5 7 9 4-1.5 7-4.5 7-9V6z"/><path d="m9 12 2 2 4-4"/>',
    "cite": '<path d="M10 14a4 4 0 0 1 0-5.7l2.3-2.3a4 4 0 0 1 5.7 5.7l-1.5 1.5"/>'
            '<path d="M14 10a4 4 0 0 1 0 5.7l-2.3 2.3a4 4 0 0 1-5.7-5.7l1.5-1.5"/>',
    "alert": '<path d="M12 4 3 20h18z"/><path d="M12 10v4"/><path d="M12 17h.01"/>',
    "scale": '<path d="M12 4v16"/><path d="M7 20h10"/><path d="M5 8h14"/>'
             '<path d="m5 8-3 6a3 3 0 0 0 6 0z"/><path d="m19 8-3 6a3 3 0 0 0 6 0z"/>',
    "arrow": '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>',
}


# --- the look ---------------------------------------------------------------------------------

STYLE = """
html, body { margin: 0; width: %(w)spx; background: #070B14; }
body { font-family: %(font)s; color: #DCE4F0; }
.slide { position: relative; width: %(w)spx; height: %(h)spx; overflow: hidden;
  background: #070B14; page-break-after: always; break-after: page; }
.bg { position: absolute; inset: 0; pointer-events: none; overflow: hidden; }
.glow { position: absolute; border-radius: 50%%; }
.g1 { width: 1100px; height: 720px; left: -260px; top: -320px;
  background: radial-gradient(closest-side, rgba(34,211,238,.16), transparent); }
.g2 { width: 1000px; height: 700px; right: -260px; top: -160px;
  background: radial-gradient(closest-side, rgba(167,139,250,.15), transparent); }
.g3 { width: 1000px; height: 560px; left: 620px; bottom: -380px;
  background: radial-gradient(closest-side, rgba(251,191,36,.06), transparent); }
.grid { position: absolute; inset: 0;
  background: linear-gradient(rgba(148,163,184,.045) 1px, transparent 1px) 0 0 / 48px 48px,
              linear-gradient(90deg, rgba(148,163,184,.045) 1px, transparent 1px) 0 0 / 48px 48px; }
.page { position: absolute; inset: 0; padding: 92px 120px 110px; display: flex;
  flex-direction: column; }
.kicker { font: 600 21px/1 %(font)s; letter-spacing: %(spacing)s; text-transform: uppercase;
  color: #7DD3FC; display: flex; align-items: center; gap: 16px; }
.kicker::before { content: ""; width: 34px; height: 3px; border-radius: 2px;
  background: linear-gradient(90deg, #22D3EE, #A78BFA); }
.title { font: 700 62px/1.12 %(display)s; color: #F1F5F9; letter-spacing: -.01em;
  margin: 22px 0 0; max-width: 1560px; text-wrap: balance; }
.grad { background: linear-gradient(90deg, #22D3EE, #A78BFA); -webkit-background-clip: text;
  color: transparent; }
.body { flex: 1; display: flex; align-items: center; gap: 72px; margin-top: 44px; min-height: 0; }
.points { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column;
  gap: 30px; }
.points li { position: relative; font: 500 31px/1.4 %(font)s; color: #E2E8F0;
  padding-inline-start: 44px; }
.points li::before { content: ""; position: absolute; inset-inline-start: 0; top: 17px;
  width: 18px; height: 6px; border-radius: 3px;
  background: linear-gradient(90deg, #22D3EE, #A78BFA); }
.foot { margin-top: 34px; font: 500 24px/1.4 %(font)s; color: #94A3B8; }
.line { margin-top: 28px; font: 500 30px/1.4 %(font)s; color: #E2E8F0; text-align: center; }
.glass { background: var(--fs-glass); border: 1px solid var(--fs-glass-border);
  border-top-color: var(--fs-glass-top); box-shadow: var(--fs-glass-shadow); border-radius: 22px; }
.shot { border-radius: 18px; overflow: hidden; border: 1px solid rgba(148,163,184,.22);
  box-shadow: 0 30px 80px rgba(0,0,0,.55), 0 0 50px rgba(34,211,238,.10); flex: none; }
.shot img { display: block; width: 100%%; }
.art { border-radius: 20px; overflow: hidden; margin: 0 auto;
  box-shadow: 0 30px 90px rgba(0,0,0,.55), 0 0 60px rgba(34,211,238,.10); }
.art img { display: block; width: 100%%; }
.chips { display: flex; flex-wrap: wrap; gap: 14px; justify-content: center; }
.chip { padding: 12px 22px; border-radius: 999px; font: 500 23px/1 %(font)s; color: #CBD5E1;
  border: 1px solid rgba(148,163,184,.28); background: rgba(255,255,255,.035); }
.footer { position: absolute; left: 120px; right: 120px; bottom: 44px; display: flex;
  justify-content: space-between; align-items: center; color: #64748B;
  font: 500 19px/1 %(font)s; }
.footer .wm { font-size: 26px; opacity: .85; }
.wm { justify-content: center; direction: ltr; }
.num { font-family: 'Space Grotesk', sans-serif; letter-spacing: .08em; }
.ltr { direction: ltr; unicode-bidi: isolate; }
"""

LAYOUT_CSS = """
.title-slide .page { align-items: center; justify-content: center; text-align: center; }
.title-slide .tag { margin-top: 34px; font: 600 28px/1 %(font)s; letter-spacing: %(spacing)s;
  text-transform: uppercase; color: #7DD3FC; }
.title-slide .rule { height: 2px; width: 960px; margin: 40px auto 0;
  background: linear-gradient(90deg, transparent, #22D3EE, #A78BFA, transparent); }
.title-slide .sub { margin-top: 40px; font: 500 36px/1.4 %(font)s; color: #E2E8F0;
  max-width: 1300px; text-wrap: balance; }
.title-slide .by { margin-top: 56px; font: 500 24px/1 %(font)s; color: #94A3B8;
  letter-spacing: .04em; }
.flow { display: flex; align-items: stretch; gap: 0; width: 100%%; margin-top: 6px; }
.step { flex: 1; padding: 28px 30px; text-align: center; position: relative; }
.step .h { font: 700 34px/1 %(display)s; color: #F1F5F9; }
.step .s { margin-top: 12px; font: 500 22px/1.3 %(font)s; color: #94A3B8; }
.arrow { width: 70px; display: flex; align-items: center; justify-content: center;
  color: #475569; font-size: 40px; }
.step.bad { border-color: rgba(248,113,113,.45); }
.step.bad .h { color: #FCA5A5; }
.flag { position: absolute; left: 50%%; transform: translateX(-50%%); bottom: -86px;
  white-space: nowrap; padding: 12px 22px; border-radius: 999px; color: #0B1220;
  font: 700 22px/1 %(font)s; background: linear-gradient(90deg, #22D3EE, #A78BFA);
  box-shadow: 0 0 30px rgba(34,211,238,.45); }
.flag::before { content: ""; position: absolute; left: 50%%; top: -26px; width: 2px; height: 26px;
  background: #22D3EE; }
.problem .body { flex-direction: column; align-items: stretch; gap: 0; justify-content: center; }
.problem .points { margin-top: 120px; }
.stats { display: flex; gap: 36px; justify-content: center; }
.stat { width: 440px; padding: 34px 30px 32px; text-align: center; }
.stat .v { font: 700 84px/1 'Space Grotesk', sans-serif; color: #F1F5F9; }
.stat .s { margin-top: 16px; font: 600 23px/1.3 %(font)s; letter-spacing: .06em; color: #7DD3FC; }
.data .body { flex-direction: column; justify-content: center; gap: 56px; }
.split .text { flex: 0 0 640px; }
.split .shot { flex: 1; }
.diagram .body { flex-direction: column; justify-content: center; gap: 38px; }
.cols { display: grid; grid-template-columns: repeat(3, 1fr); gap: 34px; width: 100%%; }
.col { padding: 40px 38px 42px; border-top: 4px solid var(--c); }
.col .h { font: 700 36px/1.15 %(display)s; color: var(--c); }
.col .icon { width: 64px; height: 64px; margin-bottom: 26px; color: var(--c);
  filter: drop-shadow(0 0 14px color-mix(in srgb, var(--c) 55%%, transparent)); }
.col .points { margin-top: 28px; gap: 22px; }
.col .points li { font-size: 27px; }
.col.big .points li { font-size: 32px; line-height: 1.4; }
[dir="rtl"] .icon.arrow { transform: scaleX(-1); }   /* forward is to the left */
.columns .body { flex-direction: column; justify-content: center; gap: 0; }
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 26px; width: 100%%; }
.kpi { padding: 30px 28px 32px; }
.kpi .lab { font: 600 19px/1.2 %(font)s; letter-spacing: .1em; text-transform: uppercase;
  color: #94A3B8; }
.kpi .v { font: 700 70px/1 %(display)s; color: #F1F5F9; margin: 20px 0 18px; }
.kpi .chip2 { display: inline-block; font: 500 20px/1.3 %(font)s; padding: 7px 14px;
  border-radius: 9px; color: var(--c); background: color-mix(in srgb, var(--c) 14%%, transparent); }
.kpislide .body { flex-direction: column; justify-content: center; gap: 0; }
.kpislide .line { margin-top: 44px; font-size: 27px; color: #94A3B8; }
.split2 .text { flex: 0 0 600px; }
.split2 .stack { flex: 1; position: relative; height: 640px; }
.split2 .stack .shot { position: absolute; width: 860px; }
.split2 .stack .a { inset-inline-start: 0; top: 0; }
.split2 .stack .b { inset-inline-end: 0; bottom: 0; }
.demo .body { gap: 80px; }
.demo .video { flex: 0 0 900px; position: relative; }
.demo .play { position: absolute; left: 50%%; top: 50%%; width: 130px; height: 130px;
  margin: -65px 0 0 -65px; border-radius: 50%%; background: rgba(7,11,20,.72);
  border: 2px solid rgba(34,211,238,.8); box-shadow: 0 0 40px rgba(34,211,238,.5);
  display: flex; align-items: center; justify-content: center; }
.demo .play::after { content: ""; margin-left: 10px; border-style: solid;
  border-width: 26px 0 26px 42px; border-color: transparent transparent transparent #E2E8F0; }
.demo .cap { margin-top: 22px; font: 600 26px/1 %(font)s; color: #94A3B8; text-align: center; }
.demo .links { flex: 1; display: flex; flex-direction: column; gap: 22px; }
.demo a { text-decoration: none; color: inherit; display: block; }
.link { display: flex !important; align-items: center; gap: 28px; padding: 18px 26px; }
.link img { width: 120px; height: 120px; flex: none; }
.link .k { font: 600 20px/1 %(font)s; letter-spacing: %(spacing)s; text-transform: uppercase;
  color: #7DD3FC; }
.link .u { margin-top: 14px; font: 600 28px/1.3 'Space Grotesk', sans-serif; color: #F1F5F9;
  direction: ltr; text-align: start; word-break: break-all; }
.thanks { font: 700 64px/1 %(display)s; text-align: center; margin-top: 8px; }
"""


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def points(items: list[str]) -> str:
    return '<ul class="points">' + "".join(f"<li>{esc(t)}</li>" for t in items) + "</ul>"


def header(s: dict, lang: str) -> str:
    return (f'<div class="kicker">{esc(s["kicker"][lang])}</div>'
            f'<div class="title">{esc(s["title"][lang])}</div>')


def body(s: dict, lang: str) -> tuple[str, str]:
    """The slide's content and its layout class."""
    t = s["layout"]
    if t == "title":
        return (f'{wordmark(170)}<div class="tag">{esc(s["tag"][lang])}</div>'
                f'<div class="rule"></div><div class="sub">{esc(s["sub"][lang])}</div>'
                f'<div class="by">{esc(s["by"][lang])}</div>', "title-slide")
    if t == "problem":
        st = s["steps"][lang]
        flow = (f'<div class="flow"><div class="glass step"><div class="h">{esc(st[0])}</div>'
                f'<div class="s">{esc(st[1])}</div><div class="flag">{esc(st[4])}</div></div>'
                f'<div class="arrow">{"←" if lang == "he" else "→"}</div>'
                f'<div class="glass step"><div class="h">{esc(st[2])}</div></div>'
                f'<div class="arrow">{"←" if lang == "he" else "→"}</div>'
                f'<div class="glass step bad"><div class="h">{esc(st[3])}</div></div></div>')
        return (header(s, lang) + f'<div class="body">{flow}{points(s["points"][lang])}</div>',
                "problem")
    if t == "data":
        stats = "".join(f'<div class="glass stat"><div class="v">{v}</div>'
                        f'<div class="s">{esc(label[lang])}</div></div>'
                        for v, label in s["stats"])
        chips = "".join(f'<span class="chip">{esc(c)}</span>' for c in s["chips"][lang])
        return (header(s, lang) + f'<div class="body"><div class="stats">{stats}</div>'
                f'<div class="chips">{chips}</div></div>', "data")
    if t == "split":
        foot = f'<div class="foot">{esc(s["foot"][lang])}</div>' if "foot" in s else ""
        return (header(s, lang) + f'<div class="body"><div class="text">'
                f'{points(s["points"][lang])}{foot}</div>'
                f'<div class="shot"><img src="{img(s["image"])}"></div></div>', "split")
    if t == "split2":
        a, b = s["images"]
        return (header(s, lang) + f'<div class="body"><div class="text">'
                f'{points(s["points"][lang])}<div class="foot">{esc(s["foot"][lang])}</div></div>'
                f'<div class="stack"><div class="shot a"><img src="{img(a)}"></div>'
                f'<div class="shot b"><img src="{img(b)}"></div></div></div>', "split2")
    if t == "diagram":
        extra = ""
        if "chips" in s:
            extra = ('<div class="chips">' + "".join(f'<span class="chip">{esc(c)}</span>'
                                                    for c in s["chips"][lang]) + "</div>")
        if "line" in s:
            extra = f'<div class="line">{esc(s["line"][lang])}</div>'
        return (header(s, lang) + f'<div class="body"><div class="art" style="width:'
                f'{s["width"]}px"><img src="{img(s["image"])}"></div>{extra}</div>', "diagram")
    if t == "columns":
        size = " big" if all(len(items["en"]) == 1 for _, _, items in s["columns"]) else ""
        icons = s.get("icons", [""] * len(s["columns"]))
        cols = "".join(f'<div class="glass col{size}" style="--c:{c}">'
                       + (f'<svg class="icon {icon}" viewBox="0 0 24 24" fill="none" '
                          f'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" '
                          f'stroke-linejoin="round">{ICONS[icon]}</svg>' if icon else "")
                       + f'<div class="h">{esc(h[lang])}</div>{points(items[lang])}</div>'
                       for (h, c, items), icon in zip(s["columns"], icons, strict=True))
        foot = f'<div class="foot">{esc(s["foot"][lang])}</div>' if "foot" in s else ""
        return (header(s, lang) + f'<div class="body"><div class="cols">{cols}</div>{foot}</div>',
                "columns")
    if t == "kpis":
        cells = "".join(f'<div class="glass kpi" style="--c:{c}"><div class="lab">'
                        f'{esc(label[lang])}</div><div class="v">{esc(v[lang])}</div>'
                        f'<div class="chip2">{esc(sub[lang])}</div></div>'
                        for label, v, sub, c in s["kpis"])
        return (header(s, lang) + f'<div class="body"><div class="kpis">{cells}</div>'
                f'<div class="line">{esc(s["line"][lang])}</div></div>', "kpislide")
    if t == "demo":
        urls = [url[lang] if isinstance(url, dict) else url for _, url in s["links"]]
        links = "".join(f'<a class="glass link" href="{url}"><img src="{qr(url)}"><div>'
                        f'<div class="k">{esc(k[lang])}</div>'
                        f'<div class="u">{esc(url.removeprefix("https://"))}</div></div></a>'
                        for (k, _), url in zip(s["links"], urls, strict=True))
        return (header(s, lang) + f'<div class="body"><a class="video" href="{VIDEO_URL[lang]}">'
                f'<div class="shot"><img src="{img(s["image"])}"></div><div class="play"></div>'
                f'<div class="cap">{esc(s["video"][lang])}</div></a>'
                f'<div class="links">{links}<div class="thanks grad">'
                f'{esc(s["thanks"][lang])}</div></div></div>', "demo")
    raise ValueError(t)


def deck(lang: str) -> str:
    """Every slide of one language, as one HTML document (a page each, for the PDF)."""
    font = "'Heebo', sans-serif" if lang == "he" else "Inter, sans-serif"
    display = "'Heebo', sans-serif" if lang == "he" else "'Space Grotesk', sans-serif"
    spacing = ".04em" if lang == "he" else ".26em"
    values = {"w": W, "h": H, "font": font, "display": display, "spacing": spacing}
    app_css = ui.STYLE.split("<style>", 1)[1].rsplit("</style>", 1)[0]
    pages = []
    for i, s in enumerate(SLIDES, 1):
        content, kind = body(s, lang)
        footer = "" if kind == "title-slide" else (
            f'<div class="footer">{wordmark(26)}<span class="num ltr">{i:02d} / '
            f'{len(SLIDES):02d}</span></div>')
        pages.append(f'<section class="slide {kind}"><div class="bg"><div class="glow g1">'
                     f'</div><div class="glow g2"></div><div class="glow g3"></div>'
                     f'<div class="grid"></div></div><div class="page">{content}</div>'
                     f"{footer}</section>")
    direction = ' dir="rtl" lang="he"' if lang == "he" else ' lang="en"'
    return (f'<!doctype html><html{direction}><head><meta charset="utf-8">'
            f'<link rel="stylesheet" href="{FONTS}"><style>{app_css}</style>'
            f"<style>{STYLE % values}{LAYOUT_CSS % values}"
            f"@page {{ size: {W}px {H}px; margin: 0; }}</style></head>"
            f'<body>{"".join(pages)}</body></html>')


def render(lang: str, keep_png: bool, videos: Path) -> None:
    pngs = ROOT / "runs" / "slides" / lang
    shutil.rmtree(pngs, ignore_errors=True)
    pngs.mkdir(parents=True)
    pdf = OUT / f"Foresight slides{SUFFIX[lang]}.pdf"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": W, "height": H})
        page.set_content(deck(lang), wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(500)
        for i, section in enumerate(page.locator("section.slide").all(), 1):
            section.screenshot(path=str(pngs / f"{i:02d}.png"))
        # where the demo slide's video picture is, and that picture (with its play button)
        demo = page.locator("section.demo")
        shot, top = demo.locator(".video .shot").bounding_box(), demo.bounding_box()["y"]
        box = {"x": shot["x"], "y": shot["y"] - top, "w": shot["width"], "h": shot["height"]}
        page.screenshot(path=str(pngs / "poster.png"), full_page=True,
                        clip={"x": shot["x"], "y": shot["y"], "width": shot["width"],
                              "height": shot["height"]})
        page.pdf(path=str(pdf), width=f"{W}px", height=f"{H}px", print_background=True,
                 prefer_css_page_size=True)
        browser.close()
    show = Presentation()
    show.slide_width, show.slide_height = Emu(12192000), Emu(6858000)   # 16:9
    scale = show.slide_width / W
    video = videos / f"Foresight demo{SUFFIX[lang]}.mp4"
    for i, s in enumerate(SLIDES, 1):
        slide = show.slides.add_slide(show.slide_layouts[6])   # blank
        slide.shapes.add_picture(str(pngs / f"{i:02d}.png"), 0, 0, show.slide_width,
                                 show.slide_height)
        if s["layout"] == "demo" and video.exists():
            # the demo video itself, over its picture: a click plays it in the slide
            slide.shapes.add_movie(str(video), Emu(int(box["x"] * scale)),
                                   Emu(int(box["y"] * scale)), Emu(int(box["w"] * scale)),
                                   Emu(int(box["h"] * scale)),
                                   poster_frame_image=str(pngs / "poster.png"),
                                   mime_type="video/mp4")
        slide.notes_slide.notes_text_frame.text = s["notes"][lang]
        if lang == "he":
            right_to_left(slide.notes_slide.notes_text_frame)
    show.save(str(OUT / f"Foresight slides{SUFFIX[lang]}.pptx"))
    if not keep_png:
        shutil.rmtree(pngs, ignore_errors=True)
    played = f"with {video.name} on slide 12" if video.exists() else "without the video"
    print(f"{lang}: {pdf.name} ({pdf.stat().st_size / 1e6:.1f} MB) and the .pptx, {played}")


def right_to_left(frame) -> None:
    """Hebrew notes as PowerPoint expects them: right-to-left paragraphs, aligned right, in
    Hebrew. Without this they read left to right, and English words and numbers in a sentence
    shuffled its parts."""
    for paragraph in frame.paragraphs:
        paragraph.alignment = PP_ALIGN.RIGHT
        paragraph._p.get_or_add_pPr().set("rtl", "1")
        for run in paragraph.runs:
            props = run._r.get_or_add_rPr()
            props.set("lang", "he-IL")
            props.set("altLang", "en-US")


def notes() -> None:
    lines = ["# Speaker notes", "",
             "What to say on each slide, about 30 to 40 seconds a slide (about 7 minutes "
             "without the demo video). Made by `scripts/make_slides.py`, from the same text as "
             "the slides.", ""]
    for i, s in enumerate(SLIDES, 1):
        name = s.get("kicker", {"en": "Title"})["en"]
        lines += [f"## {i}. {name}", "", s["notes"]["en"], "",
                  f'<div dir="rtl">{s["notes"]["he"]}</div>', ""]
    (OUT / "Speaker notes.md").write_bytes("\r\n".join(lines).encode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang", choices=["en", "he"], help="one language (default: both)")
    parser.add_argument("--png", action="store_true", help="keep runs/slides/<lang>/*.png")
    parser.add_argument("--videos", type=Path, default=Path.home() / "Videos",
                        help="where scripts/record_demo.py saved the demo videos (embedded in "
                             "the .pptx: Foresight demo.mp4, Foresight demo (Hebrew).mp4)")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for lang in [args.lang] if args.lang else ["en", "he"]:
        render(lang, args.png, args.videos)
    notes()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
