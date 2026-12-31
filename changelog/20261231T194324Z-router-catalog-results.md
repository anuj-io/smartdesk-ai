# Measure Qwen with the handbook topic catalog

The live Qwen and FAISS rerun used the same cases, handbook and index as the
original baseline. Correct routes rose from 28/33 to 29/33 and correct final
actions rose from 26/33 to 27/33. The sick-leave-to-password-reset switch passed.
The other four previously missed routes still failed. All six near misses
escalated and the boundary cases produced zero unexpected ticket draft routes.
Median turn time rose from 5.88 to 6.36 seconds in these individual runs.

See evals/experiments/router-topics/qwen-faiss.md and its adjacent JSON.
