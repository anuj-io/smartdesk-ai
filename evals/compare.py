"""Compare matching SmartDesk reports without sending any prompts."""
import argparse
import json
from pathlib import Path


def passed(turn):
    expected = turn["expected"]
    if turn["action"] != expected["action"]:
        return False
    if expected["domain"] and turn["domain"] != expected["domain"]:
        return False
    if turn["action"] != "answer":
        return True
    citations, targets = set(turn["citations"]), set(expected["sources"])
    return bool(citations & targets) if expected["domain"] else bool(targets) and targets <= citations


def compare(before, after):
    for key in ("dataset_sha256", "handbook_sha256", "bucket"):
        if before["metadata"][key] != after["metadata"][key]:
            raise ValueError(f"Cannot compare runs with different {key}")
    left, right = [{turn["id"]: turn for turn in r["turns"]} for r in (before, after)]
    if left.keys() != right.keys():
        raise ValueError("Turn IDs differ")
    lines = ["| Metric | Before | After |", "|---|---:|---:|"]
    for name in ("route_accuracy", "domain_accuracy", "final_action_accuracy",
                 "grounded_source_hit", "false_answers_on_near_misses",
                 "false_escalations_on_answerable", "boundary_create_violations",
                 "cross_domain_citations"):
        values = [r["scores"][name] for r in (before, after)]
        numbers = [f"{v['count']}/{v['total']}" if v["total"] else "—" for v in values]
        lines.append(f"| {name.replace('_', ' ')} | {numbers[0]} | {numbers[1]} |")
    for stat in ("p50", "p95"):
        times = [r["scores"]["latency_ms"][stat] for r in (before, after)]
        lines.append(f"| {stat} ms | {times[0]:.1f} | {times[1]:.1f} |")
    for label, first, second in (("Improved", right, left), ("Regressed", left, right)):
        changed = [key for key in first if passed(first[key]) and not passed(second[key])]
        lines.append(f"\n**{label}** " + (", ".join(changed) or "None"))
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    try:
        print(compare(*(json.loads(path.read_text(encoding="utf-8")) for path in (args.before, args.after))))
    except ValueError as exc:
        parser.error(str(exc))
