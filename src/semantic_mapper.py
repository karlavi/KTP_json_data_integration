# src/semantic_mapper.py
"""
Task 2 (Stage 1): Semantic mapping table generator (UPDATED)

Fixes included (based on your output):
1) Prevent false matches like $.diagnoses being mapped into careReviewHistory
   - parent-context boost is applied ONLY if there is at least 1 keyword hit
2) Normalise container paths to more precise semantic targets:
   - $.careReviews            -> $.careReviews.entries
   - $.riskAssessment.pressure_ulcer_risk -> $.riskAssessment.pressure_ulcer_risk.score
3) Keep code lightweight: diff-driven candidates + simple keyword rules + light validation
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Tuple, Set


# -------------------------
# IO
# -------------------------
def _load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_json(path: str, obj: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


# -------------------------
# Path / token helpers
# -------------------------
def _strip_selectors(path: str) -> str:
    # $.arr[id=ex1].x -> $.arr.x
    return re.sub(r"\[[^\]]+\]", "", path)


def _path_parent(path: str) -> str:
    return path.rsplit(".", 1)[0] if "." in path else path


def _path_leaf(path: str) -> str:
    return path.split(".")[-1]


def _tokenize(text: str) -> Set[str]:
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)  # camelCase
    text = text.replace("_", " ").replace("-", " ")
    text = re.sub(r"[^a-zA-Z0-9 ]+", " ", text).lower()
    return {t for t in text.split() if t}


def _get_simple_path(doc: Dict[str, Any], path: str) -> Any:
    """Minimal getter for paths like $.a.b.c (no arrays/selectors)."""
    if not path.startswith("$."):
        return None
    cur: Any = doc
    for key in path[2:].split("."):
        if not isinstance(cur, dict):
            return None
        if key not in cur:
            return None
        cur = cur[key]
    return cur


# -------------------------
# Diff candidate extraction
# -------------------------
def _extract_added_removed(diff_obj: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    added, removed = [], []
    for ch in diff_obj.get("changes", []):
        t = ch.get("type")
        p = ch.get("path")
        if not p:
            continue
        if t in ("addition", "array_addition"):
            added.append(p)
        elif t == "removal":
            removed.append(p)
    return added, removed


# -------------------------
# Concepts (targeted to your residents)
# -------------------------
CONCEPTS = [
    {
        "concept": "careReviewHistory",
        "canonicalPath": "$.careReviews.entries",
        "keywords": {"review", "history", "care", "reviews", "entries"},
        "parent_hint": "$",
    },
    {
        "concept": "fallsRisk",
        "canonicalPath": "$.riskAssessment.fallsRisk",
        "keywords": {"falls", "risk", "level", "band"},
        "parent_hint": "$.riskAssessment",
    },
    {
        "concept": "pressureUlcerRisk",
        "canonicalPath": "$.riskAssessment.pressureUlcerRiskScore",
        "keywords": {"pressure", "ulcer", "risk", "score", "band"},
        "parent_hint": "$.riskAssessment",
    },
    {
        "concept": "mobilityFallsRisk",
        "canonicalPath": "$.riskAssessment.mobilityFallsRisk",
        "keywords": {"mobility", "locomotion", "falls", "risk", "band", "level", "high"},
        "parent_hint": "$.riskAssessment",
    },
]


def _canonicalize_candidate_path(path: str) -> str:
    """
    Make candidates more precise BEFORE mapping:
    - $.careReviews -> $.careReviews.entries (if present)
    - $.riskAssessment.pressure_ulcer_risk -> $.riskAssessment.pressure_ulcer_risk.score
    """
    if path == "$.careReviews":
        return "$.careReviews.entries"
    if path == "$.riskAssessment.pressure_ulcer_risk":
        return "$.riskAssessment.pressure_ulcer_risk.score"
    return path


def _score_path_for_concept(path: str, concept: Dict[str, Any]) -> int:
    # keyword overlap on the LEAF is the core signal
    leaf_tokens = _tokenize(_path_leaf(path))
    overlap = len(leaf_tokens & concept["keywords"])

    # IMPORTANT FIX:
    # parent boost only helps if we already have at least 1 keyword match
    if overlap > 0 and _path_parent(path) == concept["parent_hint"]:
        overlap += 2

    return overlap


def _best_concept(path: str, threshold: int = 2) -> str | None:
    best_name, best_score = None, 0
    for c in CONCEPTS:
        s = _score_path_for_concept(path, c)
        if s > best_score:
            best_name, best_score = c["concept"], s
    return best_name if best_score >= threshold else None


# -------------------------
# Light validation
# -------------------------
def _value_kind(v: Any) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        if v.strip().upper() in {"H", "M", "L"}:
            return "band"
        return "string"
    if isinstance(v, dict):
        return "object"
    if isinstance(v, list):
        return "array"
    if v is None:
        return "none"
    return "other"


def _pick_value(doc: Dict[str, Any], paths: List[str]) -> Any:
    for p in paths:
        v = _get_simple_path(doc, p)
        if v is not None:
            return v
    return None


def _valid_for_concept(concept: str, old_val: Any, new_val: Any) -> bool:
    ok = {
        "careReviewHistory": {("array", "object"), ("array", "array"), ("object", "object"), ("object", "array")},
        "fallsRisk": {("string", "band"), ("band", "string"), ("string", "string"), ("band", "band")},
        "pressureUlcerRisk": {("number", "number"), ("number", "object"), ("object", "number"), ("object", "object")},
        "mobilityFallsRisk": {
            ("string", "band"), ("band", "string"), ("string", "string"), ("band", "band"),
            ("string", "bool"), ("band", "bool"), ("bool", "string"), ("bool", "band"), ("bool", "bool")
        },
    }
    return (_value_kind(old_val), _value_kind(new_val)) in ok.get(concept, set())


# -------------------------
# Mapping builder (per resident)
# -------------------------
def build_mapping_table(old_doc: Dict[str, Any],
                        new_doc: Dict[str, Any],
                        diff_obj: Dict[str, Any]) -> List[Dict[str, Any]]:
    added, removed = _extract_added_removed(diff_obj)

    buckets: Dict[str, Set[str]] = {}
    for raw in removed + added:
        p = _canonicalize_candidate_path(_strip_selectors(raw))
        concept = _best_concept(p)
        if concept:
            buckets.setdefault(concept, set()).add(p)

    table: List[Dict[str, Any]] = []

    for c in CONCEPTS:
        concept = c["concept"]
        paths = sorted(buckets.get(concept, set()))
        if not paths:
            continue

        # existence check
        if not any(
            (_get_simple_path(old_doc, p) is not None) or
            (_get_simple_path(new_doc, p) is not None)
            for p in paths
        ):
            continue

        # type check
        old_val = _pick_value(old_doc, paths)
        new_val = _pick_value(new_doc, paths)
        if old_val is not None and new_val is not None:
            if not _valid_for_concept(concept, old_val, new_val):
                continue

        # avoid over-mapping
        if concept != "careReviewHistory" and len(paths) < 2:
            continue

        # -------- FIXED review handling --------
        if concept == "careReviewHistory":
            paths = []

            has_old = _get_simple_path(old_doc, "$.reviewHistory") is not None
            has_new = (
                _get_simple_path(new_doc, "$.careReviews") is not None or
                _get_simple_path(new_doc, "$.careReviews.entries") is not None
            )

            if has_old:
                paths.append("$.reviewHistory")
            if has_new:
                paths.append("$.careReviews.entries")

            if len(paths) < 1:
                continue
        # --------------------------------------

        table.append({
            "concept": concept,
            "canonicalPath": c["canonicalPath"],
            "equivalentPaths": paths,
            "evidence": "diff_candidates + keyword_overlap + parent_context + light_validation",
        })

    return table



def merge_tables(tables: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}
    for t in tables:
        for row in t:
            concept = row["concept"]
            merged.setdefault(concept, {
                "concept": concept,
                "canonicalPath": row["canonicalPath"],
                "equivalentPaths": set(),
                "evidence": row.get("evidence", "rule_based"),
            })
            merged[concept]["equivalentPaths"].update(row["equivalentPaths"])

    out: List[Dict[str, Any]] = []
    for concept, row in merged.items():
        out.append({
            "concept": concept,
            "canonicalPath": row["canonicalPath"],
            "equivalentPaths": sorted(row["equivalentPaths"]),
            "evidence": row["evidence"],
        })
    out.sort(key=lambda x: x["concept"])
    return out


def main():
    pairs = [
        {
            "old": "data/old/resident1_old.json",
            "new": "data/new/resident1_new.json",
            "diff": "outputs/task1_diffs/resident1_diff.json",
        },
        {
            "old": "data/old/resident2_old.json",
            "new": "data/new/resident2_new.json",
            "diff": "outputs/task1_diffs/resident2_diff.json",
        },
    ]

    per_resident: List[List[Dict[str, Any]]] = []
    for p in pairs:
        old_doc = _load_json(p["old"])
        new_doc = _load_json(p["new"])
        diff_obj = _load_json(p["diff"])
        per_resident.append(build_mapping_table(old_doc, new_doc, diff_obj))

    global_table = merge_tables(per_resident)
    _save_json("outputs/task2/mapping_table.json", global_table)

    print("Saved: outputs/task2/mapping_table.json")
    print("Concepts:", [r["concept"] for r in global_table])
    for r in global_table:
        print(f"- {r['concept']}: {r['equivalentPaths']}")


if __name__ == "__main__":
    main()
