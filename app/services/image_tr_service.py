import base64
import hashlib
import io
import json
import textwrap
import zipfile
from pathlib import Path
import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.core.config import settings
from app.core.security_crypto import decrypt_credential

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
MAX_IMAGE_SIDE = 1568

READ_SYSTEM_PROMPT = (
    "You are the text-detection step of a novel reader. You are given one image taken from a novel: "
    "an illustration, a map, a sign, a page scan, a chapter title page and so on. List every piece of "
    "readable text in it, in reading order, so that each piece can later be translated and redrawn in the same place.\n\n"
    "Output format: one JSON object per line (JSON Lines) and nothing else: no code fences, no commentary, no preface. "
    "Each object has exactly these keys:\n"
    '- "text": the text exactly as written, in its original language. A block of text that wraps over several lines is ONE entry, with the lines joined by a space.\n'
    '- "box": [x, y, width, height], the tight rectangle around the whole text block, in pixels of the image as you see it. (0, 0) is the top-left corner.\n'
    '- "decorative": true for stylized lettering that must stay untouched (logos, ornamental titles, stamps, large artistic SFX), false for ordinary readable text.\n'
    '- "color": the main color of the letters as "#rrggbb".\n'
    '- "stroke": the color of a clearly visible outline or border around the letters as "#rrggbb", otherwise null.\n'
    '- "font": "serif" or "sans", whichever looks closer to the lettering.\n'
    '- "bold": true or false.\n'
    '- "align": "left", "center" or "right", the alignment of the text inside its box.\n\n'
    "Rules:\n"
    "- List every piece of text, however small. Do not skip anything and do not invent text.\n"
    "- If the image has no readable text at all, output exactly: NONE"
)


def image_key(image_path: str) -> str:
    return hashlib.sha256(image_path.encode("utf-8")).hexdigest()[:16]


def get_image_tr_dir(project_id: str) -> Path:
    base = Path(settings.STORAGE_PATH) / "projects" / project_id / "image_tr"
    base.mkdir(parents=True, exist_ok=True)
    return base


def list_epub_images(epub_path: Path, project_id: str) -> list[dict]:
    if not epub_path.exists():
        return []
    tr_dir = get_image_tr_dir(project_id)
    items: list[dict] = []
    with zipfile.ZipFile(epub_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if ".." in name or name.startswith("/") or name.startswith("\\"):
                continue
            ext = Path(name).suffix.lower()
            if ext not in IMAGE_EXTS:
                continue
            key = image_key(name)
            meta_file = tr_dir / f"{key}.json"
            has_translated = False
            blocks_count = 0
            if meta_file.exists():
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                    out_file = tr_dir / meta.get("translated_file", "")
                    has_translated = out_file.exists()
                    blocks_count = len(meta.get("blocks", []))
                except Exception:
                    pass
            items.append({
                "path": name,
                "filename": Path(name).name,
                "size": info.file_size,
                "has_translated": has_translated,
                "blocks_count": blocks_count,
            })
    return items


def list_chapter_images(epub_path: Path, project_id: str, chapter_identifier: str) -> list[dict]:
    """Returns EPUB images referenced in a specific chapter HTML, preserving appearance order."""
    import posixpath
    import re
    from urllib.parse import unquote

    all_images = list_epub_images(epub_path, project_id)
    if not all_images:
        return []

    by_path = {item["path"]: item for item in all_images}
    by_lower = {item["path"].lower(): item for item in all_images}

    try:
        with zipfile.ZipFile(epub_path, "r") as zf:
            if chapter_identifier not in zf.namelist():
                return []
            raw_html = zf.read(chapter_identifier).decode("utf-8", errors="replace")
    except Exception:
        return []

    chap_dir = posixpath.dirname(chapter_identifier)
    refs = re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+)["\']', raw_html, flags=re.IGNORECASE)
    matched: list[dict] = []
    seen: set[str] = set()

    for ref in refs:
        clean_ref = unquote(ref.split("#")[0].split("?")[0]).strip()
        if not clean_ref:
            continue
        resolved = (
            posixpath.normpath(posixpath.join(chap_dir, clean_ref))
            if chap_dir
            else posixpath.normpath(clean_ref)
        )
        item = by_path.get(resolved) or by_lower.get(resolved.lower())
        if item and item["path"] not in seen:
            seen.add(item["path"])
            matched.append(item)

    return matched


def read_epub_image_bytes(epub_path: Path, image_path: str) -> tuple[bytes, str]:
    if ".." in image_path or image_path.startswith("/") or image_path.startswith("\\"):
        raise ValueError("Invalid image path")
    with zipfile.ZipFile(epub_path, "r") as zf:
        if image_path not in zf.namelist():
            raise FileNotFoundError(f"Image not found in EPUB: {image_path}")
        data = zf.read(image_path)
    ext = Path(image_path).suffix.lower()
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(ext, "application/octet-stream")
    return data, mime


def _parse_hex_color(value: str | None, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    if not value or not isinstance(value, str):
        return fallback
    s = value.strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=max(10, size))
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_text_to_box(
    draw: ImageDraw.ImageDraw,
    text: str,
    box_w: int,
    box_h: int,
) -> tuple[str, ImageFont.FreeTypeFont | ImageFont.ImageFont, int, int]:
    """Wraps text on word boundaries and shrinks font size until it fits inside (box_w, box_h)."""
    words = text.split()
    if not words:
        font = _load_font(12)
        return "", font, 0, 0

    best_wrapped = text
    best_font = _load_font(10)
    best_tw, best_th = box_w, box_h

    for font_size in range(min(32, max(12, int(box_h * 0.45))), 7, -1):
        font = _load_font(font_size)
        lines: list[str] = []
        current = ""
        too_wide = False

        for word in words:
            candidate = f"{current} {word}".strip()
            w_px = draw.textlength(candidate, font=font)
            if w_px <= box_w:
                current = candidate
            else:
                if current:
                    lines.append(current)
                if draw.textlength(word, font=font) > box_w:
                    too_wide = True
                    break
                current = word

        if too_wide:
            continue
        if current:
            lines.append(current)

        wrapped = "\n".join(lines)
        bbox = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=2)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        best_wrapped, best_font, best_tw, best_th = wrapped, font, tw, th
        if tw <= box_w and th <= box_h:
            return wrapped, font, tw, th

    # Fallback at minimum readable size if box is extremely narrow
    font = _load_font(9)
    approx_chars = max(4, int(box_w / 5.5))
    lines = textwrap.wrap(text, width=approx_chars, break_long_words=True) or [text]
    wrapped = "\n".join(lines)
    bbox = draw.multiline_textbbox((0, 0), wrapped, font=font, spacing=2)
    return wrapped, font, bbox[2] - bbox[0], bbox[3] - bbox[1]


def compose_translated_image(image_bytes: bytes, blocks: list[dict], ext_hint: str = ".png") -> tuple[bytes, str]:
    img = Image.open(io.BytesIO(image_bytes)).convert("RGBA")
    w, h = img.size

    for blk in blocks:
        if blk.get("decorative"):
            continue
        dst = (blk.get("dst") or "").strip().replace("**", "").replace("*", "")
        if not dst:
            continue
        box = blk.get("box") or []
        if len(box) != 4:
            continue
        bx, by, bw, bh = [int(v) for v in box]
        bx = max(0, min(bx, w - 2))
        by = max(0, min(by, h - 2))
        bw = max(12, min(bw, w - bx))
        bh = max(12, min(bh, h - by))

        # Sample interior & edge luminance so white manga bubbles stay crisp white (opaque)
        pad = 3
        sx1, sy1 = max(0, bx - pad), max(0, by - pad)
        sx2, sy2 = min(w, bx + bw + pad), min(h, by + bh + pad)
        patch = img.crop((sx1, sy1, sx2, sy2))
        px = patch.load()
        pw, ph = patch.size
        samples: list[tuple[int, int, int]] = []
        step_x = max(1, pw // 12)
        step_y = max(1, ph // 12)
        for x in range(0, pw, step_x):
            for y in range(0, ph, step_y):
                samples.append(px[x, y][:3])

        if samples:
            lums = sorted((0.299 * r + 0.587 * g + 0.114 * b, (r, g, b)) for r, g, b in samples)
            # Use 75th percentile (background inside speech bubble is brighter than ink/borders)
            p75_lum, p75_rgb = lums[int(len(lums) * 0.75)]
            if p75_lum >= 185:
                fill_color = (255, 255, 255, 255)
            elif p75_lum <= 65:
                fill_color = (20, 20, 20, 255)
            else:
                fill_color = (p75_rgb[0], p75_rgb[1], p75_rgb[2], 255)
        else:
            fill_color = (255, 255, 255, 255)

        ex1, ey1 = max(0, bx - 2), max(0, by - 2)
        ex2, ey2 = min(w, bx + bw + 2), min(h, by + bh + 2)
        erased = Image.new("RGBA", (ex2 - ex1, ey2 - ey1), fill_color)
        img.paste(erased, (ex1, ey1))

        draw = ImageDraw.Draw(img)
        if fill_color[0] <= 65 and fill_color[1] <= 65 and fill_color[2] <= 65:
            text_color = (250, 250, 250)
            stroke_color = (15, 15, 15)
        else:
            text_color = _parse_hex_color(blk.get("color"), (18, 18, 18))
            if sum(text_color) > 600:
                text_color = (18, 18, 18)
            stroke_color = _parse_hex_color(blk.get("stroke"), (255, 255, 255)) if blk.get("stroke") else None

        align = blk.get("align") if blk.get("align") in {"left", "center", "right"} else "center"
        wrapped, font, tw, th = _wrap_text_to_box(draw, dst, max(12, bw - 2), max(12, bh - 2))

        tx = bx + max(0, (bw - tw) // 2) if align == "center" else (bx + max(0, bw - tw) if align == "right" else bx)
        ty = by + max(0, (bh - th) // 2)

        draw.multiline_text(
            (tx, ty),
            wrapped,
            font=font,
            fill=(*text_color, 255),
            align=align,
            spacing=2,
            stroke_width=2 if stroke_color else 0,
            stroke_fill=(*stroke_color, 255) if stroke_color else None,
        )

    out_buf = io.BytesIO()
    if ext_hint.lower() in {".jpg", ".jpeg"}:
        img.convert("RGB").save(out_buf, format="JPEG", quality=92)
        return out_buf.getvalue(), "image/jpeg"
    img.save(out_buf, format="PNG")
    return out_buf.getvalue(), "image/png"


def _parse_jsonl_blocks(raw_text: str) -> list[dict]:
    if not raw_text or raw_text.strip().upper() == "NONE":
        return []
    blocks: list[dict] = []
    for line in raw_text.splitlines():
        s = line.strip()
        if not s or s.startswith("```"):
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict) and obj.get("text") and isinstance(obj.get("box"), list) and len(obj["box"]) == 4:
                blocks.append({
                    "src": str(obj["text"]).strip(),
                    "dst": "",
                    "box": [int(float(v)) for v in obj["box"]],
                    "decorative": bool(obj.get("decorative", False)),
                    "color": obj.get("color") or "#111111",
                    "stroke": obj.get("stroke"),
                    "font": obj.get("font") or "sans",
                    "bold": bool(obj.get("bold", False)),
                    "align": obj.get("align") or "center",
                })
        except Exception:
            continue
    return blocks


async def detect_and_translate_image(
    project,
    image_bytes: bytes,
    mime_type: str,
    glossary_terms: list[tuple[str, str]],
) -> list[dict]:
    """
    Uses a vision-capable LLM (Gemini or OpenAI-compatible) to detect text blocks in the image
    and translate non-decorative blocks into project.target_language.
    """
    img = Image.open(io.BytesIO(image_bytes))
    orig_width, orig_height = img.size
    longest = max(orig_width, orig_height)
    scale = 1.0
    send_bytes = image_bytes
    send_mime = mime_type
    send_w, send_h = orig_width, orig_height
    if longest > MAX_IMAGE_SIDE:
        k = MAX_IMAGE_SIDE / longest
        send_w = max(1, int(round(orig_width * k)))
        send_h = max(1, int(round(orig_height * k)))
        scale = orig_width / send_w
        resized = img.convert("RGB").resize((send_w, send_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="JPEG", quality=90)
        send_bytes = buf.getvalue()
        send_mime = "image/jpeg"

    b64 = base64.b64encode(send_bytes).decode("ascii")

    provider_name = (project.llm_provider or settings.LLM_PROVIDER or "qwen_nvidia").lower()
    api_key = decrypt_credential(project.encrypted_api_key) if project.encrypted_api_key else None

    if not api_key:
        if "nvidia" in provider_name or "qwen" in provider_name:
            api_key = settings.NVIDIA_API_KEY
        elif "gemini" in provider_name or "google" in provider_name:
            api_key = settings.GEMINI_API_KEY
        elif "openai" in provider_name or "gpt" in provider_name:
            api_key = getattr(settings, "OPENAI_API_KEY", None)
        else:
            api_key = settings.NVIDIA_API_KEY or settings.GEMINI_API_KEY

    if not api_key:
        raise RuntimeError("No vision-capable API key configured for this project or server.")

    user_msg = f"The image is {send_w} pixels wide and {send_h} pixels high. List all the text in it."

    raw_detect = ""
    if "gemini" in provider_name or "google" in provider_name:
        model = project.llm_model or settings.GEMINI_MODEL or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "systemInstruction": {"parts": [{"text": READ_SYSTEM_PROMPT}]},
            "contents": [{
                "parts": [
                    {"text": user_msg},
                    {"inline_data": {"mime_type": send_mime, "data": b64}},
                ]
            }],
        }
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            raw_detect = data["candidates"][0]["content"]["parts"][0]["text"]
    else:
        if "nvidia" in provider_name or "qwen" in provider_name:
            base_url = (project.api_base_url or settings.NVIDIA_BASE_URL or "https://integrate.api.nvidia.com/v1").rstrip("/")
            model = project.llm_model or settings.NVIDIA_MODEL or "google/gemma-3-12b-it"
        else:
            base_url = (project.api_base_url or "https://api.openai.com/v1").rstrip("/")
            model = project.llm_model or "gpt-4o-mini"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": READ_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_msg},
                        {"type": "image_url", "image_url": {"url": f"data:{send_mime};base64,{b64}"}},
                    ],
                },
            ],
        }
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
            raw_detect = data["choices"][0]["message"]["content"]

    blocks = _parse_jsonl_blocks(raw_detect)
    if scale != 1.0:
        for blk in blocks:
            blk["box"] = [int(round(v * scale)) for v in blk["box"]]
    if not blocks:
        return []

    translatable = [b for b in blocks if not b["decorative"]]
    if not translatable:
        return blocks

    # Translate detected blocks in one batch using the project's LLM
    from app.providers.factory import get_provider_for_project
    import asyncio

    glossary_hint = ""
    if glossary_terms:
        glossary_hint = "\nGlossary:\n" + "\n".join(f"- {s} => {t}" for s, t in glossary_terms[:40])

    numbered = "\n".join(f"[{i + 1}] {b['src']}" for i, b in enumerate(translatable))
    tr_prompt = (
        f"Translate each numbered manga/novel illustration text block from {project.source_language} to {project.target_language}. "
        "Keep each translation natural, concise, and plain text ONLY (NO markdown like *, _, or backticks). "
        "Return ONLY lines in the exact format `[N] translated text`."
        f"{glossary_hint}\n\n{numbered}"
    )
    provider = get_provider_for_project(project)
    llm = provider.create_llm()
    tr_raw = await asyncio.to_thread(llm.request, tr_prompt)

    tr_map: dict[int, str] = {}
    for line in (tr_raw or "").splitlines():
        s = line.strip()
        if s.startswith("[") and "]" in s:
            idx_str, rest = s[1:].split("]", 1)
            if idx_str.isdigit():
                tr_map[int(idx_str)] = rest.strip()

    for i, blk in enumerate(translatable, start=1):
        blk["dst"] = tr_map.get(i, blk["src"])

    return blocks
