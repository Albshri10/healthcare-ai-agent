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

1. Start the project's PostgreSQL service in Ubuntu and use the existing project
   database configuration. The original local setup uses port 8766 from Windows.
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
- The browser keeps the conversation in memory for this page. The server keeps
  only pending agent sessions under single-use handles. Each handle expires
  after 15 minutes or on reset. The store holds at most 128 pending sessions
  in one process. New chat also discards late replies to an earlier request.
- Errors from the model or the database are shown in the chat. Missing actuals
  stay unavailable. The application contains no fallback dataset or scripted
  answers to the example questions.
- Arabic fonts are Noto Sans Arabic. See the [font license](../app/static/fonts/OFL.txt).
