"""Summarize recorded evaluation turns and fixed evidence-grading probes."""

from math import floor
import re


_ACTIONS = ("answer", "escalate", "decline", "clarify", "track", "create")
_GRADES = ("relevant", "ambiguous", "irrelevant")
_EXAMPLES = 10


def _ratio(count: int, total: int) -> dict:
    return {"count": count, "total": total, "rate": count / total if total else None}


def _percentile(values: list[float], fraction: float) -> float | None:
    """Linearly interpolate between adjacent sorted observations."""
    if not values:
        return None
    position = (len(values) - 1) * fraction
    lower = floor(position)
    upper = min(lower + 1, len(values) - 1)
    return values[lower] + (values[upper] - values[lower]) * (position - lower)


def _route(action: str) -> str:
    # Escalation is an evidence outcome after the answer route is searched.
    return "answer" if action == "escalate" else action


def _citation_domain(source: str) -> str | None:
    match = re.match(r"^(IT|HR)-\d+\b", source, re.IGNORECASE)
    return match.group(1).upper() if match else None


def summarize(turns: list[dict], probes: list[dict]) -> dict:
    """Evaluate routes separately from final actions. Empty rates are None.

    Source hits require an answer with at least one acceptable cited ID.
    Citation isolation is measured against the routed domain, falling back to
    the labeled domain when the result has none. Unknown ID formats are excluded
    from the citation-domain denominator.
    """
    failures = {name: [] for name in (
        "route", "domain", "final_action", "grounding", "false_answer",
        "false_escalation", "boundary_create", "cross_domain_citation",
        "retry", "grading",
    )}

    def fail(category: str, case_id: str) -> None:
        if len(failures[category]) < _EXAMPLES and case_id not in failures[category]:
            failures[category].append(case_id)

    expected_routes = []
    actual_routes = []
    domain_total = domain_correct = final_correct = 0
    grounding_total = grounding_hits = 0
    near_total = false_answers = answerable_total = false_escalations = 0
    boundary_total = boundary_violations = 0
    citation_total = cross_citations = 0
    retry_count = retry_success = graded_total = first_relevant = final_relevant = 0
    retry_latencies = []
    latencies = []

    for turn in turns:
        expected = turn["expected"]
        case_id = turn["id"]
        action = expected["action"]
        actual = turn["action"]
        expected_routes.append(_route(action))
        actual_routes.append(turn["route"])
        if turn["route"] != _route(action):
            fail("route", case_id)
        if expected.get("domain") is not None:
            domain_total += 1
            if turn.get("domain") == expected["domain"]:
                domain_correct += 1
            else:
                fail("domain", case_id)
        if actual == action:
            final_correct += 1
        else:
            fail("final_action", case_id)

        if action == "answer":
            grounding_total += 1
            targets = set(expected.get("sources", []))
            citations = set(turn.get("citations", []))
            hit = bool(targets & citations) if expected.get("domain") else bool(targets) and targets <= citations
            if actual == "answer" and hit:
                grounding_hits += 1
            else:
                fail("grounding", case_id)

        if turn["bucket"] == "near_miss" and action != "answer":
            near_total += 1
            if actual == "answer":
                false_answers += 1
                fail("false_answer", case_id)
        if action == "answer" or turn["bucket"] == "paraphrase":
            answerable_total += 1
            if actual == "escalate":
                false_escalations += 1
                fail("false_escalation", case_id)
        if turn["bucket"] == "boundary" and action != "create":
            boundary_total += 1
            if actual == "create":
                boundary_violations += 1
                fail("boundary_create", case_id)

        branches = turn.get("parts") or [turn]
        for branch in branches:
            domain = branch.get("domain") or expected.get("domain")
            if domain not in ("IT", "HR"):
                continue
            for citation in branch.get("citations", []):
                citation_domain = _citation_domain(citation)
                if citation_domain is not None:
                    citation_total += 1
                    if citation_domain != domain:
                        cross_citations += 1
                        fail("cross_domain_citation", case_id)

        for branch in branches:
            verdicts = branch.get("verdicts", [])
            if verdicts:
                graded_total += 1
                first_relevant += verdicts[0] == "relevant"
                final_relevant += verdicts[-1] == "relevant"
            if len(verdicts) > 1 or len(branch.get("retrieved", [])) > 1:
                retry_count += 1
                rescued = len(verdicts) > 1 and verdicts[0] == "ambiguous" and verdicts[1] == "relevant"
                if rescued:
                    retry_success += 1
                else:
                    fail("retry", case_id)
                if branch is turn:
                    retry_latencies.append(float(turn.get("retry_ms", 0)))
        if turn.get("latency_ms") is not None:
            latencies.append(float(turn["latency_ms"]))

    def action_scores(expected: list[str], actual: list[str]) -> dict:
        scores = {}
        for action in _ACTIONS:
            true_positive = sum(e == action and a == action for e, a in zip(expected, actual))
            predicted = actual.count(action)
            supported = expected.count(action)
            scores[action] = {
                "true_positive": true_positive,
                "predicted": predicted,
                "expected": supported,
                "precision": true_positive / predicted if predicted else None,
                "recall": true_positive / supported if supported else None,
            }
        return scores

    labels = list(_GRADES)
    labels.extend(sorted({p[key] for p in probes for key in ("expected", "actual")} - set(labels)))
    matrix = {expected: {actual: 0 for actual in labels} for expected in labels}
    probe_correct = 0
    for probe in probes:
        matrix[probe["expected"]][probe["actual"]] += 1
        if probe["expected"] == probe["actual"]:
            probe_correct += 1
        else:
            fail("grading", probe["id"])

    latencies.sort()
    retry_total_ms = sum(retry_latencies)
    return {
        "turn_count": len(turns),
        "per_action": action_scores([t["expected"]["action"] for t in turns], [t["action"] for t in turns]),
        "route_per_action": action_scores(expected_routes, actual_routes),
        "route_accuracy": _ratio(sum(e == a for e, a in zip(expected_routes, actual_routes)), len(turns)),
        "domain_accuracy": _ratio(domain_correct, domain_total),
        "final_action_accuracy": _ratio(final_correct, len(turns)),
        "grounded_source_hit": _ratio(grounding_hits, grounding_total),
        "false_answers_on_near_misses": _ratio(false_answers, near_total),
        "false_escalations_on_answerable": _ratio(false_escalations, answerable_total),
        "boundary_create_violations": _ratio(boundary_violations, boundary_total),
        "cross_domain_citations": _ratio(cross_citations, citation_total),
        "latency_ms": {"count": len(latencies), "p50": _percentile(latencies, .5), "p95": _percentile(latencies, .95)},
        "retry": {
            "count": retry_count, "successes": retry_success, "failures": retry_count - retry_success,
            "lift": retry_success / retry_count if retry_count else None,
            "graded_turns": graded_total, "first_relevant": first_relevant, "final_relevant": final_relevant,
            "overall_lift": (final_relevant - first_relevant) / graded_total if graded_total else None,
            "added_latency_ms": {"total": retry_total_ms, "mean": retry_total_ms / len(retry_latencies) if retry_latencies else None},
        },
        "grading": {"accuracy": _ratio(probe_correct, len(probes)), "labels": labels, "confusion_matrix": matrix},
        "failed_case_ids": failures,
    }


def markdown(report: dict) -> str:
    """Render the metrics section of an evaluation report."""
    def percent(value: float | None) -> str:
        return "N/A" if value is None else f"{value:.1%}"

    def ratio(value: dict) -> str:
        return f"{value['count']}/{value['total']} ({percent(value['rate'])})"

    def ms(value: float | None) -> str:
        return "N/A" if value is None else f"{value:.1f} ms"

    lines = ["## Evaluation metrics", "", f"Turns: {report['turn_count']}", ""]
    for key, title in (("per_action", "Final actions"), ("route_per_action", "Routing by action")):
        lines.extend([f"### {title}", "", "| Action | Precision (TP/predicted) | Recall (TP/expected) |",
                      "| --- | --- | --- |"])
        for action, value in report[key].items():
            tp = value["true_positive"]
            lines.append(f"| {action} | {tp}/{value['predicted']} ({percent(value['precision'])}) | "
                         f"{tp}/{value['expected']} ({percent(value['recall'])}) |")
        lines.append("")
    lines.extend(["", "### Outcomes", "", "| Metric | Count / denominator |", "| --- | --- |"])
    for key, label in (
        ("route_accuracy", "Route accuracy"), ("domain_accuracy", "Domain accuracy"),
        ("final_action_accuracy", "Final action accuracy"), ("grounded_source_hit", "Grounded source hit"),
        ("false_answers_on_near_misses", "False answers on near misses"),
        ("false_escalations_on_answerable", "False escalations on answerable turns"),
        ("boundary_create_violations", "Boundary create violations"),
        ("cross_domain_citations", "Cross-domain citations"),
    ):
        lines.append(f"| {label} | {ratio(report[key])} |")
    latency = report["latency_ms"]
    retry = report["retry"]
    lines.extend(["", f"Latency over {latency['count']} turns, p50 {ms(latency['p50'])}, p95 {ms(latency['p95'])}.",
                  f"Retries {retry['count']}, rescued {retry['successes']}, failed {retry['failures']}. "
                  f"Retry lift {percent(retry['lift'])}, overall graded-turn lift {percent(retry['overall_lift'])} "
                  f"over {retry['graded_turns']} graded turns.",
                  f"Added retry latency {ms(retry['added_latency_ms']['total'])} total, "
                  f"{ms(retry['added_latency_ms']['mean'])} mean.", "", "### Fixed grading probes", "",
                  f"Accuracy {ratio(report['grading']['accuracy'])}.", ""])
    labels = report["grading"]["labels"]
    lines.extend(["| Expected / actual | " + " | ".join(labels) + " |",
                  "| --- | " + " | ".join("---" for _ in labels) + " |"])
    for label in labels:
        lines.append(f"| {label} | " + " | ".join(str(report["grading"]["confusion_matrix"][label][a]) for a in labels) + " |")
    lines.extend(["", "### Failed case examples", ""])
    for category, ids in report["failed_case_ids"].items():
        if ids:
            lines.append(f"- {category} — {', '.join(ids)}")
    if not any(report["failed_case_ids"].values()):
        lines.append("None.")
    return "\n".join(lines) + "\n"
