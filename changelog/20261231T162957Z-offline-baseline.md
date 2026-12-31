# Compare three retrieval engines and publish the offline scorecards

All three offline engines produced 23 correct final actions in 33 turns. On eight paraphrases lexical recall@3 was 5/8, FAISS and fusion 6/8. FAISS led in MRR@3. The evaluation guide defines denominators, probes and latency scope. Compare two matching reports with python3 evals/compare.py BEFORE.json AFTER.json. Verified the CLI, the comparison and all three offline runs. GitHub Actions now appends a lexical report to the summary. Live FAISS results follow separately.
