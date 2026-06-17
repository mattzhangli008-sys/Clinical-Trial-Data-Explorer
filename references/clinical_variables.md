# Clinical Trial Variable Reference

Use this reference when interpreting candidate columns after running `scripts/explore_clinical_trial_data.py`.

## Default Exploration Scope

Prefer comprehensive exploration first because users often do not know which conclusions the dataset can support. Present candidate focus domains for confirmation:

- Efficacy: response, tumor burden, RECIST 1.1, ORR, DCR, PFS, OS, DoR.
- Safety: AE, SAE, TEAE, CTCAE grade, lab abnormalities, treatment discontinuation.
- Baseline and subgroup: age, sex, ECOG, stage, diagnosis, biomarker, mutation, prior therapy, treatment line.
- Exposure: treatment arm, dose, cycle, dose intensity, treatment duration, interruptions, reductions.

## Common Table Roles

- Subject-level table: one row per subject; often contains demographic, diagnosis, randomization, arm, baseline, and disposition fields.
- Efficacy assessment table: repeated rows per subject; often contains visit/date, RECIST result, lesion sum, percent change, new lesion, progression.
- Lesion table: target/non-target lesion measurements by visit; often needs aggregation before endpoint analysis.
- AE table: repeated rows per subject; AE term, SOC/PT, start/end, seriousness, severity/grade, causality, outcome.
- Lab table: repeated rows per subject and analyte; visit/date, parameter, value, unit, normal range, grade.
- Exposure table: treatment dates, dose, cycle, interruptions, reductions, cumulative dose.
- Survival/follow-up table: event flags, event dates, censoring dates, last contact, death.

## Endpoint Recognition

Treat endpoint detection as a candidate-generation step, not a final decision.

- ORR: usually CR + PR among evaluable subjects. Confirm denominator and confirmation rules.
- DCR: usually CR + PR + SD. Confirm minimum SD duration if protocol specifies one.
- BOR: best overall response across assessments. Confirm RECIST version and visit window handling.
- PFS: time from randomization/start to progression or death. Confirm origin date, event definition, censoring, and analysis population.
- OS: time from randomization/start to death. Confirm censoring at last known alive date.
- DoR: time from first response to progression/death among responders. Confirm response confirmation requirements.
- Tumor change: percent change from baseline in target lesion sum. Confirm baseline definition and handling of new lesions/non-target progression.

## Join Key Guidance

Use deterministic keys first: USUBJID, SUBJID, patient ID, screening number, randomization number, or site + subject composite keys.

Avoid patient name as a default join key. If the script finds name-like fields, mark them low priority and require explicit user confirmation because names are sensitive, non-unique, and often inconsistently de-identified.

For many-to-one or one-to-many joins, identify the grain before merging:

- Subject-level: one row per subject.
- Visit-level: one row per subject per visit/date.
- Event-level: multiple rows per subject for AE, medication, lesion, lab, or procedure records.

## Data Quality Checks

Always review these before final analysis:

- Missingness by field and by subject.
- Duplicate records and duplicate subject IDs in subject-level tables.
- Inconsistent categorical values, including case, whitespace, punctuation, Chinese/English mixed labels, and full-width characters.
- Date conflicts, such as assessment before consent/start, AE end before AE start, death before progression, or future dates.
- Unit conflicts for labs or lesion measurements.
- Sparse categories that make subgroup comparisons unstable.
- Inconsistent RECIST/BOR values for the same subject.
- Outliers that may be real clinical extremes or data entry errors.

## Privacy

Do not expose direct identifiers in final reports. Mask patient names, full medical record numbers, phone numbers, ID numbers, and exact dates when not required for analysis. Use subject IDs or hashed labels in examples and plots.
