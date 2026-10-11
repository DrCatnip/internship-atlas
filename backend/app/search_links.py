from urllib.parse import urlencode


def external_searches(skills: list[str]) -> list[dict]:
    # Only a recognized skill is included in these links, never resume text.
    query = f"{skills[0]} internship" if skills else "internship"
    return [
        {"name": "LinkedIn", "url": "https://www.linkedin.com/jobs/search/?" + urlencode({"keywords": query, "f_E": "1"}), "kind": "Job site"},
        {"name": "Indeed", "url": "https://www.indeed.com/jobs?" + urlencode({"q": query}), "kind": "Job site"},
        {"name": "Internshala", "url": "https://internshala.com/internships/", "kind": "Job site"},
        {"name": "Google Careers", "url": "https://www.google.com/about/careers/applications/jobs/results/?q=intern", "kind": "Employer"},
        {"name": "Microsoft Careers", "url": "https://careers.microsoft.com/v2/global/en/search.html?query=internship", "kind": "Employer"},
        {"name": "Amazon Jobs", "url": "https://www.amazon.jobs/en/search?base_query=intern", "kind": "Employer"},
    ]
