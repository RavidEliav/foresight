# Speaker notes

What to say on each slide, about 30 to 40 seconds a slide (about 7 minutes without the demo video). Made by `scripts/make_slides.py`, from the same text as the slides.

## 1. Title

Hi, I'm Ravid Eliav. This is Foresight: a multi-agent AI system that helps a chip fab find failing production runs early, and explains why they fail. In the next few minutes I'll show the problem, how Foresight works, and what it achieved on real fab data.

<div dir="rtl">היי, אני רביד אליאב. זה Foresight: מערכת בינה מלאכותית מרובת סוכנים שעוזרת למפעל שבבים לזהות מוקדם ריצות ייצור שנכשלות, ולהסביר למה. בדקות הקרובות אציג את הבעיה, איך Foresight עובד, ומה הוא השיג על נתונים אמיתיים ממפעל.</div>

## 2. The business problem

In a fab, a failing run is usually discovered only at the final test. By then the wafers have already used hours of tool time and material. Each run logs hundreds of sensor signals, so finding the cause by hand is slow. What engineers need is an early warning: which runs are at risk, and which sensors explain it.

<div dir="rtl">במפעל שבבים, ריצה כושלת מתגלה בדרך כלל רק בבדיקה הסופית. עד אז הפרוסות כבר צרכו שעות של זמן מכונה וחומר. כל ריצה רושמת מאות אותות חיישנים, ולכן איתור הסיבה באופן ידני הוא איטי. מה שמהנדסים צריכים זו התרעה מוקדמת: אילו ריצות בסיכון, ואילו חיישנים מסבירים את זה.</div>

## 3. The data

The data is SECOM, a public data set from a real semiconductor line: 1,567 runs, 590 sensor signals each, and only 104 failures, 6.6 percent. It's hard: the sensors have no names, values are missing, many sensors never change, and there are very few failures to learn from. The runs are in time order, so I test on the most recent period, like a real line would.

<div dir="rtl">הנתונים הם SECOM, מאגר ציבורי מקו ייצור אמיתי של שבבים: 1,567 ריצות, 590 אותות חיישנים בכל אחת, ורק 104 כישלונות, 6.6 אחוז. זה מאגר קשה: לחיישנים אין שמות, יש ערכים חסרים, הרבה חיישנים לא משתנים בכלל, ויש מעט מאוד כישלונות ללמוד מהם. הריצות מסודרות לפי זמן, ולכן אני בודק על התקופה האחרונה, כמו בקו אמיתי.</div>

## 4. The solution

Foresight turns that raw sensor data into answers. With one click it checks the data, ranks the riskiest runs, flags anomalies, and writes an engineering report where every claim cites its evidence. You can then ask it questions in plain English. A full analysis takes about two and a half minutes and costs less than a cent.

<div dir="rtl">Foresight הופך את נתוני החיישנים הגולמיים לתשובות. בלחיצה אחת הוא בודק את הנתונים, מדרג את הריצות המסוכנות, מסמן חריגות, וכותב דוח הנדסי שבו כל טענה מפנה לראיה שלה. אחר כך אפשר לשאול אותו שאלות בשפה פשוטה. ניתוח מלא לוקח כשתיים וחצי דקות ועולה פחות מסנט.</div>

## 5. Architecture

Under the hood, a CrewAI Flow runs the analysis with OpenAI's gpt-4o-mini. The app is built with Streamlit and works on a phone too. Results and the search index live in Supabase Postgres with pgvector. It's deployed on Railway with separate dev and main environments, and every change passes CI, browser tests, and tests against the live app after each deploy.

<div dir="rtl">מאחורי הקלעים, CrewAI Flow מריץ את הניתוח עם gpt-4o-mini של OpenAI. האפליקציה בנויה ב-Streamlit ועובדת גם בטלפון. התוצאות ואינדקס החיפוש נשמרים ב-Supabase Postgres עם pgvector. המערכת פרוסה ב-Railway עם סביבות dev ו-main נפרדות, וכל שינוי עובר CI, בדיקות דפדפן, ובדיקות מול האפליקציה החיה אחרי כל פריסה.</div>

## 6. Workflow

The analysis runs in five stages with four AI agents: a data analyst, a data scientist, an investigator and a report writer. One rule shapes the design: Python computes every number, and the agents only interpret them, through read-only tools. Between the stages, automatic checks decide whether the work can move on.

<div dir="rtl">הניתוח רץ בחמישה שלבים עם ארבעה סוכני בינה מלאכותית: אנליסט נתונים, מדען נתונים, חוקר וכותב דוחות. כלל אחד מעצב את כל המערכת: פייתון מחשב את כל המספרים, והסוכנים רק מפרשים אותם, דרך כלים לקריאה בלבד. בין השלבים, בדיקות אוטומטיות מחליטות אם אפשר להמשיך.</div>

## 7. Trust by design

Trust was a design goal from day one. A Data Contract checks every column before any AI sees the data. After the report is written, 26 automatic checks reject any report that invents a number, a sensor or a cause. And every finding cites the evidence behind it, so an engineer can verify it in seconds.

<div dir="rtl">אמינות הייתה מטרה מהיום הראשון. חוזה נתונים בודק כל עמודה לפני שבינה מלאכותית רואה את הנתונים. אחרי שהדוח נכתב, 26 בדיקות אוטומטיות דוחות כל דוח שממציא מספר, חיישן או סיבה. וכל ממצא מפנה לראיה שמאחוריו, כך שמהנדס יכול לאמת אותו תוך שניות.</div>

## 8. Data insights

First, Python cleans the data: sensors that are more than half empty, or never change, are dropped. The data analyst agent then explores the sensors and ranks the ones that differ most between failing and passing runs. These rankings feed both the model and the investigation, and an engineer sees them directly in the app.

<div dir="rtl">קודם, פייתון מנקה את הנתונים: חיישנים שריקים ביותר ממחצית, או שלא משתנים, מוסרים. אחר כך סוכן אנליסט הנתונים חוקר את החיישנים ומדרג את אלה השונים ביותר בין ריצות שנכשלו לריצות שעברו. הדירוגים האלה מזינים גם את המודל וגם את החקירה, ומהנדס רואה אותם ישירות באפליקציה.</div>

## 9. Model results

Here are the results on the most recent period. The model ranks every run by risk, and alarms go only to the riskiest ten percent, a load a real line can handle. Those 40 alarms caught 5 of the 24 failing runs: 12.5 percent precision, twice the base fail rate. It's an honest result on a hard data set: a real lift, not magic. And the report passed all 26 of its checks.

<div dir="rtl">אלה התוצאות על התקופה האחרונה. המודל מדרג כל ריצה לפי סיכון, וההתראות ניתנות רק ל-10 האחוזים המסוכנים ביותר, עומס שקו אמיתי יכול לעמוד בו. 40 ההתראות האלה תפסו 5 מתוך 24 הריצות שנכשלו: דיוק של 12.5 אחוז, פי שניים משיעור הכישלון הבסיסי. זו תוצאה כנה על מאגר קשה: שיפור אמיתי, לא קסם. והדוח עבר את כל 26 הבדיקות שלו.</div>

## 10. Investigation and Ask

The investigator agent flags unusual runs, maps runs with similar sensor profiles, and tests hypotheses about the causes. Then you can simply ask. Ask Foresight answers from the analysis's own reports and data, using retrieval, and shows its sources. On 28 test questions it found the right source first 86 percent of the time, and it refused every out-of-scope question.

<div dir="rtl">סוכן החוקר מסמן ריצות חריגות, ממפה ריצות עם פרופיל חיישנים דומה, ובודק השערות לגבי הסיבות. ואז פשוט שואלים. Ask Foresight עונה מתוך הדוחות והנתונים של הניתוח עצמו, בעזרת שליפה, ומציג את המקורות. ב-28 שאלות מבחן הוא מצא את המקור הנכון ראשון ב-86 אחוז מהמקרים, וסירב לכל שאלה שמחוץ לתחום.</div>

## 11. Limitations, ethics, next steps

Some honest limits: the sensors have no names, so causes stay statistical; with so few failures the confidence intervals are wide; and the wafer view is a simulation. Ethically, Foresight supports decisions, it doesn't make them, and every claim is cited and checked. Next, I'd like to try real fab data with named sensors, add voice, and expose Foresight's tools as an MCP server.

<div dir="rtl">כמה מגבלות כנות: לחיישנים אין שמות, ולכן הסיבות נשארות סטטיסטיות; עם כל כך מעט כישלונות, רווחי הסמך רחבים; ותצוגת הפרוסה היא הדמיה. מבחינה אתית, Foresight תומך בהחלטות, הוא לא מקבל אותן, וכל טענה מגיעה עם מקור ונבדקת. בהמשך אני רוצה לנסות נתוני מפעל אמיתיים עם חיישנים מזוהים, להוסיף שאלות בקול, ולחשוף את הכלים של Foresight כשרת MCP.</div>

## 12. Demo

Now let's see it in action. [Play the demo video.] The app is live at foresight-ai.up.railway.app, the code is on GitHub and the video is on YouTube: scan the codes to try it yourself. Thank you, I'm happy to take questions.

<div dir="rtl">עכשיו בואו נראה את זה בפעולה. [מפעילים את סרטון ההדגמה.] האפליקציה זמינה ב-foresight-ai.up.railway.app, הקוד נמצא ב-GitHub והסרטון ב-YouTube: אפשר לסרוק את הקודים ולנסות בעצמכם. תודה, אשמח לשאלות.</div>
