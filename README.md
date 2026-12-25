# LLM Security Research, 2018–2026

A data wrangling project on how research into the security of large language models is growing and changing.

## Start here
- `LLM_Security_Report.docx`: the written report
- `llm_security_analysis.ipynb`: the analysis, with code and charts (`.html` is the same thing for a browser)
- `data/clean/llm_security_papers.xlsx`: the dataset, summary tables and data dictionary

## Folders
- `scripts/`: collection, cleaning, workbook and hand-check scripts, numbered in order
- `data/raw/`: data as collected, never edited
- `data/clean/`: clean data, cleaning log, excluded papers and hand-check sample
- `figures/`: the seven charts

## Run it again
From this folder:

```
pip install -r requirements.txt
python scripts/3_clean_data.py
python scripts/4_build_workbook.py
```

Then open the notebook and run all cells.

- **Scripts 1 and 2** download fresh data and overwrite `data/raw`, so results will change. Script 1 needs an `OPENALEX_API_KEY` environment variable.
- **Script 5** replaces `validation_sample.xlsx`. Rename your copy before running it if you have started filling it in.

## Still to do
The keyword filter and topic tags have not been checked by hand. Fill in the yellow columns of `data/clean/validation_sample.xlsx`, then add the accuracy figures to the report.
