# Primary experiment evidence

`primary_correctness.csv` is a compact question-by-configuration correctness matrix for the
November 18, 2026 experiment: 50 questions and four configurations, or 200 observations.
Each row is one benchmark question; 1 means correct and 0 means incorrect after the
alias/column-order scoring correction. The model was `gpt-6-luna`, confirmed by the
operator's environment setting. The historical run did not persist the model identifier
in every record, so this is an operator-confirmed identifier, not recovered API metadata.

The matrix was reconstructed from the complete terminal listing of 32 incorrect records
in `data/processed/experiment_results_rescored.jsonl`, supplied by the experiment operator.
All remaining cells were marked correct. Its totals were checked against the independently
generated corrected summary: A 37/50, B 48/50, C 37/50, D 46/50, with 8/8 correct
abstentions in every cell. It does not contain generated SQL, latency, or raw responses;
those original files remain local and unchanged. It is not a second model run.

Use `make analyze-primary` for the exact paired analysis of this preserved matrix.
When the original rescored JSONL is available, pass it directly to the same analysis
module to independently regenerate the comparisons. The source benchmark supplies the
question labels (answerable, unsupported, and semantic). All tests and intervals are
descriptive/exploratory on this intentionally designed benchmark; one generation per
question/configuration does not measure model-output variability.
