# Lab data pipeline

A Python and PostgreSQL pipeline that takes raw water-test results from instruments to a compliance and
turnaround report. It checks each result, sets problems aside with a reason, and keeps a record of
what was decided and why.

The full [roadmap](docs/roadmap.md) covers three steps from sample intake to final report: metals and nitrate in drinking water in detail, with upstream quoting/sampling and organics outlined.

**Start here:** [walkthrough notebook](notebooks/01_v1_walkthrough.ipynb) ·
[design decisions](docs/decisions.md) · [architecture](docs/architecture.md) ·
[glossary](docs/glossary.md) for non-chemists

## Following one result

Sample `BC-DW-0008` is a rush drinking-water sample from the project's synthetic data. Its lead result
is **less than 0.010 mg/L**. The Health Canada limit is **0.005 mg/L**. Is the water within the limit?

| Question | What the pipeline finds | Where |
|---|---|---|
| Can the result be read? | Yes. The sample ID, number and unit are valid. Rows that fail go to a quarantine queue with a reason. | [`ingest.py`](src/labpipe/pipeline/ingest.py) |
| Was the batch in control? | Yes. Lead's blank, control sample and the calibration checks around this sample all passed. | [`batch_qc.py`](src/labpipe/analysis/batch_qc.py) |
| Which limit applies? | The drinking-water limit. A river sample wouldn't be compared with it. | [`guidelines.py`](src/labpipe/pipeline/guidelines.py) |
| Could the test see low enough? | **No.** The sample was diluted 20 times, so the test could only detect lead above 0.010, twice the limit. | [Decision 3](docs/decisions.md#3-three-valued-guideline-compliance-true--false--null-for-elevated-lors) |
| How is it reported? | As **inconclusive**, not as a pass. It gets a warning, and the report counts it separately. | [SQL views](db/schema.sql) |
| Was it on time? | Yes: 16 hours, against a 24-hour target. | [SQL views](db/schema.sql) |

The answer is "we can't tell from this test", and the report says so.

## What it covers

| What the pipeline does | How |
|---|---|
| Cleans and stores results in layers | Raw, validated and reporting layers in PostgreSQL, with rules enforced by the database |
| Shows data quality and limitations | Inconclusive results, missing quality checks and quarantined rows are all visible in the report |
| Produces reports for decisions | SQL views for compliance, data problems, turnaround time and reruns, plus a generated report |
| Protects privacy | The compliance table hides groups with fewer than five results. No personal or clinical data is used |
| Tests itself on every change | 50 automated tests, including missing IDs, wrong units, duplicates and failed quality checks |

## Where it stands

- **Working:** the full path from raw rows to report, on synthetic data with deliberate errors. A
  failed quality check holds only the results it affects ([decision 8](docs/decisions.md#8-a-failed-qc-check-holds-only-the-results-it-affects)).
- **Next:** let a reviewer rerun or release held results, with a record of who, when and why. Then
  load a real BC water-quality download.
- **Known gaps:** loading the same data twice doubles the results, and a result of `NaN` or `Infinity`
  stops the whole load. Both are on the list to fix.
- **Not covered:** patient data, a commercial lab information system, or a Power BI dashboard.

The [roadmap](docs/roadmap.md) has the full plan.

## About this project

This project is about the pipeline itself: the system between a lab's raw results and the people
who use them. It applies the same checks to every result, holds back what fails, and records why,
so the analysis that follows starts from data whose limits are known. I build it with a
[team](https://github.com/xqzr2000#who-we-are) of agents: Claude, Codex and Antigravity.

### Sources

The test results are synthetic, with errors added on purpose. The limits and methods behind them
are published:

- **Drinking-water limits:** Health Canada, [Guidelines for Canadian Drinking Water Quality](https://www.canada.ca/en/health-canada/services/environmental-workplace-health/reports-publications/water-quality/guidelines-canadian-drinking-water-quality-summary-table.html), December 2025
- **Test methods:** US EPA [200.8](https://www.epa.gov/homeland-security-research/epa-method-2008-determination-trace-elements-waters-and-wastes) (arsenic, lead, manganese), [200.7](https://www.epa.gov/sites/default/files/2015-08/documents/method_200-7_rev_4-4_1994.pdf) (copper, iron) and [300.0](https://www.epa.gov/sites/default/files/2015-08/documents/method_300-0_rev_2-1_1993.pdf) (nitrate)
- **Planned, real BC data:** [results from the province's Environmental Monitoring Data System](https://catalogue.data.gov.bc.ca/dataset/bc-environmental-monitoring-data-system-results), under the [Open Government Licence – British Columbia](https://www2.gov.bc.ca/gov/content?id=A519A56BC2BF44E4A008B33FCF527F61)

Nothing here is proprietary or confidential.

## Getting started

**Codespaces:** open the repo in a Codespace. The devcontainer starts Python and Postgres,
installs dependencies with uv and loads `db/schema.sql`. Then:

```bash
uv run pytest
```

**Locally:** install [uv](https://docs.astral.sh/uv/), then:

```bash
uv sync --all-groups
docker compose -f .devcontainer/docker-compose.yml up -d db
DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run pytest -v
DATABASE_URL=postgresql://lab:lab@localhost:5432/lab uv run python -m labpipe.report.cli --reset-schema
```

**BC data (in progress):** `--bc-ems-csv` loads a CSV laid out like the made-up
[sample file](tests/fixtures/bc_ems_sample.csv). It can't read the province's own downloads yet,
because their dates and column names differ.
