# LM Studio Setup Guide

G-Assistant uses [LM Studio](https://lmstudio.ai) to run a language model locally on your machine. This guide explains how to install it, download a model, and start the local server.

---

## What Is LM Studio?

LM Studio is a desktop app that lets you download and run open-source language models (like Gemma, Llama, Mistral, etc.) on your own hardware — with no internet connection required during inference.

G-Assistant talks to LM Studio through its **local OpenAI-compatible API**, so the model behaves exactly like a cloud LLM but stays 100% private on your machine.

---

## Step 1 — Download & Install LM Studio

1. Go to [https://lmstudio.ai](https://lmstudio.ai)
2. Download the installer for your OS (Windows / macOS / Linux)
3. Install and launch LM Studio

---

## Step 2 — Download a Model

G-Assistant works with any instruction-tuned chat model. Here are recommended options:

| Model | Size | VRAM Required | Quality |
|---|---|---|---|
| `gemma-2-2b-it` | ~1.5 GB | 4 GB | Fast, lightweight |
| `gemma-3-4b-it` | ~3 GB | 6 GB | Good balance |
| `gemma-3-12b-it` | ~8 GB | 12 GB | High quality |
| `mistral-7b-instruct` | ~4 GB | 8 GB | Very capable |
| `llama-3.2-3b-instruct` | ~2 GB | 5 GB | Fast |

**To download in LM Studio:**

1. Click the **Search** tab (magnifying glass icon in the left sidebar)
2. Search for your chosen model (e.g. `gemma-2-2b-it`)
3. Click **Download** on your preferred quantisation (Q4_K_M is a good default)
4. Wait for the download to complete

> **No GPU?** LM Studio also runs on CPU — it's slower but works. Use a small model (2B parameters) for best performance.

---

## Step 3 — Load the Model

1. Click the **My Models** tab (grid icon)
2. Find your downloaded model
3. Click **Load** (or drag it to the chat window)
4. Wait for the model to finish loading — you'll see a green status indicator

---

## Step 4 — Start the Local Server

1. Click the **Local Server** tab (server icon `<->` in the left sidebar)
2. Make sure the loaded model is selected in the dropdown
3. Click **Start Server**
4. The server starts on `http://127.0.0.1:1234` by default

You should see:
```
Server running at: http://127.0.0.1:1234
```

---

## Step 5 — Configure G-Assistant

In your `.env` file, set:

```env
LM_STUDIO_URL=http://127.0.0.1:1234/v1/chat/completions
MODEL_NAME=gemma-2-2b-it
```

> **Important:** `MODEL_NAME` must exactly match the model identifier shown in LM Studio. You can find it in the server tab — it's listed under "Model loaded".

---

## Checking the Connection

With the server running, you can verify it's working:

```bash
curl http://127.0.0.1:1234/v1/models
```

You should see a JSON response listing the loaded model.

---

## Performance Tips

### Slow responses?
- Use a smaller model (2B or 4B params)
- Reduce context: set `CONTEXT_WINDOW=15` in `.env`
- Close other GPU-heavy apps

### Getting 400 errors?
- The model's context window is being exceeded by large emails
- G-Assistant automatically trims payloads but very large newsletters can still cause issues
- Try `LLM_TEMPERATURE=0.1` for more consistent responses

### Model keeps saying "I cannot send emails"?
- Some models are over-aligned and refuse tool calls — switch to a different model
- Gemma and Mistral instruct models work best with G-Assistant

### Best models tested with G-Assistant
- `gemma-2-2b-it` — fastest, good for quick tasks
- `gemma-3-4b-it` — recommended balance of speed and capability  
- `mistral-7b-instruct-v0.3` — most capable for complex reasoning

---

## Changing the Port

If port 1234 is taken, change it in LM Studio's server settings, then update `.env`:

```env
LM_STUDIO_URL=http://127.0.0.1:YOUR_PORT/v1/chat/completions
```

---

## Using a Different Local LLM Server

G-Assistant works with any OpenAI-compatible local server. Alternatives to LM Studio:

| Server | URL |
|---|---|
| Ollama | `http://127.0.0.1:11434/v1/chat/completions` |
| llama.cpp server | `http://127.0.0.1:8080/v1/chat/completions` |
| Jan | `http://127.0.0.1:1337/v1/chat/completions` |

Set `LM_STUDIO_URL` in `.env` to match your server's endpoint.
