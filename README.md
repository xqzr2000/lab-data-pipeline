# Lab data pipeline

A Python and PostgreSQL pipeline that takes water-test results from raw records to a compliance and
turnaround report. It checks each result, sets problems aside with a reason, and keeps a record of
what was decided and why.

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
| Could the test see low enough? | **No.** The sample was diluted 20 times, so the test could only detect lead above 0.010, twice the limit. | [Decision 3](docs/decisions.md) |
| How is it reported? | As **inconclusive**, not as a pass. It gets a warning, and the report counts it separately. | [SQL views](db/schema.sql) |
| Was it on time? | Yes: 16 hours, against a 24-hour target. | [SQL views](db/schema.sql) |

The answer is "we can't tell from this test", and the report says so.

## How this relates to health authority work

The tasks below come from public job descriptions for lab information system and data analysts at BC
health authorities.

| Task | In this project |
|---|---|
| Test and validate lab systems | 50 automated tests, run on every change, including missing IDs, wrong units, duplicates and failed quality checks |
| Extract, clean and document data with SQL | Raw, validated and reporting layers in PostgreSQL, with rules enforced by the database |
| Advise on data quality and limitations | Inconclusive results, missing quality checks and quarantined rows are all visible in the report |
| Build reports for decisions | SQL views for compliance, data problems, turnaround time and reruns, plus a generated report |
| Protect privacy | Groups with fewer than five results are hidden. No personal or clinical data is used |

## Where it stands

- **Working:** the full path from raw rows to report, on synthetic data with deliberate errors. A
  failed quality check holds only the results it affects ([decision 8](docs/decisions.md)).
- **Next:** let a reviewer rerun or release held results, with a record of who, when and why. Then
  load a real BC water-quality download.
- **Not covered:** patient data, a commercial lab information system, or a Power BI dashboard.

The [roadmap](docs/roadmap.md) has the full plan.

## About this project

This project showcases my data experience from working in analytical labs. I built it in collaboration
with a team of agents: Claude, Codex and Antigravity. I set the direction and make the lab and data
decisions, and the agents write most of the code. That way coding doesn't hold the project up, and my
time goes into understanding the work and being able to explain it.

I practise coding separately, by hand. My study notebooks
([math for data science](https://github.com/xqzr2000/Russell-Study-ML/blob/main/Math4DS_Notes_Done.ipynb),
[math for machine learning](https://github.com/xqzr2000/Russell-Study-ML/blob/main/Math4ML_Notes_Done.ipynb)) hold code I wrote, had reviewed, corrected,
and explained in my own words.

Everything here comes from public methods, public guidelines and synthetic data, with no proprietary
or confidential material. More about me is on [my GitHub homepage](https://github.com/xqzr2000).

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

To run against a BC EMS / EnMoDs water-quality CSV export instead of the seeded synthetic generator,
pass `--bc-ems-csv path/to/export.csv` and `--source-license` (see `tests/fixtures/bc_ems_sample.csv`
for the expected column structure; that file is made up). Batch QC, turnaround, region and matrix
stay empty unless the file states them.
