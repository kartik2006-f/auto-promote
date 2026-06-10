"""
config.py — Configuration & environment management for Auto-Marketer.

Loads API keys from .env, validates them, and exposes all tunable
parameters as module-level constants.
"""

import os
import sys
from dotenv import load_dotenv

# ── Load .env file ──────────────────────────────────────────────────────────
load_dotenv()

# ── API Keys ────────────────────────────────────────────────────────────────
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
HF_TOKEN = os.environ.get("HF_TOKEN", "")
STABILITY_API_KEY = os.environ.get("STABILITY_API_KEY", "")
TOGETHER_API_KEY = os.environ.get("TOGETHER_API_KEY", "")

# ── Scraper Settings ───────────────────────────────────────────────────────
SCRAPE_TIMEOUT = 10            # seconds per HTTP request
SCRAPE_MAX_CHARS = 4000        # max characters of page text sent to LLM
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0",
]

# ── LLM Settings (Groq) ───────────────────────────────────────────────────
LLM_PRIMARY_MODEL = "llama-3.3-70b-versatile"
LLM_FALLBACK_MODEL = "llama-3.1-8b-instant"
LLM_TIMEOUT = 30               # seconds per LLM call
LLM_MAX_RETRIES = 3
LLM_RETRY_BASE_DELAY = 1       # seconds (exponential: 1, 2, 4)
LLM_CAPTION_TEMPERATURE = 0.8
LLM_PROMPT_TEMPERATURE = 0.7

# ── Image Generation Settings (HuggingFace) ───────────────────────────────
IMAGE_PRIMARY_MODEL = "black-forest-labs/FLUX.1-schnell"
IMAGE_FALLBACK_MODEL = "stabilityai/stable-diffusion-xl-base-1.0"
IMAGE_TIMEOUT = 120             # seconds (models can cold-start)
IMAGE_MAX_RETRIES = 3
IMAGE_RETRY_BASE_DELAY = 5     # seconds (image models load slowly)

# ── Output Settings ────────────────────────────────────────────────────────
OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")


def _is_valid_key(key: str, placeholder: str = "") -> bool:
    """Check if an API key is set and not a placeholder."""
    if not key:
        return False
    placeholders = [
        "your_groq_api_key_here",
        "your_huggingface_token_here",
        "your_stability_key_here",
        "your_together_key_here",
    ]
    return key not in placeholders


def validate_keys(require_hf: bool = True) -> list[str]:
    """
    Check that required API keys are present.
    Returns a list of warning/error messages (empty = all good).
    """
    issues = []

    if not _is_valid_key(GROQ_API_KEY):
        issues.append(
            "GROQ_API_KEY is missing. "
            "Get one free at https://console.groq.com"
        )

    # Check if ANY image provider is configured
    has_image_provider = (
        _is_valid_key(HF_TOKEN)
        or _is_valid_key(STABILITY_API_KEY)
        or _is_valid_key(TOGETHER_API_KEY)
    )

    if require_hf and not has_image_provider:
        issues.append(
            "No image API key configured. Add one to .env: "
            "HF_TOKEN, STABILITY_API_KEY, or TOGETHER_API_KEY"
        )

    return issues
