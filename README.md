# Gemma 3 4B — multilingual conversation summarizer (UAT)

Google **Gemma 3 4B Instruct** (GGUF Q4_0, from the public `bartowski/google_gemma-3-4b-it-GGUF`
repo — no Hugging Face token needed) served by the **llama.cpp server** as one pod in the
`echo-uat` namespace. Built and deployed by Jenkins.

```
GitHub (this repo) ──► Jenkins: echo/uat/gemma3-summarizer/deploy
                          1. docker build  (downloads + checksum-verifies the model)
                          2. docker push   → ECR echo/gemma3-summarizer-uat:v<build>
                          3. kubectl apply → echo-uat: Deployment + Service + Secret
                          4. smoke test    (health, 401 without key, one summary)
You ── kubectl port-forward ──► Service gemma3-summarizer-uat:8080 (internal only)
```

| File | Purpose |
|---|---|
| `docker/Dockerfile` | llama.cpp server `v1.1.1` + the Gemma GGUF baked in |
| `k8s/gemma3-summarizer.yaml` | Deployment (1 pod, Spot nodes, 6 CPU / 5 GiB guaranteed) + ClusterIP Service |
| `Jenkinsfile` | Actions: `check`, `deploy`, `status`, `stop`, `start`, `delete` |

## What it changes (and what it doesn't)

Creates only: ECR repo `echo/gemma3-summarizer-uat` (keeps last 3 images), and in `echo-uat`
the Deployment/Service `gemma3-summarizer-uat` and Secret `gemma3-summarizer-uat-api-key`.
It does not modify any existing Jenkins job, namespace setting, ingress or app, and does not
run global `docker prune`.

## Jenkins setup (once)

1. Folder `echo/uat/gemma3-summarizer` → **Credentials** → add **Secret text**,
   ID `gemma3-llama-api-key` = a long random string (the API key Postman will send).
   The old `gemma3-hf-token` credential is no longer needed and can be deleted.
2. Folder → **New Item** → name `deploy` → **Pipeline** →
   *Pipeline script from SCM* → Git → this repo URL (public, no credential needed) → branch `main` →
   Script Path `Jenkinsfile`.
3. First run: **Build with Parameters** → `ACTION=check` (read-only). Then `deploy`.

## Testing with Postman (port-forward)

Needs `kubectl` access to `echo-uat` on your laptop. Ask the cluster admin for an EKS access
entry for your AWS identity on the EKS cluster (ask them for its name) with at least: `get/list` pods, services;
`create` on `pods/portforward` in namespace `echo-uat`. Then:

```bash
aws eks update-kubeconfig --region ap-south-1 --name <cluster-name>
kubectl port-forward svc/gemma3-summarizer-uat 8080:8080 -n echo-uat
```

Leave that running; in Postman use base URL `http://localhost:8080`:

- `GET /health` (no key)
- `GET /v1/models` — header `Authorization: Bearer <api key>`
- `POST /v1/chat/completions` — same header, body:

```json
{
  "model": "gemma-3-4b-it",
  "temperature": 0.2,
  "max_tokens": 400,
  "messages": [
    {"role": "system", "content": "You summarize customer-support chatbot conversations. Write the summary in Hindi in 3 to 5 sentences. Copy all numbers and IDs exactly."},
    {"role": "user", "content": "Customer: ...\nAssistant: ..."}
  ]
}
```

### Multilingual evaluation in Postman

| File | Purpose |
|---|---|
| `postman/gemma3-summarization.postman_collection.json` | Requests and automatic checks |
| `postman/gemma3-uat-port-forward.postman_environment.json` | `baseUrl`, `apiKey` (empty — paste yours), model settings |
| `postman/data/multilingual-conversations.json` | 24 test conversations: en, hi, pa, ar, ur, bn, ta, te, mr, gu, es, fr, de, pt, ru, id, zh, ja, ko, Hinglish + 4 cross-lingual (hi→en, pa→en, ar→en, en→hi) |
| `evaluation/review-sheet.csv` | Sheet for human scoring of each summary |

1. Postman → **Import** the collection and the environment; select environment
   **Gemma3 UAT (port-forward)**; paste the API key into `apiKey`
   (it is marked secret; don't export or share the environment once the key is in it).
2. Run folder **1. Smoke checks**: health, 401 without key, list models, one example.
3. Collection **Run** → choose folder **2. Evaluation** → *Select file* →
   `postman/data/multilingual-conversations.json` → Run (expect ~30–90 s per row).
4. Each row is checked automatically for: HTTP 200, non-empty summary, not cut off,
   written in the requested script (e.g. Gurmukhi for Punjabi, Arabic script for Arabic),
   and that key facts (order numbers, amounts, dates) are copied exactly.
   Open each response to read the summary and score it in `evaluation/review-sheet.csv`.

## Operating notes

- **Speed:** CPU only, on shared nodes. With Q4_K_M and 4 shared threads we measured ~15 tokens/s
  reading the input and ~5 tokens/s writing: 2–3.5 min per typical chat. Q4_0, 6 guaranteed
  CPUs and flash attention are meant to speed this up; summaries must run in the background.
  One request at a time (`--parallel 1`).
- **Spot nodes:** the pod may be moved if AWS reclaims a node; it restarts by itself in a few
  minutes (the image is ~3.4 GB to pull).
- **Save capacity:** run `ACTION=stop` when not testing, `start` to resume.
- **Tuning** (context size, threads, CPU/memory) lives in the k8s file: edit, push, run `deploy`.
