from __future__ import annotations

import pytest

from app.resume import detect_skills
from app import scoring
from app.scoring import score_job


@pytest.mark.parametrize(
    ("text", "canonical"),
    [
        ("I write Python scripts for data tasks.", "python"),
        ("I develop Java applications.", "java"),
        ("I build JavaScript interfaces.", "javascript"),
        ("I use TypeScript in web projects.", "typescript"),
        ("I build React interfaces.", "react"),
        ("I deploy services with Node.js.", "node.js"),
        ("I build APIs with FastAPI.", "fastapi"),
        ("I maintain Django applications.", "django"),
        ("I built a Flask app.", "flask"),
        ("I write SQL queries.", "sql"),
        ("I use PostgreSQL databases.", "postgresql"),
        ("I use MySQL for application data.", "mysql"),
        ("I maintain MongoDB collections.", "mongodb"),
        ("I deploy services on AWS.", "aws"),
        ("I work with Microsoft Azure.", "azure"),
        ("I package applications with Docker.", "docker"),
        ("I deploy containers to Kubernetes.", "kubernetes"),
        ("I use Git for version control.", "git"),
        ("I build machine learning models.", "machine learning"),
        ("I experiment with deep learning.", "deep learning"),
        ("I train models with PyTorch.", "pytorch"),
        ("I use TensorFlow for model training.", "tensorflow"),
        ("I analyze data with pandas.", "pandas"),
        ("I use NumPy for numerical work.", "numpy"),
        ("I train classifiers with scikit-learn.", "scikit-learn"),
        ("I work on natural language processing (NLP).", "nlp"),
        ("I perform data analysis for product metrics.", "data analysis"),
        ("I build REST APIs for internal tools.", "rest api"),
        ("I structure pages with HTML.", "html"),
        ("I style pages with CSS.", "css"),
        ("I develop native modules in C++.", "c++"),
        ("I build Go services.", "go"),
        ("I wrote the command-line tool in Rust.", "rust"),
        ("I administer Linux servers.", "linux"),
    ],
)
def test_every_legacy_skill_is_detected_from_natural_text(text: str, canonical: str):
    assert canonical in detect_skills(text)


@pytest.mark.parametrize(
    ("text", "canonical"),
    [
        ("We use nodejs for backend services.", "node.js"),
        ("I build interfaces with ReactJS.", "react"),
        ("I train estimators with sklearn.", "scikit-learn"),
        ("I deploy workloads on k8s.", "kubernetes"),
        ("I query Postgres databases.", "postgresql"),
        ("I build services with Golang.", "go"),
        ("I implement REST APIs.", "rest api"),
        ("I use ML models for recommendations.", "machine learning"),
        ("I maintain C# applications.", "c#"),
        ("I deploy applications to .NET.", ".net"),
        ("I create reports in Power BI.", "power bi"),
        ("I plot results with Matplotlib.", "matplotlib"),
        ("I process records with Apache Spark.", "spark"),
    ],
)
def test_aliases_return_canonical_names(text: str, canonical: str):
    assert canonical in detect_skills(text)


def test_skill_and_alias_occurrences_do_not_duplicate_canonical_output():
    skills = detect_skills("I use scikit-learn and sklearn, React and ReactJS.")
    assert skills.count("scikit-learn") == 1
    assert skills.count("react") == 1


@pytest.mark.parametrize(
    "text",
    [
        "Go beyond expectations.",
        "We will go to market next quarter.",
        "The R&D team will review the project.",
        "We excel at teamwork.",
        "Spark curiosity with an interesting question.",
        "Swift response times matter to customers.",
        "C-level executives attended the meeting.",
    ],
)
def test_ambiguous_plain_english_phrases_are_not_skills(text: str):
    detected = detect_skills(text)
    assert not set(detected).intersection({"go", "r", "c", "excel", "spark", "swift"})


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Python, R, Spark and Tableau", {"python", "r", "spark", "tableau"}),
        ("Excel, SQL and VBA", {"excel", "sql"}),
        ("Swift and Kotlin", {"swift", "kotlin"}),
        ("Julia and Python", {"julia", "python"}),
        ("C++/Python, Java, and Go", {"c++", "python", "java", "go"}),
    ],
)
def test_ambiguous_skills_are_allowed_in_technical_lists(text: str, expected: set[str]):
    assert expected.issubset(detect_skills(text))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("C++/Python", {"c++", "python"}),
        ("Python, Java, and Go.", {"python", "java", "go"}),
        ("(React)", {"react"}),
        ("node.js/express", {"node.js", "express.js"}),
    ],
)
def test_punctuation_around_skills(text: str, expected: set[str]):
    assert expected.issubset(detect_skills(text))


def test_skill_detection_order_is_deterministic():
    text = "Go programming, Python, React, and SQL."
    expected = detect_skills(text)
    assert expected == ["python", "go", "sql", "react"]
    assert detect_skills(text) == expected


@pytest.mark.parametrize("text", ["", "A short sentence with no relevant tools."])
def test_empty_or_no_skill_text_returns_empty_list(text: str):
    assert detect_skills(text) == []


@pytest.mark.parametrize(
    ("text", "forbidden"),
    [
        ("Go beyond expectations", {"go"}),
        ("we will go to market", {"go"}),
        ("R&D team", {"r"}),
        ("we excel at teamwork", {"excel"}),
        ("spark curiosity", {"spark"}),
        ("swift response times", {"swift"}),
        ("C-level executives", {"c"}),
        ("assembly line", {"assembly"}),
        ("TS/SCI clearance", {"typescript"}),
    ],
)
def test_ambiguous_and_clearance_phrases_do_not_match(text: str, forbidden: set[str]):
    assert not forbidden.intersection(detect_skills(text))


@pytest.mark.parametrize(
    "text",
    ["assembly", "assembly line", "TS/SCI clearance"],
)
def test_bare_assembly_and_ts_sci_are_not_skills(text: str):
    assert not set(detect_skills(text)).intersection({"assembly", "typescript"})


@pytest.mark.parametrize(
    "text",
    ["assembly language", "x86 assembly", "ARM assembly", "asm"],
)
def test_assembly_requires_or_uses_technical_context(text: str):
    assert "assembly" in detect_skills(text)


def test_score_job_matches_and_reports_missing_expanded_vocabulary():
    score, matched, missing = score_job(
        "I use Apache Spark and Python to process sample data.",
        "Data Engineering Intern",
        "Use Apache Spark, Tableau, and Python to prepare reporting datasets.",
    )
    assert score > 0
    assert matched == ["python", "spark"]
    assert missing == ["tableau"]


def test_score_job_reuses_detected_resume_skills(monkeypatch):
    scoring._resume_skills.cache_clear()
    detected_texts = []
    original_detect_skills = scoring.detect_skills

    def counting_detector(text: str) -> list[str]:
        detected_texts.append(text)
        return original_detect_skills(text)

    monkeypatch.setattr(scoring, "detect_skills", counting_detector)
    resume = "Unique cached resume with Python, Spark and SQL."
    score_job(resume, "Data Intern", "Use Python and SQL.")
    score_job(resume, "Backend Intern", "Use Python and Docker.")

    assert detected_texts.count(resume) == 1
    scoring._resume_skills.cache_clear()


@pytest.mark.parametrize(
    ("resume", "title", "description", "expected_score"),
    [
        (
            "Python developer with SQL projects and experience.",
            "Data Intern",
            "Use Python, SQL, Docker, and AWS to build services.",
            65,
        ),
        (
            "React developer building user interfaces.",
            "Frontend Intern",
            "Build React, TypeScript, and CSS interfaces for customers.",
            44,
        ),
        (
            "Java developer with SQL database project experience.",
            "Java Developer Intern",
            "Build Java services that query PostgreSQL and use Docker.",
            53,
        ),
    ],
)
def test_old_skill_score_results_remain_stable(
    resume: str, title: str, description: str, expected_score: int
):
    score, _, _ = score_job(resume, title, description)
    assert score == pytest.approx(expected_score, abs=1)
