"""Clean, deduplicate and merge the arXiv and OpenAlex LLM-security data.

Setup:
    pip install pandas numpy rapidfuzz pycountry
Run:
    python scripts/3_clean_data.py
    python scripts/3_clean_data.py --openalex path/to/openalex.jsonl --arxiv path/to/arxiv.csv

Outputs (in data/clean/):
    papers_clean.csv      one row per unique paper
    cleaning_log.csv      what every cleaning step did, with counts
    excluded_papers.csv   records removed as off-topic or non-papers, with the reason
Raw files are only read, never changed.
"""
import argparse
import html
import json
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process

ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--openalex", default=ROOT / "data" / "raw" / "openalex.jsonl")
ap.add_argument("--arxiv", default=ROOT / "data" / "raw" / "arxiv.csv")
ap.add_argument("--out", default=ROOT / "data" / "clean")
args = ap.parse_args()
OUT = Path(args.out)
OUT.mkdir(parents=True, exist_ok=True)

PARTIAL_YEAR = 2026  # collection happened during this year, so it is incomplete

# ---------------------------------------------------------------- settings
# OpenAlex record types that are not research papers (data uploads, code, peer reviews ...)
EXCLUDE_TYPES = {
    "dataset", "software", "paratext", "peer-review", "study-registration", "standard",
    "supplementary-materials", "erratum", "retraction", "editorial", "letter",
    "reference-entry", "book-review",
}
# When versions of one paper are merged, keep the "most final" version.
TYPE_PRIORITY = ["article", "conference-paper", "review", "book-chapter", "report", "dissertation",
                 "book", "data-paper", "software-paper", "conference-abstract", "other", "preprint"]

LLM_RE = re.compile(
    r"large language model|\bLLMs?\b|language model|\bGPT|chatgpt|foundation model|generative ai|"
    r"\bllama\b|\bclaude\b|\bgemini\b|agentic|\bai agents?\b", re.I)
# Specific security phrases. "exploit" alone is not evidence: most papers use it as "make use of".
# "backdoor adjustment/path/criterion" is a causal-inference term, not an attack.
_BACKDOOR = r"backdoor(?! (?:adjust|path|criteri|correct|admissib))"
STRONG_RE = re.compile(
    r"prompt.injection|injection attack|jail-?break|\bred.?team|" + _BACKDOOR + r"|\btrojan|"
    r"(?:data|model|tool|memory|knowledge|corpus|rag|retrieval|training|instruction|weight|label|database)[- ]poison|"
    r"poison(?:ing|ed) (?:attack|data|sample|model|document|tool)|"
    r"malware|ransomware|phishing|cyber.?(?:secur|attack|threat|crim|defen[cs])|penetration test|pentest|"
    r"\bCVEs?\b|\bCWEs?\b|attack success|attack surface|attack vector|"
    r"adversarial (?:attack|prompt|suffix|example|input|robust|threat|manipulat|perturb)|"
    r"(?:inference|extraction|inversion|evasion|supply.chain|side.channel|privacy|security|stealth\w*|"
    r"black.box|white.box|gradient.based|universal|transfer\w*) attack|"
    r"membership inference|differential(?:ly)? priva|exfiltrat|prompt (?:leak|extraction|stealing)|privacy leak|"
    r"(?:security|software|code|smart contract|zero.day) (?:vulnerabilit|flaw|weakness)|"
    r"vulnerabilit(?:y|ies) (?:detect|repair|discover|assess|analy|locali|scan|manage|exploit|classif|identif|predict|fix)|"
    r"vulnerable code|(?:in)?secure code|code security|exploit (?:generat|code|develop|chain)|"
    r"(?:LLM|AI|agent|model|language model)s? (?:security|guardrail)|safety (?:guardrail|alignment|filter|bypass)|"
    r"intrusion detect|threat (?:model|intelligence|actor)|"
    r"malicious (?:prompt|instruct|code|user|actor|input|agent|content|package|use)|"
    r"harmful (?:quer|request|prompt|instruct|output|content|respons)", re.I)
TITLE_SEC_RE = re.compile(
    r"vulnerabilit|attack|adversarial|\bsecur|malicious|threat|privacy|privat|safety|guardrail|leak|poison|" +
    _BACKDOOR + r"|hack|defend|defen[cs]es?\b|unlearn|watermark|fingerprint|fuzzing", re.I)
GENERAL_WORDS = [re.compile(p, re.I) for p in (
    r"\battack", r"adversar", r"\bsecur(?:e|ity)\b", r"malicious", r"\bthreats?\b", r"\bprivacy\b",
    r"\bleak", r"vulnerabilit", r"\bguardrail", r"\bsafety\b")]
NON_PAPER_TITLE_RE = re.compile(r"^\s*(?:ep(?:isode)?\.?\s*#?\d+\s*[:\-]|podcast\b|title pending\b)", re.I)
PODCAST_TEXT_RE = re.compile(r"chatterbox tts|podcast episode|episode summary", re.I)
OPEN_UPLOAD_RE = re.compile(r"zenodo|figshare|osf preprints|researchgate", re.I)
AI_CONTEXT_RE = re.compile(
    r"\bAI\b|artificial intelligence|neural|machine learning|deep learning|\bmodel|agent|VLM|"
    r"multimodal|vision.language|generative", re.I)

TAGS = {  # tag name -> pattern searched in title + abstract
    "prompt_injection": r"prompt injection|indirect injection|injection attack",
    "jailbreak": r"jailbreak|jail-break|\bred.?team",
    "poisoning_backdoor": r"poison|" + _BACKDOOR + r"|\btrojan",
    "agent_security": r"\bagentic\b|(?:LLM|AI|language.model|autonomous|multi|coding|web|GUI|mobile|"
                      r"computer.use|tool.?using|intelligent|software)(?:[- ]based|[- ]powered|[- ]driven)?[- ]agents?\b|"
                      r"\bagent (?:security|safety|skill|framework|system|tool|memory|protocol)|"
                      r"model context protocol|\bMCP\b|tool poisoning|tool.calling",
    "privacy_leakage": r"privacy|membership inference|data leak|memoriz|extraction attack|\bPII\b",
    "code_vulnerability": r"vulnerability (?:detection|repair|discovery)|vulnerable code|secure code|"
                          r"insecure code|code security|\bCVE\b|malware|smart contract|\bfuzz(?:ing|ers?)\b",
    "adversarial_robustness": r"adversarial(?:ly)? (?:attack|prompt|suffix|example|input|robust|perturb|train|manipulat|text)|"
                              r"robust\w* (?:against|to) (?:\w+ )?(?:attack|adversar|perturb|jailbreak)",
    "iot_smart_home": r"\bIoT\b|internet of things|smart.home|smart device|edge device",
    "defense_guardrails": r"guardrail|defen[cs]e|mitigat|safeguard",
    "small_models": r"small language model|\bSLMs?\b|smaller (language )?models?|lightweight (LLM|language model)|"
                    r"compact model|on-device|tiny (?:LLM|model)",
}
TAG_RES = {k: re.compile(re.sub(r"\((?!\?)", "(?:", v), re.I) for k, v in TAGS.items()}
PRIMARY_ORDER = ["prompt_injection", "jailbreak", "poisoning_backdoor", "agent_security",
                 "privacy_leakage", "code_vulnerability", "adversarial_robustness",
                 "iot_smart_home", "defense_guardrails"]

try:
    import pycountry
    def country_name(code):
        c = pycountry.countries.get(alpha_2=code)
        return c.name if c else code
except ImportError:  # fall back to ISO codes
    def country_name(code):
        return code

log = []
excluded = []
def exclude(df, reason, source):
    if len(df):
        excluded.append(pd.DataFrame({
            "source": source, "reason": reason, "title": df.title, "year": df.year, "venue": df.get("venue", ""),
            "url": df.url if "url" in df else df.arxiv_url, "abstract": df.abstract}))

def note(action, detail, before=None, after=None, affected=None):
    log.append({"step": len(log) + 1, "action": action, "detail": detail,
                "records_before": before, "records_after": after, "records_affected": affected})

# ---------------------------------------------------------------- helpers
TAG_HTML = re.compile(r"</?[A-Za-z][^>]*>")

def clean_text(s):
    if s is None or (isinstance(s, float) and np.isnan(s)):
        return ""
    s = html.unescape(str(s))
    s = TAG_HTML.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()

def norm_title(s):
    s = unicodedata.normalize("NFKD", clean_text(s).lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[\W_]+", " ", s).strip()  # keeps letters of any alphabet (Cyrillic, Chinese ...)

def norm_doi(d):
    if not d or (isinstance(d, float) and np.isnan(d)):
        return ""
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", str(d).strip().lower())

def arxiv_id_from_doi(doi):
    m = re.match(r"10\.48550/arxiv\.(.+)$", doi or "")
    return re.sub(r"v\d+$", "", m.group(1)) if m else ""

def arxiv_id_from_url(u):
    m = re.search(r"arxiv\.org/(?:abs|pdf)/([^?#\s]+)", str(u), re.I)
    return re.sub(r"v\d+$", "", m.group(1).replace(".pdf", "")) if m else ""

def rebuild_abstract(inv):
    if not inv:
        return ""
    pos = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos))

ABS_PREFIX = re.compile(r"^(abstract|summary)\s*[:.\-]?\s+", re.I)

ORG_RE = re.compile(r"association|society|conference|proceedings|committee|institute of|\bIEEE\b|\bACM\b|"
                    r"workshop|symposium|computational linguistics|artificial intelligence \d{4}", re.I)

def first_author_match(a, b):
    if not a or not b or ORG_RE.search(a) or ORG_RE.search(b):
        return True  # missing or organisation-style 'author': cannot disprove a match
    return fuzz.token_set_ratio(a.lower(), b.lower()) >= 85

# ---------------------------------------------------------------- 1. load
oa_rows = []
with open(args.openalex, encoding="utf-8") as f:
    for line in f:
        w = json.loads(line)
        auths = w.get("authorships") or []
        names, countries, insts = [], set(), []
        for a in auths:
            nm = clean_text((a.get("author") or {}).get("display_name") or a.get("raw_author_name"))
            if nm:
                names.append(nm)
            countries.update(a.get("countries") or [])
            for i in a.get("institutions") or []:
                n = i.get("display_name")
                if n and n not in insts:
                    insts.append(n)
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        t0 = (w.get("topics") or [{}])[0]
        doi = norm_doi(w.get("doi"))
        raw_abs = rebuild_abstract(w.get("abstract_inverted_index"))
        oa_rows.append({
            "openalex_id": (w.get("id") or "").replace("https://openalex.org/", ""),
            "doi": doi,
            "arxiv_id": arxiv_id_from_doi(doi) or arxiv_id_from_url(loc.get("landing_page_url")),
            "raw_title": w.get("title"),
            "title": clean_text(w.get("title")),
            "year": w.get("publication_year"),
            "publication_date": w.get("publication_date"),
            "record_type": w.get("type"),
            "venue": clean_text(src.get("display_name")),
            "venue_type": src.get("type") or "",
            "is_open_access": loc.get("is_oa"),
            "authors": "; ".join(names),
            "first_author": names[0] if names else "",
            "n_authors": len(names),
            "country_codes": sorted(countries),
            "institutions": "; ".join(insts[:8]),
            "cited_by_count": w.get("cited_by_count") or 0,
            "openalex_topic": clean_text(t0.get("display_name")),
            "openalex_field": clean_text((t0.get("field") or {}).get("display_name")),
            "raw_abstract": raw_abs,
            "abstract": clean_text(raw_abs),
            "url": loc.get("landing_page_url") or (("https://doi.org/" + doi) if doi else ""),
        })
oa = pd.DataFrame(oa_rows)
ax = pd.read_csv(args.arxiv)
note("Load raw OpenAlex data", f"File: {Path(args.openalex).name}", None, len(oa), None)
note("Load raw arXiv data", f"File: {Path(args.arxiv).name}", None, len(ax), None)

# abstracts rebuilt
n_abs = int((oa.abstract != "").sum())
note("Rebuild OpenAlex abstracts",
     "OpenAlex stores abstracts as an inverted index (word -> positions). Rebuilt into normal text.",
     len(oa), len(oa), n_abs)
n_noabs = int((oa.abstract == "").sum())
note("Flag missing abstracts", "Records with no abstract in OpenAlex (kept, but flagged).",
     len(oa), len(oa), n_noabs)

# ---------------------------------------------------------------- 2. arXiv tidy
ax["arxiv_id"] = ax["arxiv_url"].map(arxiv_id_from_url)
ax["raw_title"] = ax["title"]
ax["title"] = ax["title"].map(clean_text)
ax["raw_abstract"] = ax["abstract"]
ax["abstract"] = ax["abstract"].map(clean_text)
ax["authors"] = ax["authors"].fillna("").map(clean_text)
ax["doi"] = ax["doi"].map(norm_doi)
ax["publication_date"] = ax["published"].str[:10]
ax["year"] = ax["published"].str[:4].astype(int)
ax["updated"] = pd.to_datetime(ax["updated"], errors="coerce")
before = len(ax)
ax = ax.sort_values("updated").drop_duplicates("arxiv_id", keep="last")
note("Remove duplicate arXiv records", "Same arXiv ID appearing twice; kept the latest update.",
     before, len(ax), before - len(ax))
ax = ax.reset_index(drop=True)

# ---------------------------------------------------------------- 3. OpenAlex filtering
before = len(oa)
oa = oa[oa.title != ""]
note("Drop records with no title", "Cannot be identified or matched.", before, len(oa), before - len(oa))

before = len(oa)
oa = oa[~oa.record_type.isin(EXCLUDE_TYPES)]
note("Drop non-paper record types",
     "Removed OpenAlex types that are not research papers: " + ", ".join(sorted(EXCLUDE_TYPES)) + ".",
     before, len(oa), before - len(oa))

before = len(oa)
pod = oa.title.str.contains(NON_PAPER_TITLE_RE) | (
    oa.venue.str.contains(OPEN_UPLOAD_RE) & oa.abstract.str.contains(PODCAST_TEXT_RE))
exclude(oa[pod], "podcast episode or placeholder title", "openalex")
oa = oa[~pod]
note("Drop podcast episodes and placeholders",
     "Removed uploads whose title marks a podcast episode or a placeholder ('Title Pending'), or whose "
     "description says it is a generated podcast.", before, len(oa), before - len(oa))

# ---------------------------------------------------------------- 4. text fixes
changed = int((oa.raw_title.fillna("") != oa.title).sum()) + int((ax.raw_title != ax.title).sum())
note("Clean titles", "Removed HTML tags (e.g. <i>), decoded entities (&amp;), collapsed line breaks "
     "and extra spaces. Count covers both sources.", None, None, changed)
before = len(oa)
oa["abstract"] = oa.abstract.str.replace(ABS_PREFIX, "", regex=True)
ax["abstract"] = ax.abstract.str.replace(ABS_PREFIX, "", regex=True)
abs_changed = int((oa.raw_abstract != oa.abstract).sum()) + int((ax.raw_abstract.fillna("") != ax.abstract).sum())
note("Clean abstracts", "Removed markup, line breaks and extra spaces; removed a leading word 'Abstract' "
     "where present. Count covers both sources.", None, None, abs_changed)

# ---------------------------------------------------------------- 5. relevance filter
def relevance(df, is_cs_cr):
    text = df.title + " " + df.abstract
    llm = text.str.contains(LLM_RE)
    has_abs = df.abstract.str.len() > 0
    n_strong = text.map(lambda s: len(STRONG_RE.findall(s)))
    n_general = sum(text.str.contains(p).astype(int) for p in GENERAL_WORDS)
    title_strong = df.title.str.contains(STRONG_RE)
    title_sec = title_strong | df.title.str.contains(TITLE_SEC_RE)
    title_ai = df.title.str.contains(LLM_RE) | df.title.str.contains(AI_CONTEXT_RE)

    basis = pd.Series("", index=df.index)
    basis[n_strong.eq(1) & n_general.ge(3)] = "one security phrase + 3 general words"
    basis[n_strong.ge(2)] = "two or more security phrases"
    basis[title_sec & (n_strong.ge(1) | n_general.ge(2))] = "security topic in title"
    basis[is_cs_cr] = "arXiv security category"
    basis[~llm & ~is_cs_cr] = ""
    basis[~has_abs] = ""
    basis[~has_abs & title_sec & title_ai] = "title only (no abstract)"
    label = np.where(basis == "", "off-topic",
             np.where(has_abs, "verified (title+abstract)", "unverified (no abstract)"))
    reason = np.where(~has_abs, "no abstract, title not clearly LLM security",
              np.where(~llm, "no LLM term", np.where((n_strong == 0) & (n_general == 0),
                       "no security term ('exploit' alone does not count)", "security only mentioned in passing")))
    return pd.DataFrame({"check": label, "basis": basis, "reason": reason}, index=df.index)

cs_cr = ax["categories"].fillna("").str.contains("cs.CR", regex=False)
# OpenAlex copies of arXiv security papers get the same treatment, so their citations are not lost
cr_ids = set(ax.arxiv_id[cs_cr])
cr_titles = {t for t in ax.title[cs_cr].map(norm_title) if len(t.split()) >= 5}
oa_cr = oa.arxiv_id.isin(cr_ids) | oa.title.map(norm_title).isin(cr_titles)
for frame, flag, label in ((oa, oa_cr, "openalex"), (ax, cs_cr, "arxiv")):
    rel = relevance(frame, flag)
    frame["relevance_check"], frame["relevance_basis"] = rel.check, rel.basis
    off = frame.relevance_check == "off-topic"
    for why, part in frame[off].groupby(rel.reason[off]):
        exclude(part, why, label)

for name, df in (("OpenAlex", oa), ("arXiv", ax)):
    off = int((df.relevance_check == "off-topic").sum())
    note(f"Relevance filter ({name})",
         "Keep a paper only if it has an LLM term AND real security evidence: a security topic in the title "
         "backed by the abstract, two or more specific security phrases (e.g. 'prompt injection', 'backdoor attack'), "
         "one such phrase plus three general security words, or arXiv category cs.CR. The word 'exploit' alone "
         "does not count. Papers without an abstract need both an AI term and a security term in the title and are "
         "flagged 'unverified'. Removed papers are listed in excluded_papers.csv.",
         len(df), len(df) - off, off)
oa = oa[oa.relevance_check != "off-topic"].reset_index(drop=True)
ax = ax[ax.relevance_check != "off-topic"].reset_index(drop=True)

# ---------------------------------------------------------------- 6. dedupe inside OpenAlex
oa["norm_title"] = oa.title.map(norm_title)
oa["type_rank"] = oa.record_type.map(lambda t: TYPE_PRIORITY.index(t) if t in TYPE_PRIORITY else 99)
oa["has_abs"] = (oa.abstract != "").astype(int)
oa = oa.sort_values(["norm_title", "type_rank", "has_abs", "cited_by_count"],
                    ascending=[True, True, False, False]).reset_index(drop=True)

keep_rows, version_info = [], {}
clusters_by_title = {}
for idx, row in oa.iterrows():
    placed = False
    key = row.norm_title or f"__untitled_{idx}"  # never merge titles with no letters/digits
    for cl in clusters_by_title.get(key, []):
        rep = oa.loc[cl["rep"]]
        # long titles (5+ words) are practically unique; short ones also need the same first author
        if abs((row.year or 0) - (rep.year or 0)) <= 3 and (
                len(row.norm_title.split()) >= 5 or first_author_match(row.first_author, rep.first_author)):
            cl["members"].append(idx)
            placed = True
            break
    if not placed:
        clusters_by_title.setdefault(key, []).append({"rep": idx, "members": [idx]})

before = len(oa)
reps = []
for cls in clusters_by_title.values():
    for cl in cls:
        mem = oa.loc[cl["members"]]
        rep = oa.loc[cl["rep"]].copy()
        rep["n_versions"] = len(mem)
        rep["version_types"] = ", ".join(sorted(set(mem.record_type)))
        rep["cited_by_count"] = int(mem.cited_by_count.max())
        for col in ("abstract", "doi", "venue", "institutions", "arxiv_id", "authors", "first_author"):
            if not rep[col]:
                vals = [v for v in mem[col] if v]
                rep[col] = vals[0] if vals else ""
        rep["country_codes"] = sorted({c for cc in mem.country_codes for c in cc})
        rep["all_dois"] = {d for d in mem.doi if d}
        rep["all_arxiv_ids"] = {a for a in mem.arxiv_id if a}
        reps.append(rep)
oa = pd.DataFrame(reps).reset_index(drop=True)
note("Merge duplicate versions inside OpenAlex",
     "Same title (after lowercasing/removing punctuation) + years within 3, and either a long title (5+ words) or the same first author = one paper "
     "(e.g. preprint + published version). Kept the most 'final' version (article > conference paper > preprint); "
     "kept the highest citation count; filled gaps from other versions.",
     before, len(oa), before - len(oa))

# ---------------------------------------------------------------- 7. match arXiv to OpenAlex
doi_map, id_map = {}, {}
for i, r in oa.iterrows():
    for d in r.all_dois:
        doi_map.setdefault(d, i)
    for a in r.all_arxiv_ids:
        id_map.setdefault(a, i)
title_map = {}
for i, r in oa.iterrows():
    title_map.setdefault(r.norm_title, []).append(i)

ax["norm_title"] = ax.title.map(norm_title)
ax["first_author"] = ax.authors.map(lambda s: s.split(";")[0].strip() if s else "")
match, how = {}, {}
for j, r in ax.iterrows():
    hit = id_map.get(r.arxiv_id)
    if hit is not None:
        match[j], how[j] = hit, "arXiv ID"
        continue
    if r.doi and r.doi in doi_map:
        match[j], how[j] = doi_map[r.doi], "DOI"
        continue
    for i in (title_map.get(r.norm_title, []) if r.norm_title else []):
        o = oa.loc[i]
        if abs(r.year - (o.year or 0)) <= 2 and (len(r.norm_title.split()) >= 4 or
                                                 first_author_match(r.first_author, o.first_author)):
            match[j], how[j] = i, "exact title"
            break

unmatched = [j for j in ax.index if j not in match and ax.at[j, "norm_title"]]
if unmatched:
    q = ax.loc[unmatched, "norm_title"].tolist()
    choices = oa.norm_title.tolist()
    scores = process.cdist(q, choices, scorer=fuzz.ratio, score_cutoff=94, dtype=np.uint8, workers=-1)
    for k, j in enumerate(unmatched):
        cand = np.nonzero(scores[k])[0]
        for i in sorted(cand, key=lambda c: -int(scores[k][c])):
            o = oa.loc[i]
            if abs(ax.at[j, "year"] - (o.year or 0)) <= 2 and first_author_match(ax.at[j, "first_author"], o.first_author):
                match[j], how[j] = i, "fuzzy title"
                break

counts = pd.Series(how).value_counts().to_dict()
note("Match arXiv papers to OpenAlex papers",
     "Matched in order: arXiv ID found inside OpenAlex, shared DOI, exact title (years within 2), "
     "fuzzy title (similarity >= 94%, same first author, years within 2). Matches: " +
     ", ".join(f"{k}: {v:,}" for k, v in counts.items()) + ".",
     len(ax), len(ax) - len(match), len(match))

# ---------------------------------------------------------------- 8. combine
oa["source"] = "openalex"
oa["arxiv_primary_category"] = ""
for j, i in match.items():
    r = ax.loc[j]
    oa.at[i, "source"] = "both"
    oa.at[i, "arxiv_id"] = oa.at[i, "arxiv_id"] or r.arxiv_id
    oa.at[i, "arxiv_primary_category"] = r.primary_category
    if not oa.at[i, "abstract"]:
        oa.at[i, "abstract"] = r.abstract
    if not oa.at[i, "authors"]:
        oa.at[i, "authors"], oa.at[i, "first_author"] = r.authors, r.first_author

ax_only = ax[~ax.index.isin(match)].copy()
before = len(ax_only)
ax_only = ax_only.sort_values("updated").drop_duplicates(
    subset=["norm_title", "year"], keep="last").loc[lambda x: x.norm_title != ""]
ax_dups = before - len(ax_only)
note("Remove duplicate arXiv-only papers", "Same title and year under different arXiv IDs (re-submissions); "
     "kept the latest.", before, len(ax_only), ax_dups)
new_rows = []
for j, r in ax_only.iterrows():
    new_rows.append({
        "source": "arxiv", "openalex_id": "", "doi": r.doi, "arxiv_id": r.arxiv_id, "title": r.title,
        "year": r.year, "publication_date": r.publication_date, "record_type": "preprint",
        "venue": ("arXiv - " + r.journal_ref) if isinstance(r.journal_ref, str) and r.journal_ref else "arXiv",
        "venue_type": "repository", "is_open_access": True, "authors": r.authors,
        "first_author": r.first_author, "n_authors": len([a for a in r.authors.split(";") if a.strip()]),
        "country_codes": [], "institutions": "", "cited_by_count": np.nan, "openalex_topic": "",
        "openalex_field": "", "abstract": r.abstract, "url": r.arxiv_url,
        "relevance_check": r.relevance_check, "relevance_basis": r.relevance_basis, "n_versions": 1, "version_types": "preprint",
        "arxiv_primary_category": r.primary_category, "norm_title": r.norm_title,
    })
df = pd.concat([oa, pd.DataFrame(new_rows)], ignore_index=True)
note("Combine sources",
     "OpenAlex papers + arXiv papers that have no OpenAlex match. 'source' column: openalex / arxiv / both. "
     "arXiv-only papers have no citation counts or institutions (those come from OpenAlex).",
     None, len(df), len(new_rows))

before = len(df)
df = df.sort_values("cited_by_count", ascending=False, na_position="last", kind="stable")
df = df[~(df.arxiv_id.fillna("").ne("") & df.arxiv_id.duplicated())].reset_index(drop=True)
note("Remove repeated arXiv IDs", "Same arXiv ID left on two rows because the title changed between versions; "
     "kept the more cited row.", before, len(df), before - len(df))

# ---------------------------------------------------------------- 9. derived columns
df["country_codes"] = df.country_codes.map(lambda x: x if isinstance(x, list) else [])
df["countries"] = df.country_codes.map(lambda cs: "; ".join(country_name(c) for c in cs))
df["n_countries"] = df.country_codes.map(len)
df["has_bangladesh_author"] = df.country_codes.map(lambda cs: "BD" in cs)
note("Standardise countries", "OpenAlex country codes turned into country names. Papers with no "
     "affiliation data have an empty country list.", None, None, int((df.n_countries == 0).sum()))

text = df.title + " " + df.abstract
for name, rx in TAG_RES.items():
    df["tag_" + name] = text.str.contains(rx)
def primary(row):
    for name in PRIMARY_ORDER:
        if row["tag_" + name]:
            return name
    return "general_llm_security"
df["primary_subtopic"] = df.apply(primary, axis=1)
note("Tag subtopics", "Keyword rules on title+abstract (see Data Dictionary). A paper can have several tags; "
     "primary_subtopic is the first rule that matches in a fixed priority order.", None, None, None)

df["is_open_upload"] = df.venue.fillna("").str.contains(OPEN_UPLOAD_RE)
note("Flag open uploads", "Papers hosted on Zenodo, figshare, OSF or ResearchGate, where anyone can upload without "
     "review. Kept, but flagged in is_open_upload so results can be checked without them.",
     None, None, int(df.is_open_upload.sum()))
df["date_precision"] = np.where(df.publication_date.astype(str).str.endswith("-01-01"), "year only (likely)", "day")
note("Flag placeholder dates", "Dates of 1 January usually mean only the year was known. Use these papers for "
     "yearly counts, not monthly ones.", None, None, int((df.date_precision != "day").sum()))

df["abstract_missing"] = df.abstract == ""
df["is_partial_year"] = df.year == PARTIAL_YEAR
df["year"] = df.year.astype(int)
df = df.sort_values(["publication_date", "title"], ascending=[False, True]).reset_index(drop=True)
df.insert(0, "paper_id", ["P" + str(i + 1).zfill(5) for i in range(len(df))])

cols = ["paper_id", "title", "year", "publication_date", "date_precision", "is_partial_year", "source", "record_type",
        "venue", "venue_type", "is_open_upload", "is_open_access", "authors", "first_author", "n_authors", "countries",
        "n_countries", "has_bangladesh_author", "institutions", "cited_by_count", "openalex_topic",
        "openalex_field", "primary_subtopic"] + ["tag_" + t for t in TAGS] + [
        "relevance_check", "relevance_basis", "n_versions", "version_types", "doi", "arxiv_id", "openalex_id",
        "arxiv_primary_category", "url", "abstract_missing", "abstract"]
final = df[cols]
note("Final dataset", "One row per unique paper.", None, len(final), None)

final.to_csv(OUT / "papers_clean.csv", index=False, encoding="utf-8-sig")
pd.concat(excluded, ignore_index=True).to_csv(OUT / "excluded_papers.csv", index=False, encoding="utf-8-sig")
pd.DataFrame(log).to_csv(OUT / "cleaning_log.csv", index=False, encoding="utf-8-sig")
print(pd.DataFrame(log)[["step", "action", "records_before", "records_after", "records_affected"]].to_string(index=False))
print(f"\nSaved {len(final):,} papers to {OUT / 'papers_clean.csv'}")
