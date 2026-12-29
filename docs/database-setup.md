# Set up PostgreSQL for a first run

**Skip this guide if the application already connects to a populated project database.**
The [offline chat tests](../README.md#check-the-chat-without-external-services) also work without PostgreSQL.

Start with a running local PostgreSQL server (tested with version 16) and the Python environment from [Run locally](../README.md#run-locally). Run PowerShell commands from the repository root. LM Studio can stay off during setup.

## 1. Create an empty database

Open the PostgreSQL shell as a local administrator. For example, if PostgreSQL is installed on Windows and `psql` is on your PATH, run this command in PowerShell.

```powershell
psql -X -h 127.0.0.1 -p 5432 -U postgres -d postgres
```

In `psql`, run these commands one at a time. The password prompt is for the new application role. Stop if either name is already in use.

```text
CREATE ROLE healthcare_local_app LOGIN;
\password healthcare_local_app
CREATE DATABASE healthcare_local OWNER healthcare_local_app;
\q
```

## 2. Configure the connection

Create `.env` beside `README.md` in a text editor. Fill in the password locally. Git ignores this file. Keep it private.

```dotenv
DB_HOST=127.0.0.1
DB_PORT=5432
DB_NAME=healthcare_local
DB_USER=healthcare_local_app
DB_PASSWORD=
```

Use the port reachable from Python. For example, use `8766` only if your setup forwards that port to PostgreSQL. Existing environment variables take precedence over `.env`.

## 3. Create the tables once

This block checks the database and role, then runs the numbered [SQL files](../sql/) in one transaction. If `core` already exists, it stops. Leave existing schemas intact.

```powershell
.\.venv\Scripts\python.exe -B -c @'
from pathlib import Path
from src.ingestion.db_connection import get_connection

files = sorted(Path('sql').glob('[0-9][0-9][0-9]_*.sql'))
if [p.name[:3] for p in files] != [f'{n:03d}' for n in range(1, 26)]:
    raise SystemExit('Expected SQL files 001 through 025. Check your project copy.')

conn = get_connection()
try:
    cur = conn.cursor()
    cur.execute('SELECT current_database(), current_user')
    if tuple(cur.fetchone()) != ('healthcare_local', 'healthcare_local_app'):
        raise SystemExit('Check the database and role before continuing.')
    cur.execute('CREATE SCHEMA core')
    for path in files:
        cur.execute(path.read_text(encoding='utf-8-sig'))
    conn.commit()
finally:
    conn.close()
print('SQL files applied:', len(files))
'@
```

## 4. Load the supplied data

Continue only after the previous step prints `SQL files applied: 25`. Keep the same connection settings. The [ingestion pipeline](../src/ingestion/run_ingestion.py) validates the CSV files in [data/processed](../data/processed/) before loading the tables. You can leave the raw files and notebooks untouched.

```powershell
.\.venv\Scripts\python.exe -B -m src.ingestion.run_ingestion
```

## 5. Verify the installation

After `Ingestion completed successfully.`, run the test suite with PostgreSQL integration enabled.

```powershell
& {
    $previous = $env:RUN_ANALYTICS_INTEGRATION
    try {
        $env:RUN_ANALYTICS_INTEGRATION = "1"
        .\.venv\Scripts\python.exe -B -m unittest discover -s tests
    }
    finally {
        $env:RUN_ANALYTICS_INTEGRATION = $previous
    }
}
```

When the suite reports `OK`, [start the live application](../README.md#start-the-live-application). For the bundled 2024 data, the [first sample question](../README.md#try-a-conversation) should return **41,199** staff at Ministry of Health primary care centers.
