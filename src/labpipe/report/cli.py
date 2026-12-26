"""CLI entrypoint to run the v1 pipeline and generate the Decision-Support report."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg

from labpipe.pipeline.bc_ems import load_bc_ems_csv
from labpipe.pipeline.db import apply_schema
from labpipe.pipeline.ingest import run_ingest_pipeline
from labpipe.report.decision_support import generate_markdown_report
from labpipe.synth.generator import generate_synthetic_lab_dataset


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run lab-data-pipeline into PostgreSQL and render the Decision-Support report."
    )
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL"),
        help="PostgreSQL connection string (defaults to DATABASE_URL env var).",
    )
    parser.add_argument(
        "--reset-schema",
        action="store_true",
        help="Drop and recreate raw/validated/reporting schemas before loading.",
    )
    parser.add_argument(
        "--bc-ems-csv",
        type=Path,
        default=None,
        help="Optional BC EMS/EnMoDs CSV path; if omitted, uses the seeded synthetic dataset.",
    )
    parser.add_argument(
        "--source-license",
        default="Not stated",
        help="Licence to record for the --bc-ems-csv file, as published by its source.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20261225,
        help="Random seed for the synthetic dataset (ignored when --bc-ems-csv is set).",
    )
    parser.add_argument(
        "--n-samples",
        type=int,
        default=36,
        help="Number of synthetic samples to generate (ignored when --bc-ems-csv is set).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional file path to write the Markdown report (defaults to stdout).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.database_url:
        print("Error: set --database-url or DATABASE_URL.", file=sys.stderr)
        return 2

    if args.bc_ems_csv is not None:
        dataset = load_bc_ems_csv(args.bc_ems_csv, source_license=args.source_license)
    else:
        dataset = generate_synthetic_lab_dataset(seed=args.seed, n_samples=args.n_samples)

    with psycopg.connect(args.database_url) as conn:
        if args.reset_schema:
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA IF EXISTS reporting, validated, raw CASCADE;")
            conn.commit()
        apply_schema(conn)
        run_ingest_pipeline(conn, dataset)
        report_md = generate_markdown_report(conn)

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(report_md, encoding="utf-8")
    else:
        print(report_md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
