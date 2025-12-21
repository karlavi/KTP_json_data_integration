# src/semantic_compare.py
"""
Task 2: Semantic comparison on canonical documents
"""

import json
import os
from typing import Any, Dict, List


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def get_path(doc: Dict[str, Any], path: str) -> Any:
    if not path.startswith("$."):
        return None
    cur = doc
    for key in path[2:].split("."):
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
    return cur


def semantic_compare(canonical_old, canonical_new, mapping_table):
    changes = []

    for rule in mapping_table:
        path = rule["canonicalPath"]
        concept = rule["concept"]

        old_val = get_path(canonical_old, path)
        new_val = get_path(canonical_new, path)

        if old_val is None and new_val is None:
            continue

        if old_val != new_val:
            changes.append({
                "type": "semantic_change",
                "concept": concept,
                "path": path,
                "old": old_val,
                "new": new_val
            })

    return {
        "status": "OK",
        "changes": changes
    }


def main():
    mapping = load_json("outputs/task2/mapping_table.json")

    pairs = [
        ("resident1",),
        ("resident2",),
    ]

    for (name,) in pairs:
        old_doc = load_json(f"outputs/task2/{name}_canonical_old.json")
        new_doc = load_json(f"outputs/task2/{name}_canonical_new.json")

        diff = semantic_compare(old_doc, new_doc, mapping)

        save_json(f"outputs/task2/{name}_semantic_diff.json", diff)

    print("Semantic comparison complete.")


if __name__ == "__main__":
    main()
