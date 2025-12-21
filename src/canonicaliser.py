# src/canonicaliser.py
"""
Task 2 (Stage 2): Canonicaliser

Purpose:
- Apply mapping_table.json to old.json and new.json
- Rewrite both documents into the SAME canonical schema
- Normalise values where needed (H/M/L → high/medium/low)
- Remove old variant fields to reduce diff noise
"""

from __future__ import annotations
import json
import copy
import os
from typing import Any, Dict, List


# -------------------------
# IO helpers
# -------------------------
def load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, obj: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


# -------------------------
# Minimal path helpers
# -------------------------
def get_path(doc: Dict[str, Any], path: str) -> Any:
    """Get value for paths like $.a.b.c"""
    if not path.startswith("$."):
        return None
    cur: Any = doc
    for key in path[2:].split("."):
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
    return cur


def set_path(doc: Dict[str, Any], path: str, value: Any) -> None:
    """Set value for paths like $.a.b.c"""
    cur: Any = doc
    keys = path[2:].split(".")
    for k in keys[:-1]:
        if k not in cur or not isinstance(cur[k], dict):
            cur[k] = {}
        cur = cur[k]
    cur[keys[-1]] = value


def delete_path(doc: Dict[str, Any], path: str) -> None:
    """Delete a simple path if it exists"""
    if not path.startswith("$."):
        return
    cur: Any = doc
    keys = path[2:].split(".")
    for k in keys[:-1]:
        if k not in cur or not isinstance(cur[k], dict):
            return
        cur = cur[k]
    cur.pop(keys[-1], None)


# -------------------------
# Value normalisation
# -------------------------
BAND_TO_LEVEL = {"H": "high", "M": "medium", "L": "low"}


def normalise_value(value: Any) -> Any:
    """Normalise risk band codes if applicable"""
    if isinstance(value, str):
        return BAND_TO_LEVEL.get(value.strip().upper(), value)
    return value


def extract_score_if_object(value: Any) -> Any:
    """
    Safety: if a value is an object like {"score": 12}, extract the score.
    (Helps if you ever accidentally capture the container instead of the scalar.)
    """
    if isinstance(value, dict) and "score" in value:
        return value["score"]
    return value


# -------------------------
# Canonicalisation logic
# -------------------------
def canonicalise_document(doc: Dict[str, Any],
                          mapping_table: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Apply mapping rules to ONE document (old or new)
    """
    canonical = copy.deepcopy(doc)

    for rule in mapping_table:
        canonical_path = rule["canonicalPath"]
        equivalent_paths = rule["equivalentPaths"]

        value = None

        # 1) Pick first available value
        for p in equivalent_paths:
            v = get_path(canonical, p)
            if v is not None:
                value = v
                break

        if value is None:
            continue

        # 2) Concept-specific handling (minimal + safe)
        concept = rule.get("concept", "")

        if concept == "fallsHighFlag":
            # ensure boolean
            value = bool(value)

        elif concept == "pressureUlcerRiskScore":
            # ensure we keep the numeric score if value is wrapped
            value = extract_score_if_object(value)

        # normalise bands for ordinal risks (fallsRisk, mobilityRisk, etc.)
        value = normalise_value(value)

        # 3) Write canonical value
        set_path(canonical, canonical_path, value)

        # 4) Remove old variant fields
        for p in equivalent_paths:
            delete_path(canonical, p)

    return canonical


# -------------------------
# Runner
# -------------------------
def main():
    mapping_table = load_json("outputs/task2/mapping_table.json")

    pairs = [
        ("data/old/resident1_old.json", "data/new/resident1_new.json", "resident1"),
        ("data/old/resident2_old.json", "data/new/resident2_new.json", "resident2"),
    ]

    for old_path, new_path, name in pairs:
        old_doc = load_json(old_path)
        new_doc = load_json(new_path)

        canonical_old = canonicalise_document(old_doc, mapping_table)
        canonical_new = canonicalise_document(new_doc, mapping_table)

        save_json(f"outputs/task2/{name}_canonical_old.json", canonical_old)
        save_json(f"outputs/task2/{name}_canonical_new.json", canonical_new)

    print("Canonicalisation complete.")


if __name__ == "__main__":
    main()
