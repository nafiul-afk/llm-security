"""Draw random papers for checking the filter and tags by hand.

Run after 3_clean_data.py:
    python scripts/5_make_validation_sample.py
Output: data/clean/validation_sample.xlsx
Running it again replaces the file, so rename your copy once you start filling it in.
"""
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

CLEAN = Path(__file__).resolve().parent.parent / "data" / "clean"
N_KEPT, N_EXCLUDED, SEED = 100, 50, 2026

papers = pd.read_csv(CLEAN / "papers_clean.csv", low_memory=False)
excluded = pd.read_csv(CLEAN / "excluded_papers.csv")
kept = papers.sample(N_KEPT, random_state=SEED)
removed = excluded.sample(N_EXCLUDED, random_state=SEED)

wb = Workbook()
ws = wb.active
ws.title = "Results"
head_fill = PatternFill("solid", fgColor="1F3A5F")
answer_fill = PatternFill("solid", fgColor="FFF6D6")
wrap = Alignment(wrap_text=True, vertical="top")


def add_sheet(name, frame, answers):
    sh = wb.create_sheet(name)
    heads = list(frame.columns) + answers
    sh.append(heads)
    for c in sh[1]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), head_fill, wrap
    for rec in frame.itertuples(index=False):
        sh.append([None if pd.isna(v) else v for v in rec] + [None] * len(answers))
    last = len(frame) + 1
    yes_no = DataValidation(type="list", formula1='"yes,no"', allow_blank=True)
    sh.add_data_validation(yes_no)
    for row in sh.iter_rows(min_row=2, max_row=last):
        for c in row:
            c.alignment = wrap
            if isinstance(c.value, str) and c.value.startswith("="):
                c.data_type = "s"
        for c, a in zip(row[-len(answers):], answers):
            c.fill = answer_fill
            if a != "notes":
                yes_no.add(c)
    for i, h in enumerate(heads):
        width = {"title": 50, "abstract": 90, "url": 30, "notes": 30, "reason": 28}.get(h, 18)
        sh.column_dimensions[sh.cell(row=1, column=i + 1).column_letter].width = width
    sh.freeze_panes = "B2"
    return {h: f"'{name}'!${sh.cell(row=1, column=i + 1).column_letter}$2:"
               f"${sh.cell(row=1, column=i + 1).column_letter}${last}" for i, h in enumerate(heads)}


kept["abstract"] = kept.abstract.str.slice(0, 1500)
removed["abstract"] = removed.abstract.str.slice(0, 1500)
k = add_sheet("Kept papers", kept[["paper_id", "title", "primary_subtopic", "abstract", "url"]],
              ["about LLM security?", "subtopic correct?", "notes"])
x = add_sheet("Excluded papers", removed[["title", "reason", "abstract", "url"]],
              ["about LLM security?", "notes"])

rows = [
    ("Hand-check results", None),
    ("Answer yes or no in the yellow columns of the other two sheets. The figures below update as you go.", None),
    ("Kept papers checked", f'=COUNTA({k["about LLM security?"]})'),
    ("Correctly kept (precision)", f'=IFERROR(COUNTIF({k["about LLM security?"]},"yes")/B3,"")'),
    ("Subtopic correct", f'=IFERROR(COUNTIF({k["subtopic correct?"]},"yes")/COUNTA({k["subtopic correct?"]}),"")'),
    ("Excluded papers checked", f'=COUNTA({x["about LLM security?"]})'),
    ("Wrongly excluded", f'=IFERROR(COUNTIF({x["about LLM security?"]},"yes")/B6,"")'),
]
for r in rows:
    ws.append(r)
ws["A1"].font = Font(bold=True, size=14)
for cell in ("B4", "B5", "B7"):
    ws[cell].number_format = "0%"
ws.column_dimensions["A"].width = 40
wb.save(CLEAN / "validation_sample.xlsx")
print("Saved", CLEAN / "validation_sample.xlsx")
