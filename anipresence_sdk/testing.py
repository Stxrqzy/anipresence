"""Shared fixture runner for developer tools and isolated CI."""
from .runtime import Runtime, collect_fixture
from .validation import ValidationError, read_json
from .packages import MAX_FILE, validate_files


def run(files):
    manifest, rules = validate_files(files)
    runtime = Runtime(manifest, rules)
    rows = []
    for name, raw in sorted(files.items()):
        if not name.startswith("fixtures/"):
            continue
        fixture = read_json(raw, MAX_FILE)
        try:
            if not isinstance(fixture, dict):
                raise ValidationError("Invalid fixture schema")
            if fixture.get("schema") == 1:
                if (set(fixture)-{"schema", "url", "html", "players", "expected"}
                        or not {"url", "html", "expected"} <= set(fixture)):
                    raise ValidationError("Invalid HTML fixture schema")
                context = collect_fixture(runtime, fixture["url"], fixture["html"], players=fixture.get("players"))
                evaluator = runtime
            elif fixture.get("schema") == 2:
                if set(fixture) != {"schema", "context", "settings", "expected"}:
                    raise ValidationError("Invalid snapshot fixture schema")
                from .snapshots import snapshot
                evaluator = Runtime(manifest, rules, fixture["settings"])
                context = snapshot(evaluator, fixture["context"])
                if context != fixture["context"]:
                    raise ValidationError("Snapshot fixtures must contain only declared, redacted fields")
            else:
                raise ValidationError("Invalid fixture schema")
            evaluation = evaluator.explain(context)
            result = evaluation["result"]
            expected = fixture["expected"]
            success = result is None if expected is None else (
                isinstance(expected, dict) and bool(expected) and isinstance(result, dict)
                and all(result.get(key) == value for key, value in expected.items()))
            rows.append({"fixture": name, "passed": success, "actual": result, "expected": expected})
            if not success:
                rows[-1]["diagnostics"] = evaluation["diagnostics"]
        except (ValueError, TypeError, KeyError) as exc:
            rows.append({"fixture": name, "passed": False, "error": str(exc)[:300]})
    return {"id": manifest["id"], "passed": bool(rows) and all(row["passed"] for row in rows),
            "count": len(rows), "results": rows}
