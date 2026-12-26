# Architecture (v1)

`lab-data-pipeline` is structured around a three-schema PostgreSQL 16 governance boundary (`raw` → `validated` → `reporting`) designed for public-health lab informatics and operational decision support.

## End-to-end flow

```mermaid
flowchart LR
    S1["Public BC EMS / EnMoDs CSV<br/>(bc_ems.py)"] --> RAW
    S2["Seeded synthetic lab & QC generator<br/>(synth/generator.py)"] --> RAW
    G["Health Canada GCDWQ 2025<br/>(pipeline/guidelines.py)"] --> VAL

    subgraph PG["PostgreSQL 16 (db/schema.sql)"]
        RAW["raw schema<br/>ingest_batches (SHA-256)<br/>incoming_results (verbatim)"]
        VAL["validated schema<br/>guidelines · analytical_batches<br/>samples · qc_controls · results<br/>quarantine_queue · audit_log"]
        REP["reporting schema (BI-ready views)<br/>v_compliance_summary (n&lt;5 suppressed)<br/>v_qc_and_quarantine<br/>v_lab_turnaround_sla<br/>v_rerun_bottleneck_attribution<br/>v_batch_qc"]
    end

    RAW -->|"ingest.py + qc_rules.py<br/>parse · unit normalize · LOR/QC gate"| VAL
    VAL --> REP
    REP --> RPT["Decision-Support Report<br/>(report/decision_support.py & cli.py)"]
```

## Module map

| Layer | File | Responsibility |
|---|---|---|
| **Schema & BI Views** | `db/schema.sql` | Declares `raw`, `validated`, and `reporting` schemas, check constraints, indexes, and five BI-ready SQL views. |
| **Schema Loader** | `src/labpipe/pipeline/db.py` | Loads and applies `db/schema.sql` cleanly against PostgreSQL 16. |
| **Public Guidelines** | `src/labpipe/pipeline/guidelines.py` | Stores 12 Health Canada *Guidelines for Canadian Drinking Water Quality* (Dec 2025) thresholds and idempotently seeds `validated.guidelines`. |
| **QC & Compliance Rules** | `src/labpipe/analysis/qc_rules.py` | Pure, unit-tested rules: method blanks, spike/CCV recovery windows, LOR-aware duplicate evaluation (`rpd_above_lor` vs. `abs_diff_near_lor`), three-valued `<LOR` compliance, and raw value/unit parsing (`ug/L → mg/L`). |
| **Batch QC Decisions** | `src/labpipe/analysis/batch_qc.py` | Works out pass or fail for each QC check, then releases, flags or holds each result by what the failed check affects. |
| **BC Open-Data Adapter** | `src/labpipe/pipeline/bc_ems.py` | Parses BC EMS / EnMoDs water-quality CSV exports (`RESULT_LETTER='<'`, `METHOD_DETECTION_LIMIT`, `MDL_UNIT` conversion, parameter mapping). Adds no QC, turnaround, region or matrix values that the file doesn't state. |
| **Synthetic Generator** | `src/labpipe/synth/generator.py` | Produces deterministic synthetic BC drinking-water batches with intentional failure modes (bad units, corrupt strings, duplicate rows, a drifting CCV, a contaminated blank, a low spike recovery, elevated-LOR dilution, small-cell region, and rerun-driven SLA breaches). |
| **Ingest & Quarantine** | `src/labpipe/pipeline/ingest.py` | Stages raw rows verbatim with SHA-256 lineage, validates without silent drops, routes exceptions to `validated.quarantine_queue`, and logs lifecycle actions in `validated.audit_log`. |
| **Decision-Support Report** | `src/labpipe/report/decision_support.py`, `src/labpipe/report/cli.py` | Queries `raw.ingest_batches` and all five `reporting.*` views into a reproducible Markdown report. |

## Data separation & privacy boundary

- **Public regulatory data:** Health Canada Drinking Water Quality Guidelines (MAC / AO / OG).
- **Public-schema water monitoring:** BC EMS / EnMoDs CSV format (Open Government Licence – British Columbia when run against official BC Data Catalogue exports; checked-in `tests/fixtures/bc_ems_sample.csv` is explicitly synthetic).
- **Synthetic operational & QC layers:** Batch QC controls and turnaround timestamps exist only in the synthetic dataset. Imported public data keeps them empty. The repository contains no proprietary code or schemas and no private clinical data.
