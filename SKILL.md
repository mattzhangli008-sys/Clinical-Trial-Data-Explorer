---
name: clinical-trial-data-explorer
description: Explore post-clinical-trial tabular datasets from CSV, TSV, XLS, XLSX, or multi-sheet Excel files. Use when Codex needs to profile uploaded clinical trial data, handle complex or multi-row headers, infer table roles and join keys, identify candidate endpoints or focus variables, scan data quality issues, recommend efficacy/safety/baseline/exposure analyses, generate exploratory statistics and chart suggestions, and draft cautious hypothesis-generating findings.
---

# Clinical Trial Data Explorer

## Core Workflow

Use comprehensive exploration as the default because users often do not know what conclusions their data can support. Do not immediately narrow to efficacy unless the user asks for an efficacy-only analysis.

1. Inventory all provided CSV/TSV/Excel files and sheets.
2. Run the bundled explorer script before writing ad hoc analysis code.
3. Review candidate endpoints/focus variables across efficacy, safety, baseline/subgroup, and exposure domains.
4. Ask the user to confirm the analysis focus, primary candidate endpoints, and join keys before making final merged datasets or final claims.
5. Review data quality issues and propose governance decisions before changing or excluding data.
6. Use exploratory association results and chart recommendations to produce hypothesis-generating findings with explicit limitations.

## Script-First Rule

Prefer `scripts/explore_clinical_trial_data.py` for repeatable work. Write new one-off scripts only when the bundled script cannot answer a necessary task.

The bundled script performs the first-pass association scan. Model judgment is used to interpret, prioritize, and explain those results, not to invent statistical findings. Generate additional scripts only for analyses not covered by the bundled script, such as user-confirmed cross-table merged analyses, protocol-specific endpoint derivations, Cox models, mixed models, or sensitivity analyses.

Install dependencies if needed:

```bash
python3 -m pip install -r /path/to/clinical-trial-data-explorer/requirements.txt
```

Run:

```bash
python3 /path/to/clinical-trial-data-explorer/scripts/explore_clinical_trial_data.py data1.xlsx data2.csv -o output_dir
```

For complex Excel files, keep `--max-header-rows 4` or raise it to test more top rows as multi-row headers:

```bash
python3 /path/to/clinical-trial-data-explorer/scripts/explore_clinical_trial_data.py workbook.xlsx --max-header-rows 6 -o output_dir
```

Use the generated files:

- `exploration_report.md`: human-readable report for user confirmation.
- `exploration_report.json`: structured report for follow-up analysis.
- `column_profiles.csv`: column types, missingness, uniqueness, examples.
- `candidate_endpoints.csv`: candidate efficacy/safety/baseline/exposure variables.
- `candidate_relationships.csv`: cross-table join candidates.
- `data_quality_issues.csv`: missingness, duplicates, outliers, category variants, date issues.
- `exploratory_associations.csv`: first-pass within-table exploratory associations.
- `figures/`: basic missingness and association charts when plotting dependencies are available.

Do not run cross-table association analysis until the user confirms join keys and table grain. After confirmation, aggregate event-level tables to the subject/visit level before relating them to subject-level endpoints.

## Excel And Header Handling

Expect messy clinical Excel workbooks:

- Multiple sheets with different grains.
- Multi-row headers.
- Merged cells exported as blank/Unnamed fields.
- Chinese/English mixed field names.
- Visit names, units, or parameter names embedded in header rows.

Let the script infer and flatten multi-row headers first. If the generated column names still look wrong, inspect the workbook manually and rerun with a higher `--max-header-rows` or create a cleaned working copy only after telling the user what was changed.

## User Confirmation Gates

Pause for confirmation before these steps:

- Joining tables across files/sheets.
- Using patient name as a join key.
- Defining ORR, DCR, BOR, PFS, OS, DoR, or RECIST-derived endpoints.
- Dropping records, imputing missing values, collapsing categories, or excluding outliers.
- Presenting findings as final rather than exploratory.

Ask concise questions. Prefer offering a recommended option and the evidence from the report, for example: "The strongest join candidate is `USUBJID` across three sheets with 98% overlap; should I use it as the subject key?"

## Interpretation Rules

State results as exploratory and hypothesis-generating unless the user provides a protocol/SAP-defined analysis plan. Do not infer causality from association scans.

For each association or conclusion, include:

- Observed pattern.
- Sample size and missingness.
- Effect size or direction when available.
- Statistical support when appropriate dependencies/methods are available.
- Clinical plausibility and major confounders.
- Suggested validation or sensitivity analysis.

Avoid exposing direct identifiers. Mask names, full medical record numbers, ID numbers, phone numbers, and exact dates unless the user explicitly needs them for data cleaning.

## References

Read `references/clinical_variables.md` when interpreting table roles, endpoint candidates, join keys, and data quality issues.

Read `references/statistics_and_charts.md` when choosing statistical methods, chart types, or wording exploratory findings.
