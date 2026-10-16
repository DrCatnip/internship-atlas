from __future__ import annotations

import re

RULE_VERSION = "eligibility-1"


def check_eligibility(profile: dict, title: str, description: str) -> dict:
    """Conservative signals only. Missing evidence never means proven ineligible."""
    issues = []
    education = set(profile.get("degrees", []))
    sentences = [title] + re.split(r"(?<=[.!?;])\s+|\n+", description)
    phd_required = []
    for sentence in sentences:
        if not re.search(r"\bph\.?d\b|doctoral|doctorate", sentence, re.I):
            continue
        if re.search(r"preferred|nice.to.have|optional|not required|not mandatory|or equivalent|master|bachelor|\bm\.?s\b|\bm\.?sc\b|undergrad", sentence, re.I):
            continue
        if sentence == title or re.search(r"must|required|enrolled|pursuing|candidate|qualifications", sentence, re.I):
            phd_required.append(sentence[:350])
    if phd_required and "phd" not in education:
        issues.append({"kind": "degree", "status": "potential_mismatch" if education else "unknown", "requirement": phd_required[0], "reason": "Doctoral study is requested; the resume does not document a PhD program."})
    for sentence in sentences:
        if re.search(r"graduat(?:e|ing|ion)", sentence, re.I) and re.search(r"must|required|between|expected|graduating|graduation date", sentence, re.I) and not re.search(r"preferred|or equivalent", sentence, re.I):
            years = [int(year) for year in re.findall(r"\b20\d{2}\b", sentence)]
            if years:
                candidate = profile.get("graduation_year")
                mismatch = candidate is not None and not min(years) <= candidate <= max(years)
                issues.append({"kind": "graduation", "status": "potential_mismatch" if mismatch else "unknown" if candidate is None else "supported", "requirement": sentence[:350], "reason": "Confirm the required graduation window." if not mismatch else "The stated graduation year falls outside this window."})
                break
    for kind, pattern, reason in [
        ("authorization", r"citizenship|citizen\b|authorized to work|work authori[sz]ation|visa sponsorship|sponsorship.*(?:not|unavailable)|(?:no|without).*sponsorship", "Work authorization and sponsorship eligibility are not confirmed by this profile."),
        ("enrollment", r"currently enrolled|currently pursuing|must be enrolled", "Confirm current enrollment and any return-to-study requirement."),
    ]:
        sentence = next((s for s in sentences if re.search(pattern, s, re.I)), None)
        if sentence:
            supported = kind == "enrollment" and profile.get("current_student") is True
            issues.append({"kind": kind, "status": "supported" if supported else "unknown", "requirement": sentence[:350], "reason": reason})
    issues.append({"kind": "location", "status": "unknown", "requirement": "Location and work arrangement", "reason": "Your preferred location and ability to work there have not been confirmed."})
    status = "potential_mismatch" if any(issue["status"] == "potential_mismatch" for issue in issues) else "needs_confirmation"
    return {"status": status, "issues": issues}
