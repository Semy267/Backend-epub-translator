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


class EpubParser:
    """
    Lightweight read-only EPUB parser.
    Uses standard library zipfile and ElementTree ONLY. Zero dependency on epub_translator.
    """

    def parse(self, epub_path: Path) -> EpubInfo:
        try:
            with zipfile.ZipFile(epub_path, "r") as zf:
                # Check for zip traversal vulnerabilities
                for name in zf.namelist():
                    if ".." in name or name.startswith("/") or name.startswith("\\"):
                        raise InvalidEpubError(f"Security error: ZIP path traversal detected in {name}")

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

        root = ET.fromstring(container_xml)
        root_file = root.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
        if root_file is None or "full-path" not in root_file.attrib:
            raise InvalidEpubError("Invalid container.xml structure: rootfile full-path not found")

        return root_file.attrib["full-path"]

    def _parse_metadata(self, zf: zipfile.ZipFile, opf_path: str) -> EpubMetadata:
        opf_data = zf.read(opf_path)
        root = ET.fromstring(opf_data)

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
        root = ET.fromstring(opf_data)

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
            root = ET.fromstring(content)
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
