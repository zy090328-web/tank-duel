#!/usr/bin/env python3
"""Index the official NSAA and ENGAA Section 1 papers listed by UAT-UK.

Downloads the papers and answer keys to pdfs/ (kept out of git: UAT-UK allows
downloads for personal use, not republishing) and writes questions.json with
facts about each question: number, part, page, option letters, answer letter.
The wording is not copied; practice.html shows the original PDF page instead.

Needs PyMuPDF:  pip install pymupdf
Usage:          python3 index_papers.py && python3 build.py
"""
import json, pathlib, re, sys, time, urllib.request
import pymupdf

HERE = pathlib.Path(__file__).parent
PDFS = HERE / "pdfs"
INDEX = "https://esat-tmua.ac.uk/esat-preparation-materials/"
LINK = re.compile(r'https://uat-wp\.s3\.[^"]+/((ENGAA|NSAA)_(\d{4})_S1_(QuestionPaper|AnswerKey)\.pdf)')
PART = re.compile(r"PART ([A-E])\s+([A-Z][A-Za-z ]+?)\s*$", re.M)
# How many questions the papers' own front pages announce.
EXPECTED = {"ENGAA": lambda y: 54 if y <= 2018 else 40,
            "NSAA": lambda y: 90 if y <= 2019 else 80}
KEY_TAG = {"MATH": "Mathematics", "PHYS": "Physics", "CHEM": "Chemistry", "BIOL": "Biology"}


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def crosses(page):
    """Boxes of the small crosses UAT-UK draws over out-of-specification numbers."""
    for g in page.get_drawings():
        r = g["rect"]
        if [i[0] for i in g["items"]] == ["l", "l"] and 8 < r.width < 18 and 8 < r.height < 18:
            yield r


def read_paper(path):
    """Return {number: {page, part, subject, labels, crossed}}."""
    found, part, want = {}, None, 1
    for n, page in enumerate(pymupdf.open(path), 1):
        text = page.get_text()
        heads = [] if "...." in text else PART.findall(text)
        if heads:
            part = heads[-1]
        if part is None:
            continue
        spans = [s for b in page.get_text("dict")["blocks"] for l in b.get("lines", [])
                 for s in l["spans"] if "Bold" in s["font"] and s["text"].strip()]
        spans.sort(key=lambda s: (round(s["bbox"][1]), s["bbox"][0]))
        marks = list(crosses(page))
        for s in spans:
            t, box = s["text"].strip(), pymupdf.Rect(s["bbox"])
            if t == str(want) and box.x0 < 85 and box.y0 < 780:
                found[want] = dict(page=n, part=part[0], subject=part[1].strip(), labels=[], bold=set(), top=box.y0, left=box.x0,
                                   crossed=any(box.intersects(m) for m in marks))
                want += 1
            elif want > 1:
                labels = found[want - 1]["labels"]
                found[want - 1]["bold"].add(t)
                if t == chr(65 + len(labels)):
                    labels.append(t)
    for q in found.values():
        # Options printed on a graph's curves are not in reading order.
        run = [c for c in "ABCDEFGH" if set("ABCDEFGH"[:ord(c) - 64]) <= q["bold"]]
        if len(run) > len(q["labels"]):
            q["graph_labels"], q["labels"] = q["labels"], run
    return found


def add_wording(path, qs):
    """Reduce each question's wording to bare letters and digits, only to spot repeats."""
    doc = pymupdf.open(path)
    for n, q in qs.items():
        after = qs.get(n + 1)
        end = after["top"] - 2 if after and after["page"] == q["page"] else 780
        page = doc[q["page"] - 1]
        clip = pymupdf.Rect(q["left"] + 20, q["top"] - 2, page.rect.width, end)
        q["wording"] = re.sub(r"[^a-z0-9]", "", page.get_text(clip=clip, sort=True).lower())


def note_repeats(rows, wording):
    """The two exams share questions: say so in both entries."""
    groups = {}
    for row in rows:
        if len(wording[row["id"]]) >= 40:
            groups.setdefault((row["year"], wording[row["id"]]), []).append(row)
    for same in groups.values():
        for row in same:
            row["same_as"] = [o["id"] for o in same if o is not row]
        if len({row["correct_answer"] for row in same}) > 1:
            yield f"repeated question with different answers: {[row['id'] for row in same]}"


def read_key(path):
    text = "\n".join(p.get_text() for p in pymupdf.open(path))
    pairs = re.findall(r"^\s*Q?(\d{1,2})\s+([A-H])\s*(?:\n\s*(MATH|PHYS|CHEM|BIOL)\b)?", text, re.M)
    key = {}
    for n, a, tag in pairs:
        if int(n) in key:
            sys.exit(f"{path.name}: question {n} appears twice in the key")
        key[int(n)] = (a, KEY_TAG.get(tag))
    return key


def main():
    PDFS.mkdir(exist_ok=True)
    links = {m[1]: m[0] for m in LINK.finditer(get(INDEX).decode("utf-8"))}
    for name, url in links.items():
        if not (PDFS / name).exists():
            (PDFS / name).write_bytes(get(url))
            time.sleep(1)
    papers = sorted(n for n in links if n.endswith("QuestionPaper.pdf"))
    (PDFS / "available.js").write_text(f"window.LOCAL_PDFS = {json.dumps(papers)};\n")

    out, problems, wording = [], [], {}
    for name in papers:
        exam, year = name.split("_")[0], int(name.split("_")[1])
        key_name = name.replace("QuestionPaper", "AnswerKey")
        qs, key = read_paper(PDFS / name), read_key(PDFS / key_name)
        add_wording(PDFS / name, qs)
        want = set(range(1, EXPECTED[exam](year) + 1))
        if set(qs) != want or set(key) != want:
            problems.append(f"{name}: expected {len(want)}, found {len(qs)} questions and {len(key)} answers")
        for n, q in sorted(qs.items()):
            answer, tag = key.get(n, (None, None))
            if len(q["labels"]) < 4 or answer not in q["labels"]:
                problems.append(f"{name} Q{n} page {q['page']}: options {q['labels']}, answer {answer}")
            if tag and tag != q["subject"]:
                problems.append(f"{name} Q{n}: paper says {q['subject']}, key says {tag}")
            qid = f"{exam}-{year}-S1-Q{n:02}"
            wording[qid] = q["wording"]
            out.append({
                "id": qid, "year": year, "exam": exam,
                "section": f"Section 1 Part {q['part']}", "subject": q["subject"],
                "question_number": n, "question_text": None, "text_status": "not_reproduced",
                "choices": [{"label": l, "text": None} for l in q["labels"]],
                "correct_answer": answer, "explanation": None,
                "outside_esat_spec": q["crossed"],
                "source_url": links[name], "source_page": q["page"],
                "answer_source_url": links[key_name],
                "classification": "official_past_paper", "same_as": [], "notes": None})
    problems += note_repeats(out, wording)
    if problems:
        sys.exit("\n".join(problems))
    (HERE / "questions.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"{len(papers)} papers, {len(out)} questions, "
          f"{sum(bool(q['same_as']) for q in out)} of them repeated in the other exam, "
          f"{sum(q['outside_esat_spec'] for q in out)} marked outside the ESAT specification")


if __name__ == "__main__":
    main()
