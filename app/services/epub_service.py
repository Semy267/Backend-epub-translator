import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET


class InvalidEpubError(Exception):
    pass


@dataclass
class EpubMetadata:
    title: str
    author: str
    language: str


@dataclass
class ChapterInfo:
    order: int
    title: str | None
    path: str


@dataclass
class EpubInfo:
    metadata: EpubMetadata
    chapters: list[ChapterInfo]


def validate_epub_bytes(content: bytes, max_size_mb: int = 100) -> None:
    if len(content) > max_size_mb * 1024 * 1024:
        raise InvalidEpubError(f"File size exceeds maximum allowed limit of {max_size_mb}MB")

    if not content.startswith(b"PK\x03\x04"):
        raise InvalidEpubError("Uploaded file is not a valid ZIP archive (invalid magic bytes)")


def safe_parse_xml(xml_content: bytes | str) -> ET.Element:
    """
    Parses XML data securely with defensive protections against:
    - XML Entity Expansion (Billion Laughs / quadratic blowup attacks via <!ENTITY)
    - Malicious external DTD subsets
    """
    raw_bytes = xml_content.encode("utf-8") if isinstance(xml_content, str) else xml_content
    upper = raw_bytes.upper()

    if b"<!ENTITY" in upper:
        raise InvalidEpubError("Security error: Prohibited XML <!ENTITY declaration detected (potential entity expansion attack)")

    if b"<!DOCTYPE" in upper and b"[" in upper:
        doctype_start = upper.find(b"<!DOCTYPE")
        bracket_pos = upper.find(b"[", doctype_start)
        doctype_end = upper.find(b">", doctype_start)
        if bracket_pos != -1 and (doctype_end == -1 or bracket_pos < doctype_end):
            raise InvalidEpubError("Security error: Custom internal DTD entity definitions are prohibited in XML content")

    try:
        return ET.fromstring(raw_bytes)
    except ET.ParseError as e:
        raise InvalidEpubError("Invalid XML format inside EPUB file") from e


class EpubParser:
    """
    Lightweight read-only EPUB parser with strict security hardening.
    Protects against Zip Slip, Decompression/Zip Bombs, and XML Entity Expansion attacks.
    Uses standard library zipfile and ElementTree ONLY. Zero dependency on epub_translator.
    """

    MAX_UNCOMPRESSED_BYTES = 250 * 1024 * 1024  # 250 MB max uncompressed archive size
    MAX_COMPRESSION_RATIO = 100.0  # Max 100:1 compression ratio
    MAX_ARCHIVE_ENTRIES = 5000  # Max number of entries inside archive

    def parse(self, epub_path: Path) -> EpubInfo:
        try:
            with zipfile.ZipFile(epub_path, "r") as zf:
                infolist = zf.infolist()
                if len(infolist) > self.MAX_ARCHIVE_ENTRIES:
                    raise InvalidEpubError(
                        f"Security error: Archive contains too many files ({len(infolist)} > {self.MAX_ARCHIVE_ENTRIES})"
                    )

                total_uncompressed = 0
                for info in infolist:
                    name = info.filename
                    # 1. Zip Slip path traversal check
                    if ".." in name or name.startswith("/") or name.startswith("\\"):
                        raise InvalidEpubError(f"Security error: ZIP path traversal detected in {name}")

                    # 2. Cumulative uncompressed size check (Decompression Bomb protection)
                    total_uncompressed += info.file_size
                    if total_uncompressed > self.MAX_UNCOMPRESSED_BYTES:
                        raise InvalidEpubError(
                            f"Security error: Total uncompressed size ({total_uncompressed / (1024*1024):.1f} MB) "
                            f"exceeds maximum allowed limit of {self.MAX_UNCOMPRESSED_BYTES / (1024*1024):.0f} MB"
                        )

                    # 3. Per-file compression ratio check (Zip Bomb protection)
                    if info.compress_size > 0 and info.file_size > 1024 * 1024:
                        ratio = info.file_size / info.compress_size
                        if ratio > self.MAX_COMPRESSION_RATIO:
                            raise InvalidEpubError(
                                f"Security error: Suspicious compression ratio ({ratio:.1f}x) in {name}, "
                                "possible Zip Bomb attack detected"
                            )

                opf_path = self._find_opf(zf)
                metadata = self._parse_metadata(zf, opf_path)
                chapters = self._parse_spine(zf, opf_path)
                return EpubInfo(metadata=metadata, chapters=chapters)
        except zipfile.BadZipFile as e:
            raise InvalidEpubError("File is corrupted or not a valid ZIP archive") from e
        except ET.ParseError as e:
            raise InvalidEpubError("Invalid XML format inside EPUB file") from e

    def _find_opf(self, zf: zipfile.ZipFile) -> str:
        try:
            container_xml = zf.read("META-INF/container.xml")
        except KeyError as e:
            raise InvalidEpubError("Missing META-INF/container.xml in EPUB archive") from e

        root = safe_parse_xml(container_xml)
        root_file = root.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
        if root_file is None or "full-path" not in root_file.attrib:
            raise InvalidEpubError("Invalid container.xml structure: rootfile full-path not found")

        return root_file.attrib["full-path"]

    def _parse_metadata(self, zf: zipfile.ZipFile, opf_path: str) -> EpubMetadata:
        opf_data = zf.read(opf_path)
        root = safe_parse_xml(opf_data)

        # Namespaces
        dc_ns = "{http://purl.org/dc/elements/1.1/}"

        title_elem = root.find(f".//{dc_ns}title")
        author_elem = root.find(f".//{dc_ns}creator")
        lang_elem = root.find(f".//{dc_ns}language")

        title = title_elem.text.strip() if title_elem is not None and title_elem.text else "Untitled"
        author = author_elem.text.strip() if author_elem is not None and author_elem.text else "Unknown Author"
        language = lang_elem.text.strip() if lang_elem is not None and lang_elem.text else "en"

        return EpubMetadata(title=title, author=author, language=language)

    def _parse_spine(self, zf: zipfile.ZipFile, opf_path: str) -> list[ChapterInfo]:
        opf_dir = Path(opf_path).parent
        opf_data = zf.read(opf_path)
        root = safe_parse_xml(opf_data)

        # Strip namespace for easier parsing
        manifest_items: dict[str, tuple[str, str]] = {}
        manifest = root.find(".//{*}manifest")
        if manifest is not None:
            for item in manifest.findall("{*}item"):
                item_id = item.get("id")
                href = item.get("href")
                media_type = item.get("media-type", "")
                if item_id and href:
                    manifest_items[item_id] = (href, media_type)

        spine = root.find(".//{*}spine")
        chapters: list[ChapterInfo] = []

        if spine is not None:
            order = 0
            for itemref in spine.findall("{*}itemref"):
                idref = itemref.get("idref")
                if idref and idref in manifest_items:
                    href, media_type = manifest_items[idref]
                    if media_type in ("application/xhtml+xml", "text/html"):
                        full_chapter_path = (opf_dir / href).as_posix() if str(opf_dir) != "." else href
                        # Try to read chapter title or generate fallback
                        chapter_title = self._extract_chapter_title(zf, full_chapter_path, order + 1)
                        chapters.append(
                            ChapterInfo(
                                order=order,
                                title=chapter_title,
                                path=full_chapter_path,
                            )
                        )
                        order += 1

        return chapters

    def _extract_chapter_title(self, zf: zipfile.ZipFile, chapter_path: str, default_num: int) -> str:
        try:
            content = zf.read(chapter_path)
            root = safe_parse_xml(content)
            for h in ["h1", "h2", "h3", "title"]:
                elem = root.find(f".//{{*}}{h}")
                if elem is not None and elem.text and elem.text.strip():
                    return elem.text.strip()
        except Exception:
            pass
        return f"Chapter {default_num}"

    def extract_chapter_html(self, epub_path: Path, chapter_identifier: str) -> str | None:
        try:
            with zipfile.ZipFile(epub_path, "r") as zf:
                raw_bytes = zf.read(chapter_identifier)
                return raw_bytes.decode("utf-8", errors="replace")
        except Exception:
            return None

    def extract_cover_image(self, epub_path: Path) -> tuple[bytes, str] | None:
        """Extracts cover image bytes and extension (e.g. '.jpg') from an EPUB archive."""
        import posixpath
        from urllib.parse import unquote

        mime_to_ext = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/webp": ".webp",
            "image/gif": ".gif",
        }
        try:
            with zipfile.ZipFile(epub_path, "r") as zf:
                opf_path = self._find_opf(zf)
                opf_dir = posixpath.dirname(opf_path)
                root = safe_parse_xml(zf.read(opf_path))

                manifest = root.find(".//{*}manifest")
                if manifest is None:
                    return None

                items = manifest.findall("{*}item")
                by_id: dict[str, tuple[str, str]] = {}
                cover_href: str | None = None
                cover_mime: str = ""

                # 1. EPUB 3: properties="cover-image"
                for item in items:
                    item_id = item.get("id") or ""
                    href = item.get("href") or ""
                    media_type = (item.get("media-type") or "").lower()
                    props = (item.get("properties") or "").split()
                    if item_id and href:
                        by_id[item_id] = (href, media_type)
                    if "cover-image" in props and media_type.startswith("image/"):
                        cover_href = href
                        cover_mime = media_type
                        break

                # 2. EPUB 2: <meta name="cover" content="cover-id" />
                if not cover_href:
                    for meta in root.findall(".//{*}meta"):
                        if (meta.get("name") or "").lower() == "cover":
                            cover_id = meta.get("content") or ""
                            if cover_id in by_id and by_id[cover_id][1].startswith("image/"):
                                cover_href, cover_mime = by_id[cover_id]
                                break

                # 3. Fallback: image item whose id or href mentions "cover"
                if not cover_href:
                    for item in items:
                        item_id = (item.get("id") or "").lower()
                        href = item.get("href") or ""
                        media_type = (item.get("media-type") or "").lower()
                        if media_type.startswith("image/") and (
                            "cover" in item_id or "cover" in href.lower()
                        ):
                            cover_href = href
                            cover_mime = media_type
                            break

                if not cover_href:
                    return None

                clean_href = unquote(cover_href.split("#")[0])
                resolved = (
                    posixpath.normpath(posixpath.join(opf_dir, clean_href))
                    if opf_dir
                    else posixpath.normpath(clean_href)
                )
                names = set(zf.namelist())
                if resolved not in names:
                    lower_map = {n.lower(): n for n in names}
                    resolved = lower_map.get(resolved.lower(), "")
                if not resolved:
                    return None

                ext = mime_to_ext.get(cover_mime)
                if not ext:
                    suffix = Path(resolved).suffix.lower()
                    ext = suffix if suffix in (".jpg", ".jpeg", ".png", ".webp", ".gif") else ".jpg"
                return zf.read(resolved), ext
        except Exception:
            return None
