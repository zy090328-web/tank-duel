# Source index

Checked on 23 December 2026.

## What is in the question files

All entries are **official past paper** questions: NSAA and ENGAA Section 1, 2016 to 2023. There are 1042 entries. Of these, 412 are 206 questions that appear word for word in both exams (`same_as`), so there are at most 836 different questions.

There are no candidate recalls and no third-party questions, because no source allowed reuse. 2024 onwards is missing: UAT-UK has not published those papers.

| Field | Where it comes from |
| --- | --- |
| Number, part, page, option letters | Read from the official paper |
| `subject` | The paper's own part title. ENGAA mixes maths and physics in each part, and so does NSAA Part E (2016 to 2019); they are not split further |
| `correct_answer` | The official answer key |
| `outside_esat_spec` | True where UAT-UK has drawn a cross over the question number |
| `question_text`, option text | Empty (`not_reproduced`): see the terms below |
| `explanation` | Empty: the official keys give letters only |

## Using it

1. `pip install pymupdf`, then `python3 index_papers.py && python3 build.py`. This downloads the papers to `pdfs/`, which git ignores, and rebuilds the files.
2. Open `practice.html` in a browser. It shows each question on its original page. Without step 1 it links to the paper on UAT-UK's server instead.

To add questions you have the right to use, add entries to `questions.json` with `text_status` set to `included`, then run `build.py`. Running `index_papers.py` again replaces `questions.json`, so keep a copy of your own entries.

## UAT-UK (official)

- Page: https://esat-tmua.ac.uk/esat-preparation-materials/
- Delivery: ordinary HTML with direct PDF links; questions are only in the PDFs.
- [Terms](https://esat-tmua.ac.uk/website-terms-of-use/): material may be viewed, downloaded and printed for personal use. All other rights are reserved, and copies may not be modified. This repository is public, so the wording is not included.
- The page also has ESAT guides for all five modules; these are not questions and are not indexed.

| Paper | Questions | Crossed out | Also in the other exam | Paper | Key |
| --- | --- | --- | --- | --- | --- |
| ENGAA 2016 | 54 | 13 | 39 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07112055/ENGAA_2016_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07112109/ENGAA_2016_S1_AnswerKey.pdf) |
| ENGAA 2017 | 54 | 13 | 10 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07112231/ENGAA_2017_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07112228/ENGAA_2017_S1_AnswerKey.pdf) |
| ENGAA 2018 | 54 | 13 | 45 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07113017/ENGAA_2018_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07113023/ENGAA_2018_S1_AnswerKey.pdf) |
| ENGAA 2019 | 40 | 10 | 36 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115511/ENGAA_2019_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115515/ENGAA_2019_S1_AnswerKey.pdf) |
| ENGAA 2020 | 40 | 10 | 20 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115613/ENGAA_2020_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115614/ENGAA_2020_S1_AnswerKey.pdf) |
| ENGAA 2021 | 40 | 10 | 19 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115611/ENGAA_2021_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115613/ENGAA_2021_S1_AnswerKey.pdf) |
| ENGAA 2022 | 40 | 10 | 18 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115611/ENGAA_2022_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115612/ENGAA_2022_S1_AnswerKey.pdf) |
| ENGAA 2023 | 40 | 10 | 19 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115605/ENGAA_2023_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07115610/ENGAA_2023_S1_AnswerKey.pdf) |
| NSAA 2016 | 90 | 9 | 39 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120539/NSAA_2016_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120540/NSAA_2016_S1_AnswerKey.pdf) |
| NSAA 2017 | 90 | 9 | 10 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120538/NSAA_2017_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120538/NSAA_2017_S1_AnswerKey.pdf) |
| NSAA 2018 | 90 | 9 | 45 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120537/NSAA_2018_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120537/NSAA_2018_S1_AnswerKey.pdf) |
| NSAA 2019 | 90 | 9 | 36 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120534/NSAA_2019_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120535/NSAA_2019_S1_AnswerKey.pdf) |
| NSAA 2020 | 80 | 0 | 20 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120533/NSAA_2020_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120535/NSAA_2020_S1_AnswerKey.pdf) |
| NSAA 2021 | 80 | 0 | 19 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120532/NSAA_2021_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120532/NSAA_2021_S1_AnswerKey.pdf) |
| NSAA 2022 | 80 | 0 | 18 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120525/NSAA_2022_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120531/NSAA_2022_S1_AnswerKey.pdf) |
| NSAA 2023 | 80 | 0 | 19 | [paper](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120523/NSAA_2023_S1_QuestionPaper.pdf) | [key](https://uat-wp.s3.eu-west-2.amazonaws.com/wp-content/uploads/2024/05/07120531/NSAA_2023_S1_AnswerKey.pdf) |

## Third-party sites (nothing copied)

| Site | What it offers | Delivery | Why nothing was taken |
| --- | --- | --- | --- |
| [MioMath](https://miomath.com/esat/past-papers) | Links to the 16 official papers; 10 candidate-recall papers for 2024 to 2026 (223 questions); 14 mocks (378 questions) | HTML page plus JavaScript bundles on assets.miomath.com, which was not reachable from here. Two worked examples are in the page itself | [Terms](https://miomath.com/terms) forbid copying, automated bulk extraction and extracting source code. Recalls need the paid Pro Max plan |
| [FrontierVUE (方添优学)](https://www.frontiervue.com/zh/guides) | By its search listing: official papers and an original mock | Not inspected | Every request, robots.txt included, got a bot check (HTTP 429). It was not bypassed, so its terms are unread |
| [TutorAura](https://www.tutoraura.com/esat/practice-tests) | Free timed tests: 27 questions for each of five modules, and an 81-question engineering test | Next.js app. The listing page holds no questions; the tests load separately and were not opened | [Terms](https://www.tutoraura.com/terms) say TutorAura or its licensors own the questions, and give no permission to reuse them. robots.txt blocks /test/ and /api/ |
| [Mintnib / Lucas Rey](https://mintnib.com/esat/practice-papers/) | 150 original questions with worked solutions, including four sample papers. The old lucasrey.com practice page redirects here | Static HTML pages, with a PDF for the sample paper that was checked | [Terms](https://mintnib.com/terms/) allow short quotes with a link, but not whole questions or solutions |

The third-party counts are the sites' own figures.

## Checks made

- Each paper's question count matches the number expected for that exam and year, and every answer is one of the options found.
- All 1042 answers were read by two different parsers, with no differences.
- All 125 crosses are matched to a question.
- The 206 repeated questions have the same answer in both keys.
- For NSAA 2021 to 2023, the subject in the key matches the part in the paper.
