# Care-Plan JSON Diff & Semantic Normalisation

This repository implements a two-stage pipeline for comparing care-plan JSON records.  
**Task 1** performs structured, schema-aware comparison, while **Task 2** extends this with semantic normalisation to identify meaningful clinical changes despite schema drift.

---

## Project Overview

- **Task 1:** Custom structured JSON diff engine (no external diff libraries)
- **Task 2:** Rule-based semantic normalisation and semantic comparison
- **Demonstration data:** Two patient record pairs (Patient 1 and Patient 2)

---

## Task 1 — Structured JSON Diff Engine

Task 1 compares two care-plan JSON documents and produces a structured diff with JSONPath-style paths.

### Scripts
- `compare_diff_engine.py` — reusable recursive diff engine
- `run_diff.py` — runner script for validation and execution

### Features
- Detects additions, removals, value changes, type changes, and array differences
- Structure-aware comparison with key-based array matching
- Identity validation before comparison
- Outputs machine-readable diff files

### Outputs

These files are used as inputs for Task 2.

---

## Task 2 — Semantic Normalisation Layer

Task 2 introduces a lightweight semantic layer to align structurally different but semantically equivalent fields across care-plan records.

### Scripts
- `semantic_mapper.py` — generates semantic mapping table
- `canonicaliser.py` — rewrites records into a canonical schema
- `semantic_compare.py` — produces semantic diffs

### Workflow
1. Analyse Task-1 diffs to detect schema drift  
2. Generate a semantic mapping table  
3. Canonicalise old and new JSON documents  
4. Compare canonicalised records to extract semantic changes  

### Outputs

---

## Execution Order

Run the scripts in the following order:

```bash
python src/run_diff.py
python src/semantic_mapper.py
python src/canonicaliser.py
python src/semantic_compare.py
