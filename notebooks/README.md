# Notebooks

Companion walkthrough notebooks for `lab-data-pipeline`.

- [`01_v1_walkthrough.ipynb`](01_v1_walkthrough.ipynb) — Runs through the v1 pipeline end to end:
  1. Why duplicate QC switches from RPD to `2x LOR` near the detection limit (worked table and numbers).
  2. Three-valued `<LOR` guideline compliance against published Health Canada GCDWQ 2025 limits.
  3. Loading the seeded synthetic BC drinking-water dataset through PostgreSQL (`raw → validated → reporting`) and printing the live Decision-Support & Compliance report (including FIPPA `n < 5` small-cell suppression, quarantine backlog, lab TAT/SLA stage splits, and rerun bottleneck attribution).
