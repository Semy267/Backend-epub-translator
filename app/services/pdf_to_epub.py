import html
import io
import uuid
import zipfile
from pathlib import Path
from pypdf import PdfReader


class InvalidPdfError(Exception):
    pass


def validate_pdf_bytes(content: bytes, max_size_mb: int = 100) -> None:
    if len(content) > max_size_mb * 1024 * 1024:
        raise InvalidPdfError(f"File size exceeds maximum allowed limit of {max_size_mb}MB")
    if not content.lstrip().startswith(b"%PDF-"):
        raise InvalidPdfError("Uploaded file is not a valid PDF document")


def _extract_paragraphs(text: str) -> list[str]:
    if not text:
        return []
    raw_blocks = text.replace("\r\n", "\n").split("\n\n")
    paras: list[str] = []
    for block in raw_blocks:
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        if lines:
            paras.append(" ".join(lines))
    return paras


def convert_pdf_to_epub(pdf_bytes: bytes, output_epub_path: Path, fallback_title: str = "Converted PDF") -> Path:
    """
    Converts a PDF document into a standard EPUB archive (XHTML chapters + extracted images)
    so the existing EPUB translation, reading, editing, and export pipelines work seamlessly.
    """
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except Exception as exc:
        raise InvalidPdfError(f"Failed to read PDF: {exc}") from exc

    if len(reader.pages) == 0:
        raise InvalidPdfError("PDF has no pages")

    meta = reader.metadata or {}
    title = str(getattr(meta, "title", None) or meta.get("/Title") or fallback_title).strip() or fallback_title
    author = str(getattr(meta, "author", None) or meta.get("/Author") or "Unknown Author").strip() or "Unknown Author"
    book_uuid = str(uuid.uuid4())

    # Group pages into chapters (every 5 pages per chapter, or 1 chapter if <= 5 pages)
    pages_per_chapter = 5
    chapters: list[dict] = []
    images: list[tuple[str, str, bytes]] = []  # (filename, media_type, data)
    img_counter = 0

    total_pages = len(reader.pages)
    for start_idx in range(0, total_pages, pages_per_chapter):
        end_idx = min(total_pages, start_idx + pages_per_chapter)
        ch_num = len(chapters) + 1
        ch_title = f"Pages {start_idx + 1}–{end_idx}" if total_pages > pages_per_chapter else title
        body_parts: list[str] = [f"<h1>{html.escape(ch_title)}</h1>"]

        for p_idx in range(start_idx, end_idx):
            page = reader.pages[p_idx]
            text = page.extract_text() or ""
            for para in _extract_paragraphs(text):
                body_parts.append(f"<p>{html.escape(para)}</p>")

            # Extract embedded images from PDF page
            try:
                for img_file in page.images:
                    img_counter += 1
                    ext = Path(img_file.name).suffix.lower() or ".png"
                    if ext not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                        ext = ".png"
                    safe_img_name = f"page_{p_idx + 1}_img_{img_counter}{ext}"
                    media_type = "image/jpeg" if ext in {".jpg", ".jpeg"} else f"image/{ext.lstrip('.')}"
                    images.append((safe_img_name, media_type, img_file.data))
                    body_parts.append(
                        f'<div class="illustration"><img src="../images/{html.escape(safe_img_name)}" alt="Illustration" /></div>'
                    )
            except Exception:
                pass

        if len(body_parts) == 1:
            body_parts.append("<p></p>")

        xhtml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" lang="en">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(ch_title)}</title>
</head>
<body>
  {''.join(body_parts)}
</body>
</html>"""
        chapters.append({
            "id": f"chapter_{ch_num}",
            "href": f"text/chapter_{ch_num}.xhtml",
            "title": ch_title,
            "xhtml": xhtml,
        })

    output_epub_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_epub_path, "w") as zf:
        # mimetype must be stored uncompressed first
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr(
            "META-INF/container.xml",
            """<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>""",
            compress_type=zipfile.ZIP_DEFLATED,
        )

        manifest_items = ['<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>']
        spine_items = []
        nav_points = []

        for idx, ch in enumerate(chapters, start=1):
            zf.writestr(f"OEBPS/{ch['href']}", ch["xhtml"].encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)
            manifest_items.append(
                f'<item id="{ch["id"]}" href="{ch["href"]}" media-type="application/xhtml+xml"/>'
            )
            spine_items.append(f'<itemref idref="{ch["id"]}"/>')
            nav_points.append(
                f"""<navPoint id="navPoint-{idx}" playOrder="{idx}">
      <navLabel><text>{html.escape(ch["title"])}</text></navLabel>
      <content src="{ch["href"]}"/>
    </navPoint>"""
            )

        for idx, (img_name, media_type, img_data) in enumerate(images, start=1):
            zf.writestr(f"OEBPS/images/{img_name}", img_data, compress_type=zipfile.ZIP_DEFLATED)
            manifest_items.append(
                f'<item id="img_{idx}" href="images/{html.escape(img_name)}" media-type="{media_type}"/>'
            )

        opf = f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="BookId" version="2.0">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:title>{html.escape(title)}</dc:title>
    <dc:creator>{html.escape(author)}</dc:creator>
    <dc:language>en</dc:language>
    <dc:identifier id="BookId">urn:uuid:{book_uuid}</dc:identifier>
  </metadata>
  <manifest>
    {''.join(manifest_items)}
  </manifest>
  <spine toc="ncx">
    {''.join(spine_items)}
  </spine>
</package>"""
        zf.writestr("OEBPS/content.opf", opf.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)

        ncx = f"""<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
  <head>
    <meta name="dtb:uid" content="urn:uuid:{book_uuid}"/>
  </head>
  <docTitle><text>{html.escape(title)}</text></docTitle>
  <navMap>
    {''.join(nav_points)}
  </navMap>
</ncx>"""
        zf.writestr("OEBPS/toc.ncx", ncx.encode("utf-8"), compress_type=zipfile.ZIP_DEFLATED)

    return output_epub_path
