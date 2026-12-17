# Bilingual healthcare analytics agent

Ask a question in Arabic or English about an annual count, its year-over-year change, or a one-year forecast. The local language model extracts the request. Python checks the scope and dates, selects the tools, and builds the answer from their results.

## Run the local chat

From the repository root, activate the project virtual environment with its dependencies installed. Start PostgreSQL with the project data loaded and the existing database settings in place. In LM Studio, start the local server on `127.0.0.1:1234` with model identifier `qwen/qwen3.5-9b`.

```powershell
python -I -B .\scripts\check_agent_conversation.py --chat
```

Try this exchange using the 2020–2024 reference data.

> **User** · كم عدد المنومين بمستشفيات المملكة؟
>
> **Agent** · ما السنة المطلوبة؟
>
> **User** · ٢٠٢٤
>
> **Agent** · بلغ عدد المنوّمين في مستشفيات المملكة بجميع القطاعات الصحية 3,630,334 عام 2024.
>
> البيانات من inpatients_total.csv

Then ask “Compare actual Saudi hospital inpatients in 2024 to the next year's estimate.” The exploratory estimate for 2025 is about **3,482,651**, or **4.07% below** the 2024 observation. Asking for the **actual** 2025 count on the same data returns `unavailable`.

Use `/reset` to clear a pending question and `/quit` to exit. A session can collect a missing year or confirm one proposed scope. A new question replaces the pending request. Once the agent answers, ask the next question in full.

## Supported measures

| Target | Population counted | Processed source |
| --- | --- | --- |
| `total_inpatients` | Inpatients in Saudi hospitals across all health sectors | `inpatients_total.csv` |
| `total_workforce` | Staff at Ministry of Health (MoH) primary healthcare centers | `workforce_detail.csv` |

The two populations cover different facilities. Dividing these counts would give a misleading workload ratio. Neither series establishes why the other changed. Hospital discharges, admission rates and private-sector staffing are outside this annual agent's scope.

## How a question reaches the tools

The [parser](../src/agent/intent_parser.py) sends one question and classification instructions to the local `POST /api/v1/chat` endpoint. It requests reasoning off, disables storage for the request and supplies no integrations. KPI tables, credentials and previous turns stay out of the model request.

The parser checks the JSON structure, allowed field values, scope cues and explicit years. An incomplete request stops before data access. For example, “Predict the staffing level of primary healthcare centers for 2029” leaves the employer unspecified. The agent keeps 2029 and asks whether the user means MoH centers. A short confirmation resumes the request without another model call.

| Intent | Meaning of `year` | Tool sequence on success |
| --- | --- | --- |
| `actual` | Requested observation | `get_actual` |
| `year_over_year` | Later of two consecutive observations | `get_year_over_year` |
| `forecast` | Requested forecast year | `get_forecast` |
| `compare_next_year` | Observed baseline year | `get_actual` → `get_forecast` → `compare_actual_to_forecast` |

The [decision loop](../src/agent/decision_loop.py) records up to three tool calls. A comparison proceeds only if the baseline is the latest observation for that target. The tools reuse the same data load and check the target, years, unit, scope and sources before comparing. A zero baseline leaves the percentage undefined.

The [forecasting engine](forecasting.md) uses the year after each series ends. No simulated date is needed. With observations through 2024, the eligible year is 2025. If observations later extend through 2026, the eligible year becomes 2027. Model selection can still abstain. The reference run used three historical test years, and future accuracy remains unverified.

| Outcome | What the user receives |
| --- | --- |
| `observed`, `forecasted`, `compared` | A count, change, exploratory estimate or comparison with source information. |
| `needs_clarification` | A request for missing information or an explanation of the supported scope. |
| `unavailable` | An explanation of a missing observation, undefined change or year outside the forecast horizon. |
| `abstained` | The reason the engine withheld an estimate. A verified baseline can still be shown. |
| `unsupported` | The structured request used an unsupported operation or target. |
| `error` | A message about a service, input or validation failure without raw exception details. |

## Inspect a result in Python

Create one [session](../src/agent/conversation.py) per chat. The [answer builder](../src/agent/answer_builder.py) can render the same completed result in a second language without repeating inference or data access.

```python
from src.agent.answer_builder import format_answer
from src.agent.conversation import AgentSession

session = AgentSession()
question = "Compare the 2025 staffing forecast for MoH primary care centers with the 2024 actual."
answer = session.ask(question)
result = answer.turn.result
print(answer.text)
print(result.status, [step.tool for step in result.trace])
if result.status == "compared":
    print(format_answer(question, answer.turn, language="ar"))
```

## Verify the behavior

Run these checks from the repository root. The live checks use the 2020–2024 release as a reference. When data changes, review the expected values in the live checks separately from the fixed test snapshot.

| PowerShell command | Required services | Coverage |
| --- | --- | --- |
| `python -I -B .\scripts\check_agent_conversation.py --offline` | None | Answer formatting, follow-ups and session isolation |
| `python -I -B .\scripts\check_agent_questions.py` | LM Studio | 48 questions against fixed KPI tables, including routing and data integrity |
| `python -I -B .\scripts\check_live_agent.py` | LM Studio and PostgreSQL | 12 questions covering database reads, tool routes and values |
| `python -I -B .\scripts\check_agent_answers.py` | LM Studio and PostgreSQL | 7 questions rendered in both languages |
| `python -I -B .\scripts\check_agent_conversation.py` | LM Studio and PostgreSQL | 4 conversations with short replies |
| `python -I -B .\scripts\check_agent_conversation.py --wording` | LM Studio and PostgreSQL | 7 cases covering phrasing, spelling and scope |

**Reading the 48-question check.** In the reference run, 47 raw model responses matched exactly. In `SCOPE-AR02`, the model assumed MoH employment. Validation removed that assumption, preserved 2029 and requested clarification without calling a tool. All 48 checked requests and agent outcomes matched. The script still flags the raw mismatch for review and returns exit code `1`. These results describe this question set only.
