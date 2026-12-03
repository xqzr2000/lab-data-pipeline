# Part A: what the raw data looks like

> Draft outline. Each section gets a plain-language summary first, then the domain detail.

## A1. Sample login

- One sample: matrix, methods requested, ~50 analyses.
- Each analysis carries its own required LOR, set by the client or project.
- One or more regulatory guidelines to compare against.

## A2. Instrument output

### Raw signal
- GC-MS: chromatograms (intensity over retention time) and mass spectra.
- ICP-OES: emission intensities at one or more wavelengths per element.

### Vendor result tables
- Peak areas, retention times, calculated concentrations, dilution factors.

## A3. Batch structure

- Calibration standards; ICV and CCV.
- Blanks.
- LCS; matrix spike and matrix spike duplicate (MS/MSD).
- Lab duplicates.
- Surrogates and internal standards.
- Certified reference materials.

## A4. Human labels

- Login metadata.
- Review decisions: accept, reject, rerun, dilute.
- Manual integrations and re-picked peaks.
- Result qualifiers.
- Values transcribed by hand from one system's output into another.

## A5. Why a data scientist should care

- Labels are noisy and only partly recorded.
- Transcription is a data-quality risk the pipeline can check for.
- Recorded review decisions are a training target (v2).
