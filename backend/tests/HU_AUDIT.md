# Hashemite University plan audit, issue #20

Reviewed the supplied 36 PDFs (267 pages), 42 catalog rows and 283 timetable rows
for term 2026-2. The scheduled dataset is a **partial CS example**. It cannot
certify eligibility for all six programs or both cohorts.

## Year and program coverage

Counts below use distinct course numbers across English pages 2–10, including
elective choices and placement tests. Leading zeros were removed only for
comparison. Each pair is 2022 / 2026. Added and removed refer to codes, which
can change even when a title stays the same.

| Program | Plan codes | In catalog | In timetable | Added | Removed |
|---|---:|---:|---:|---:|---:|
| Data Science and AI | 115 / 118 | 16 / 15 | 38 / 37 | 9 | 6 |
| BIT | 117 / 120 | 20 / 18 | 33 / 33 | 22 | 19 |
| CIS | 119 / 123 | 11 / 25 | 24 / 38 | 34 | 30 |
| CS | 119 / 120 | 37 / 36 | 28 / 29 | 7 | 6 |
| Cyber Security (CSE) | 119 / 120 | 26 / 22 | 36 / 36 | 6 | 5 |
| Software Engineering | 112 / 115 | 19 / 18 | 35 / 30 | 11 | 8 |

All matching codes agreed on credits. Only 20 of 99 distinct timetable codes
occur in the catalog. Absence from a timetable means no matching offering for
that term. Similar names alone cannot establish an equivalent course.

English page 1 and the compulsory tables give 18 university, 22 faculty and
71 specialization credits. Add 12 specialization electives and 9 university
electives for 132. **BIT 2026** instead specifies 15 university electives and
138 total. Its Arabic cover also shows 138. All six English plans replace
110101152 with 2010042101 in the faculty list in 2026, yet several prerequisites
still cite 110101152. CS adds the two-credit 2610011251 lab alongside
1910011250 and the one-credit 151002311 lab alongside 151002310.

The Arabic CIS and CS files under 2022 each display **2026** on page 1.
Each matches all 11 rendered pages of its 2026 counterpart. File sizes match
within each pair (785720 and 765469 bytes respectively), but bytes differ.
SHA-256 prefixes for CIS are 54e9b1bd0599 / ca64c9f93cc3 and for CS
488f7db57a14 / ff4e1b86bec1. Use the English documents for these year comparisons.
The remaining Arabic covers follow their folder years. Arabic review used
cover and page-image comparison, not independent transcription of every cell.

## Prerequisite and corequisite review

Reviewed all six guidance documents and six trees visually. These include
older curricula (CS tree 2019, CIS guidance 2020, SE guidance 2015). The SE
guide is title-based. Do not infer a cohort or exact code from a title.

- CS tree, years 1–2, draws the arrow from the Object Oriented 1 **lab**
  1910011111 to Data Structures 1910011250. English p.6 agrees in 11 plans.
  CS guidance p.2 and the catalog use lecture 1910011110. CIS 2022 instead
  uses 151001250 with 151001111 OR 111001111. The catalog's lecture/lab
  pairing reduces the difference for new registrations, but transfer histories
  can contain only one. Keep both source interpretations visible in review.
- Cyber, AI and CIS trees also show a lab-to-structures path. BIT connects
  structures and databases with a double arrow. Its guide puts structures
  before databases. SE draws structures before databases. The CS catalog
  requires 1910011250 for 151002240, whereas English CS p.7 prints 151001250.
  The CIS guide uses older 151001-series codes. Cyber and AI guidance use
  1910011111 for structures. No automatic cross-code substitutions are safe.
- CS p.7 requires 1910011101 for 1910011110, while the catalog requires
  1910011100. CS pp.6–7 mark labs synchronous with their lectures. The catalog
  enforces both directions for the programming, object-oriented, visual and
  database pairs. General Physics Lab 110102103 is synchronous in p.8 but
  the catalog requires prior completion of 1701081136.
- CS p.7 uses 1910011123 for Networks and Operating Systems. The CS tree
  and catalog go through 110408240. Numerical Methods on p.8 adds 111001110
  to 110101241. Internet Programming and Computer Design print alternatives.
  The current flat prerequisite list cannot represent OR or alias resolution.
- The CS tree and guide show 80 hours for Project 1 and 90 for training.
  The guide lists training as 111002490, the catalog as 1910011480. The other
  trees show program-specific project and training codes. Never apply these
  CS gates globally. The CS guide's university split (12 + 15) also differs
  from the two English CS covers (18 + 9).

## Engine behavior and verification

The database keys courses by dataset and code. A catalog's year is a study
level. There is no automatic major/cohort selection. Use separate validated
datasets and explicit bucket categories. The main CSV omits category, so
its default required category cannot enforce each program's elective limits.
R1 checks passed codes and hour gates, R2 checks corequisites, and R6 checks
offerings. This audit leaves conflicting official data unchanged.

English p.10 assigns zero degree hours to placement requirements. Older CS/CIS
use 111405098/099, newer plans use 121601099 and 121602099. Tests cover all
12 supplied Jordan grade points including D at 1.50 and F at zero. This is
a software scale check, not a claim that the plan PDFs define grading policy.
Cleared remedials now satisfy code checks without adding GPA or plan credits.
The existing inclusive completed-hours field still includes exemptions.
The two-column report parser now retains an explicit university elective
target and recomputes completion from passes. It does not infer BIT from names.

Run from backend with the ignored resources installed and English Tesseract
available. The optional scan uses fixed columns for this specific edition.
Review source pages on OCR failures before changing expectations.

```sh
HU_OCR=1 OMP_THREAD_LIMIT=1 python -m pytest -q
```
