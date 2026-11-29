---
date: 2026-11-29
area: Data and modeling
tags: [lesson, data, modeling]
---
# Data and modeling

## What happened
SECOM has 1,567 runs, 590 anonymized sensors, 6.6% failing runs, 4.5% missing values, 116 constant sensors, and a fail rate that drifts strongly by month ([[ADR-001 SECOM as dataset]]). The final ranking (model and anomaly score combined) catches 5 of 24 failing runs in the test period with 40 alarms: 12.5% precision, about twice the fail rate. The model's PR-AUC is 0.085 against 0.061 for random guessing.

## What worked / what didn't
- **Worked: a time-ordered split** ([[ADR-010 Time-ordered 75-25 split]]). Stratified CV scored about 0.19 PR-AUC; time-ordered CV scored 0.16, and the untouched test period 0.085. Shuffled CV would have promised twice what the line would see.
- **Worked: an alarm budget instead of a fixed threshold** ([[ADR-011 Time CV model selection and alarm budget]]). The threshold tuned on older runs raised no alarm at all in the test period; "flag the riskiest 10%" kept working under drift.
- **Worked: a committed Data Contract** ([[ADR-009 Committed reference Data Contract]]), so an upload with other columns or types stops with a plain reason instead of a broken analysis.
- **Worked: keeping missing values and imputing on the training split only** ([[ADR-008 Keep missing values, impute on training split]]).
- **Worked: two anomaly methods.** IsolationForest missed problems confined to a few of the ~446 kept sensors; SPC z-scores catch those ([[ADR-012 Two anomaly methods, combined with the model only if CV helps]]).
- **Didn't: expecting a strong model.** With 24 failing runs in the test period the confidence intervals are wide (recall 4% to 35%), and anonymized sensors mean causes stay statistical. Saying so plainly became part of the product.
- **Library surprises:** scikit-learn 1.8 deprecated `penalty="l1"`, pandas 3 refused mixed timestamp precisions, and a missing value arriving as NaN broke a Trends card halfway.

## What I'd do differently
- Plot the target over time before choosing a split or a metric; the drift decided both.
- Agree on the operating point (how many alarms a shift can handle) with the users first, then pick the model for it.
- Keep a written rule for synthetic data from the start: scenarios change only the training period ([[ADR-029 Synthetic scenarios change only the training period]]), so the test period stays real.
- Pin the data stack's versions and read the release notes when upgrading pandas or scikit-learn.
