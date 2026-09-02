import io
import zipfile
import pytest
from pathlib import Path
from app.services.epub_service import EpubParser, validate_epub_bytes, InvalidEpubError


def create_mock_epub_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?>'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '  <rootfiles>'
            '    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
            "  </rootfiles>"
            "</container>",
        )
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            "  <metadata xmlns:dc=\"http://purl.org/dc/elements/1.1/\">"
            "    <dc:title>Test Book</dc:title>"
            "    <dc:creator>Test Author</dc:creator>"
            "    <dc:language>en</dc:language>"
            "  </metadata>"
            "  <manifest>"
            '    <item id="ch1" href="chapter1.xhtml" media-type="application/xhtml+xml"/>'
            "  </manifest>"
            "  <spine>"
            '    <itemref idref="ch1"/>'
            "  </spine>"
            "</package>",
        )
        zf.writestr(
            "OEBPS/chapter1.xhtml",
            '<?xml version="1.0"?><html><body><h1>Chapter One</h1><p>Hello world.</p></body></html>',
        )
    return buf.getvalue()


def test_validate_epub_bytes_valid():
    content = create_mock_epub_bytes()
    validate_epub_bytes(content)  # Should not raise


def test_validate_epub_bytes_invalid_magic():
    with pytest.raises(InvalidEpubError, match="invalid magic bytes"):
        validate_epub_bytes(b"INVALID_HEADER_DATA")


def test_epub_parser_parse(tmp_path: Path):
    epub_file = tmp_path / "test.epub"
    epub_file.write_bytes(create_mock_epub_bytes())

    parser = EpubParser()
    info = parser.parse(epub_file)

    assert info.metadata.title == "Test Book"
    assert info.metadata.author == "Test Author"
    assert info.metadata.language == "en"
    assert len(info.chapters) == 1
    assert info.chapters[0].title == "Chapter One"
    assert info.chapters[0].path == "OEBPS/chapter1.xhtml"


def test_epub_parser_extract_html(tmp_path: Path):
    epub_file = tmp_path / "test.epub"
    epub_file.write_bytes(create_mock_epub_bytes())

    parser = EpubParser()
    html = parser.extract_chapter_html(epub_file, "OEBPS/chapter1.xhtml")

    assert html is not None
    assert "Chapter One" in html
    assert "Hello world." in html
