import json
import hashlib
from collections import Counter


class JSONDiffEngine:
    """
    Task 1: Structured JSON diff engine (no JSON diff libraries).

    Produces structured changes:
      - value_change
      - addition
      - removal
      - type_change
      - array_addition / array_removal
      - move (optional post-pass, exact-value match only)
    """

    def __init__(self, detect_moves: bool = True, list_match_keys=None):
        # list_match_keys: keys to match list-of-objects when no 'id' exists
        # default works well for this dataset: medications/contacts by 'name'
        self.detect_moves = detect_moves
        self.list_match_keys = list_match_keys or ["id", "name"]
        self.diffs = []

    # ---------- Public API ----------

    def compare(self, old_val, new_val, path: str = "$"):
        """Compare two JSON values and return structured diffs."""
        self.diffs = []  # reset for each run
        self._diff(old_val, new_val, path)

        # Only run move detection once (at top-level)
        if path == "$" and self.detect_moves:
            self._detect_moves()

        return self.diffs

    def get_diffs(self):
        return self.diffs

    # ---------- Core recursion ----------

    def _diff(self, old_val, new_val, path: str):
        old_kind = self._kind(old_val)
        new_kind = self._kind(new_val)

        # 1) Structural/type change first
        if old_kind != new_kind:
            self.diffs.append({
                "type": "type_change",
                "path": path,
                "old_type": old_kind,
                "new_type": new_kind,
                "old": old_val,
                "new": new_val
            })
            return

        # 2) Dict/object
        if isinstance(old_val, dict):
            self._diff_dict(old_val, new_val, path)
            return

        # 3) List/array
        if isinstance(old_val, list):
            self._diff_list(old_val, new_val, path)
            return

        # 4) Scalar
        if old_val != new_val:
            self.diffs.append({
                "type": "value_change",
                "path": path,
                "old": old_val,
                "new": new_val
            })

    # ---------- Dict handling ----------

    def _diff_dict(self, old_obj: dict, new_obj: dict, path: str):
        old_keys = set(old_obj.keys())
        new_keys = set(new_obj.keys())

        # Removals (use 'value' for consistency)
        for key in sorted(old_keys - new_keys):
            self.diffs.append({
                "type": "removal",
                "path": self._join(path, key),
                "value": old_obj[key]
            })

        # Additions
        for key in sorted(new_keys - old_keys):
            self.diffs.append({
                "type": "addition",
                "path": self._join(path, key),
                "value": new_obj[key]
            })

        # Shared keys -> recurse
        for key in sorted(old_keys & new_keys):
            self._diff(old_obj[key], new_obj[key], self._join(path, key))

    # ---------- List handling ----------

    def _diff_list(self, old_list: list, new_list: list, path: str):
        # Case A: primitive list -> multiset diff (handles duplicates)
        if self._is_primitive_list(old_list) and self._is_primitive_list(new_list):
            old_c = Counter(old_list)
            new_c = Counter(new_list)

            # removals
            for v, count in (old_c - new_c).items():
                for _ in range(count):
                    self.diffs.append({
                        "type": "array_removal",
                        "path": path,
                        "value": v
                    })

            # additions
            for v, count in (new_c - old_c).items():
                for _ in range(count):
                    self.diffs.append({
                        "type": "array_addition",
                        "path": path,
                        "value": v
                    })
            return

        # Case B: list of objects -> try match by stable keys (id, name, etc.)
        if self._is_object_list(old_list) and self._is_object_list(new_list):
            match_key = self._choose_match_key(old_list, new_list)
            if match_key:
                # Guard: if match_key values are not unique, fallback to index-based
                if self._has_duplicate_match_values(old_list, new_list, match_key):
                    self._diff_list_by_index(old_list, new_list, path)
                else:
                    self._diff_object_list_by_key(old_list, new_list, path, match_key)
                return

        # Case C: fallback -> index-based compare
        self._diff_list_by_index(old_list, new_list, path)

    def _diff_object_list_by_key(self, old_list, new_list, path, key):
        old_map = {str(item[key]): item for item in old_list if key in item}
        new_map = {str(item[key]): item for item in new_list if key in item}

        old_ids = set(old_map.keys())
        new_ids = set(new_map.keys())

        for rid in sorted(old_ids - new_ids):
            self.diffs.append({
                "type": "removal",
                "path": f"{path}[{key}={rid}]",
                "value": old_map[rid]
            })

        for aid in sorted(new_ids - old_ids):
            self.diffs.append({
                "type": "addition",
                "path": f"{path}[{key}={aid}]",
                "value": new_map[aid]
            })

        for cid in sorted(old_ids & new_ids):
            self._diff(old_map[cid], new_map[cid], f"{path}[{key}={cid}]")

    def _diff_list_by_index(self, old_list, new_list, path):
        max_len = max(len(old_list), len(new_list))
        for i in range(max_len):
            current_path = f"{path}[{i}]"
            if i >= len(old_list):
                self.diffs.append({"type": "addition", "path": current_path, "value": new_list[i]})
            elif i >= len(new_list):
                self.diffs.append({"type": "removal", "path": current_path, "value": old_list[i]})
            else:
                self._diff(old_list[i], new_list[i], current_path)

    # ---------- Optional move detection ----------

    def _detect_moves(self):
        """
        Post-pass: if an identical value was removed from one path and added at another path,
        replace the pair with a single 'move' entry.

        This is structural only (exact value match). It does NOT claim semantic equivalence.
        """
        removals = []
        additions = []

        for idx, d in enumerate(self.diffs):
            if d["type"] == "removal":
                removals.append((idx, d))
            elif d["type"] == "addition":
                additions.append((idx, d))

        # index additions by value signature
        add_by_sig = {}
        for idx, a in additions:
            sig = self._signature(a.get("value"))
            add_by_sig.setdefault(sig, []).append((idx, a))

        used_rem = set()
        used_add = set()
        moves = []

        for r_idx, r in removals:
            sig = self._signature(r.get("value"))
            candidates = add_by_sig.get(sig, [])
            match = None
            for a_idx, a in candidates:
                if a_idx not in used_add:
                    match = (a_idx, a)
                    break

            if match:
                a_idx, a = match
                used_rem.add(r_idx)
                used_add.add(a_idx)
                moves.append({
                    "type": "move",
                    "old_path": r["path"],
                    "new_path": a["path"],
                    "value": r.get("value")
                })

        # rebuild diffs without consumed add/remove, then append moves
        new_diffs = []
        for idx, d in enumerate(self.diffs):
            if idx in used_rem or idx in used_add:
                continue
            new_diffs.append(d)

        new_diffs.extend(moves)
        self.diffs = new_diffs

    # ---------- Helpers ----------

    def _kind(self, x):
        if x is None:
            return "null"
        if isinstance(x, dict):
            return "object"
        if isinstance(x, list):
            return "array"
        if isinstance(x, bool):
            return "bool"
        if isinstance(x, (int, float)):
            return "number"
        if isinstance(x, str):
            return "string"
        return type(x).__name__

    def _is_primitive_list(self, xs):
        return all(not isinstance(x, (dict, list)) for x in xs)

    def _is_object_list(self, xs):
        return len(xs) > 0 and all(isinstance(x, dict) for x in xs)

    def _choose_match_key(self, old_list, new_list):
        """
        Choose the first key from self.list_match_keys that exists in ALL objects
        (both old and new lists). This avoids false matching.
        """
        for key in self.list_match_keys:
            if all(key in x for x in old_list) and all(key in x for x in new_list):
                # Ensure key values are usable as identifiers (str/int)
                if all(isinstance(x[key], (str, int)) for x in old_list) and all(isinstance(x[key], (str, int)) for x in new_list):
                    return key
        return None

    def _has_duplicate_match_values(self, old_list, new_list, key: str) -> bool:
        """If key values are not unique, matching by key becomes unsafe."""
        old_vals = [str(x.get(key)) for x in old_list]
        new_vals = [str(x.get(key)) for x in new_list]
        return (len(set(old_vals)) != len(old_vals)) or (len(set(new_vals)) != len(new_vals))

    def _join(self, path: str, key: str) -> str:
        # path is always like "$" or "$.a.b"
        if path == "$":
            return f"$.{key}"
        return f"{path}.{key}"

    def _signature(self, value):
        try:
            s = json.dumps(value, sort_keys=True, ensure_ascii=False)
        except TypeError:
            s = str(value)
        return hashlib.sha1(s.encode("utf-8")).hexdigest()
