# Local web chat

**Agentic AI Healthcare Analytics and Decision Support System**

Run the chat from the repository root in Windows PowerShell. The Python environment
uses the project's FastAPI and Uvicorn dependencies. The interface, icons and
Arabic fonts are served locally. The browser needs no Node.js installation.

## Offline checks

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p "test_web_chat.py" -v
```

These tests exercise the ASGI application, the bilingual parser, session handling,
KPI calculations and forecasting. They replace the LM Studio HTTP connection and
the SQL loader with test inputs. They need neither service.

## Start a live conversation

1. Start PostgreSQL. On a new installation, [create and populate the project
   database](database-setup.md). If the database is ready, keep the existing
   settings. The original Ubuntu setup uses port 8766 from Windows.
2. In LM Studio, start the local server on port 1234 with `qwen/qwen3.5-9b`.
3. Run the following command and open [the chat](http://127.0.0.1:8000/) in a
   browser. Use the served page so the interface and API share the same origin.

```powershell
.\.venv\Scripts\python.exe -B -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Press Ctrl+C in the terminal to stop. Keep the application bound to the local
machine. It is a single-user development application without user accounts.
Enter aggregate questions only and keep personal health information out of chat.

## Verify the live path

With SQL and LM Studio running, use this read-only check from the project root.
It calls the chat handler directly and does not require Uvicorn.

```powershell
.\.venv\Scripts\python.exe -I -B .\scripts\check_chat_coverage.py
```

Read the two generated descriptions to check the scope and language. The
automated checks use the most recent recorded inpatient year to verify the
observed count, an unavailable observation for the following year, and a
separately labeled forecast for that same year. The checks assess how the
application reports a forecast. They do not measure its future accuracy.

To check a workforce change, a definition and a follow-up about possible
reasons, use the same script with the change option.

~~~powershell
.\.venv\Scripts\python.exe -I -B .\scripts\check_chat_coverage.py --change
~~~

### Choosing what to review

Open an observed workforce or inpatient result and choose **وش تنصح أراجع؟**
or **What should I review?**. You can also ask after a definition or a change
explanation. A fresh chat or a forecast requires an observed result first.

For a card ending in year Y, the assistant reads the same measure again and
compares Y with Y−1, then Y−1 with Y−2. It distinguishes a continuation, a
reversal and movement after a flat year. A gap or zero baseline in the earlier
pair means persistence is unknown. An unchanged total may hide offsetting
changes. A missing or undefined latest comparison cannot produce a review.

The suggested starting point is the occupation or sector with the largest
change in count in the direction of the latest total change. Ties are kept.
The review prioritizes records to check. Counts alone cannot establish a
cause, staffing shortage, quality of care or need for a capacity change.
Local demand and capacity records would be needed to support those decisions.
There is no clinical risk score or automatic action.

The local handler uses the single-use observation reference and one fresh
data load. The model cannot select this route or provide its numbers.
To check both measures using the local SQL and LM Studio services, run

~~~powershell
.\.venv\Scripts\python.exe -I -B .\scripts\check_chat_coverage.py --review
~~~

This smoke test expects three consecutive observations for each measure
and nonzero baselines. Missing years and zero baselines are covered offline.

### Explaining annual changes

Select **التغيّر السنوي للكوادر**, ask **وش يعني العدد الفعلي؟**, then ask
**طيب ليه انخفض عدد العاملين؟ وش الأسباب المحتملة؟**. An English example
is **What caused the decline?**. The agent uses the last observed metric and
the year shown on its card. A label definition preserves that reference.
The next turn reads the data again, so a correction in SQL can change the
answer. The actual direction comes from the records even if the question
assumes a decline. The response distinguishes arithmetic changes from
hypotheses that require other records to verify.

For staffing the components are mutually exclusive occupations, combining
both nationalities once. For national inpatients they are the three sectors.
The annual numbers and the components use the same validated data for both
years. Each year's components must add up to the corresponding annual total.
If the previous observation is absent or zero, the usual annual-change
limitation applies. A forecast cannot supply an observed reference.

The application handles these short follow-ups locally. Only recognized
wording can reuse a previous scope. Neither the figures nor the hypotheses
are generated by Qwen. The chat handler returns the explanation as text
with the sources, without repeating the chart.

Try **السلام عليكم** then **من أنت؟** and **وش تسوي؟**. They should elicit a
greeting, a brief introduction and a description of supported tasks. Check for
**صاغه Qwen** or **Written by Qwen** on generated replies. A standalone greeting
can also receive a local courtesy reply if the model is unavailable or its
output fails validation. This reply has no generation label.

Ask **كم واحد كان يشتغل بمراكز الرعاية الصحية الأولية سنة 2024؟** and wait
for the agent to ask about Ministry of Health coverage. Reply **إيه بس أقصد
2023**. With the reference data, the workforce count is 45,084 for 2023. Check
that the last year of the chart and table is 2023 and that the source is
`workforce_detail.csv`. Use **New chat** and enter **yes** alone. The old
question should no longer be available.

For an English comparison, try **Compare the actual count of inpatients in
Saudi hospitals in 2024 with the forecast for 2025.** A forecast can only
follow the latest observed year for that metric. If more observations have
been loaded, use the latest observed year and the year after it.

### Trying a percentage change

Start with an actual count or annual change. Choose **ماذا لو زاد العدد؟**
or **What if it decreased?** and edit the selected percentage before sending.
You can also type **لو نقص ٢٫٥٪؟** or **What if it rose by 5%?** after a
definition, an explanation or a review of the same observation.

For a standalone scenario, name the population and baseline year before the
percentage. For example, ask **لو زاد عدد العاملين بمراكز الرعاية الأولية
التابعة لوزارة الصحة عام 2024 بنسبة 5%؟** or **What if the inpatient count
across Saudi hospitals in 2024 fell by 10%?**. The year must have an observed
count. A missing year, forecast or unconfirmed scope cannot supply a baseline.

Each calculation reads the original metric and year again. A second scenario
starts from that observation even if another scenario was displayed more
recently. The app stores only the observation reference. The percentage and
hypothetical count stay out of the historical series and the forecast model.

The local parser accepts one direction and an unsigned percentage with up to
four whole digits and two decimal places. A decrease cannot exceed 100%.
The agent scales the count, rounds the result once to the nearest whole number
with ties rounded up, then subtracts the actual count to show the difference.
For example, a 5% increase on 41,199 gives 43,259, a difference of 2,060.
The two bars use a shared zero baseline. The API returns the assumption in
hundredths of a percent as signed `scenario.basis_points` and keeps `report` empty.

With SQL and LM Studio running, verify both series against the latest available
year for each, including two successive assumptions on each observation.

~~~powershell
.\.venv\Scripts\python.exe -I -B .\scripts\check_chat_coverage.py --what-if
~~~

## Behavior and scope

- The browser posts typed questions, suggested questions and follow-ups to
  `/api/chat`. The lightbulb inserts an editable prompt. Switching the interface
  language preserves the original messages. A new question determines its own
  answer language.
- For conversation, Qwen receives the current message and a short description
  of the assistant's scope. It receives no previous turns or KPI tables. The
  application accepts only a short reply in the requested language, with a
  recognized conversation type, no digits and no data tools. These checks
  cannot verify every statement in a generated explanation.
- A greeting before an analytical question gets a short greeting back and the
  rest of the request follows the normal analysis route. The agent checks
  scope, chooses tools and formats the validated result. A greeting or help
  request on its own leaves a pending question open. A confirmation or year
  can still complete it locally.
- The API sets `generated` to true when the model wrote the conversational
  reply. A populated `model` field with `generated` false means the model
  interpreted an analytical request and the application formatted the answer.
- Check the scope as well as the generation label. Compare the same measure
  across consecutive years or its latest observation with the next year's
  forecast. The assistant can explain why a comparison between hospitals or
  between inpatients and staff is unavailable. These scope explanations are
  local and do not load data. If a model draft makes a recognized unsupported
  claim, the assistant asks for one new draft and checks it again. If that
  draft fails, a local description appears without a model credit.
- Ask **وش يعني الفعلي؟** or **What is the difference between actual and forecast?**
  to explain the two labels. These definitions need no model or SQL call and
  preserve pending confirmations. The browser can illustrate them with matching
  values from the preceding card. An unrelated question or a new chat clears
  this reference. The browser never sends card values back to the agent.
- The application loads primary data on demand, at most once per turn. An
  unresolved question does not read SQL. The answer and chart share the same
  validated annual tables. Historical charts end at the requested year.
  Estimates have a separate label and a dashed line.
- The two measures cover hospital inpatients across Saudi Arabia and staff at
  Ministry of Health primary care centers. Their populations differ. A ratio
  between them cannot measure staff workload.
- The browser keeps the conversation in memory for this page. The server stores
  a pending clarification under a single-use `context` handle or one observed
  metric and year under a separate single-use `reference` handle. It stores no
  previous question text, answers or tables. A reference cannot confirm a
  scope. Handles expire after 15 minutes or on reset. The store holds at most
  128 sessions in one process. New chat also discards late replies to an
  earlier request.
- Errors from the model or the database are shown in the chat. Missing actuals
  stay unavailable. The application contains no fallback dataset or scripted
  answers to the example questions.
- Arabic fonts are Noto Sans Arabic. See the [font license](../app/static/fonts/OFL.txt).
