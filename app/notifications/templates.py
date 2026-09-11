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


def slugify_title(text: str) -> str:
    """Converts a project title to a clean telegram command-safe slug like /harry_potter."""
    import re
    cleaned = re.sub(r"[^\w\s-]", "", text.strip().lower())
    slug = re.sub(r"[-\s]+", "_", cleaned).strip("_")
    return slug or "project"


def render_progress_bar(percentage: float, length: int = 10) -> str:
    """Renders visual progress bar. Accepts either 0.0-1.0 or 0.0-100.0."""
    val = float(percentage)
    if 0.0 < val <= 1.0:
        val = val * 100.0
    clamped = max(0.0, min(100.0, val))
    filled_len = int(round(length * (clamped / 100.0)))
    filled_len = max(0, min(length, filled_len))
    return "█" * filled_len + "░" * (length - filled_len)


def render_help_message(chat_id: str | int | None = None) -> str:
    """Renders /start and /help command instructions."""
    chat_str = f"<code>{chat_id}</code>" if chat_id else "<i>Belum terdeteksi</i>"
    return (
        "👋 <b>Selamat datang di AI EPUB Translator Bot!</b>\n\n"
        "Bot ini terhubung dengan platform AI EPUB Translator Anda untuk memantau progres dan mengontrol translasi buku langsung dari Telegram.\n\n"
        "📌 <b>Daftar Perintah:</b>\n\n"
        "• <b>/projects</b>\n"
        "  Melihat semua daftar proyek buku dan shortcut perintahnya.\n\n"
        "• <b>/progress</b> atau <b>/status</b>\n"
        "  Melihat ringkasan progres dari seluruh proyek buku yang ada.\n\n"
        "• <b>/&lt;nama_project&gt; progress</b>\n"
        "  Melihat detail persentase dan chapter yang sedang diproses untuk buku tertentu.\n"
        "  <i>Contoh:</i> <code>/harry_potter progress</code> atau <code>/p1 progress</code>\n\n"
        "• <b>/&lt;nama_project&gt; retry</b>\n"
        "  Melanjutkan/mengulang kembali translasi chapter buku yang sempat gagal.\n"
        "  <i>Contoh:</i> <code>/harry_potter retry</code> atau <code>/p1 retry</code>\n\n"
        "• <b>/help</b>\n"
        "  Menampilkan bantuan ini kapan saja.\n\n"
        f"🔑 <b>ID Chat Telegram Anda:</b> {chat_str}\n"
        "<i>(Gunakan ID ini pada setting notifikasi proyek atau variabel TELEGRAM_CHAT_ID).</i>"
    )


def render_projects_list_message(projects: list[dict[str, Any]]) -> str:
    """Renders the response for /projects command."""
    if not projects:
        return (
            "📚 <b>Daftar Proyek Buku</b>\n\n"
            "<i>Belum ada proyek buku yang dibuat di sistem.</i>\n"
            "Silakan unggah file EPUB terlebih dahulu melalui web dashboard."
        )

    lines = [f"📚 <b>Daftar Proyek Buku ({len(projects)} buku):</b>\n"]
    for idx, p in enumerate(projects, start=1):
        title = html.escape(str(p.get("title", "Tanpa Judul")))
        status = p.get("status", "READY")
        progress_val = float(p.get("progress", 0.0))
        pct = progress_val * 100.0 if progress_val <= 1.0 else progress_val
        slug = slugify_title(p.get("title", f"p{idx}"))
        p_index_cmd = f"p{idx}"

        status_emoji = {
            "TRANSLATING": "🔄",
            "COMPLETED": "✅",
            "FAILED": "⚠️",
            "READY": "⏳",
            "QUEUED": "⏱️",
        }.get(status, "📄")

        progress_str = f" - <b>{pct:.1f}%</b>" if status in ["TRANSLATING", "COMPLETED", "FAILED"] else ""

        lines.append(
            f"<b>{idx}. {status_emoji} {title}</b>\n"
            f"   Status: <code>{status}</code>{progress_str}\n"
            f"   👉 Cek progres: /{slug}_progress atau /{p_index_cmd}_progress\n"
            f"   👉 Retry jika gagal: /{slug}_retry atau /{p_index_cmd}_retry\n"
        )

    lines.append(
        "💡 <i>Tip: Anda juga bisa mengetik:</i>\n"
        "<code>/&lt;nama_buku&gt; progress</code> atau <code>/&lt;nama_buku&gt; retry</code>"
    )
    return "\n".join(lines)


def render_single_project_progress(p: dict[str, Any]) -> str:
    """Renders detailed status for a single project (/<project> progress)."""
    title = html.escape(str(p.get("title", "EPUB Translation")))
    status = p.get("status", "READY")
    progress_val = float(p.get("progress", 0.0))
    pct = progress_val * 100.0 if progress_val <= 1.0 else progress_val
    pct = max(0.0, min(100.0, pct))
    bar = render_progress_bar(pct)

    ch_title = html.escape(str(p.get("current_chapter", "Belum dimulai")))
    ch_order = p.get("current_chapter_order")
    ch_total = p.get("total_chapters", 0)
    ch_comp = p.get("completed_chapters", 0)

    if ch_order is not None and ch_order > 0:
        ch_str = f"Chapter {ch_order}: {ch_title}"
    else:
        ch_str = ch_title

    chapter_stats = f" ({ch_comp}/{ch_total} chapter)" if ch_total > 0 else ""

    in_tok = p.get("input_tokens", 0)
    out_tok = p.get("output_tokens", 0)
    stage = html.escape(str(p.get("current_stage", status)))
    duration = format_duration(p.get("duration_seconds"))
    src_lang = p.get("source_language", "en").upper()
    tgt_lang = p.get("target_language", "id").upper()
    slug = slugify_title(title)

    status_badge = {
        "TRANSLATING": "🔄 <b>SEDANG DITERJEMAHKAN</b>",
        "COMPLETED": "✅ <b>SELESAI (100%)</b>",
        "FAILED": "⚠️ <b>GAGAL</b>",
        "READY": "⏳ <b>SIAP DITERJEMAHKAN</b>",
        "QUEUED": "⏱️ <b>DALAM ANTRIAN</b>",
    }.get(status, f"📄 <b>{status}</b>")

    retry_hint = (
        f"\n💡 <i>Gagal? Ketik</i> <code>/{slug}_retry</code> <i>untuk melanjutkan.</i>\n"
        if status in ["FAILED", "CANCELLED"] or p.get("failed_chapters_count", 0) > 0
        else ""
    )

    return (
        f"📖 <b>{title}</b>\n"
        f"🌐 Bahasa: {src_lang} ➔ {tgt_lang}\n"
        f"🏷️ Status: {status_badge}\n"
        f"📊 <b>Progress:</b> <b>{pct:.1f}%</b>\n"
        f"<code>[{bar}]</code>\n\n"
        f"📑 <b>Chapter Saat Ini:</b>\n"
        f"👉 <b>{ch_str}</b>{chapter_stats}\n\n"
        f"📍 <b>Tahap:</b> {stage}\n"
        f"⏱️ <b>Waktu Berjalan:</b> {duration}\n"
        f"💡 <b>Penggunaan Token:</b> {in_tok:,} in | {out_tok:,} out"
        f"{retry_hint}"
    )


def render_all_projects_progress(projects: list[dict[str, Any]]) -> str:
    """Renders summary of all projects for /progress or /status without args."""
    if not projects:
        return (
            "ℹ️ <b>Tidak ada proyek translasi yang terdaftar saat ini.</b>\n\n"
            "<i>Unggah file EPUB melalui web dashboard untuk memulai.</i>"
        )

    active_projects = [p for p in projects if p.get("status") in ["TRANSLATING", "QUEUED"]]
    finished_projects = [p for p in projects if p.get("status") == "COMPLETED"]
    failed_projects = [p for p in projects if p.get("status") in ["FAILED", "CANCELLED"]]
    other_projects = [p for p in projects if p.get("status") not in ["TRANSLATING", "QUEUED", "COMPLETED", "FAILED", "CANCELLED"]]

    messages = ["📊 <b>[AI EPUB Translator] Status Seluruh Proyek</b>\n"]

    if active_projects:
        messages.append("🔄 <b>Sedang Berjalan Aktif:</b>")
        for p in active_projects:
            title = html.escape(str(p.get("title", "Novel")))
            progress_val = float(p.get("progress", 0.0))
            pct = progress_val * 100.0 if progress_val <= 1.0 else progress_val
            pct = max(0.0, min(100.0, pct))
            bar = render_progress_bar(pct)
            ch_title = html.escape(str(p.get("current_chapter", "Memproses...")))
            ch_order = p.get("current_chapter_order")
            ch_total = p.get("total_chapters", 0)
            ch_comp = p.get("completed_chapters", 0)
            ch_str = f"Chapter {ch_order}: {ch_title}" if ch_order else ch_title
            chapter_stats = f" ({ch_comp}/{ch_total} ch)" if ch_total > 0 else ""

            messages.append(
                f"• <b>{title}</b>\n"
                f"  <b>{pct:.1f}%</b> <code>[{bar}]</code>\n"
                f"  👉 <i>{ch_str}</i>{chapter_stats}\n"
            )

    if failed_projects:
        messages.append("⚠️ <b>Perlu Perhatian (Gagal):</b>")
        for p in failed_projects:
            title = html.escape(str(p.get("title", "Novel")))
            slug = slugify_title(title)
            messages.append(f"• <b>{title}</b> — Gagal 👉 Ketik <code>/{slug}_retry</code> untuk lanjut")
        messages.append("")

    if finished_projects:
        messages.append(f"✅ <b>Selesai:</b> {len(finished_projects)} buku (siap diunduh di dashboard)")

    if other_projects:
        messages.append(f"⏳ <b>Draft / Belum Dijalankan:</b> {len(other_projects)} buku")

    messages.append("\n💡 <i>Ketik /projects untuk melihat daftar lengkap dan shortcut buku.</i>")
    return "\n".join(messages)


def render_projects_keyboard(projects: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Renders an interactive Inline Keyboard for the projects list.
    Each project is a clickable button that transitions the message into project detail view.
    """
    keyboard: list[list[dict[str, str]]] = []

    status_emojis = {
        "TRANSLATING": "🔄",
        "COMPLETED": "✅",
        "FAILED": "⚠️",
        "READY": "⏳",
        "QUEUED": "⏱️",
    }

    for idx, p in enumerate(projects, start=1):
        status = p.get("status", "READY")
        emoji = status_emojis.get(status, "📖")
        title = str(p.get("title") or f"Buku {idx}").strip()
        progress_val = float(p.get("progress", 0.0))
        pct = progress_val * 100.0 if progress_val <= 1.0 else progress_val
        pct = max(0.0, min(100.0, pct))

        # Truncate title for button readability
        display_title = title if len(title) <= 24 else f"{title[:21]}..."
        button_text = f"{emoji} {display_title} ({pct:.0f}%)"

        keyboard.append([
            {"text": button_text, "callback_data": f"proj:{p['id']}"}
        ])

    # Bottom utility buttons
    bottom_row = [
        {"text": "🔄 Refresh List", "callback_data": "cmd:projects"},
        {"text": "📊 Semua Progres", "callback_data": "cmd:all_progress"},
    ]
    keyboard.append(bottom_row)

    return {"inline_keyboard": keyboard}


def render_project_detail_keyboard(p_data: dict[str, Any]) -> dict[str, Any]:
    """
    Renders action buttons for the single project detail view.
    Includes Refresh, Retry (if applicable), and Back to List.
    """
    proj_id = str(p_data.get("id", ""))
    status = p_data.get("status", "READY")
    failed_count = p_data.get("failed_chapters_count", 0)

    action_row: list[dict[str, str]] = [
        {"text": "🔄 Refresh Progres", "callback_data": f"proj:{proj_id}"}
    ]

    # Show retry button if not currently translating and either failed or has failed chapters
    if status in ["FAILED", "CANCELLED"] or failed_count > 0:
        action_row.append({"text": "⚡ Retry Gagal", "callback_data": f"retry:{proj_id}"})
    elif status == "READY":
        action_row.append({"text": "🚀 Mulai Translasi", "callback_data": f"retry:{proj_id}"})

    keyboard: list[list[dict[str, str]]] = [
        action_row,
        [{"text": "⬅️ Kembali ke Daftar Proyek", "callback_data": "cmd:projects"}],
    ]
    return {"inline_keyboard": keyboard}


def render_all_progress_keyboard() -> dict[str, Any]:
    """Renders keyboard for all projects progress view."""
    return {
        "inline_keyboard": [
            [
                {"text": "🔄 Refresh Status", "callback_data": "cmd:all_progress"},
                {"text": "⬅️ Daftar Proyek", "callback_data": "cmd:projects"},
            ]
        ]
    }

