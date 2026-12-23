#!/usr/bin/env python3
"""Validate questions.json, then write questions.csv and questions.js.

questions.js holds the same data for practice.html, because a page opened from
disk (file://) is not allowed to fetch a JSON file.

Usage: python3 build.py [folder]    (default: this script's folder)
"""
import csv, json, pathlib, sys

FIELDS = ["id", "year", "exam", "section", "subject", "question_number",
          "question_text", "text_status", "choices", "correct_answer",
          "explanation", "outside_esat_spec", "source_url", "source_page",
          "answer_source_url", "classification", "same_as", "notes"]
CLASSES = {"official_past_paper", "candidate_recall", "third_party_original"}
# included: wording may be reused. not_reproduced: read it at source_url.
TEXT = {"included", "not_reproduced"}


def check(qs):
    errors, seen = [], set()
    for i, q in enumerate(qs):
        def bad(msg):
            errors.append(f"[{i}] {q.get('id')}: {msg}")
        if set(q) != set(FIELDS):
            bad(f"fields differ: {sorted(set(q) ^ set(FIELDS))}")
            continue
        if q["id"] in seen:
            bad("duplicate id")
        seen.add(q["id"])
        if q["classification"] not in CLASSES:
            bad("unknown classification")
        if q["text_status"] not in TEXT:
            bad("unknown text_status")
        if (q["text_status"] == "included") != bool(q["question_text"]):
            bad("question_text and text_status disagree")
        if not str(q["source_url"]).startswith("https://"):
            bad("source_url missing")
        if q["correct_answer"] and not q["answer_source_url"]:
            bad("answer has no source")
        labels = [c["label"] for c in q["choices"]]
        if len(labels) < 2 or len(set(labels)) != len(labels):
            bad("needs at least two distinct choices")
        if q["correct_answer"] and q["correct_answer"] not in labels:
            bad("answer is not one of the choices")
    for q in qs:
        for other in q.get("same_as", []):
            if other not in seen:
                errors.append(f"{q['id']}: same_as names unknown {other}")
    return errors


def main():
    d = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else pathlib.Path(__file__).parent)
    qs = json.loads((d / "questions.json").read_text("utf-8"))
    errors = check(qs)
    if errors:
        sys.exit("\n".join(errors))
    with open(d / "questions.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        for q in qs:
            w.writerow({**q, "choices": json.dumps(q["choices"], ensure_ascii=False),
                        "same_as": " ".join(q["same_as"])})
    data = json.dumps(qs, ensure_ascii=False).replace("<", "\\u003c")
    (d / "questions.js").write_text(f"window.QUESTIONS = {data};\n", "utf-8")
    print(f"{len(qs)} questions, "
          f"{sum(bool(q['correct_answer']) for q in qs)} with a sourced answer")


if __name__ == "__main__":
    main()
