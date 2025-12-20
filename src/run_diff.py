import json
import os
from compare_diff_engine import JSONDiffEngine

DATA_OLD_DIR = "data/old"
DATA_NEW_DIR = "data/new"
OUTPUT_DIR = "outputs/task1_diffs"

RESIDENT_PAIRS = [
    ("resident1_old.json", "resident1_new.json", "resident1_diff.json"),
    ("resident2_old.json", "resident2_new.json", "resident2_diff.json"),
    ("resident3_old.json", "resident3_new.json", "resident3_diff.json"),
]


# ---------- Helpers: safe loading + identity checks ----------

def load_single_json_or_fail(path: str):
    """
    Loads exactly ONE JSON object from a file.

    If the file contains:
      - invalid JSON, or
      - multiple concatenated JSON objects
    returns (None, error_dict) instead of crashing.
    """
    with open(path, "r", encoding="utf-8") as f:
        content = f.read().strip()

    decoder = json.JSONDecoder()

    # Try to parse the first JSON object
    try:
        obj1, idx = decoder.raw_decode(content)
    except json.JSONDecodeError as e:
        return None, {
            "status": "FAILED_JSON_PARSE",
            "reason": f"Invalid JSON in file: {e}"
        }

    # If there's remaining non-whitespace, then file has extra data
    remaining = content[idx:].strip()
    if remaining:
        # Optional: try to parse a 2nd object just to enrich the reason
        try:
            obj2, _ = decoder.raw_decode(remaining)
            rid1 = obj1.get("residentId")
            rid2 = obj2.get("residentId")
            if rid1 and rid2 and rid1 == rid2:
                return None, {
                    "status": "FAILED_IDENTITY_CHECK",
                    "reason": f"Multiple records with same residentId '{rid1}' found in file"
                }
        except json.JSONDecodeError:
            pass

        return None, {
            "status": "FAILED_FILE_INTEGRITY",
            "reason": "Multiple JSON objects (or extra data) found in file"
        }

    return obj1, None


def identity_check(old_json: dict, new_json: dict):
    """
    Identity check for pairwise comparison.

    - Hard check: residentId must match
    - Soft check: firstName/lastName/dateOfBirth should match if present
    - Intentionally does NOT check sex/gender (can legitimately change)
    """
    if old_json.get("residentId") != new_json.get("residentId"):
        return False, "residentId differs between old and new"

    old_demo = old_json.get("demographics", {}) or {}
    new_demo = new_json.get("demographics", {}) or {}

    for key in ["firstName", "lastName", "dateOfBirth"]:
        if key in old_demo and key in new_demo and old_demo.get(key) != new_demo.get(key):
            return False, f"Demographic mismatch on: {key}"

    return True, None


def write_output(out_path: str, payload: dict):
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


# ---------- Main runner ----------

def run():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    for old_file, new_file, out_file in RESIDENT_PAIRS:
        old_path = os.path.join(DATA_OLD_DIR, old_file)
        new_path = os.path.join(DATA_NEW_DIR, new_file)
        out_path = os.path.join(OUTPUT_DIR, out_file)

        # Load OLD safely
        old_json, old_err = load_single_json_or_fail(old_path)
        if old_err:
            write_output(out_path, {"old_file": old_file, "new_file": new_file, **old_err})
            print(f"✖ Skipped diff for {out_file}: {old_err['status']} - {old_err['reason']}")
            continue

        # Load NEW safely
        new_json, new_err = load_single_json_or_fail(new_path)
        if new_err:
            write_output(out_path, {"old_file": old_file, "new_file": new_file, **new_err})
            print(f"✖ Skipped diff for {out_file}: {new_err['status']} - {new_err['reason']}")
            continue

        # Identity check (pipeline-level)
        ok, reason = identity_check(old_json, new_json)
        if not ok:
            write_output(out_path, {
                "old_file": old_file,
                "new_file": new_file,
                "status": "FAILED_IDENTITY_CHECK",
                "reason": reason
            })
            print(f"✖ Skipped diff for {out_file}: FAILED_IDENTITY_CHECK - {reason}")
            continue

        # Run diff engine
        engine = JSONDiffEngine(detect_moves=True)
        diffs = engine.compare(old_json, new_json, path="$")

        # Save output
        write_output(out_path, {
            "old_file": old_file,
            "new_file": new_file,
            "status": "OK",
            "changes": diffs
        })

        print(f"✔ Diff generated: {out_path} ({len(diffs)} changes)")


if __name__ == "__main__":
    run()
