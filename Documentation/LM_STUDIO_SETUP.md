# LM Studio Setup Guide — Local Model Hosting

This guide walks you through hosting models locally with LM Studio to power the Consensus Routing System.

---

## Why Local Models?

- **Zero API costs** — no OpenRouter charges
- **No internet required** — fully offline after download
- **Low latency** — no network round-trip, ~200-800ms per vote
- **Privacy** — patient data never leaves your machine

---

## Step 1: Install LM Studio

1. Download from [https://lmstudio.ai](https://lmstudio.ai) (macOS, Windows, Linux)
2. Install and launch
3. The app opens on a model discovery page

## Step 2: Download Models

You need **two models** — one for HIGH reasoning, one for LOW reasoning:

### HIGH Reasoning Model (14B parameters)
- Search for: **`qwen2.5-14b-instruct`** (recommended)
- Alternative: **`llama-3.1-8b-instruct`** (smaller, faster)
- Click **Download** → wait for completion (~8-10 GB)

### LOW Reasoning Model (7B parameters)
- Search for: **`qwen2.5-7b-instruct`** (recommended)
- Alternative: **`gemma-2-2b-it`** (ultra-fast, smaller)
- Click **Download** → wait for completion (~4-5 GB)

> **Hardware Tip:** For M1/M2/M3 Macs, the 14B model runs well with 16GB RAM. If you have 8GB RAM, use `qwen2.5-7b-instruct` for both models.

## Step 3: Start the LM Studio Server

1. In LM Studio, go to the **Local Server** tab (left sidebar — server icon)
2. Load your HIGH reasoning model (e.g., `qwen2.5-14b-instruct`)
3. Click **Start Server**
4. The server starts on `http://localhost:1234` by default
5. You should see `Server started on port 1234` in the console

> **Note:** LM Studio's server is OpenAI-compatible. Our system uses it exactly like OpenRouter, just with `localhost:1234` as the base URL.

## Step 4: Configure Environment Variables

Edit your `.env` file in the project root:

```env
# ── LOCAL MODELS (LM Studio) ──
LOCAL_HIGH_REASONING_API_KEY="lm-studio"
LOCAL_HIGH_REASONING_BASE_URL="http://localhost:1234/v1"
LOCAL_HIGH_REASONING_MODEL="qwen2.5-14b-instruct"

LOCAL_LOW_REASONING_API_KEY="lm-studio"
LOCAL_LOW_REASONING_BASE_URL="http://localhost:1234/v1"
LOCAL_LOW_REASONING_MODEL="qwen2.5-7b-instruct"

LOCAL_CONFIG_API_KEY="lm-studio"
LOCAL_CONFIG_BASE_URL="http://localhost:1234/v1"
LOCAL_CONFIG_MODEL="qwen2.5-14b-instruct"
```

When `LOCAL_*_API_KEY` is set to a non-empty value (like `"lm-studio"`), the system **automatically** uses local models instead of cloud ones.

## Step 5: Verify It Works

Restart the backend:
```bash
cd backend
python3 -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

You should see in the logs:
```
MODEL CONFIGURATION
============================================================
High Reasoning: qwen2.5-14b-instruct (LOCAL)
  Base URL: http://localhost:1234/v1
Low Reasoning:  qwen2.5-7b-instruct (LOCAL)
  Base URL: http://localhost:1234/v1
============================================================
```

## Step 6: Test Consensus Routing

Open the app and type any query. In the backend logs, you'll see:

```
[ConsensusRouter] HIGH vote: admission (confidence=0.95, 450ms) — Patient admission request
[ConsensusRouter] LOW vote: admission (confidence=0.88, 220ms) — Admit to ICU
[ConsensusRouter] ✅ CONSENSUS: both models agree on 'admission'
[Orchestrator] Consensus routing: dept=admission, method=consensus, latency=470ms
```

If models disagree:
```
[ConsensusRouter] HIGH vote: encounter (confidence=0.72, 500ms) — Create clinical visit
[ConsensusRouter] LOW vote: query (confidence=0.65, 200ms) — Show patient data
[ConsensusRouter] ⚠️ DISAGREEMENT: HIGH=encounter vs LOW=query. Requesting tiebreaker...
[ConsensusRouter] 🏆 TIEBREAKER: 'encounter' (confidence=0.90, 480ms)
[Orchestrator] Consensus routing: dept=encounter, method=tiebreaker, latency=980ms
```

---

## Running Both Models Simultaneously

LM Studio only loads one model at a time by default. To run BOTH models simultaneously:

### Option A: Two LM Studio Instances (Recommended)
1. Start LM Studio instance 1 → load `qwen2.5-14b-instruct` → port `1234`
2. Start LM Studio instance 2 → load `qwen2.5-7b-instruct` → port `1235`
3. Update `.env`:
```env
LOCAL_HIGH_REASONING_BASE_URL="http://localhost:1234/v1"
LOCAL_LOW_REASONING_BASE_URL="http://localhost:1235/v1"
```

### Option B: Single Model for Both (Simpler)
Use the same model for both HIGH and LOW. The consensus still works because:
- Both models see the same routing prompt
- The tiebreaker gets **extra context** (both votes)
- Even with the same model, the tiebreaker often self-corrects

```env
LOCAL_HIGH_REASONING_MODEL="qwen2.5-14b-instruct"
LOCAL_LOW_REASONING_MODEL="qwen2.5-14b-instruct"
```

---

## Cloud Fallback

If local models are NOT configured (empty `LOCAL_*_API_KEY`), the system automatically falls back to cloud:

| Role | Cloud Model | Provider |
|------|------------|----------|
| HIGH Reasoning | `deepseek/deepseek-r1` | OpenRouter |
| LOW Reasoning | `google/gemini-2.0-flash-lite-001` | OpenRouter |

You can mix local and cloud:
```env
LOCAL_HIGH_REASONING_API_KEY="lm-studio"     # Local 14B
LOCAL_LOW_REASONING_API_KEY=""                # Cloud (Gemini Flash)
```

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `Connection refused` on port 1234 | LM Studio server not running. Start it from the Local Server tab. |
| Very slow responses (>10s) | Model too large for your RAM. Use a smaller model. |
| `Model not found` error | Model name in `.env` must exactly match LM Studio's loaded model name. |
| Both votes always disagree | Try using the same model for both tiers as a starting point. |
