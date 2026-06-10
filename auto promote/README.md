# ⚡ Auto-Marketer — AI Marketing Campaign Generator

Transform any URL into a full marketing campaign in seconds. The pipeline scrapes web content, generates a punchy marketing caption, analyzes the brand's tone to craft an image prompt, and produces a matching marketing visual — all powered by AI.

![Python](https://img.shields.io/badge/Python-3.10+-blue?logo=python)
![Flask](https://img.shields.io/badge/Flask-Web_UI-green?logo=flask)
![Groq](https://img.shields.io/badge/Groq-LLM-orange)
![HuggingFace](https://img.shields.io/badge/HuggingFace-Image_Gen-yellow)

---

## 🏗️ Architecture

```
URL ──→ 🕷️ Scraper ──→ 🧠 LLM: Caption ──→ 🎨 LLM: Image Prompt ──→ 🖼️ Image Generator ──→ 📦 Output
```

| Stage | What it does | Technology |
|-------|-------------|------------|
| **Scrape** | Extracts text from any URL with 4-level fallback | `requests` + `BeautifulSoup` + `trafilatura` |
| **Caption** | Generates a 2-sentence marketing caption | Groq API (`llama-3.3-70b-versatile`) |
| **Image Prompt** | Analyzes brand tone → writes image gen prompt | Groq API (same model) |
| **Image** | Generates marketing visual from the prompt | HuggingFace (`FLUX.1-schnell`) |

---

## 🚀 Quick Start

### 1. Clone & Install

```bash
cd auto-promote
pip install -r requirements.txt
```

### 2. Configure API Keys

Copy the example and add your keys:

```bash
cp .env.example .env
```

Edit `.env`:
```env
GROQ_API_KEY=gsk_your_key_here      # Free at https://console.groq.com
HF_TOKEN=hf_your_token_here          # Free at https://huggingface.co/settings/tokens
```

### 3. Run

**Option A: Web UI** (recommended)
```bash
python app.py
```
Open http://localhost:5000 in your browser.

**Option B: CLI**
```bash
python pipeline.py https://stripe.com
```

---

## 📋 Usage Examples

### CLI
```bash
# Generate campaign for Stripe
python pipeline.py https://stripe.com

# Generate campaign for a blog post
python pipeline.py https://openai.com/blog

# Generate campaign for a product page
python pipeline.py https://notion.so
```

### Web UI
1. Open http://localhost:5000
2. Paste any URL into the input field
3. Click "Generate" or press Enter
4. Watch the 4-stage pipeline run in real-time
5. Download the image and copy the caption

---

## 📁 Output

Generated campaigns are saved to the `output/` directory:

```
output/
├── campaign_20240115_143022.png   ← Marketing image
└── campaign_20240115_143022.txt   ← Caption + image prompt
```

Each `.txt` file contains:
```
=== MARKETING CAPTION ===

Your punchy 2-sentence caption here.

=== IMAGE GENERATION PROMPT ===

The detailed image prompt used to generate the visual.
```

---

## 🛡️ Error Handling

The pipeline is built to be resilient:

| Failure Mode | Handling Strategy |
|-------------|------------------|
| URL unreachable | 4-level fallback: basic → UA rotation → trafilatura → SSL bypass |
| Bot blocking (403) | Rotates User-Agent headers across 3 browsers |
| API rate limit (429) | Exponential backoff retry (3 attempts) |
| API timeout | 30s timeout for LLM, 120s for image gen, with retries |
| LLM model failure | Falls back from `llama-3.3-70b` → `llama-3.1-8b-instant` |
| Image model cold start | Retries with progressive delays for 503 responses |
| Image model failure | Falls back from `FLUX.1-schnell` → `SDXL` |
| Partial pipeline | Saves whatever succeeded (caption without image, etc.) |

---

## 🧩 Project Structure

```
auto promote/
├── app.py                 # Flask web server
├── pipeline.py            # Pipeline orchestrator (CLI + importable)
├── scraper.py             # Multi-strategy web scraper
├── llm_client.py          # Groq LLM integration
├── image_gen.py           # HuggingFace image generation
├── config.py              # Configuration & env management
├── requirements.txt       # Python dependencies
├── .env                   # API keys (not committed)
├── .env.example           # Template for API keys
├── static/
│   ├── css/style.css      # Premium dark UI styles
│   └── js/app.js          # Frontend interactivity
├── templates/
│   └── index.html         # Main web page
└── output/                # Generated campaigns
```

---

## 🔑 API Keys (Free Tier)

| Service | Purpose | Free? | Link |
|---------|---------|-------|------|
| **Groq** | LLM (caption + image prompt) | ✅ No credit card | [console.groq.com](https://console.groq.com) |
| **HuggingFace** | Image generation | ✅ Free tier | [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) |

---

## 🔧 Troubleshooting

**"GROQ_API_KEY is missing"**
→ Make sure your `.env` file has `GROQ_API_KEY=gsk_...`

**"HF_TOKEN is missing"**
→ Add your HuggingFace token: `HF_TOKEN=hf_...`

**Image generation returns 503**
→ The model is cold-starting. The pipeline automatically retries. Wait ~30s.

**Scraper returns empty text**
→ Some sites use heavy JavaScript rendering. The pipeline tries multiple strategies but some SPAs may not work.

**Rate limited (429)**
→ You've hit the free tier limit. Wait a minute and try again.
