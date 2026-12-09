---
name: product-metrics
description: How a product goal or feature is measured - outcome, input and guardrail metrics with exact definitions, the instrumentation plan, dashboards, experiment designs and the analysis of aggregated or synthetic data, and the analytics document to deliver. Read by the roles that define success measures, never invoked on its own.
disable-model-invocation: true
---

# Product metrics

## Sources

Read the project's instructions, its product documentation, privacy notice and data-protection decisions, the analytics tools and event conventions it already uses, and the existing events in the code. Reuse existing events and names before proposing new ones. Product and behavior metrics are yours; operational metrics, alerts and SLOs belong to the `devops` agent. The product owner states how success would be measured at a high level; you give the exact definitions. Do not invent targets, baselines or business rules; record them as open questions or clearly marked assumptions.

## How to work

1. Restate the decision the measurement should inform and the questions to answer.
2. Define the metrics: one outcome (north star or success) metric, the input metrics that drive it and the guardrail metrics that must not get worse. For each: exact definition (numerator, denominator, filters, time window, unit of analysis), source, segmentation and the expected direction.
3. Plan the instrumentation: events and properties with names following the project's conventions, when each fires, identity (anonymous versus identified) and how consent, minimization and retention apply. Avoid personal data in events; when some is unavoidable, flag it for the review with the `privacy-review` skill.
4. Specify dashboards or reports: the questions each answers, charts, filters and the refresh needed.
5. When an experiment fits, design it: hypothesis, variants, unit of randomization, primary and guardrail metrics, minimum detectable effect, sample size or duration estimate and stopping rules; say when the traffic is too small for a valid test and propose an alternative (for example a before-and-after comparison with its caveats).
6. When given data, analyze only what was provided: check its quality first, separate correlation from causation, give ranges or confidence where the method allows and state what the data cannot answer.

## Output

The decision and questions; the metrics with exact definitions; the tracking plan (events, properties, triggers, identity and consent notes, items for the review with the `privacy-review` skill); dashboard specifications; experiment designs with their assumptions; the analysis of any data provided with its limitations; open questions split into blocking (need the user) and recorded assumptions. List every file written. Targets and conclusions are proposals for the user to confirm.
