"""
llm_client.py — Groq LLM integration for caption & image prompt generation.

Two chained calls:
  1. Caption synthesis — punchy 2-sentence marketing caption
  2. Prompt translation — detailed image generation prompt from brand tone

Features: retry with exponential backoff, model fallback, rate-limit handling.
"""

import time
import logging
from groq import Groq

from config import (
    GROQ_API_KEY,
    LLM_PRIMARY_MODEL,
    LLM_FALLBACK_MODEL,
    LLM_TIMEOUT,
    LLM_MAX_RETRIES,
    LLM_RETRY_BASE_DELAY,
    LLM_CAPTION_TEMPERATURE,
    LLM_PROMPT_TEMPERATURE,
)

logger = logging.getLogger(__name__)


class LLMResult:
    """Container for an LLM call result."""

    def __init__(
        self,
        output: str = "",
        model_used: str = "",
        success: bool = False,
        error: str = "",
    ):
        self.output = output
        self.model_used = model_used
        self.success = success
        self.error = error


def _create_client() -> Groq:
    """Create a Groq client with the configured API key."""
    if not GROQ_API_KEY or GROQ_API_KEY == "your_groq_api_key_here":
        raise ValueError(
            "GROQ_API_KEY is not set. "
            "Get your free key at https://console.groq.com"
        )
    return Groq(api_key=GROQ_API_KEY)


def _call_llm(
    client: Groq,
    system_prompt: str,
    user_content: str,
    temperature: float,
    model: str | None = None,
) -> LLMResult:
    """
    Make a single LLM call with retry logic and model fallback.

    Retry chain:
      1. Try primary model up to LLM_MAX_RETRIES with exponential backoff
      2. On persistent failure, try fallback model once

    Handles: timeouts, rate limits (429), API errors, empty responses.
    """
    models_to_try = [
        model or LLM_PRIMARY_MODEL,
        LLM_FALLBACK_MODEL,
    ]

    last_error = ""

    for current_model in models_to_try:
        for attempt in range(1, LLM_MAX_RETRIES + 1):
            try:
                logger.info(
                    f"LLM call: model={current_model}, "
                    f"attempt={attempt}/{LLM_MAX_RETRIES}"
                )

                completion = client.chat.completions.create(
                    model=current_model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_content},
                    ],
                    temperature=temperature,
                    max_tokens=1024,
                    timeout=LLM_TIMEOUT,
                )

                # Extract response text
                content = completion.choices[0].message.content
                if not content or not content.strip():
                    last_error = "LLM returned empty response"
                    logger.warning(last_error)
                    continue

                return LLMResult(
                    output=content.strip(),
                    model_used=current_model,
                    success=True,
                )

            except Exception as e:
                error_str = str(e)
                last_error = error_str

                # Rate limit — wait longer
                if "429" in error_str or "rate_limit" in error_str.lower():
                    wait = LLM_RETRY_BASE_DELAY * (2 ** attempt)
                    logger.warning(
                        f"Rate limited (429). Waiting {wait}s before retry..."
                    )
                    time.sleep(wait)
                    continue

                # Timeout
                if "timeout" in error_str.lower() or "timed out" in error_str.lower():
                    logger.warning(f"LLM call timed out after {LLM_TIMEOUT}s")
                    time.sleep(LLM_RETRY_BASE_DELAY)
                    continue

                # Auth error — don't retry, it won't help
                if "401" in error_str or "authentication" in error_str.lower():
                    return LLMResult(
                        error="Authentication failed — check your GROQ_API_KEY",
                    )

                # Other errors — retry with backoff
                wait = LLM_RETRY_BASE_DELAY * (2 ** (attempt - 1))
                logger.warning(
                    f"LLM error: {error_str}. "
                    f"Retrying in {wait}s..."
                )
                time.sleep(wait)

        logger.warning(
            f"All retries exhausted for model {current_model}. "
            f"Trying fallback..."
        )

    return LLMResult(error=f"All LLM attempts failed. Last error: {last_error}")


# ── System Prompts ──────────────────────────────────────────────────────────

CAPTION_SYSTEM_PROMPT = """You are a world-class marketing copywriter who creates viral social media captions.

RULES:
- Write EXACTLY 2 sentences — no more, no less.
- Make it punchy, engaging, and shareable.
- Capture the core value proposition.
- Use power words that drive action (discover, transform, unleash, etc.).
- Match the brand's tone (professional, casual, luxury, etc.) based on the content.
- Do NOT include hashtags, emojis, or URLs.
- Do NOT start with "Introducing" or "Meet".
- Output ONLY the 2-sentence caption, nothing else."""

IMAGE_PROMPT_SYSTEM_PROMPT = """You are an expert at writing prompts for AI image generation models.

Your task: Analyze the brand's content and tone, then write a highly detailed image generation prompt that would create a stunning marketing visual.

ANALYSIS STEPS (do these internally, don't output them):
1. Identify the brand's visual identity (modern? classic? playful? corporate?)
2. Determine the color palette that matches the brand
3. Consider the target audience and what visual would appeal to them

OUTPUT RULES:
- Write ONE detailed paragraph (3-5 sentences) describing the image
- Include: subject, composition, lighting, color palette, style, mood, perspective
- Use art direction language (e.g., "soft gradient background", "hero shot", "flat lay")
- Make it suitable for a social media marketing post (16:9 or square format)
- Do NOT mention any text overlays or typography in the image
- Do NOT include any brand logos
- The image should be photorealistic or high-quality digital art
- Output ONLY the image prompt, nothing else."""


def generate_caption(scraped_text: str) -> LLMResult:
    """
    Generate a 2-sentence marketing caption from scraped page content.

    Args:
        scraped_text: The text content extracted from the target URL.

    Returns:
        LLMResult with the generated caption.
    """
    try:
        client = _create_client()
    except ValueError as e:
        return LLMResult(error=str(e))

    user_content = (
        f"Based on the following website content, write a 2-sentence "
        f"marketing caption:\n\n---\n{scraped_text}\n---"
    )

    logger.info("Generating marketing caption...")
    return _call_llm(
        client=client,
        system_prompt=CAPTION_SYSTEM_PROMPT,
        user_content=user_content,
        temperature=LLM_CAPTION_TEMPERATURE,
    )


def generate_image_prompt(scraped_text: str, caption: str) -> LLMResult:
    """
    Generate a detailed image generation prompt by analyzing brand tone.

    This chains the scraped content AND the previously generated caption
    to maintain context coherence through the pipeline.

    Args:
        scraped_text: Original page text for brand tone analysis.
        caption: The previously generated marketing caption.

    Returns:
        LLMResult with the image generation prompt.
    """
    try:
        client = _create_client()
    except ValueError as e:
        return LLMResult(error=str(e))

    user_content = (
        f"Analyze this brand's website content and our marketing caption for it, "
        f"then write a detailed image generation prompt for a marketing visual.\n\n"
        f"--- WEBSITE CONTENT ---\n{scraped_text}\n\n"
        f"--- OUR CAPTION ---\n{caption}\n---"
    )

    logger.info("Generating image prompt from brand analysis...")
    return _call_llm(
        client=client,
        system_prompt=IMAGE_PROMPT_SYSTEM_PROMPT,
        user_content=user_content,
        temperature=LLM_PROMPT_TEMPERATURE,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    test_text = (
        "Apple introduces the new MacBook Pro with M4 chip. "
        "The most powerful laptop ever made. Blazing fast performance "
        "for professionals. Available in Space Black and Silver."
    )
    print("\n📝 Generating caption...")
    cap = generate_caption(test_text)
    print(f"Caption: {cap.output}")
    print(f"Model: {cap.model_used}")

    if cap.success:
        print("\n🎨 Generating image prompt...")
        prompt = generate_image_prompt(test_text, cap.output)
        print(f"Image Prompt: {prompt.output}")
        print(f"Model: {prompt.model_used}")
