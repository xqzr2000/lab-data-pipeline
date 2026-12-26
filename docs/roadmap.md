# Roadmap

The build plan: what lab data looks like, what clients ask of it, and the stages of this project.
The [README](../README.md) covers what works today.

## Part A: what the raw data looks like → [`raw-data.md`](raw-data.md)

1. **Sample login.** Each sample arrives with a matrix (water, soil, ore, tissue…), the methods
   requested, around 50 analyses, a required LOR for each analysis, and one or more regulatory
   guidelines to compare against.
2. **Instrument output, at two levels.**
   - *Raw signal*: GC-MS chromatograms and mass spectra; ICP-OES emission intensities.
   - *Vendor result tables*: peak areas, retention times, concentrations.
3. **Batch structure.** Calibration standards, ICV/CCV, blanks, LCS, matrix spikes (MS/MSD), lab
   duplicates, surrogates and internal standards, certified reference materials.
4. **Human labels.** Login metadata, review decisions (accept, reject, rerun, dilute), manual
   integrations, result qualifiers, and values transcribed by hand from one system into another.
5. **Why a data scientist should care.** The labels are noisy and only partly recorded;
   transcription is a data-quality risk the pipeline can check for; and recorded review decisions
   are the natural training target for v2.

## Part B: what clients want → [`client-questions.md`](client-questions.md)

1. **Compliance.** Is each result above or below each guideline that applies? One sample is often
   compared against several standards (land use, aquatic life, drinking water). Regulations also
   set the method, the QC acceptance criteria and the LOR needed.
2. **Ultra-low detection limits in a difficult matrix.** When interference makes the required LOR
   hard to reach: switch method or instrument (ICP-OES → ICP-MS, GC-MS → GC-MS/MS), or remove the
   interference before measuring.
3. **Can the result be trusted?** Batch QC, and the duplicate rule: relative percent difference
   (RPD) when both results are well above the LOR, absolute difference against a multiple of the
   LOR near it, where RPD becomes meaningless.
4. **Shifting LORs.** The reported LOR changes by client or project, by sample (dilution, sample
   size, moisture) and by analyte. With about 50 analyses per sample, that becomes a decision for
   every cell: *is this result's LOR low enough to judge against this limit?*

## Stages

**v0, the frame:** this structure, tooling, Postgres in Codespaces, one passing test.

**v1, public data + LIMS/QC pipeline + lab operational analytics:**

1. **Schema & BI views (`db/schema.sql`):** three PostgreSQL schemas (`raw`, `validated`,
   `reporting`) covering ingest lineage, published guidelines, batches, QC controls, samples with
   lifecycle timestamps & SLA targets, analytical results (`<LOR` flags, shifting LORs), a
   quarantine/exception queue, an audit log, and BI-ready views for compliance (with small-cell
   suppression flags), QC/quarantine backlogs, lab turnaround time (TAT)/SLA, and rerun bottleneck
   attribution.
2. **Public data + guidelines (`pipeline/`):** verify and ingest 100% public, license-cleared
   Canadian/BC water-quality monitoring data (Open Government Licence – BC EMS/EnMoDs) and
   published Health Canada *Guidelines for Canadian Drinking Water Quality* thresholds.
3. **Synthetic QC & lab operations (`synth/`):** generate realistic batch QC (blanks, ICV/CCV,
   LCS, MS/MSD, lab duplicates), dilution-driven LOR shifts, drift, transcription mismatches,
   noisy reviewer flags, and realistic turnaround/rerun timestamps. *Not built yet: ICV, MS/MSD,
   drift, transcription mismatches and noisy reviewer flags.* *(Raw GC-MS chromatogram /
   peak-picking simulation is intentionally deferred out of v1.)*
4. **Validation & analysis (`pipeline/`, `analysis/`):** parse → validate → load/quarantine; apply
   batch QC, duplicate rule (RPD vs. LOR), per-cell LOR adequacy, and exceedances.
5. **Reporting (`report/`):** auditable compliance and operational decision-support report +
   companion walkthrough notebook.

**v2, regulated ML & governance** (pick one first):

- **ML vs rules:** train a triage classifier on synthetic review decisions and compare it against
  deterministic QC rules on precision, recall, calibration, and every disagreement—including
  explicit false-negative risk analysis.
- **Drift and anomaly detection** on QC samples over time, with alerts.

**v3, audited SQL agent bridge:**

- Connect `Russells_BaseAgent` (Jack's read-only SQL MCP analyst) to answer verifiable, logged
  decision-support questions over the `reporting` views.

## Open questions

- [ ] Which exact BC EMS/EnMoDs open-data slice and analyte subset (e.g., Arsenic, Lead,
      Manganese, Copper, Nitrate, Turbidity) best anchor v1 offline fixtures and live download?
- [ ] Should v1 include a lightweight marimo dashboard alongside SQL views and the compliance report?
- [ ] Which decisions should stay strictly rule-based versus assisted by ML triage?
