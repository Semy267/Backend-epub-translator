import html
from typing import Any


def format_duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "N/A"
    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60
    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    elif minutes > 0:
        return f"{minutes}m {secs}s"
    else:
        return f"{secs}s"


def render_telegram_message(event_type: str, payload: dict[str, Any]) -> str:
    """Renders HTML-formatted message suitable for Telegram Bot API."""
    project_name = html.escape(str(payload.get("project_name", "EPUB Translation")))
    
    if event_type == "JOB_COMPLETED":
        duration = format_duration(payload.get("duration_seconds"))
        chapters_count = payload.get("chapters_count", 0)
        input_tokens = payload.get("input_tokens", 0)
        output_tokens = payload.get("output_tokens", 0)
        cost = payload.get("estimated_cost")
        cost_line = f"\n💰 <b>Estimated Cost:</b> ${cost:.4f}" if cost is not None else ""

        return (
            f"🎉 <b>[AI EPUB Translator] Translation Completed!</b>\n\n"
            f"📖 <b>Project:</b> {project_name}\n"
            f"⏱️ <b>Duration:</b> {duration}\n"
            f"📊 <b>Chapters:</b> {chapters_count} chapters translated\n"
            f"💡 <b>Tokens:</b> {input_tokens:,} input | {output_tokens:,} output{cost_line}\n\n"
            f"⬇️ <b>Status:</b> Translated EPUB file is ready for download!"
        )

    elif event_type == "JOB_FAILED":
        stage = html.escape(str(payload.get("stage", "Translating Chapters")))
        progress = float(payload.get("progress", 0.0)) * 100
        error_msg = html.escape(str(payload.get("error_message", "Unknown error")))
        # Truncate very long stack traces for clean chat view
        if len(error_msg) > 300:
            error_msg = error_msg[:297] + "..."

        return (
            f"⚠️ <b>[AI EPUB Translator] Job Failed!</b>\n\n"
            f"📖 <b>Project:</b> {project_name}\n"
            f"📍 <b>Stage:</b> {stage} ({progress:.1f}% completed)\n"
            f"❌ <b>Error:</b> <code>{error_msg}</code>\n\n"
            f"💡 <b>Tip:</b> You can retry this job to resume from the last saved chapter."
        )

    else:
        # Generic notification fallback
        details = html.escape(str(payload.get("details", "")))
        return (
            f"ℹ️ <b>[AI EPUB Translator] {html.escape(event_type)}</b>\n\n"
            f"📖 <b>Project:</b> {project_name}\n"
            f"{details}"
        )
