"""Recompute a completed evaluation export and optionally update the README result."""
import argparse
import json
from pathlib import Path

from app.evaluation_metrics import markdown_report, metrics_for_export

START = "<!-- EVALUATION_RESULT_START -->"
END = "<!-- EVALUATION_RESULT_END -->"
ROOT = Path(__file__).resolve().parents[2]


def update_readme(data: dict, path: Path = ROOT / "README.md") -> None:
    metrics = metrics_for_export(data)
    if metrics["sample_size"] != 20 or data["snapshot"].get("dataset_kind") != "personal" or data["snapshot"].get("label_origin", "human") != "human":
        raise ValueError("README human-evaluation claims require 20 human-ranked personal roles; AI and demo labels are excluded")
    report = markdown_report(data)
    content = path.read_text(encoding="utf-8")
    if content.count(START) != 1 or content.count(END) != 1 or content.index(START) > content.index(END):
        raise ValueError("README needs exactly one ordered evaluation-result marker pair")
    before, rest = content.split(START, 1)
    _, after = rest.split(END, 1)
    path.write_text(before + START + "\n\n" + report + "\n" + END + after, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Completed evaluation JSON downloaded from the app")
    parser.add_argument("--update-readme", action="store_true", help="Replace only the marked README result section")
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    if args.update_readme:
        update_readme(data)
        print("Updated README evaluation section. Review the change before committing it.")
    else:
        print(markdown_report(data))


if __name__ == "__main__":
    main()
