# Exploratory Statistics And Chart Reference

Use this reference after the script identifies candidate endpoints, predictors, and associations.

## Interpretation Standard

State findings as exploratory and hypothesis-generating unless the user provides a protocol/SAP-defined analysis plan. Do not claim causality from association scans. Prefer:

1. Observed pattern.
2. Possible clinical explanation.
3. Statistical support and sample size.
4. Missingness and bias risks.
5. Suggested validation analysis.

## Method Selection

- Binary endpoint vs categorical predictor: contingency table, Fisher exact test for sparse counts, chi-square for adequate counts; report risk difference/odds ratio when feasible.
- Binary endpoint vs numeric predictor: Wilcoxon/Mann-Whitney or logistic regression; report medians by group or odds ratio.
- Multi-class response vs categorical predictor: chi-square or exact/collapsed categories; report Cramer's V and sparse-cell warnings.
- Numeric endpoint vs categorical predictor: box/violin plots, Wilcoxon/Kruskal-Wallis, median difference or standardized effect size.
- Numeric endpoint vs numeric predictor: scatter plot, Spearman correlation; consider robust regression if enough data.
- Time-to-event endpoint: Kaplan-Meier, log-rank, Cox model; require clear time origin, event flag, censoring rule, and strata.
- Repeated measures: summarize per subject first unless the user requests longitudinal modeling; consider mixed models only when enough repeated data and visit structure exist.

## Multiple Testing

Exploration may scan many pairs. Warn about multiplicity. Rank by effect size, consistency, clinical plausibility, and sample size instead of p-value alone. Use FDR/q-values only as supportive screening, not proof.

## Recommended Charts

- Data map or relationship network: candidate joins across files/sheets.
- Missingness heatmap/bar chart: fields and records with missing data.
- Baseline characteristics table: demographics and disease features overall and by response/treatment/subgroup.
- Waterfall plot: best percent change in tumor burden per subject; annotate RECIST categories.
- Spider plot: longitudinal tumor change by subject.
- Swimmer plot: treatment duration, response onset, progression, discontinuation, death/censoring.
- Kaplan-Meier curve: PFS/OS/DoR when time and event fields are reliable.
- Forest plot: subgroup effect estimates with confidence intervals.
- Stacked bar chart: RECIST/BOR categories by subgroup or treatment.
- AE incidence bar chart: AE/SAE/grade >=3 by term or system organ class.
- Lab shift plot: baseline to worst grade or visit-level lab change.
- Association heatmap/bubble chart: exploratory strength across endpoint-predictor pairs.

## Minimum Reporting Fields

For each association, include:

- Endpoint and predictor names.
- Analysis population and number of non-missing records.
- Direction and effect size when possible.
- p-value only if the appropriate dependency and method are available.
- Missingness and sparse-cell cautions.
- Clinical interpretation guardrail.

## Common Failure Modes

- Joining event-level tables directly to subject-level endpoints without aggregation.
- Treating repeated visits as independent subjects.
- Using patient names or raw medical record numbers in outputs.
- Reporting ORR/DCR without confirming denominator.
- Treating RECIST text variants as separate categories.
- Running survival analysis without censoring rules.
- Ignoring treatment arm, baseline disease burden, ECOG, line of therapy, or biomarker confounding.
