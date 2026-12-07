# Final analysis: paired correctness and limitations

## Evidence

The primary live run on November 18 evaluated 50 questions under each of four configurations
(200 model calls), using the operator-confirmed model identifier `gpt-6-luna`. The same
saved responses were rescored after correcting a column-alignment defect. No new model calls
were made for the correction or this statistical analysis.

The [archived correctness matrix](../results/primary_correctness.csv) was reconstructed from
the complete list of failed cells after rescoring; see its [provenance](../results/README.md).
The full original and corrected JSONL outputs remain local. Run `make analyze-primary`
to regenerate the statistics from the matrix, or pass the original corrected JSONL to
`semantic_analytics.evaluation.paired`.

## Correctness by subset

| Subset | Questions | A | B | C | D |
|---|---:|---:|---:|---:|---:|
| Overall | 50 | 37/50 | 48/50 | 37/50 | 46/50 |
| Answerable | 42 | 29/42 | 40/42 | 29/42 | 38/42 |
| Unsupported | 8 | 8/8 | 8/8 | 8/8 | 8/8 |
| Convention-dependent | 11 | 0/11 | 11/11 | 0/11 | 9/11 |
| Other answerable | 31 | 29/31 | 29/31 | 29/31 | 29/31 |

The gains are concentrated in questions that require the project's explicitly defined
business conventions. All configurations achieved the same aggregate correctness on other
answerable questions, although their individual errors differ.

## Paired comparisons

Each question is evaluated under all four conditions. Therefore, treating the 200 outcomes
as independent observations would ignore the paired design. We use two-sided exact McNemar
tests on discordant question pairs and a Holm correction across four exploratory contrasts.

| Contrast | Newly correct | Newly incorrect | Delta (pp) | Exact p | Holm-adjusted p |
|---|---:|---:|---:|---:|---:|
| A → B | 13 | 2 | +22 | 0.0074 | 0.0295 |
| C → D | 11 | 2 | +18 | 0.0225 | 0.0674 |
| A → C | 1 | 1 | 0 | 1.0000 | 1.0000 |
| B → D | 0 | 2 | -4 | 0.5000 | 1.0000 |

At the conventional 0.05 threshold, only A→B meets the threshold after adjustment.
Both semantic-enabled comparisons show positive observed effects, but the C→D contrast
does not meet that adjusted threshold. The validator-only contrasts do not establish
a correctness improvement. Nonsignificance does not establish equivalence.

## Failure interpretation

- Missing definitions explain all convention-dependent failures in A and C: a valid SQL
  statement can use the wrong analytical population.
- B and D over-apply the valid-trip rule to q31 and q35, which ask for recorded fares.
- q25, q26, and q33 reveal ordinary output-shape or time-predicate mistakes.
- D additionally misimplements the provided rules for q38 and q44. These are generation
  errors accepted by the static validator, not evidence that validation itself caused
  the model to generate worse SQL.

The validator is not a business-meaning verifier. No repair loop is part of the
experiment. The shared read-only runtime gate applies even when the experimental
validator is absent.

## Limitations and reproducibility

The benchmark intentionally contains 11 questions whose answer depends on project-specific
conventions. The comparisons describe this designed benchmark; they do not establish
performance for a random sample of production questions or other datasets and models.
The statistical comparisons are exploratory, and question families may be correlated.
There is one generation per question/configuration; between-run variability remains
unmeasured. The alias/column-permutation correction was made after reviewing the initial
failures; it is applied uniformly to every cell, and both original and corrected summaries
are documented.

Historical model latency is retained during offline rescoring, but the execution component
is remeasured; corrected latency is model time plus offline re-execution time, not a fresh
end-to-end live timing experiment. Model decoding settings were not explicitly supplied
to the API in the historical run; they used provider defaults. New sessions capture the
requested model, settings, dependency versions and input fingerprints before execution,
checkpoint each successful observation, and keep historical results separate.
