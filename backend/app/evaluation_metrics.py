"""Pure metrics on complete, unique rankings of the same role set."""
from __future__ import annotations


def compare_rankings(reference: list[int], predicted: list[int], labels: dict | None = None) -> dict:
    count = len(reference)
    if count < 2 or len(set(reference)) != count or len(predicted) != count or set(reference) != set(predicted):
        raise ValueError("Both rankings must contain the same unique role IDs")
    positions = {job_id: rank for rank, job_id in enumerate(predicted)}
    concordant = sum(positions[left] < positions[right] for i, left in enumerate(reference) for right in reference[i + 1:])
    pairs = count * (count - 1) // 2
    squared_distance = sum((rank - positions[job_id]) ** 2 for rank, job_id in enumerate(reference))
    k = min(5, count)
    overlap = len(set(reference[:k]) & set(predicted[:k]))
    judgments = [(labels or {}).get(str(job_id), {}).get("relevance") for job_id in predicted[:k]]
    return {
        "pairwise_agreement": round(concordant / pairs, 6),
        "agreeing_pairs": concordant, "comparable_pairs": pairs,
        "spearman_rho": round(1 - 6 * squared_distance / (count * (count * count - 1)), 6),
        "top_five_overlap": {"shared": overlap, "denominator": k},
        "top_five_judgments": {"suitable": judgments.count("suitable"), "unsuitable": judgments.count("unsuitable"), "uncertain": judgments.count("uncertain"), "unlabeled": judgments.count(None), "denominator": k},
    }


def metrics_for_export(data: dict) -> dict:
    if data.get("status") != "completed":
        raise ValueError("Complete the reference ranking before calculating final metrics")
    snapshot = data["snapshot"]
    labels = data["labels"]
    ids = [role["id"] for role in snapshot["roles"]]
    if set(labels) != {str(job_id) for job_id in ids}:
        raise ValueError("Every sampled role needs a reference rank")
    ranks = [labels[str(job_id)].get("rank") for job_id in ids]
    if any(type(rank) is not int for rank in ranks) or sorted(ranks) != list(range(1, len(ids) + 1)):
        raise ValueError("Reference ranks must be a complete permutation without ties")
    human = sorted(ids, key=lambda job_id: labels[str(job_id)]["rank"])
    result = {"sample_size": len(ids), "app": compare_rankings(human, snapshot["app_order"], labels), "local": compare_rankings(human, snapshot["local_order"], labels), "agent": None}
    agent = snapshot.get("agent")
    if agent:
        selected = agent["job_ids"]
        if len(set(selected)) != len(selected) or not set(selected).issubset(ids):
            raise ValueError("Agent selections must be unique roles in the evaluation snapshot")
        k = min(5, len(ids))
        result["agent"] = {"returned": len(selected), "top_five_overlap": {"shared": len(set(human[:k]) & set(selected[:5])), "denominator": k}, "note": "Agent shortlist was generated from the wider inventory before the sample was frozen; this is a pooled-sample comparison, not a full agent ranking."}
    return result


def markdown_report(data: dict) -> str:
    metrics = metrics_for_export(data)
    snapshot = data["snapshot"]
    app, local = metrics["app"], metrics["local"]
    n = metrics["sample_size"]
    overlap = app["top_five_overlap"]
    claim = f"On {n} manually ranked internships for one resume, the app achieved {app['pairwise_agreement'] * 100:.2f}% pairwise agreement across {app['comparable_pairs']} comparisons, with {overlap['shared']}/{overlap['denominator']} top-five overlap."
    if snapshot.get("dataset_kind") != "personal":
        claim = "Synthetic/demo evaluation only. This result is not evidence of real-resume recommendation quality."
    elif snapshot.get("label_origin", "human") != "human":
        claim = f"AI-generated reference ranking of {n} internships: {app['pairwise_agreement'] * 100:.2f}% pairwise agreement across {app['comparable_pairs']} comparisons, with {overlap['shared']}/{overlap['denominator']} top-five overlap. This measures agreement with AI judgment, not human validation."
    lines = ["## Evaluation result", "", claim, "", f"- Evaluation ID: {data['id']}; frozen at {data['created_at']}.", f"- Resume version: `{data['resume_hash'][:12]}`; {n} unique ranks, no ties.", f"- Ranking version: `{snapshot.get('ranking_version', 'not recorded (legacy)')}`; skill vocabulary: `{snapshot.get('skills_version', 'not recorded (legacy)')}`.", f"- Sampling: {snapshot['sampling_method']}", "- App order includes its eligibility ordering and any cached AI scores. Local baseline uses only local text/skill scores.", f"- App Spearman correlation: {app['spearman_rho']:.4f}.", f"- Local baseline: {local['pairwise_agreement'] * 100:.2f}% pairwise agreement; Spearman {local['spearman_rho']:.4f}; top-five overlap {local['top_five_overlap']['shared']}/{local['top_five_overlap']['denominator']}."]
    lines.append(f"- Reference labels: {snapshot.get('label_origin', 'human')}.")
    if metrics["agent"]:
        agent = metrics["agent"]
        lines.append(f"- Agent shortlist: {agent['top_five_overlap']['shared']}/{agent['top_five_overlap']['denominator']} top-five overlap; {agent['returned']} roles returned. {agent['note']}")
    else:
        lines.append("- Agent comparison: unavailable; no matching completed agent shortlist existed at snapshot creation.")
    judgments = app["top_five_judgments"]
    lines.extend([f"- App top-five relevance labels: {judgments['suitable']} suitable, {judgments['unsuitable']} unsuitable, {judgments['uncertain']} uncertain, {judgments['unlabeled']} unlabeled.", "", "This is one small personal evaluation on a deliberately pooled sample, not a general accuracy benchmark. The app's top recommendations and score-range samples are overrepresented. Labels are locked after the first comparison is revealed.", ""])
    return "\n".join(lines)
