"""Job-market alignment and skill-gap computation (deterministic)."""

from __future__ import annotations

from skills.datasets import JobProfiles, Taxonomy, load_job_profiles, load_taxonomy


def gap_severity(gap: int) -> str:
    return "CRITICAL" if gap >= 3 else "MAJOR" if gap == 2 else "MINOR"


def align_profiles(
    competency_scores: list[dict],
    *,
    markets: list[str] | None = None,
    profile_codes: list[str] | None = None,
    taxonomy: Taxonomy | None = None,
    profiles: JobProfiles | None = None,
) -> dict:
    taxonomy = taxonomy or load_taxonomy()
    profiles = profiles or load_job_profiles()
    by_code = {c["code"]: c for c in competency_scores}
    alignments, gaps = [], []
    for profile in profiles.profiles:
        if markets and profile.market not in markets:
            continue
        if profile_codes and profile.code not in profile_codes:
            continue
        total_w = sum(r.weight for r in profile.requirements)
        achieved = 0.0
        covered = 0
        for req in profile.requirements:
            demo = by_code.get(req.competency, {"level": 0, "score": 0.0, "signals": []})
            achieved += req.weight * min(demo["level"] / req.required_level, 1.0)
            if demo["level"] >= req.required_level:
                covered += 1
                continue
            comp = taxonomy.get(req.competency)
            weakest = sorted(demo.get("signals", []), key=lambda s: s["normalised"])[:2]
            weak_txt = ", ".join(f"{s['signal']}={s['normalised']:.2f}" for s in weakest)
            gap = req.required_level - demo["level"]
            gaps.append(
                {
                    "job_profile": profile.code,
                    "market": profile.market,
                    "competency": req.competency,
                    "required_level": req.required_level,
                    "demonstrated_level": demo["level"],
                    "demonstrated_score": demo["score"],
                    "severity": gap_severity(gap),
                    "priority": round(req.weight * gap / 5, 3),
                    "explanation": (
                        f"{profile.title} ({profile.market}) expects {comp.name} at level "
                        f"{req.required_level} (weight {req.weight:.2f}); the repository evidence "
                        f"supports level {demo['level']} (score {demo['score']:.1f}). "
                        + (f"Weakest signals: {weak_txt}." if weak_txt else "")
                    ),
                    "recommendations": comp.improvement_actions,
                }
            )
        alignments.append(
            {
                "job_profile": profile.code,
                "title": profile.title,
                "market": profile.market,
                "alignment_score": round(100 * achieved / total_w, 2),
                "covered_requirements": covered,
                "total_requirements": len(profile.requirements),
            }
        )
    alignments.sort(key=lambda a: (-a["alignment_score"], a["job_profile"]))
    gaps.sort(key=lambda g: (-g["priority"], g["job_profile"], g["competency"]))
    return {
        "dataset_version": profiles.version,
        "dataset_notice": profiles.notice,
        "alignments": alignments,
        "gaps": gaps,
    }
