"""Write the student's Stage 3 submission cover from explicitly supplied details."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--student-id", required=True)
    args = parser.parse_args()
    name, student_id = args.name.strip(), args.student_id.strip()
    if (not name or not student_id or any(c in name + student_id for c in "\r\n\t")
            or name == "Your Name"
            or student_id == "Your Student ID"):
        parser.error("Supply the student's actual name and student ID, without control characters")
    root = Path(__file__).resolve().parents[1]
    folder = root / "docs/stage03"
    english = ("# Stage 3 Submission Cover\n\n" + f"Student name: {name}\n\n"
               + f"Student ID: {student_id}\n\n"
               + "Project: TradingAgents Group Project 37\n\n"
               + "Responsibility: Trader and the three risk analysts, risk voting and handoff.\n")
    (folder / "Stage03_Author_EN.md").write_text(english, encoding="utf-8")
    manifest = folder / "governance/file-manifest.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["files"] = sorted(set(data["files"]) | {"docs/stage03/Stage03_Author_EN.md"})
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("English cover written. Review and stage the cover and updated manifest.")


if __name__ == "__main__":
    main()
