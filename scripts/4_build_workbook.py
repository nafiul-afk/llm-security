"""Build a presentable Excel workbook from the cleaned data.

Setup:
    pip install pandas openpyxl
Run (after 3_clean_data.py):
    python scripts/4_build_workbook.py
Output: data/clean/llm_security_papers.xlsx
"""
import argparse
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ap = argparse.ArgumentParser()
ap.add_argument("--clean", default=Path(__file__).resolve().parent.parent / "data" / "clean")
ap.add_argument("--abstract-chars", type=int, default=600,
                help="abstracts are shortened to this length in Excel only (the CSV keeps them in full)")
ap.add_argument("--collected", default="19 Nov 2026", help="date the raw data was collected")
args = ap.parse_args()
CLEAN = Path(args.clean)

df = pd.read_csv(CLEAN / "papers_clean.csv", low_memory=False, keep_default_na=False, na_values=[""])
log = pd.read_csv(CLEAN / "cleaning_log.csv")
N = len(df)
LAST = N + 1  # last data row on the Papers sheet

FONT = "Arial"
NAVY, TEAL, LIGHT = "1F3A5F", "0E7C86", "EAF1F8"
f_norm = Font(name=FONT, size=10)
f_bold = Font(name=FONT, size=10, bold=True)
f_head = Font(name=FONT, size=10, bold=True, color="FFFFFF")
f_title = Font(name=FONT, size=18, bold=True, color=NAVY)
f_sub = Font(name=FONT, size=11, color="555555")
f_h2 = Font(name=FONT, size=12, bold=True, color=TEAL)
f_note = Font(name=FONT, size=9, italic=True, color="666666")
fill_head = PatternFill("solid", fgColor=NAVY)
fill_light = PatternFill("solid", fgColor=LIGHT)
thin = Side(style="thin", color="C9CED6")
box = Border(left=thin, right=thin, top=thin, bottom=thin)
wrap = Alignment(wrap_text=True, vertical="top")

wb = Workbook()
ws_over = wb.active
ws_over.title = "Overview"
ws_sum = wb.create_sheet("Summary")
ws_p = wb.create_sheet("Papers")
ws_dd = wb.create_sheet("Data Dictionary")
ws_log = wb.create_sheet("Cleaning Log")

# ------------------------------------------------------------------ Papers
cols = list(df.columns)
col = {c: get_column_letter(i + 1) for i, c in enumerate(cols)}

def rng(c):
    return f"Papers!${col[c]}$2:${col[c]}${LAST}"

ws_p.append(cols)
for c in range(1, len(cols) + 1):
    cell = ws_p.cell(row=1, column=c)
    cell.font, cell.fill = f_head, fill_head
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
ws_p.row_dimensions[1].height = 32

looks_like_formula = []
dates = pd.to_datetime(df["publication_date"], errors="coerce")
full_abs = df["abstract"].fillna("")
df["abstract"] = full_abs.map(lambda a: a if len(a) <= args.abstract_chars else a[:args.abstract_chars].rstrip() + " ...")
for i, rec in enumerate(df.itertuples(index=False), start=2):
    row = []
    for c, v in zip(cols, rec):
        if c == "publication_date":
            v = dates.iloc[i - 2].to_pydatetime() if pd.notna(dates.iloc[i - 2]) else None
        elif pd.isna(v):
            v = None
        elif isinstance(v, (bool,)):
            pass
        elif hasattr(v, "item"):
            v = v.item()
        row.append(v)
    ws_p.append(row)
    for j, v in enumerate(row, start=1):
        if isinstance(v, str) and v.startswith("="):
            looks_like_formula.append((i, j))  # keep as text, not a formula

for (rr, cc) in looks_like_formula:
    ws_p.cell(row=rr, column=cc).data_type = "s"

widths = {"paper_id": 10, "title": 60, "year": 7, "publication_date": 13, "is_partial_year": 10,
          "source": 10, "record_type": 15, "venue": 32, "venue_type": 12, "is_open_access": 10,
          "authors": 40, "first_author": 22, "n_authors": 9, "countries": 28, "n_countries": 10,
          "has_bangladesh_author": 12, "institutions": 40, "cited_by_count": 10, "openalex_topic": 30,
          "openalex_field": 20, "primary_subtopic": 22, "relevance_check": 24, "n_versions": 9,
          "version_types": 20, "doi": 28, "arxiv_id": 14, "openalex_id": 14, "arxiv_primary_category": 12,
          "url": 35, "abstract_missing": 10, "abstract": 70}
for c in cols:
    ws_p.column_dimensions[col[c]].width = widths.get(c, 13 if not c.startswith("tag_") else 12)
date_letter = col["publication_date"]
for r in range(2, LAST + 1):
    ws_p[f"{date_letter}{r}"].number_format = "yyyy-mm-dd"
ws_p.freeze_panes = "C2"
ws_p.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{LAST}"

# ------------------------------------------------------------------ Summary
ws = ws_sum
ws.sheet_view.showGridLines = False
ws["A1"], ws["A1"].font = "Summary of the cleaned dataset", f_title
ws["A2"] = ("All counts below are live formulas that read the Papers sheet. "
            "A paper can carry several subtopic tags, so tag counts add up to more than the total.")
ws["A2"].font = f_note

def header(r, labels, c0=1):
    for k, lab in enumerate(labels):
        cell = ws.cell(row=r, column=c0 + k, value=lab)
        cell.font, cell.fill, cell.border = f_head, fill_head, box
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

def body(cell, fmt=None, bold=False):
    cell.font = f_bold if bold else f_norm
    cell.border = box
    if fmt:
        cell.number_format = fmt

# papers per year
ws["A4"], ws["A4"].font = "1. Papers per year", f_h2
header(5, ["Year", "Papers", "OpenAlex only", "arXiv only", "In both", "All arXiv-search papers", "Note"])
years = list(range(2018, 2027))
r0 = 6
for k, y in enumerate(years):
    r = r0 + k
    ws.cell(row=r, column=1, value=y)
    ws.cell(row=r, column=2, value=f"=COUNTIF({rng('year')},A{r})")
    for j, src in enumerate(["openalex", "arxiv", "both"]):
        ws.cell(row=r, column=3 + j, value=f'=COUNTIFS({rng("year")},$A{r},{rng("source")},"{src}")')
    ws.cell(row=r, column=6, value=f"=D{r}+E{r}")
    ws.cell(row=r, column=7, value="Partial year: data collected " + args.collected if y == 2026 else None)
    for c in range(1, 8):
        body(ws.cell(row=r, column=c), "0" if c == 1 else "#,##0")
rt = r0 + len(years)
ws.cell(row=rt, column=1, value="Total")
for c in range(2, 7):
    L = get_column_letter(c)
    ws.cell(row=rt, column=c, value=f"=SUM({L}{r0}:{L}{rt - 1})")
for c in range(1, 8):
    body(ws.cell(row=rt, column=c), "#,##0", bold=True)
    ws.cell(row=rt, column=c).fill = fill_light
ws.cell(row=rt + 1, column=1, value=f"Check: total papers on the Papers sheet =").font = f_note
ws.cell(row=rt + 1, column=2, value=f"=COUNTA({rng('paper_id')})").number_format = "#,##0"
ws.cell(row=rt + 1, column=2).font = f_note
YEAR_TOTAL_CELL = f"$B${rt}"

# subtopics
s0 = rt + 4
ws.cell(row=s0 - 1, column=1, value="2. Subtopic tags (a paper can have several)").font = f_h2
header(s0, ["Subtopic tag", "Papers tagged", "% of all papers"])
tag_cols = [c for c in cols if c.startswith("tag_")]
for k, tc in enumerate(tag_cols):
    r = s0 + 1 + k
    ws.cell(row=r, column=1, value=tc.replace("tag_", "").replace("_", " "))
    ws.cell(row=r, column=2, value=f"=COUNTIF({rng(tc)},TRUE)")
    ws.cell(row=r, column=3, value=f"=B{r}/{YEAR_TOTAL_CELL}")
    body(ws.cell(row=r, column=1)); body(ws.cell(row=r, column=2), "#,##0"); body(ws.cell(row=r, column=3), "0.0%")
tag_first, tag_last = s0 + 1, s0 + len(tag_cols)

# primary subtopic
p0 = tag_last + 3
ws.cell(row=p0 - 1, column=1, value="3. Primary subtopic (one per paper)").font = f_h2
header(p0, ["Primary subtopic", "Papers", "% of all papers"])
prim = list(df["primary_subtopic"].value_counts().index)
for k, name in enumerate(prim):
    r = p0 + 1 + k
    ws.cell(row=r, column=1, value=name)
    ws.cell(row=r, column=2, value=f'=COUNTIF({rng("primary_subtopic")},A{r})')
    ws.cell(row=r, column=3, value=f"=B{r}/{YEAR_TOTAL_CELL}")
    body(ws.cell(row=r, column=1)); body(ws.cell(row=r, column=2), "#,##0"); body(ws.cell(row=r, column=3), "0.0%")
prim_last = p0 + len(prim)

# record types & relevance & source
t0 = prim_last + 3
ws.cell(row=t0 - 1, column=1, value="4. Record types").font = f_h2
header(t0, ["Record type", "Papers", "% of all papers"])
types = list(df["record_type"].value_counts().index)
for k, name in enumerate(types):
    r = t0 + 1 + k
    ws.cell(row=r, column=1, value=name)
    ws.cell(row=r, column=2, value=f'=COUNTIF({rng("record_type")},A{r})')
    ws.cell(row=r, column=3, value=f"=B{r}/{YEAR_TOTAL_CELL}")
    body(ws.cell(row=r, column=1)); body(ws.cell(row=r, column=2), "#,##0"); body(ws.cell(row=r, column=3), "0.0%")
types_last = t0 + len(types)

q0 = types_last + 3
ws.cell(row=q0 - 1, column=1, value="5. Data quality and coverage").font = f_h2
header(q0, ["Measure", "Papers", "% of all papers"])
measures = [
    ("Found in OpenAlex only", f'=COUNTIF({rng("source")},"openalex")'),
    ("Found in arXiv only", f'=COUNTIF({rng("source")},"arxiv")'),
    ("Found in both sources (merged)", f'=COUNTIF({rng("source")},"both")'),
    ("Relevance verified from title + abstract", f'=COUNTIF({rng("relevance_check")},"verified*")'),
    ("Relevance unverified (no abstract)", f'=COUNTIF({rng("relevance_check")},"unverified*")'),
    ("Open uploads without review (Zenodo, figshare, OSF, ResearchGate)", f'=COUNTIF({rng("is_open_upload")},TRUE)'),
    ("Papers with no abstract at all", f'=COUNTIF({rng("abstract_missing")},TRUE)'),
    ("Papers with country information", f'=COUNTIF({rng("n_countries")},">0")'),
    ("Papers with a Bangladesh-affiliated author", f'=COUNTIF({rng("has_bangladesh_author")},TRUE)'),
    ("Papers that merged 2+ versions (preprint + published)", f'=COUNTIF({rng("n_versions")},">1")'),
]
for k, (lab, fml) in enumerate(measures):
    r = q0 + 1 + k
    ws.cell(row=r, column=1, value=lab)
    ws.cell(row=r, column=2, value=fml)
    ws.cell(row=r, column=3, value=f"=B{r}/{YEAR_TOTAL_CELL}")
    body(ws.cell(row=r, column=1)); body(ws.cell(row=r, column=2), "#,##0"); body(ws.cell(row=r, column=3), "0.0%")
meas_last = q0 + len(measures)
COUNTRY_DATA_CELL = f"$B${q0 + 8}"

# top countries (values computed in python)
c0 = meas_last + 3
ws.cell(row=c0 - 1, column=1, value="6. Top 10 countries by number of papers").font = f_h2
header(c0, ["Country", "Papers", "% of papers with country data"])
top = (df["countries"].dropna().str.split("; ").explode().value_counts().head(10))
for k, (name, cnt) in enumerate(top.items()):
    r = c0 + 1 + k
    ws.cell(row=r, column=1, value=name)
    ws.cell(row=r, column=2, value=int(cnt))
    ws.cell(row=r, column=3, value=f"=B{r}/{COUNTRY_DATA_CELL}")
    body(ws.cell(row=r, column=1)); body(ws.cell(row=r, column=2), "#,##0"); body(ws.cell(row=r, column=3), "0.0%")
    ws.cell(row=r, column=2).font = Font(name=FONT, size=10, color="0000FF")  # blue = typed-in value
ws.cell(row=c0 + 11, column=1, value=(
    "Blue numbers are computed by 4_build_workbook.py from the Countries column (one paper can list several "
    "countries, so they overlap) and are not live formulas.")).font = f_note

# subtopic shares by year
y0 = c0 + 15
ws.cell(row=y0 - 1, column=1, value="7. Share of each year's papers carrying a tag").font = f_h2
share_years = list(range(2022, 2027))
header(y0, ["Subtopic tag"] + share_years)
for k, tc in enumerate(tag_cols):
    r = y0 + 1 + k
    ws.cell(row=r, column=1, value=tc.replace("tag_", "").replace("_", " "))
    body(ws.cell(row=r, column=1))
    for j, y in enumerate(share_years):
        L = get_column_letter(2 + j)
        c = ws.cell(row=r, column=2 + j, value=f'=COUNTIFS({rng(tc)},TRUE,{rng("year")},{L}${y0})/COUNTIF({rng("year")},{L}${y0})')
        body(c, "0.0%")
ws.cell(row=y0 + 2 + len(tag_cols), column=1, value=(
    "Shares can be compared across years, including the partial year 2026. 2022 has few papers, so its shares are unstable.")).font = f_note

for L, w in zip("ABCDEFG", [48, 14, 16, 13, 12, 16, 40]):
    ws.column_dimensions[L].width = w

# charts
ch = BarChart()
ch.type, ch.style = "col", 10
ch.title = "Papers per year (2026 is a partial year)"
ch.y_axis.title, ch.x_axis.title = "Papers", "Year"
ch.add_data(Reference(ws, min_col=2, min_row=5, max_row=rt - 1), titles_from_data=True)
ch.set_categories(Reference(ws, min_col=1, min_row=r0, max_row=rt - 1))
ch.legend = None
ch.roundedCorners = False
ch.x_axis.delete = False
ch.y_axis.delete = False
ch.height, ch.width = 8.5, 17
ws.add_chart(ch, "I4")

ch3 = LineChart()
ch3.title = "arXiv security papers per year (2026 is a partial year)"
ch3.y_axis.title, ch3.x_axis.title = "Papers", "Year"
ch3.add_data(Reference(ws, min_col=6, min_row=5, max_row=rt - 1), titles_from_data=True)
ch3.set_categories(Reference(ws, min_col=1, min_row=r0, max_row=rt - 1))
ch3.legend = None
ch3.x_axis.delete = False
ch3.y_axis.delete = False
ch3.height, ch3.width = 8.5, 17
ws.add_chart(ch3, "I42")

ch2 = BarChart()
ch2.type, ch2.style = "bar", 10
ch2.title = "Papers per subtopic tag"
ch2.add_data(Reference(ws, min_col=2, min_row=s0, max_row=tag_last), titles_from_data=True)
ch2.set_categories(Reference(ws, min_col=1, min_row=tag_first, max_row=tag_last))
ch2.legend = None
ch2.roundedCorners = False
ch2.x_axis.delete = False
ch2.y_axis.delete = False
ch2.height, ch2.width = 9.5, 17
ws.add_chart(ch2, "I22")

# ------------------------------------------------------------------ Overview
ws = ws_over
ws.sheet_view.showGridLines = False
ws.column_dimensions["A"].width = 26
ws.column_dimensions["B"].width = 100
ws["A1"], ws["A1"].font = "LLM Security Research Papers: Cleaned Dataset", f_title
ws["A2"], ws["A2"].font = "Data Wrangling course project | papers on large language model security, 2018-2026", f_sub

rows = [
    ("About", "A cleaned, de-duplicated dataset of research papers on LLM security (vulnerabilities, "
              "attacks, jailbreaks, prompt injection, poisoning and related topics), built from two free "
              "public sources: the OpenAlex API and the arXiv API."),
    ("Collected on", args.collected + ". 2026 is therefore a PARTIAL year; do not compare it directly with full years."),
    ("Unique papers", f"=COUNTA({rng('paper_id')})"),
    ("OpenAlex search", "Title or abstract mentions an LLM term (large language model, LLM, language models) "
                        "AND a vulnerability term (vulnerability, prompt injection, jailbreak, data poisoning, "
                        "backdoor, exploit); years 2018-2026."),
    ("arXiv search", "Category cs.CR (Cryptography and Security) AND abstract mentions 'large language model' "
                     "or 'LLM'; submitted 2018-2026."),
    ("Raw to clean", f"Raw files held {int(log.records_after.iloc[0]) + int(log.records_after.iloc[1]):,} records "
                     f"({int(log.records_after.iloc[0]):,} OpenAlex + {int(log.records_after.iloc[1]):,} arXiv). The Cleaning Log sheet "
                     "shows every step: wrong record types removed, off-topic papers removed, duplicate versions "
                     "merged, arXiv papers matched to OpenAlex."),
    ("Sheets", "Summary = counts, tables and charts. Papers = the dataset (filter and sort freely). "
               "Data Dictionary = what each column means. Cleaning Log = what was done, with counts and limitations."),
    ("How to cite sources", "OpenAlex (openalex.org) and arXiv (arxiv.org) data were used under their open terms, "
                            "with polite request rates (arXiv: 3 seconds between requests)."),
]
r = 4
for lab, txt in rows:
    ws.cell(row=r, column=1, value=lab).font = f_bold
    c = ws.cell(row=r, column=2, value=txt)
    c.font, c.alignment = f_norm, wrap
    ws.cell(row=r, column=1).alignment = Alignment(vertical="top")
    if txt.startswith("="):
        c.number_format = "#,##0"
        c.alignment = Alignment(horizontal="left", vertical="top")
    ws.row_dimensions[r].height = 15 * max(1, -(-len(txt) // 95)) if not txt.startswith("=") else 16
    r += 1

# ------------------------------------------------------------------ Data Dictionary
dd = {
 "paper_id": ("Text", "Unique ID created for this dataset (P00001 ...). Sorted newest first."),
 "title": ("Text", "Paper title with HTML tags removed and spaces tidied."),
 "year": ("Number", "Publication year. 2026 is incomplete."),
 "publication_date": ("Date", "Publication date from OpenAlex, or first arXiv submission date for arXiv-only papers."),
 "date_precision": ("Text", "'year only (likely)' when the date is 1 January, which usually means the exact day is unknown; otherwise 'day'."),
 "is_open_upload": ("TRUE/FALSE", "TRUE for Zenodo, figshare, OSF and ResearchGate items, which anyone can upload without review."),
 "relevance_basis": ("Text", "Which relevance rule the paper passed."),
 "is_partial_year": ("TRUE/FALSE", "TRUE for 2026, the year still in progress when the data was collected."),
 "source": ("Text", "openalex = only found in OpenAlex; arxiv = only found in arXiv; both = matched in both."),
 "record_type": ("Text", "Type of record: article, conference-paper, preprint, dissertation, etc. (OpenAlex labels)."),
 "venue": ("Text", "Journal, conference or repository name (OpenAlex primary location, or arXiv journal reference)."),
 "venue_type": ("Text", "journal, conference, repository, ebook platform, etc."),
 "is_open_access": ("TRUE/FALSE", "Whether the main location is open access."),
 "authors": ("Text", "All authors separated by semicolons."),
 "first_author": ("Text", "First listed author."),
 "n_authors": ("Number", "Number of authors."),
 "countries": ("Text", "Countries of the authors' institutions, separated by semicolons. Empty when OpenAlex has no affiliation data."),
 "n_countries": ("Number", "How many different countries."),
 "has_bangladesh_author": ("TRUE/FALSE", "TRUE if at least one author is affiliated with an institution in Bangladesh."),
 "institutions": ("Text", "Up to 8 author institutions (OpenAlex). Not standardised across spellings."),
 "cited_by_count": ("Number", "Citation count from OpenAlex when collected (highest across merged versions). Blank for arXiv-only papers."),
 "openalex_topic": ("Text", "Main topic OpenAlex assigns to the paper."),
 "openalex_field": ("Text", "Broad field of that topic (e.g. Computer Science)."),
 "primary_subtopic": ("Text", "One main subtopic chosen by keyword rules (first match in this order: prompt injection, "
                             "jailbreak, poisoning/backdoor, agent security, privacy leakage, code vulnerability, adversarial "
                             "robustness, IoT/smart home, defense/guardrails); general_llm_security if none match."),
 "tag_prompt_injection": ("TRUE/FALSE", "Title/abstract mentions prompt injection or injection attacks."),
 "tag_jailbreak": ("TRUE/FALSE", "Mentions jailbreak or red teaming."),
 "tag_poisoning_backdoor": ("TRUE/FALSE", "Mentions poisoning, backdoor or trojan."),
 "tag_agent_security": ("TRUE/FALSE", "Mentions LLM/AI/autonomous agents, agentic systems, MCP, tool calling or tool poisoning. The word agent alone does not count."),
 "tag_privacy_leakage": ("TRUE/FALSE", "Mentions privacy, membership inference, data leaks, memorization or PII."),
 "tag_code_vulnerability": ("TRUE/FALSE", "Mentions vulnerability detection/repair, insecure code, CVE, malware, smart contracts or fuzzing."),
 "tag_adversarial_robustness": ("TRUE/FALSE", "Mentions adversarial attacks, prompts or examples, or robustness to attacks."),
 "tag_iot_smart_home": ("TRUE/FALSE", "Mentions IoT, smart home or smart/edge devices."),
 "tag_defense_guardrails": ("TRUE/FALSE", "Mentions guardrails, defense, mitigation or safeguards."),
 "tag_small_models": ("TRUE/FALSE", "Mentions small language models, SLMs, smaller/lightweight/on-device models."),
 "relevance_check": ("Text", "verified = title+abstract have an LLM term and clear security evidence (see relevance_basis). unverified = no abstract, kept because the title has both an AI and a security term."),
 "n_versions": ("Number", "How many OpenAlex records were merged into this paper (preprint, published version, etc.)."),
 "version_types": ("Text", "Record types of the merged versions."),
 "doi": ("Text", "DOI in lowercase without the https://doi.org/ prefix. Missing for many records."),
 "arxiv_id": ("Text", "arXiv identifier when the paper is on arXiv."),
 "openalex_id": ("Text", "OpenAlex work ID. Blank for arXiv-only papers."),
 "arxiv_primary_category": ("Text", "Main arXiv subject category (e.g. cs.CR)."),
 "url": ("Text", "Link to the paper's landing page."),
 "abstract_missing": ("TRUE/FALSE", "TRUE when no abstract could be found in either source."),
 "abstract": ("Text", "Abstract rebuilt from OpenAlex's inverted index or taken from arXiv; markup and line breaks removed. Shortened to 600 characters in this workbook; papers_clean.csv has the full text."),
}
ws = ws_dd
ws.sheet_view.showGridLines = False
for k, lab in enumerate(["Column", "Type", "Meaning"]):
    cell = ws.cell(row=1, column=1 + k, value=lab)
    cell.font, cell.fill, cell.border = f_head, fill_head, box
for i, c in enumerate(cols, start=2):
    t, m = dd.get(c, ("", ""))
    for k, v in enumerate([c, t, m]):
        cell = ws.cell(row=i, column=1 + k, value=v)
        cell.font, cell.border, cell.alignment = f_norm, box, wrap
    ws.row_dimensions[i].height = 15 * max(1, -(-len(m) // 105))
for L, w in zip("ABC", [26, 14, 110]):
    ws.column_dimensions[L].width = w
ws.freeze_panes = "A2"

# ------------------------------------------------------------------ Cleaning Log
ws = ws_log
ws.sheet_view.showGridLines = False
ws["A1"], ws["A1"].font = "Cleaning log", f_title
heads = ["Step", "Action", "What was done", "Records before", "Records after", "Records affected"]
for k, lab in enumerate(heads):
    cell = ws.cell(row=3, column=1 + k, value=lab)
    cell.font, cell.fill, cell.border = f_head, fill_head, box
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
for i, rec in enumerate(log.itertuples(index=False), start=4):
    vals = [rec.step, rec.action, rec.detail, rec.records_before, rec.records_after, rec.records_affected]
    for k, v in enumerate(vals):
        cell = ws.cell(row=i, column=1 + k, value=None if pd.isna(v) else (int(v) if k in (3, 4, 5) else v))
        cell.font, cell.border, cell.alignment = f_norm, box, wrap
        if k in (3, 4, 5):
            cell.number_format = "#,##0"
    ws.row_dimensions[i].height = 15 * max(1, -(-len(str(rec.detail)) // 70))
lim0 = 4 + len(log) + 2
ws.cell(row=lim0, column=1, value="Known limitations (state these in the report)").font = f_h2
limits = [
    "Keyword search is not perfect: some relevant papers are missed and some loosely related ones remain. Relevance rules are listed above.",
    "2026 is a partial year, and recent papers are indexed with a delay, so 2026 counts will keep rising and growth rates for 2026 are not reliable.",
    "Country and institution data come from OpenAlex affiliations and are missing for a large share of papers (see Summary section 5). Country statistics use only papers that have this data.",
    "arXiv-only papers have no citation counts or institutions. Many are arXiv-only because the two searches use different keyword rules, not because OpenAlex lacks them.",
    "Subtopic tags are keyword-based and have not been manually validated. Check a random sample of about 100 papers and report the accuracy.",
    "The OpenAlex search did not include 'attack', 'privacy' or 'red teaming', so papers using only those words are under-counted there. The arXiv search is limited to category cs.CR.",
    "Open uploads (is_open_upload) are not reviewed and grew sharply in 2026. Check that a trend still holds without them, or use the arXiv-search counts.",
    "A small number of near-duplicate titles remain (for example a preprint and a published version more than 2-4 years apart, or very generic titles).",
    "Record type 'other' includes conference talks and similar items; a few non-paper items (e.g. repository uploads) may remain among reports and 'other'.",
]
for k, t in enumerate(limits):
    c = ws.cell(row=lim0 + 1 + k, column=1, value=f"{k + 1}.")
    c.font = f_norm
    c.alignment = Alignment(vertical="top", horizontal="right")
    ws.merge_cells(start_row=lim0 + 1 + k, start_column=2, end_row=lim0 + 1 + k, end_column=6)
    c = ws.cell(row=lim0 + 1 + k, column=2, value=t)
    c.font, c.alignment = f_norm, wrap
    ws.row_dimensions[lim0 + 1 + k].height = 30
for L, w in zip("ABCDEF", [7, 34, 78, 14, 14, 14]):
    ws.column_dimensions[L].width = w

out = CLEAN / "llm_security_papers.xlsx"
wb.save(out)
print("Saved", out)
