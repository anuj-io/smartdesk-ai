# Enable manual live Gemini evaluation on GitHub Actions

The repository secret named GEMINI_API_KEY is available to the live evaluation
step. The workflow runs on demand from main, builds the local FAISS indexes and
scores the fictional case set. The scorecard goes to the job summary. See
evals/README.md for instructions. The push and pull request workflow stays
offline. GitHub confirmed the secret entry by name. The value is stored outside
the repository and the local .env remains ignored.
