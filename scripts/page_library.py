#!/usr/bin/env python3
"""Read-only page-method validation and structural recommendation; no network I/O."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys

LOGICS = {"comparison", "decomposition", "process", "architecture", "roadmap",
          "parallel", "governance", "monitoring", "evidence", "judgment"}
EVIDENCE = {"actual", "forecast", "proposal", "synthetic"}
STATES = {"reference", "confirmed", "candidate", "retired"}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def local_asset(root, relative):
    if not isinstance(relative, str) or not relative:
        raise ValueError("asset must be a nonempty relative path")
    target = (root / relative).resolve()
    if Path(relative).is_absolute() or not target.is_relative_to(root.resolve()):
        raise ValueError("asset path escapes library")
    if not target.is_file():
        raise ValueError(f"asset missing: {relative}")
    return target


def validate_library(catalog, root, verify_sources=False):
    errors = []
    if not isinstance(catalog, dict):
        return ["catalog must be an object"]
    if not isinstance(catalog.get("sources"), list) or not isinstance(catalog.get("patterns"), list):
        return ["sources and patterns must be arrays"]
    if catalog.get("schema_version") != "1.0":
        errors.append("schema_version must be 1.0")
    if not catalog.get("version"):
        errors.append("library version missing")
    sources = {}
    for source in catalog.get("sources", []):
        if not isinstance(source, dict):
            errors.append("source must be an object")
            continue
        sid = source.get("id")
        if not sid or sid in sources:
            errors.append(f"duplicate/missing source id: {sid}")
        sources[sid] = source
        if not re.fullmatch(r"[0-9a-f]{64}", source.get("sha256", "")):
            errors.append(f"{sid}: invalid sha256")
        count = source.get("page_count")
        if type(count) is not int or count < 1:
            errors.append(f"{sid}: invalid page_count")
        elif any(type(p) is not int or not 1 <= p <= count
                 for p in source.get("visual_pages", [])):
            errors.append(f"{sid}: visual_pages out of range")
        if verify_sources:
            try:
                data = Path(source["path"]).read_bytes()
                if hashlib.sha256(data).hexdigest() != source.get("sha256"):
                    errors.append(f"{sid}: source fingerprint changed")
            except (OSError, KeyError) as exc:
                errors.append(f"{sid}: source unavailable: {exc}")
    seen = set()
    patterns = catalog.get("patterns", [])
    if not patterns:
        errors.append("patterns empty")
    for item in patterns:
        if not isinstance(item, dict):
            errors.append("pattern must be an object")
            continue
        pid = item.get("id")
        if not pid or pid in seen:
            errors.append(f"duplicate/missing pattern id: {pid}")
        seen.add(pid)
        for field in ("name", "version", "structure", "read_order", "use_when", "avoid_when", "slots"):
            if not item.get(field):
                errors.append(f"{pid}: {field} missing")
        if item.get("status") not in STATES:
            errors.append(f"{pid}: invalid status")
        if not item.get("logic") or not set(item["logic"]) <= LOGICS:
            errors.append(f"{pid}: invalid logic")
        if not item.get("evidence") or not set(item["evidence"]) <= EVIDENCE:
            errors.append(f"{pid}: invalid evidence")
        capacity = item.get("capacity", {})
        low, high = capacity.get("min"), capacity.get("max")
        if type(low) is not int or type(high) is not int or not 1 <= low <= high:
            errors.append(f"{pid}: invalid capacity")
        if not isinstance(item.get("requires"), dict) or any(
                type(v) is not bool for v in item.get("requires", {}).values()):
            errors.append(f"{pid}: requires must map conditions to bool")
        capabilities = item.get("capabilities", {})
        if not isinstance(capabilities, dict) or any(type(v) is not bool for v in capabilities.values()):
            errors.append(f"{pid}: capabilities must map capabilities to bool")
        for slot in item.get("slots", []):
            box = slot.get("box", [])
            if (not slot.get("id") or not slot.get("role") or len(box) != 4
                    or any(type(n) not in (int, float) or not math.isfinite(n) for n in box)
                    or box[0] < 0 or box[1] < 0 or box[2] <= 0 or box[3] <= 0
                    or box[0] + box[2] > 100.001 or box[1] + box[3] > 100.001):
                errors.append(f"{pid}: invalid slot {slot.get('id')}")
        try:
            local_asset(root, item.get("asset"))
        except ValueError as exc:
            errors.append(f"{pid}: {exc}")
        refs = item.get("source_refs", [])
        if item.get("status") in {"reference", "confirmed"} and not refs:
            errors.append(f"{pid}: provenance missing")
        for ref in refs:
            source = sources.get(ref.get("source_id"))
            if not source:
                errors.append(f"{pid}: unknown source {ref.get('source_id')}")
                continue
            pages = ref.get("pages", [])
            if not pages or not ref.get("derivation"):
                errors.append(f"{pid}: empty pages/derivation")
            for page in pages:
                if type(page) is not int or not 1 <= page <= source.get("page_count", 0):
                    errors.append(f"{pid}: source page out of range: {page}")
                elif item.get("status") in {"reference", "confirmed"} and page not in source.get("visual_pages", []):
                    errors.append(f"{pid}: source page not visually reviewed: {page}")
        if item.get("status") == "confirmed":
            confirmation = item.get("confirmation", {})
            if (confirmation.get("scope") != "reusable_structure"
                    or confirmation.get("actor") != "user"
                    or not confirmation.get("date") or not confirmation.get("evidence")):
                errors.append(f"{pid}: reusable-structure user confirmation missing")
    return errors


def validate_page(page):
    errors = []
    for field in ("page_id", "question", "message", "focus"):
        if not isinstance(page.get(field), str) or not page[field].strip():
            errors.append(f"{field} missing")
    if page.get("logic") not in LOGICS:
        errors.append("invalid primary logic")
    if page.get("evidence") not in EVIDENCE:
        errors.append("invalid evidence")
    if type(page.get("object_count")) is not int or page["object_count"] < 1:
        errors.append("object_count must be a positive integer")
    if not isinstance(page.get("conditions", {}), dict) or any(
            type(v) is not bool for v in page.get("conditions", {}).values()):
        errors.append("conditions must contain explicit booleans only")
    return errors


def recommend(page, catalog):
    errors = validate_page(page)
    if errors:
        return {"page_id": page.get("page_id"), "status": "invalid_brief", "errors": errors}
    matches, excluded = [], []
    for item in catalog["patterns"]:
        reasons = []
        if item["status"] not in {"reference", "confirmed"}:
            reasons.append(f"status={item['status']}")
        if page["logic"] not in item["logic"]:
            reasons.append("primary logic mismatch")
        if page["evidence"] not in item["evidence"]:
            reasons.append("evidence mismatch")
        if (page.get("constraints", {}).get("prototype_fidelity") == "high"
                and item.get("capabilities", {}).get("high_fidelity_prototype") is not True):
            reasons.append("high-fidelity prototype capability required")
        if (page.get("constraints", {}).get("editable") is True
                and item.get("capabilities", {}).get("native_rebuild") is not True):
            reasons.append("native editable construction capability required")
        if not item["capacity"]["min"] <= page["object_count"] <= item["capacity"]["max"]:
            reasons.append("object count exceeds layout capacity")
        for key, expected in item["requires"].items():
            if page.get("conditions", {}).get(key) is not expected:
                reasons.append(f"requires {key}={str(expected).lower()} (missing is unknown)")
        if reasons:
            excluded.append({"id": item["id"], "reasons": reasons})
        else:
            matches.append({"id": item["id"], "name": item["name"], "version": item["version"],
                            "status": item["status"], "reason": "主逻辑、内容性质、对象容量与必要关系均匹配；仍需阅读适用边界",
                            "asset": item["asset"], "read_order": item["read_order"],
                            "use_when": item["use_when"], "avoid_when": item["avoid_when"]})
    # Exact structural compatibility precedes preference for explicitly confirmed reuse.
    matches.sort(key=lambda item: (item["status"] != "confirmed", item["id"]))
    return {"page_id": page["page_id"], "status": "choose_after_review" if matches else "rebuild",
            "candidates": matches[:3], "other_compatible": [m["id"] for m in matches[3:]],
            "excluded": excluded,
            "fallback": "按现行规范重建并登记candidate；不捏造关系、不声称调用原组件" if not matches else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["validate", "recommend"])
    parser.add_argument("brief", nargs="?")
    parser.add_argument("--library", default=os.environ.get("DTB_PPT_PAGE_LIBRARY"))
    parser.add_argument("--verify-sources", action="store_true")
    args = parser.parse_args()
    if not args.library:
        parser.error("provide --library or DTB_PPT_PAGE_LIBRARY; no library was used")
    try:
        path = Path(args.library).resolve()
        catalog = read_json(path)
        errors = validate_library(catalog, path.parent, args.verify_sources)
        if errors:
            print(json.dumps({"status": "invalid_library", "errors": errors}, ensure_ascii=False, indent=2))
            return 2
        if args.command == "validate":
            result = {"status": "valid", "version": catalog["version"],
                      "sources": len(catalog["sources"]), "patterns": len(catalog["patterns"]),
                      "source_fingerprints_checked": args.verify_sources}
        else:
            if not args.brief:
                parser.error("recommend requires a page-plan.json path")
            brief = read_json(args.brief)
            pages = brief.get("pages") if isinstance(brief, dict) and "pages" in brief else [brief]
            if not isinstance(pages, list) or not pages or any(not isinstance(p, dict) for p in pages):
                raise ValueError("brief must be a page object or nonempty pages array")
            result = {"library_version": catalog["version"], "pages": [recommend(p, catalog) for p in pages]}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if args.command == "recommend" and any(p["status"] == "invalid_brief" for p in result["pages"]) else 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
