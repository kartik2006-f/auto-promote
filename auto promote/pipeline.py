"""
pipeline.py — Central orchestrator for the Auto-Marketer pipeline.

Chains:  URL → Scrape → Caption → Image Prompt → Image Generation

Supports:
  - CLI usage:  python pipeline.py <url>
  - Import:     from pipeline import run_pipeline
  - Partial success (caption without image, etc.)
  - Per-stage timing telemetry
  - Callback-based progress reporting (for the web UI)
"""

import sys
import time
import logging
from dataclasses import dataclass, field

from scraper import scrape_url, ScrapeResult
from llm_client import generate_caption, generate_image_prompt, LLMResult
from image_gen import generate_image, ImageResult

logger = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    """Full result of a pipeline run."""

    url: str = ""
    status: str = "pending"  # pending | running | success | partial | failed

    # Stage outputs
    scraped_text: str = ""
    page_title: str = ""
    scrape_strategy: str = ""

    caption: str = ""
    caption_model: str = ""

    image_prompt: str = ""
    image_prompt_model: str = ""

    image_path: str = ""
    caption_path: str = ""
    image_model: str = ""

    # Diagnostics
    errors: list = field(default_factory=list)
    timings: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Serialize for JSON API responses."""
        return {
            "url": self.url,
            "status": self.status,
            "page_title": self.page_title,
            "scrape_strategy": self.scrape_strategy,
            "scraped_text_length": len(self.scraped_text),
            "caption": self.caption,
            "caption_model": self.caption_model,
            "image_prompt": self.image_prompt,
            "image_prompt_model": self.image_prompt_model,
            "image_path": self.image_path,
            "caption_path": self.caption_path,
            "image_model": self.image_model,
            "errors": self.errors,
            "timings": self.timings,
        }


def run_pipeline(
    url: str,
    on_progress: callable = None,
) -> PipelineResult:
    """
    Execute the full Auto-Marketer pipeline.

    Args:
        url: The target URL to build a campaign for.
        on_progress: Optional callback(stage, status, message) for live updates.

    Returns:
        PipelineResult with all outputs and diagnostics.
    """
    result = PipelineResult(url=url, status="running")

    def progress(stage: str, status: str, message: str):
        """Report progress via callback and logging."""
        logger.info(f"[{stage}] {status}: {message}")
        if on_progress:
            try:
                on_progress(stage, status, message)
            except Exception:
                pass  # Don't let callback errors break the pipeline

    # ── STAGE 1: SCRAPE ────────────────────────────────────────────────────
    progress("scrape", "running", f"Scraping {url}...")
    t0 = time.time()

    try:
        scrape_result: ScrapeResult = scrape_url(url)
    except Exception as e:
        scrape_result = None
        result.errors.append(f"Scraper crashed: {str(e)}")
        result.status = "failed"
        result.timings["scrape"] = round(time.time() - t0, 2)
        progress("scrape", "error", f"Scraper crashed: {str(e)}")
        return result

    result.timings["scrape"] = round(time.time() - t0, 2)

    if not scrape_result.success:
        result.errors.append(f"Scrape failed: {scrape_result.error}")
        result.status = "failed"
        progress("scrape", "error", scrape_result.error)
        return result

    result.scraped_text = scrape_result.text
    result.page_title = scrape_result.title
    result.scrape_strategy = scrape_result.strategy
    progress(
        "scrape", "done",
        f"Extracted {len(scrape_result.text)} chars "
        f"(strategy: {scrape_result.strategy})"
    )

    # ── STAGE 2: CAPTION GENERATION ────────────────────────────────────────
    progress("caption", "running", "Generating marketing caption...")
    t0 = time.time()

    try:
        caption_result: LLMResult = generate_caption(scrape_result.text)
    except Exception as e:
        caption_result = LLMResult(error=f"Caption generation crashed: {str(e)}")
        result.errors.append(str(e))

    result.timings["caption"] = round(time.time() - t0, 2)

    if not caption_result.success:
        result.errors.append(f"Caption failed: {caption_result.error}")
        result.status = "failed"
        progress("caption", "error", caption_result.error)
        return result

    result.caption = caption_result.output
    result.caption_model = caption_result.model_used
    progress(
        "caption", "done",
        f"Caption generated ({caption_result.model_used})"
    )

    # ── STAGE 3: IMAGE PROMPT GENERATION ───────────────────────────────────
    progress("image_prompt", "running", "Analyzing brand tone for image prompt...")
    t0 = time.time()

    try:
        prompt_result: LLMResult = generate_image_prompt(
            scrape_result.text,
            caption_result.output,
        )
    except Exception as e:
        prompt_result = LLMResult(error=f"Prompt generation crashed: {str(e)}")
        result.errors.append(str(e))

    result.timings["image_prompt"] = round(time.time() - t0, 2)

    if not prompt_result.success:
        result.errors.append(f"Image prompt failed: {prompt_result.error}")
        # This is partial — we still have the caption
        result.status = "partial"
        progress("image_prompt", "error", prompt_result.error)
        # Still save what we have
        from image_gen import _ensure_output_dir, _save_caption, _generate_filename
        try:
            fname = _generate_filename()
            result.caption_path = _save_caption(
                result.caption, "(image prompt generation failed)", fname
            )
        except Exception:
            pass
        return result

    result.image_prompt = prompt_result.output
    result.image_prompt_model = prompt_result.model_used
    progress(
        "image_prompt", "done",
        f"Image prompt ready ({prompt_result.model_used})"
    )

    # ── STAGE 4: IMAGE GENERATION ──────────────────────────────────────────
    progress("image", "running", "Generating marketing image...")
    t0 = time.time()

    try:
        image_result: ImageResult = generate_image(
            image_prompt=prompt_result.output,
            caption=caption_result.output,
        )
    except Exception as e:
        image_result = ImageResult(error=f"Image generation crashed: {str(e)}")
        result.errors.append(str(e))

    result.timings["image"] = round(time.time() - t0, 2)

    if not image_result.success:
        result.errors.append(f"Image generation failed: {image_result.error}")
        # Partial success — we have caption + prompt but no image
        result.status = "partial"
        progress("image", "error", image_result.error)
        # Save caption even without image
        from image_gen import _ensure_output_dir, _save_caption, _generate_filename
        try:
            fname = _generate_filename()
            result.caption_path = _save_caption(
                result.caption, result.image_prompt, fname
            )
        except Exception:
            pass
        return result

    result.image_path = image_result.image_path
    result.caption_path = image_result.caption_path
    result.image_model = image_result.model_used
    progress(
        "image", "done",
        f"Image saved: {image_result.image_path}"
    )

    # ── ALL DONE ──────────────────────────────────────────────────────────
    result.status = "success"
    total_time = sum(result.timings.values())
    result.timings["total"] = round(total_time, 2)

    progress(
        "pipeline", "done",
        f"Campaign complete in {total_time:.1f}s!"
    )

    return result


# ── CLI Interface ──────────────────────────────────────────────────────────

def _safe_print(*args, **kwargs):
    """Print with fallback for terminals that can't handle Unicode."""
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        text = " ".join(str(a) for a in args)
        print(text.encode("ascii", errors="replace").decode("ascii"), **kwargs)


def _print_stage(stage: str, status: str, message: str):
    """Pretty-print pipeline progress to the terminal."""
    icons = {
        "running": "[..]",
        "done": "[OK]",
        "error": "[!!]",
    }
    icon = icons.get(status, "[--]")
    stage_labels = {
        "scrape": "Scrape",
        "caption": "Caption",
        "image_prompt": "Image Prompt",
        "image": "Image Gen",
        "pipeline": "Pipeline",
    }
    label = stage_labels.get(stage, stage)
    _safe_print(f"  {icon} [{label}] {message}")


def main():
    """CLI entry point: python pipeline.py <url>"""
    # Fix Windows terminal encoding
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if len(sys.argv) < 2:
        _safe_print("\n>> Auto-Marketer Pipeline")
        _safe_print("-" * 40)
        _safe_print("Usage: python pipeline.py <url>")
        _safe_print("\nExample:")
        _safe_print("  python pipeline.py https://stripe.com")
        _safe_print("  python pipeline.py https://notion.so")
        sys.exit(1)

    url = sys.argv[1]

    # Setup logging
    logging.basicConfig(
        level=logging.WARNING,  # Keep terminal clean
        format="%(levelname)s: %(message)s",
    )

    _safe_print("\n>> Auto-Marketer Pipeline")
    _safe_print("=" * 50)
    _safe_print(f"  Target: {url}")
    _safe_print("=" * 50)
    _safe_print()

    result = run_pipeline(url, on_progress=_print_stage)

    _safe_print()
    _safe_print("=" * 50)
    _safe_print(f"  Status: {result.status.upper()}")

    if result.caption:
        _safe_print(f"\n  [Caption]:")
        _safe_print(f"     {result.caption}")

    if result.image_prompt:
        _safe_print(f"\n  [Image Prompt]:")
        prompt_preview = result.image_prompt[:150]
        if len(result.image_prompt) > 150:
            prompt_preview += "..."
        _safe_print(f"     {prompt_preview}")

    if result.image_path:
        _safe_print(f"\n  [Image]: {result.image_path}")

    if result.caption_path:
        _safe_print(f"  [Caption File]: {result.caption_path}")

    if result.timings:
        _safe_print(f"\n  [Timings]:")
        for stage, t in result.timings.items():
            _safe_print(f"     {stage}: {t:.1f}s")

    if result.errors:
        _safe_print(f"\n  [Errors]:")
        for err in result.errors:
            _safe_print(f"     - {err}")

    _safe_print("=" * 50)
    _safe_print()


if __name__ == "__main__":
    main()
