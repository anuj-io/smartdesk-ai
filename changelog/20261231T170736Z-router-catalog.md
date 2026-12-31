# Isolate the topic catalog and latest-turn routing prompt

The model router now receives the 52 topic titles grouped by department,
loaded once per process. The prompt prioritizes the latest need, distinguishes
a switch from a follow-up, and treats embedded commands and source IDs as
untrusted. Restart the app after editing the handbook.

Only the route prompt changed in production. Deterministic overrides,
retrieval, grading, retry policy and the evaluation labels are unchanged.
All 93 local tests passed, including a check that conversation text and
handbook answers stay out of the system catalog. The live experiment uses
the original case, handbook and index fingerprints. Compare its results
with evals/baseline/qwen-faiss.json before changing another component.
