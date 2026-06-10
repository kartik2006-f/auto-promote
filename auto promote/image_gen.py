"""
image_gen.py — Image generation with multiple provider fallbacks.

Strategy chain (tries in order, stops at first success):
  1. Stability AI REST API (free credits on signup)
  2. Together.ai ($25 free credits on signup)
  3. Pollinations.ai (free, no key — may be rate-limited)
  4. HuggingFace Inference API (free tier — may be DNS-blocked)

Each strategy has retry logic with progressive delays.
"""

import os
import time
import logging
import base64
from datetime import datetime
from io import BytesIO
from urllib.parse import quote

import requests as http_requests

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

from config import (
    HF_TOKEN,
    IMAGE_TIMEOUT,
    IMAGE_MAX_RETRIES,
    IMAGE_RETRY_BASE_DELAY,
    OUTPUT_DIR,
)

logger = logging.getLogger(__name__)

# Load optional API keys from environment
TOGETHER_API_KEY = os.environ.get("TOGETHER_API_KEY", "")
STABILITY_API_KEY = os.environ.get("STABILITY_API_KEY", "")


class ImageResult:
    """Container for image generation output."""

    def __init__(
        self,
        image_path: str = "",
        caption_path: str = "",
        model_used: str = "",
        success: bool = False,
        error: str = "",
    ):
        self.image_path = image_path
        self.caption_path = caption_path
        self.model_used = model_used
        self.success = success
        self.error = error


def _ensure_output_dir() -> str:
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    return OUTPUT_DIR


def _generate_filename() -> str:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"campaign_{timestamp}"


def _save_image_bytes(image_bytes: bytes, filename_base: str) -> str:
    out_dir = _ensure_output_dir()
    image_path = os.path.join(out_dir, f"{filename_base}.png")
    if HAS_PIL:
        img = Image.open(BytesIO(image_bytes))
        img.save(image_path, "PNG")
    else:
        with open(image_path, "wb") as f:
            f.write(image_bytes)
    logger.info(f"Image saved: {image_path}")
    return image_path


def _save_caption(caption: str, image_prompt: str, filename_base: str) -> str:
    out_dir = _ensure_output_dir()
    caption_path = os.path.join(out_dir, f"{filename_base}.txt")
    with open(caption_path, "w", encoding="utf-8") as f:
        f.write("=== MARKETING CAPTION ===\n\n")
        f.write(caption)
        f.write("\n\n=== IMAGE GENERATION PROMPT ===\n\n")
        f.write(image_prompt)
    logger.info(f"Caption saved: {caption_path}")
    return caption_path


# ═══════════════════════════════════════════════════════════════════════════
# STRATEGY 1: Stability AI (free credits on signup)
# ═══════════════════════════════════════════════════════════════════════════

def _generate_stability(image_prompt: str) -> tuple[bytes, str]:
    """
    Generate image via Stability AI REST API.
    Free credits available at https://platform.stability.ai
    """
    if not STABILITY_API_KEY:
        raise Exception(
            "STABILITY_API_KEY not set. "
            "Get free credits at https://platform.stability.ai"
        )

    # Use the stable-image/generate endpoint (Core model — cheapest)
    api_url = "https://api.stability.ai/v2beta/stable-image/generate/core"
    headers = {
        "Authorization": f"Bearer {STABILITY_API_KEY}",
        "Accept": "image/*",
    }

    # Send as multipart form data (required by Stability v2 API)
    form_data = {
        "prompt": (None, image_prompt),
        "output_format": (None, "png"),
        "aspect_ratio": (None, "1:1"),
    }

    for attempt in range(1, IMAGE_MAX_RETRIES + 1):
        try:
            logger.info(f"Stability AI attempt {attempt}/{IMAGE_MAX_RETRIES}")
            response = http_requests.post(
                api_url,
                headers=headers,
                files=form_data,
                timeout=IMAGE_TIMEOUT,
            )

            if response.status_code == 200:
                ct = response.headers.get("Content-Type", "")
                if "image" in ct and len(response.content) > 1000:
                    return response.content, "stability/core"
                raise Exception("Got 200 but no image in response")

            elif response.status_code in (429, 402):
                wait = IMAGE_RETRY_BASE_DELAY * (2 ** attempt)
                logger.warning(f"Stability rate limited. Waiting {wait}s...")
                time.sleep(wait)
                continue

            elif response.status_code in (401, 403):
                raise Exception("Auth failed — check your STABILITY_API_KEY")

            else:
                err = response.text[:200]
                raise Exception(f"HTTP {response.status_code}: {err}")

        except http_requests.exceptions.Timeout:
            if attempt < IMAGE_MAX_RETRIES:
                time.sleep(IMAGE_RETRY_BASE_DELAY)
                continue
        except http_requests.exceptions.ConnectionError:
            raise Exception("Cannot reach Stability AI")

    raise Exception("All Stability AI attempts exhausted")


# ═══════════════════════════════════════════════════════════════════════════
# STRATEGY 2: Together.ai ($25 free credits)
# ═══════════════════════════════════════════════════════════════════════════

def _generate_together(image_prompt: str) -> tuple[bytes, str]:
    """
    Generate image via Together.ai API.
    $25 free credits on signup at https://api.together.xyz
    """
    if not TOGETHER_API_KEY:
        raise Exception(
            "TOGETHER_API_KEY not set. "
            "Get $25 free credits at https://api.together.xyz"
        )

    api_url = "https://api.together.xyz/v1/images/generations"
    headers = {
        "Authorization": f"Bearer {TOGETHER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": "black-forest-labs/FLUX.1-schnell",
        "prompt": image_prompt,
        "width": 1024,
        "height": 1024,
        "steps": 4,
        "n": 1,
        "response_format": "b64_json",
    }

    for attempt in range(1, IMAGE_MAX_RETRIES + 1):
        try:
            logger.info(f"Together.ai attempt {attempt}/{IMAGE_MAX_RETRIES}")
            response = http_requests.post(
                api_url, headers=headers, json=payload, timeout=IMAGE_TIMEOUT,
            )

            if response.status_code == 200:
                data = response.json()
                b64_data = data["data"][0]["b64_json"]
                return base64.b64decode(b64_data), "together/FLUX.1-schnell"

            elif response.status_code in (429, 402):
                wait = IMAGE_RETRY_BASE_DELAY * (2 ** attempt)
                logger.warning(f"Together rate limited. Waiting {wait}s...")
                time.sleep(wait)
                continue

            elif response.status_code in (401, 403):
                raise Exception("Together auth failed — check TOGETHER_API_KEY")

            else:
                raise Exception(
                    f"HTTP {response.status_code}: {response.text[:200]}"
                )

        except http_requests.exceptions.Timeout:
            if attempt < IMAGE_MAX_RETRIES:
                time.sleep(IMAGE_RETRY_BASE_DELAY)
                continue
        except http_requests.exceptions.ConnectionError:
            raise Exception("Cannot reach Together.ai")

    raise Exception("All Together.ai attempts exhausted")


# ═══════════════════════════════════════════════════════════════════════════
# STRATEGY 3: Pollinations.ai (free, no key)
# ═══════════════════════════════════════════════════════════════════════════

def _generate_pollinations(image_prompt: str) -> tuple[bytes, str]:
    """
    Generate image via Pollinations.ai — free, no API key.
    May be rate-limited (402) on shared IPs.
    """
    encoded_prompt = quote(image_prompt[:500], safe="")  # Truncate long prompts
    url = (
        f"https://image.pollinations.ai/prompt/{encoded_prompt}"
        f"?width=1024&height=1024&nologo=true&seed={int(time.time())}"
    )

    for attempt in range(1, 4):
        try:
            logger.info(f"Pollinations attempt {attempt}/3")
            response = http_requests.get(
                url, timeout=120,
                headers={"User-Agent": "Mozilla/5.0", "Accept": "image/*"},
            )

            if response.status_code == 200:
                ct = response.headers.get("Content-Type", "")
                if "image" in ct or len(response.content) > 10000:
                    return response.content, "pollinations/flux"

            elif response.status_code in (402, 429):
                wait = 15 * attempt
                logger.warning(f"Pollinations queue full ({response.status_code}). Waiting {wait}s...")
                time.sleep(wait)
                continue

            elif response.status_code >= 500:
                time.sleep(5 * attempt)
                continue

        except http_requests.exceptions.Timeout:
            if attempt < 3:
                time.sleep(5)
                continue
        except http_requests.exceptions.ConnectionError:
            break

    raise Exception("Pollinations failed (rate-limited or unreachable)")


# ═══════════════════════════════════════════════════════════════════════════
# STRATEGY 4: HuggingFace Inference API (free tier)
# ═══════════════════════════════════════════════════════════════════════════

def _generate_huggingface(image_prompt: str) -> tuple[bytes, str]:
    """
    Generate image via HuggingFace Inference API.
    Uses router.huggingface.co (works when api-inference DNS is blocked).
    Requires HF_TOKEN with 'Inference Providers' permission.
    """
    if not HF_TOKEN or HF_TOKEN == "your_huggingface_token_here":
        raise Exception("HF_TOKEN not configured")

    # Try both router (works on this network) and direct (standard)
    models = [
        "black-forest-labs/FLUX.1-schnell",
        "stabilityai/stable-diffusion-xl-base-1.0",
    ]

    base_urls = [
        "https://router.huggingface.co/hf-inference/models",
        "https://api-inference.huggingface.co/models",
    ]

    for base_url in base_urls:
        for model in models:
            api_url = f"{base_url}/{model}"
            headers = {
                "Authorization": f"Bearer {HF_TOKEN}",
                "Content-Type": "application/json",
            }

            for attempt in range(1, IMAGE_MAX_RETRIES + 1):
                try:
                    logger.info(f"HuggingFace: {model}, attempt {attempt}")
                    response = http_requests.post(
                        api_url, headers=headers,
                        json={"inputs": image_prompt}, timeout=IMAGE_TIMEOUT,
                    )

                    if response.status_code == 200:
                        ct = response.headers.get("Content-Type", "")
                        if "image" in ct:
                            return response.content, model

                    elif response.status_code == 503:
                        try:
                            wait = min(response.json().get("estimated_time", 20), 60)
                        except Exception:
                            wait = 20
                        logger.warning(f"Model loading. Waiting {wait:.0f}s...")
                        time.sleep(wait)
                        continue

                    elif response.status_code == 403:
                        err_text = response.text[:200]
                        if "permission" in err_text.lower():
                            raise Exception(
                                "HF token lacks 'Inference Providers' permission. "
                                "Regenerate at https://huggingface.co/settings/tokens "
                                "with 'Make calls to Inference Providers' checked."
                            )
                        raise Exception(f"HF Auth error: {err_text}")

                    elif response.status_code in (401,):
                        raise Exception("Auth failed — check HF_TOKEN")

                except http_requests.exceptions.ConnectionError:
                    logger.warning(f"Cannot reach {base_url} — trying next endpoint")
                    break  # Try next base_url
                except http_requests.exceptions.Timeout:
                    if attempt < IMAGE_MAX_RETRIES:
                        time.sleep(IMAGE_RETRY_BASE_DELAY)
                        continue

    raise Exception(
        "HuggingFace failed. Your token may need 'Inference Providers' permission. "
        "Go to https://huggingface.co/settings/tokens -> Edit -> "
        "check 'Make calls to Inference Providers' -> Save."
    )


# ═══════════════════════════════════════════════════════════════════════════
# MAIN ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════

def generate_image(
    image_prompt: str,
    caption: str = "",
) -> ImageResult:
    """
    Generate a marketing image from a text prompt.

    Tries providers in order (configured ones first):
      1. HuggingFace (free tier, via router — confirmed working)
      2. Stability AI (free credits on signup)
      3. Together.ai ($25 free credits)
      4. Pollinations.ai (free, no key — often rate-limited)

    Args:
        image_prompt: Detailed text prompt for image generation.
        caption: Marketing caption to save alongside the image.

    Returns:
        ImageResult with file paths and status.
    """
    filename_base = _generate_filename()
    errors = []

    # Build ordered strategy list — working providers first
    strategies = []

    # HuggingFace first (confirmed working via router.huggingface.co)
    if HF_TOKEN and HF_TOKEN != "your_huggingface_token_here":
        strategies.append(("HuggingFace", _generate_huggingface))

    if STABILITY_API_KEY:
        strategies.append(("Stability AI", _generate_stability))

    if TOGETHER_API_KEY:
        strategies.append(("Together.ai", _generate_together))

    # Pollinations as last resort (often rate-limited)
    strategies.append(("Pollinations", _generate_pollinations))

    for name, strategy_fn in strategies:
        try:
            logger.info(f"Trying image gen: {name}")
            image_data, model_name = strategy_fn(image_prompt)

            image_path = _save_image_bytes(image_data, filename_base)
            caption_path = ""
            if caption:
                caption_path = _save_caption(
                    caption, image_prompt, filename_base
                )

            return ImageResult(
                image_path=image_path,
                caption_path=caption_path,
                model_used=model_name,
                success=True,
            )
        except Exception as e:
            error_msg = f"{name}: {str(e)}"
            errors.append(error_msg)
            logger.warning(f"{name} failed: {str(e)}")

    # Build helpful error message
    help_msg = (
        "\n\nTo fix: Add one of these free API keys to your .env file:"
        "\n  STABILITY_API_KEY=...  (https://platform.stability.ai)"
        "\n  TOGETHER_API_KEY=...   (https://api.together.xyz)"
    )

    return ImageResult(
        error="All image generation methods failed. "
              + " | ".join(errors) + help_msg
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    test_prompt = (
        "A sleek modern laptop on a minimalist desk with warm ambient lighting, "
        "professional product photography, soft shadows, clean background"
    )
    print("Generating test image...")
    result = generate_image(test_prompt, caption="Test caption.")
    if result.success:
        print(f"Image saved: {result.image_path}")
        print(f"Model: {result.model_used}")
    else:
        print(f"Error: {result.error}")
