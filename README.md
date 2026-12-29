# Agentic AI Healthcare Analytics and Decision Support System

Ask a question in Arabic or English about hospital inpatients or primary care staffing in Saudi Arabia. The assistant returns a chart, a table and the source behind the numbers. Follow up to see which groups changed most, what to review or how a different assumption would affect the result.

[Power BI dashboard](#power-bi-dashboard) · [View the report (PDF, 2 pages)](dashboard/healthcare-analytics-2024.pdf) · [Sample questions](#try-a-conversation) · [Run locally](#run-locally)

**What if the primary care workforce increased by 5%?** In 2024, the data show 41,199 staff at Ministry of Health primary health care centers. A 5% increase would bring that count to **43,259** after rounding, an additional **2,060** people. Each scenario starts from the original observation.

![Arabic chat comparing 41,199 recorded staff in 2024 with 43,259 under a hypothetical 5% increase](docs/images/workforce-what-if.webp)

## What changed in 2024?

The annual series in this example cover 2020–2024. Each row compares the same population across two years.

| Measure | 2023 | 2024 | Change in count | Annual change |
|:--|--:|--:|--:|--:|
| Staff at Ministry of Health primary health care centers | 45,084 | 41,199 | −3,885 | −8.62% |
| Inpatients across all health sectors in Saudi hospitals | 3,831,824 | 3,630,334 | −201,490 | −5.26% |

The two measures cover different settings. Dividing national hospital inpatients by staff at Ministry of Health primary care centers would give a misleading estimate of workload.

## Power BI dashboard

The [two-page report](dashboard/healthcare-analytics-2024.pdf) compares 2024 with 2023 and shows annual trends from 2020 to 2024. To save the PDF, open the report and select **Download raw file** above the preview.

### Hospital inpatients by sector

Private hospitals recorded **701,766 fewer inpatients** in 2024 than in 2023. Inpatient counts rose by 458,486 at Ministry of Health hospitals and by 41,790 at other government hospitals. The combined increase of 500,276 brought the net national decline to **201,490**.

![Hospital inpatients across Saudi Arabia from 2020 to 2024, with the annual change and a breakdown by health sector](dashboard/hospital-inpatients.png)

Referral records and lists of reporting hospitals for both years would help explain the shift. The sector totals alone cannot establish its cause.

### Primary care workforce by profession and nationality

Nurses were the largest group, with **16,136 of 41,199 staff** (39.17%). Across the six professional categories, 34,636 staff were Saudi nationals. Their share fell from 84.97% in 2023 to **84.07% in 2024**.

![Ministry of Health primary care workforce by profession and nationality, with staffing and Saudization trends from 2020 to 2024](dashboard/phc-workforce.png)

The year-over-year analysis shows 3,371 fewer nurses and 931 fewer allied health staff. Other occupations gained 417 staff in total. To investigate the decline, check which centers reported in both years and review hiring, departures and transfers. Assessing a staffing shortage also requires local workload data.

**Data sources** · `inpatients_total.csv` · `inpatients_by_sector.csv` · `workforce_detail.csv`

## Try a conversation

Start with the first question in either language. The follow-ups use the same measure and year.

| العربية | English |
|---:|:---|
| كم بلغ عدد العاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة عام 2024؟ | What was the staff count at Ministry of Health primary care centers in 2024? |
| وش سبب التغيّر؟ | What caused the change? |
| وش تنصح أراجع؟ | What should I review? |
| ماذا لو زاد العدد ٥٪؟ | What if it increased by 5%? |

## How the system works

- **Data preparation.** Python and pandas process nine CSV and Excel sources into 16 CSV files for analysis. Validation checks the schema, duplicate records and missing values. The pipeline preserves the raw files, separates counts from rates and stores years as rows.
- **SQL and analysis.** PostgreSQL stores the validated data. Python calculates the indicators, checks that groups add up to each total and supplies the same annual series to the chat and Power BI. The [Jupyter notebooks](notebooks/) also explore hospital activity, health graduates and the private workforce.
- **Language and calculations.** A local Qwen model interprets questions and writes conversational replies. The [agent](src/agent/) checks the requested population and year, asks for clarification when needed and selects a Python tool. Application code calculates and formats numerical answers from the validated data.
- **Visualization.** The [FastAPI application](app/) serves a bilingual interface with interactive charts, tables and scenario comparisons. The Power BI report runs locally. The repository includes a static PDF and two page images. The editable `.pbix` file stays outside version control.

### Observations, forecasts and scenarios

An **observation** comes from a recorded year. If a year is missing, the assistant reports it as unavailable. A **scenario** applies a percentage chosen by the user to a recorded count and leaves the historical series unchanged.

A **forecast** estimates one year beyond the latest observation. The [forecasting code](src/forecasting/) compares the last observed value, historical mean, simple exponential smoothing and linear regression. Each backtest trains on earlier years and predicts the next year. The 2020–2024 series provides only three test years, so the estimates are exploratory. Future accuracy remains unverified.

## Run locally

Use Windows PowerShell from the repository root. The development environment used Python 3.14.

### Check the chat without external services

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p "test_web_chat.py"
```

The chat tests substitute test inputs for both the database and the model.

### Start the live application

For a first run, [set up PostgreSQL and load the supplied data](docs/database-setup.md). If the project database is already populated, start its service and keep your existing connection settings.

Start LM Studio on `127.0.0.1:1234` with `qwen/qwen3.5-9b`. Then run the following command.

```powershell
.\.venv\Scripts\python.exe -B -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Open [the local chat](http://127.0.0.1:8000/). This single-user application runs locally and has no account system. Use aggregate questions only. Keep personal health information out of the chat.

## Verification

At commit `fd3bb78`, **227 tests passed** with analytics integration enabled, including **76 web chat tests**. Four live checks in Arabic and English also confirmed that each scenario used the correct SQL baseline and produced the expected result. To repeat the scenario checks with PostgreSQL and LM Studio running, use a second PowerShell window in the repository root.

```powershell
.\.venv\Scripts\python.exe -I -B .\scripts\check_chat_coverage.py --what-if
```

See the [web chat guide](docs/web-chat.md) for setup details, sample conversations and live checks. The [project documentation](docs/) covers the analytics and forecasting methods.
