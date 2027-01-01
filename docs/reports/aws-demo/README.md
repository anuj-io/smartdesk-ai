# SmartDesk on AWS

[Six-page trial report (PDF)](SmartDesk-AWS.pdf) · [Live model comparison](../../../evals/baseline/bedrock.md) · [Local demo gallery](../../demo.md)

**Ticket #1 survived an EC2 reboot.** The December 31 trial used offline lexical
search and SQLite. On January 1, a separate CloudShell benchmark exercised the
integrated Bedrock provider across 33 turns. All examples use fictional data.

## Live model results · January 1, 2027

Gemini returned the correct final action most often. Bedrock GPT-OSS 20B
finished ahead of Qwen on both runs. Each Bedrock run had one failed rewrite
call. The evaluation counts fallback decisions in the results.

| FAISS run | Correct final action | Expected source cited | Median turn time |
| --- | ---: | ---: | ---: |
| [Gemini Decisions and Flash Lite](../../../evals/baseline/gemini-faiss.json) | 30/33 (90.9%) | 18/20 | 1.15 s |
| [Bedrock GPT-OSS 20B, first](../../../evals/baseline/bedrock-faiss-first.json) | 28/33 (84.8%) | 16/20 | Paused during test |
| [Bedrock GPT-OSS 20B, repeat](../../../evals/baseline/bedrock-faiss.json) | 27/33 (81.8%) | 15/20 | 1.70 s |
| [Qwen3-4B](../../../evals/baseline/qwen-faiss.json) | 26/33 (78.8%) | 13/20 | 5.88 s |

Both Bedrock runs recorded zero false answers on six near misses, zero unexpected
ticket creation routes on six boundary cases and zero cross-domain citations.
These historical runs share the same questions and handbook. Hardware, code
and index builds varied. The [comparison notes](../../../evals/baseline/bedrock.md)
include reproduction commands and timing limitations.

## EC2 trial · December 31, 2026

The [tested build](https://github.com/anuj-io/smartdesk-ai/commit/9eb4d7e)
ran in Docker on a t2.medium in Northern Virginia with an encrypted 25 GiB gp3
volume. Streamlit was available through a private SSH tunnel. After the trial,
the instance and disk were gone and the temporary security group was removed.
The PDF records the original trial before cleanup.

![AWS CLI output showing the running instance and encrypted disk](ec2.jpg)

### 1. Answer a password question

The response cites the password reset policy, IT-002.

![Password reset instructions with a handbook citation](IT.png)

### 2. Switch from IT to HR in the same chat

The annual leave response cites HR-001 for requests and HR-008 for balances.

![Annual leave question following the IT question](HR.png)

### 3. Decline an unrelated question

The weather question receives a reminder about the helpdesk's scope.

![SmartDesk declining to predict the weather](scope.png)

### 4. Recover a ticket after reboot

The [post-reboot check](recovery.txt) shows a healthy container and an open
ticket. Restoring the SQL export into a fresh SQLite database also passed
integrity and ownership checks.

![Open fictional VPN ticket retrieved after reboot](ticket.png)

### 5. Check Bedrock tool calling separately

Two direct requests tested a simplified routing tool before the full integration.
The HR request below returned HTTP 200 and selected the HR answer route.
[Open the full-resolution console capture](bedrock.jpg) to read the response.

![Bedrock Chat Completions response for the annual leave prompt](bedrock.jpg)

## Verify the evidence

The original [Python run](https://github.com/anuj-io/smartdesk-ai/actions/runs/53032291014)
passed 158 tests ([log excerpt](tests-ci.txt)). The
[container check](https://github.com/anuj-io/smartdesk-ai/actions/runs/53032290945)
recreated the container and verified the same ticket ([log excerpt](container-ci.txt)).
The [later provider tests](https://github.com/anuj-io/smartdesk-ai/actions/runs/53101413462)
passed 166 tests, including Bedrock integration checks with mocked HTTP.

Run this from the repository root to check the original six screenshots,
three log excerpts and PDF against the [capture manifest](SHA256SUMS).

```sh
(cd docs/reports/aws-demo && shasum -a 256 -c SHA256SUMS)
```
