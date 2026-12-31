# Use Gemini Decision 2 for classification and Flash-Lite for generation

Native Gemini decisions provide the route, evidence verdict and a fixed choice
of retrieved sources. Flash-Lite handles rewrites and optional verbatim excerpts
through the OpenAI-compatible endpoint. Existing offline and generic
OpenAI-compatible modes remain available. Tests passed locally (96).
See evals/experiments/gemini-decisions for the live comparison.
