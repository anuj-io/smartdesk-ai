# SmartDesk AI
**Anuj Upadhyay · Interview Kickstart · Applied Agentic AI for Software Engineers**

Milestone 1 is complete. The Streamlit chat runs locally and returns a placeholder while routing and retrieval are under development. See [setup instructions](docs/skeleton.md) and [agent handoffs](changelog/). Check off each milestone only after its tests pass.

## Goal
Build a Streamlit helpdesk where an employee can ask an IT or HR question, review and approve a support ticket when the answer is missing, and later check progress in the same chat. A policy answer should cite its source. A ticket should always require an explicit decision.

[Official project brief and rubric](https://docs.google.com/document/d/1IIp2BJ-nfgooKXjdXtOQvvdU9ClUUDrB/edit) · [Submission instructions](https://uplevel.interviewkickstart.com/resource/instruction-2101849-22963)

## Proposed architecture

```mermaid
flowchart TD
    UI[Streamlit chat] --> S[LangGraph supervisor]
    S --> IT[IT agent and IT FAISS index]
    S --> HR[HR agent and HR FAISS index]
    S -->|Create or track| T[Ticket agent]
    S -->|Unclear intent| Q[Ask for clarification]
    IT --> G{Grade retrieved evidence}
    HR --> G
    G -->|Relevant| A[Answer with source IDs]
    G -->|Ambiguous on first attempt| R[Rewrite once and search same domain]
    R --> G
    G -->|Irrelevant or retry exhausted| E[Offer escalation]
    E -->|Accepted| T
    T -->|Create| D[Collect details and preview]
    D --> H{Checkpoint and interrupt}
    H -->|Approve| W[Create GitHub issue and return link]
    H -->|Edit| D
    H -->|Cancel| C[Discard draft]
    T -->|Track| L[Find linked issues and fetch updates]
```

Use Python 3.12, LangGraph with SqliteSaver, LangChain, Sentence Transformers, FAISS, an OpenAI-compatible model supporting structured output, GitHub Issues, Streamlit and pytest. Run locally. Model calls and GitHub operations may require network access.

## Implementation milestones

- [x] **1. Establish the project skeleton.** Add pyproject.toml, app.py, smartdesk/ modules for state, supervisor, retrieval, grading, tickets and storage, plus data/, tests/ and docs/. Add .env.example for LLM_BASE_URL, LLM_MODEL, LLM_API_KEY, GITHUB_TOKEN and GITHUB_REPOSITORY. Ignore secrets, SQLite files, virtual environments and generated indices. Provide a test fixture that runs without credentials.
- [x] **2. Build the knowledge base.** Target 40 reviewed entries, 20 IT and 20 HR, meeting the brief's 30-entry minimum. Investigate [HR policies](https://huggingface.co/datasets/strova-ai/hr-policies-qa-dataset) and [IT tickets](https://huggingface.co/datasets/Console-AI/IT-helpdesk-synthetic-tickets). Verify availability, useful answers and redistribution terms before inclusion. The IT candidate contains synthetic examples. Remove personal data, duplicates and conflicting policies. Include onboarding and payroll. Keep a deliberate gap such as monitor flickering.
- [ ] **3. Index and retrieve.** Store each self-contained Q&A as one JSONL record with id, domain, topic, question, answer and source. Keep procedures intact. Use LangChain to embed records locally and build separate FAISS indices. Return the top three matches with stable source IDs. Test paraphrases and domain isolation.
- [ ] **4. Implement the supervisor and corrective retrieval.** Route by intent and conversation history. Clarify ambiguous intent and politely decline unrelated questions. Have each specialist grade whether the retrieved passages support an answer. Require a structured verdict of relevant, ambiguous or irrelevant. Rewrite only once per question, preserving the original intent. Cite only retrieved passages. Offer escalation if evidence remains insufficient. Never create an issue from a grader decision.
- [ ] **5. Gate ticket creation.** Collect employee email, summary and detailed description. Infer IT or HR and allow corrections. Show the complete draft. Use LangGraph interrupt() with SqliteSaver and a distinct thread ID per conversation. Resume with the user's decision. Put create_issue in a separate node reachable only after approval. Invalidate approval after edits. Prevent duplicate writes on Streamlit reruns and reconcile uncertain API outcomes before retrying.
- [ ] **6. Track tickets.** Map normalized email to an opaque employee ID in SQLite. Apply an employee_id:<opaque-id> label and save returned issue numbers locally. Fetch live status, labels and latest comments from a dedicated private GitHub repository. Handle zero, one and multiple matches. Let the employee select a result and check ownership before showing details. Use fictional demo identities. Email alone is insufficient for production authentication.
- [ ] **7. Connect Streamlit and test recovery.** Preserve chat history, email, pending draft and selected ticket across turns. Support a fresh conversation. Handle malformed model output, timeouts and unavailable APIs with bounded retries for reads and clear failure messages. Keep secrets out of logs.
- [ ] **8. Package the demonstration.** Document installation, index creation, environment variables, run commands and troubleshooting. Include permitted knowledge-base files, source attribution, the final architecture diagram and annotated screenshots or a 3–5 minute recording. Test from a clean clone before downloading the repository ZIP for submission.

## Acceptance tests

| Scenario | Passing result |
|---|---|
| Ask about leave, then ask a follow-up | HR agent uses context and cites the correct policy |
| Ask how to configure VPN | IT agent retrieves only IT sources |
| Force ambiguous evidence twice | Exactly two searches and one rewrite, then an escalation offer |
| Ask about the deliberate knowledge gap | No invented fix and no automatic write |
| Pause, restart, edit, then cancel | Draft resumes correctly and GitHub receives zero writes |
| Approve and refresh the page | One issue exists and the chat shows its number and link |
| Check tickets for different demo users | Correct isolation, selection, status and latest comment |
| Simulate GitHub or model failure | Clear recovery message without false success |

Use pytest with mocked model and API responses for repeatable checks. Separately verify creation and lookup against a private test repository before claiming live integration.

## Rubric and handoff
The 100 marks cover knowledge base and retrieval (25), ticket creation (20), status checks (15), orchestration (15), code and documentation (15), and robustness (10). Prioritize those behaviors before optional features. The course requires individual authorship. Review the course rules before using generated code or documentation in the submission.

SmartDesk AI is option 5. The other [available capstones](https://drive.google.com/drive/folders/19UxrqfK7m6jjyvrnTpNL4D7v4uNC9DLX) are Finnie, ContentBlitz, Call Center Intelligence System and Multi-Agent AI Customer Support.
