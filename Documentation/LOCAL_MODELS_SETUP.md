# Local Models Setup with LM Studio

## Overview

The system now supports **both local models (LM Studio) and cloud models (OpenRouter)** with automatic fallback. Local models are prioritized if configured, otherwise the system falls back to cloud models.

## Benefits of Local Models

✅ **Privacy** - All data stays on your machine  
✅ **Cost** - No API costs after initial setup  
✅ **Speed** - No network latency (if you have good hardware)  
✅ **Offline** - Works without internet connection  
✅ **Control** - Full control over model selection and parameters  

## Quick Start

### 1. Install LM Studio

Download from: https://lmstudio.ai/

### 2. Download Recommended Models

**High Reasoning (Complex tasks):**
- **Qwen/Qwen2.5-14B-Instruct-GGUF** (Q4_K_M or Q5_K_M) - **RECOMMENDED**
- DeepSeek-R1-Distill-Qwen-14B
- Llama-3.1-70B-Instruct (requires 40+ GB VRAM)

**Low Reasoning (Fast routing, SQL):**
- **Qwen/Qwen2.5-7B-Instruct-GGUF** (Q4_K_M) - **RECOMMENDED**
- Llama-3.2-3B-Instruct
- Phi-3-mini

### 3. Start LM Studio Server

1. Open LM Studio
2. Load a model (e.g., Qwen2.5-14B-Instruct)
3. Click "Start Server" button
4. Default URL: `http://localhost:1234`

### 4. Configure .env

```bash
# Enable local high reasoning model
LOCAL_HIGH_REASONING_API_KEY="lm-studio"
LOCAL_HIGH_REASONING_BASE_URL="http://localhost:1234/v1"
LOCAL_HIGH_REASONING_MODEL="qwen2.5-14b-instruct"

# Enable local low reasoning model  
LOCAL_LOW_REASONING_API_KEY="lm-studio"
LOCAL_LOW_REASONING_BASE_URL="http://localhost:1234/v1"
LOCAL_LOW_REASONING_MODEL="qwen2.5-7b-instruct"

# Enable local config model
LOCAL_CONFIG_API_KEY="lm-studio"
LOCAL_CONFIG_BASE_URL="http://localhost:1234/v1"
LOCAL_CONFIG_MODEL="qwen2.5-14b-instruct"
```

### 5. Restart Backend

```bash
cd backend
python3 -m uvicorn app.main:app --reload
```

You should see:
```
============================================================
MODEL CONFIGURATION
============================================================
High Reasoning: qwen2.5-14b-instruct (LOCAL)
  Base URL: http://localhost:1234/v1
Low Reasoning:  qwen2.5-7b-instruct (LOCAL)
  Base URL: http://localhost:1234/v1
Config Model:   qwen2.5-14b-instruct (LOCAL)
  Base URL: http://localhost:1234/v1
============================================================
```

## Model Recommendations

### High Reasoning Models

| Model | Size | VRAM | Quality | Speed | Use Case |
|-------|------|------|---------|-------|----------|
| **Qwen2.5-14B-Instruct** | 14B | ~10GB | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐ | **Best balance** |
| DeepSeek-R1-Distill-Qwen-14B | 14B | ~10GB | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | Excellent reasoning |
| Llama-3.1-70B-Instruct | 70B | ~40GB | ⭐⭐⭐⭐⭐ | ⭐⭐ | Highest quality |
| Mistral-Small-Instruct | 22B | ~15GB | ⭐⭐⭐⭐ | ⭐⭐⭐ | Good alternative |

### Low Reasoning Models

| Model | Size | VRAM | Quality | Speed | Use Case |
|-------|------|------|---------|-------|----------|
| **Qwen2.5-7B-Instruct** | 7B | ~6GB | ⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | **Best balance** |
| Llama-3.2-3B-Instruct | 3B | ~3GB | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | Very fast |
| Phi-3-mini | 3.8B | ~3GB | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ | Compact, good SQL |
| Gemma-2-9B-Instruct | 9B | ~7GB | ⭐⭐⭐⭐ | ⭐⭐⭐⭐ | Good balance |

### VRAM Requirements

**Quantization levels:**
- Q4_K_M: ~50% of original size, good quality
- Q5_K_M: ~60% of original size, better quality
- Q8_0: ~80% of original size, near-original quality

**Estimated VRAM:**
- 3B model (Q4): ~3 GB
- 7B model (Q4): ~5-6 GB
- 14B model (Q4): ~9-10 GB
- 22B model (Q4): ~14-15 GB
- 70B model (Q4): ~40+ GB

## Configuration Options

### Hybrid Setup (Recommended)

Use local for high reasoning, cloud for low reasoning:

```bash
# Local high reasoning (privacy-sensitive complex tasks)
LOCAL_HIGH_REASONING_API_KEY="lm-studio"
LOCAL_HIGH_REASONING_MODEL="qwen2.5-14b-instruct"

# Cloud low reasoning (fast, cheap, always available)
LOCAL_LOW_REASONING_API_KEY=""  # Leave empty to use cloud
LOW_REASONING_API_KEY="your-openrouter-key"
```

### All Local

```bash
LOCAL_HIGH_REASONING_API_KEY="lm-studio"
LOCAL_LOW_REASONING_API_KEY="lm-studio"
LOCAL_CONFIG_API_KEY="lm-studio"
```

### All Cloud (Default)

```bash
# Leave all LOCAL_*_API_KEY empty
HIGH_REASONING_API_KEY="your-openrouter-key"
LOW_REASONING_API_KEY="your-openrouter-key"
CONFIG_API_KEY="your-openrouter-key"
```

## Automatic Fallback

The system automatically falls back to cloud models if:
- Local API key is not set
- LM Studio server is not running
- Local model fails to respond

**Priority:** Local → Cloud

## Model Switching

### Switch Models in LM Studio

1. Stop the current server
2. Load a different model
3. Start the server again
4. Update `.env` with new model name:
   ```bash
   LOCAL_HIGH_REASONING_MODEL="new-model-name"
   ```
5. Restart backend (auto-reloads on .env change)

### Switch Between Local and Cloud

**To Local:**
```bash
LOCAL_HIGH_REASONING_API_KEY="lm-studio"
```

**To Cloud:**
```bash
LOCAL_HIGH_REASONING_API_KEY=""  # Empty = use cloud
```

## Performance Comparison

### Cloud (OpenRouter)

| Model | Latency | Cost | Quality |
|-------|---------|------|---------|
| DeepSeek-R1 | 35-45s | $2/1M tokens | ⭐⭐⭐⭐⭐ |
| Gemini Flash-Lite | 1-3s | $0.075/1M tokens | ⭐⭐⭐⭐ |

### Local (LM Studio)

| Model | Latency | Cost | Quality |
|-------|---------|------|---------|
| Qwen2.5-14B (Q4) | 5-15s* | $0 | ⭐⭐⭐⭐⭐ |
| Qwen2.5-7B (Q4) | 2-5s* | $0 | ⭐⭐⭐⭐ |

*Depends on hardware (GPU, CPU, RAM)

## Troubleshooting

### LM Studio Server Not Starting

**Check:**
1. Is LM Studio installed?
2. Is a model loaded?
3. Is the server started? (green "Running" indicator)
4. Is port 1234 available?

**Test:**
```bash
curl http://localhost:1234/v1/models
```

Should return list of loaded models.

### Model Not Found

**Error:** `Model 'qwen2.5-14b-instruct' not found`

**Fix:**
1. Check the exact model name in LM Studio
2. Update `.env` to match:
   ```bash
   LOCAL_HIGH_REASONING_MODEL="exact-model-name-from-lm-studio"
   ```

### Slow Performance

**If local models are slow:**
1. Use smaller models (7B instead of 14B)
2. Use lower quantization (Q4 instead of Q5)
3. Enable GPU acceleration in LM Studio
4. Close other applications
5. Consider hybrid setup (local high, cloud low)

### Out of Memory

**Error:** `CUDA out of memory` or system freeze

**Fix:**
1. Use smaller model (7B instead of 14B)
2. Use lower quantization (Q4 instead of Q5)
3. Close other applications
4. Reduce context length in LM Studio settings
5. Use cloud models instead

## Best Practices

### 1. Start with Hybrid Setup

```bash
# Local for complex tasks (privacy)
LOCAL_HIGH_REASONING_API_KEY="lm-studio"
LOCAL_HIGH_REASONING_MODEL="qwen2.5-14b-instruct"

# Cloud for fast tasks (reliability)
LOW_REASONING_API_KEY="your-openrouter-key"
```

### 2. Monitor Performance

Check backend logs for model selection:
```
INFO: Using LOCAL high reasoning model: qwen2.5-14b-instruct
INFO: Using CLOUD low reasoning model: google/gemini-2.0-flash-lite-001
```

### 3. Test Before Production

Test with sample queries to ensure:
- Models respond correctly
- Latency is acceptable
- Quality meets requirements

### 4. Have Fallback Ready

Always configure cloud API keys as fallback:
```bash
# Local (primary)
LOCAL_HIGH_REASONING_API_KEY="lm-studio"

# Cloud (fallback)
HIGH_REASONING_API_KEY="your-openrouter-key"
```

## Hardware Requirements

### Minimum (7B models)

- **GPU:** 8GB VRAM (RTX 3060, RTX 4060)
- **RAM:** 16GB
- **Storage:** 10GB free

### Recommended (14B models)

- **GPU:** 12GB VRAM (RTX 3080, RTX 4070)
- **RAM:** 32GB
- **Storage:** 20GB free

### High-End (70B models)

- **GPU:** 48GB VRAM (RTX 6000 Ada, A6000)
- **RAM:** 64GB
- **Storage:** 50GB free

## FAQ

### Q: Can I use different models for different tasks?

Yes! Configure each independently:
```bash
LOCAL_HIGH_REASONING_MODEL="qwen2.5-14b-instruct"  # Complex tasks
LOCAL_LOW_REASONING_MODEL="qwen2.5-7b-instruct"    # Fast tasks
LOCAL_CONFIG_MODEL="qwen2.5-14b-instruct"          # Config wizard
```

### Q: Can I run multiple models simultaneously?

LM Studio can only run one model at a time. For multiple models:
1. Use hybrid setup (local + cloud)
2. Run multiple LM Studio instances on different ports
3. Use different local LLM servers (Ollama, vLLM, etc.)

### Q: How do I know which model is being used?

Check backend logs on startup:
```
MODEL CONFIGURATION
High Reasoning: qwen2.5-14b-instruct (LOCAL)
Low Reasoning:  google/gemini-2.0-flash-lite-001 (CLOUD)
```

### Q: Can I use Ollama instead of LM Studio?

Yes! Just change the base URL:
```bash
LOCAL_HIGH_REASONING_BASE_URL="http://localhost:11434/v1"
LOCAL_HIGH_REASONING_MODEL="qwen2.5:14b"
```

### Q: What if I don't have a GPU?

Use smaller models with CPU:
- Qwen2.5-7B (Q4) - Slow but works
- Phi-3-mini - Faster on CPU
- Or use cloud models (recommended)

---

**Status:** Fully implemented and ready to use  
**Created:** 2026-05-04  
**Updated:** 2026-05-04
