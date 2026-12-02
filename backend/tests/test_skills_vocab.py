from __future__ import annotations

from app import skills_vocab
from app.resume import SKILLS, detect_skills


EXISTING_SKILLS = {
    "python", "java", "javascript", "typescript", "react", "node.js", "fastapi",
    "django", "flask", "sql", "postgresql", "mysql", "mongodb", "aws", "azure",
    "docker", "kubernetes", "git", "machine learning", "deep learning", "pytorch",
    "tensorflow", "pandas", "numpy", "scikit-learn", "nlp", "data analysis",
    "rest api", "html", "css", "c++", "go", "rust", "linux",
}


def test_vocabulary_keeps_legacy_names_and_is_bounded():
    assert 250 <= len(SKILLS) <= 350
    assert len(SKILLS) == len(set(SKILLS))
    assert EXISTING_SKILLS.issubset(SKILLS)
    assert skills_vocab.SKILLS_VERSION == "skills-2"


def test_aliases_punctuation_and_simple_plurals():
    text = "node.js nodejs, ReactJS, sklearn, k8s, Postgres, Golang, REST APIs, C#, .NET, C++."
    detected = detect_skills(text)
    assert {"node.js", "react", "scikit-learn", "kubernetes", "postgresql", "go", "rest api", "c#", ".net", "c++"}.issubset(detected)
    assert "javascript" not in detected
    assert "javascript" in detect_skills("JavaScript and JS frameworks")
    assert detect_skills("Python developers use REST APIs and Docker containers.") == [
        "python", "docker", "rest api",
    ]


def test_ambiguous_names_need_technical_context():
    ordinary = "I go to work, take a rest, and excel at writing. A spark flew during a swift walk. Java coffee and rust on metal."
    assert not set(detect_skills(ordinary)).intersection(
        {"go", "r", "c", "excel", "spark", "swift", "java", "rust"}
    )

    technical = "Skills: Go, R, C, Excel, Spark, Swift, Java, Rust."
    assert {"go", "r", "c", "excel", "spark", "swift", "java", "rust"}.issubset(
        detect_skills(technical)
    )
    assert "node.js" not in detect_skills("The graph has a node with several edges.")
    assert "express.js" not in detect_skills("I express interest in the project.")
    assert "pandas" not in detect_skills("Pandas live in bamboo forests.")


def test_skill_order_is_deterministic_and_regexes_are_compiled_once(monkeypatch):
    matchers = dict(skills_vocab._SKILL_PATTERNS)
    ambiguous_matchers = dict(skills_vocab._AMBIGUOUS_PATTERNS)
    monkeypatch.setattr(skills_vocab, "_compile_aliases", lambda *_: (_ for _ in ()).throw(AssertionError("compiled during detection")))

    first = detect_skills("React, Python, REST APIs, Kubernetes, Python")
    second = detect_skills("Kubernetes, REST APIs, Python, React")

    assert first == second == ["python", "react", "kubernetes", "rest api"]
    assert skills_vocab._SKILL_PATTERNS == matchers
    assert skills_vocab._AMBIGUOUS_PATTERNS == ambiguous_matchers

