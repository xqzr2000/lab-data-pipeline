# Design decisions

The main engineering decisions in this pipeline. Format per entry: **problem · options · chosen · why**.

---

## 1. Enforce `result_numeric IS NULL` on `<LOR` non-detects in PostgreSQL

- **Problem:** Analytical monitoring data contains censored below-detection-limit results (`<0.001 mg/L`). Storing `0.001` (or `0.0`) inside the numeric measurement column makes it easy for downstream SQL `AVG()` or BI dashboards to treat a detection limit as an observed concentration.
- **Options:** (a) Store `0` for non-detects; (b) store the LOR in `result_numeric` and rely on analysts to filter `WHERE NOT is_non_detect`; (c) enforce a database `CHECK` constraint requiring `result_numeric IS NULL` whenever `is_non_detect = TRUE`, while storing the censoring threshold in `reported_lor`.
- **Chosen:** Option (c) in `db/schema.sql` (`validated.results`).
- **Why:** Data-quality invariants belong in the schema, not in institutional memory. Any statistical substitution (e.g., Kaplan–Meier, ROS, or explicit LOR/2 sensitivity checks) must then be an intentional choice in analysis code rather than an accidental SQL bug.

## 2. Switch duplicate QC from RPD to an LOR multiple near the detection limit

- **Problem:** Relative Percent Difference (`RPD = |a - b| / mean(a, b) * 100`) explodes mathematically as concentrations approach the limit of reporting. For example, `0.0015` vs. `0.0024` at `LOR = 0.0010` yields `46.15%` RPD even though the two readings differ by less than one LOR (`0.0009`).
- **Options:** (a) Apply a flat `20%` RPD cutoff everywhere (causes constant false QC failures near LOR); (b) skip duplicate checks on low values; (c) apply `RPD <= 20%` when both values are `>= 5x LOR`, and `|a - b| <= 2x LOR` when either value is `< 5x LOR`, recording `evaluation_basis` explicitly.
- **Chosen:** Option (c) in `src/labpipe/analysis/qc_rules.py` (`evaluate_duplicate`) and `validated.qc_controls`.
- **Why:** Matches standard accredited-lab practice and prevents noise near the detection limit from triggering unnecessary reruns and SLA delays.

## 3. Three-valued guideline compliance (`TRUE / FALSE / NULL`) for elevated LORs

- **Problem:** Matrix interference or sample dilution can push a sample's `reported_lor` above the regulatory guideline (e.g., Lead `<0.010 mg/L` vs. Health Canada's `0.005 mg/L` MAC). Calling that sample "compliant" is scientifically wrong—the instrument simply could not see low enough to check the limit.
- **Options:** (a) Mark all `<LOR` results as compliant (`FALSE`); (b) drop them from the results table; (c) store `lor_adequate = FALSE` and `exceeds_guideline = NULL` (inconclusive), while also logging a `warning` entry (`LOR_ABOVE_GUIDELINE`) in `validated.quarantine_queue`.
- **Chosen:** Option (c) in `evaluate_lor_and_compliance` and `reporting.v_compliance_summary`.
- **Why:** In public-health reporting, "not detected with an insensitive method" must never be confused with "verified safe." Detected values above the guideline still evaluate to `TRUE` even when the LOR was elevated.

## 4. Quarantine exceptions instead of silently dropping bad rows (and check format before duplicates)

- **Problem:** Real monitoring exports contain malformed numbers, incompatible units (`mg/kg` in a water feed), missing IDs, duplicate records, and failed-QC batches. Silently dropping bad rows breaks auditability; crashing the whole batch blocks clean samples from releasing on time.
- **Options:** (a) Abort the entire ingest on first error; (b) drop invalid rows and log to stdout; (c) stage every raw row verbatim into `raw.incoming_results`, validate format/units before duplicate checks, route rejected/QC-held rows to `validated.quarantine_queue` with explicit reason codes, and record every action in `validated.audit_log`.
- **Chosen:** Option (c) in `src/labpipe/pipeline/ingest.py`.
- **Why:** Guarantees exact row accounting (`accepted + qc_held + rejected == staged`) and lets analysts triage exceptions by `reason_code` and `severity`. Running format/unit checks ahead of duplicate checks also ensures corrupted duplicate rows get accurately classified instead of masking upstream instrument/unit errors.

## 5. Put FIPPA-style small-cell disclosure control (`n < 5`) in the SQL `reporting` layer

- **Problem:** Public-health summary reports routinely suppress small cell counts (`n < 5`) to prevent indirect identification or over-interpretation of tiny denominators.
- **Options:** (a) Apply suppression only inside Python report rendering; (b) enforce suppression directly in `reporting.v_compliance_summary` so any BI tool (Power BI, Tableau, notebooks, SQL agents) querying the reporting schema inherits the same guardrail automatically.
- **Chosen:** Option (b) in `db/schema.sql` (`suppressed_small_cell` boolean + `NULL` counts when `n < 5`).
- **Why:** Governance controls that live in the database view layer cannot be bypassed accidentally when a second dashboard or analyst queries the same warehouse.

## 6. Defer raw GC-MS waveform simulation out of v1 in favor of lab TAT/SLA analytics

- **Problem:** Early planning included generating synthetic GC-MS chromatograms and peak-picking algorithms alongside the relational LIMS schema.
- **Options:** (a) Build synthetic signal processing in v1; (b) focus v1 on relational modeling, quarantine/QC rules, public drinking-water guidelines, and lab operational Decision Support views (turnaround time split across analytical, review-wait, and release-lag stages + rerun bottleneck attribution).
- **Chosen:** Option (b), decided 2026-12-25.
- **Why:** Lab-informatics and decision-support work centres on SQL governance, QC exceptions, turnaround SLAs, and rerun backlogs. Adding four lifecycle timestamps to `validated.samples` delivered high-value operational analytics over the exact same tables without stretching scope.

## 7. Leave QC empty when the source has none, instead of filling it in

- **Problem:** Public monitoring exports publish results and detection limits, but not lab batch QC or turnaround times. A schema that requires them forces the loader to invent values.
- **Options:** (a) Attach a synthetic, always-passing QC layer to imported data; (b) keep public results out of the validated tables; (c) allow `batch_id`, `qc_pass`, `received_at` and `sla_hours` to be `NULL`, meaning "not supplied", and count those results separately.
- **Chosen:** Option (c) in `db/schema.sql`, `src/labpipe/pipeline/bc_ems.py` and `reporting.v_compliance_summary` (`qc_not_supplied_count`).
- **Why:** A made-up pass is indistinguishable from a real one once it reaches a report. "Unknown" has to stay visible to the person making the decision. For the same reason, a guideline is applied only to the matrix it was published for: a river sample isn't judged as tap water.

## 8. A failed QC check holds only the results it affects

- **Problem:** A metals run reports many analytes for up to 20 samples. Holding the whole batch for one failed check delays good results. Releasing it lets bad ones through.
- **Options:** (a) Hold the whole batch; (b) hold the failed analyte for every sample; (c) decide by what each check actually tells you.
- **Chosen:** Option (c) in `src/labpipe/analysis/batch_qc.py`:

| Failed check | What happens, for that analyte only |
|---|---|
| ICV or CCV | Results between the last passing check and the next passing one are held. If the check read high, a non-detect there is released with a flag, because a high reading can't hide the analyte. |
| Method blank | Detected results under 5 times the blank are held. At 5 times or more they are released with a flag. Non-detects are released. |
| LCS | Held for the whole batch. |
| Matrix spike or duplicate | That sample's result is flagged, not held, because the sample itself may be the cause. |

- **Why:** The rule should match the question each check answers. The 5-times cut-off accepts up to about 20% from contamination; a stricter lab could use 10. A missing check, or a result with no calibration check on both sides, is held rather than assumed to pass. Batch status is worked out from the checks and can't be typed in, and the database refuses to accept a held result.
