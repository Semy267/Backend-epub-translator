from collections.abc import Callable, Generator
from dataclasses import dataclass
from enum import Enum, auto
from importlib.metadata import version as get_package_version
from os import PathLike
from pathlib import Path

from ..epub import (
    MetadataContext,
    TocContext,
    Zip,
    read_metadata,
    read_toc,
    search_spine_paths,
    write_metadata,
    write_toc,
)
from ..llm import LLM
from ..xml import XMLLikeNode, deduplicate_ids_in_element, find_first
from ..xml_translator import FillFailedEvent, SubmitKind, TranslationTask, XMLTranslator
from .epub_transcode import decode_metadata, decode_toc_list, encode_metadata, encode_toc_list
from .punctuation import unwrap_french_quotes
from .xml_interrupter import XMLInterrupter


class _ElementType(Enum):
    TOC = auto()
    METADATA = auto()
    CHAPTER = auto()


@dataclass
class _ElementContext:
    element_type: _ElementType
    chapter_data: tuple[Path, XMLLikeNode] | None = None
    toc_context: TocContext | None = None
    metadata_context: MetadataContext | None = None


def translate(
    source_path: PathLike | str,
    target_path: PathLike | str,
    target_language: str,
    submit: SubmitKind,
    user_prompt: str | None = None,
    max_retries: int = 5,
    max_group_tokens: int = 2600,
    concurrency: int = 1,
    llm: LLM | None = None,
    translation_llm: LLM | None = None,
    fill_llm: LLM | None = None,
    on_progress: Callable[[float], None] | None = None,
    on_fill_failed: Callable[[FillFailedEvent], None] | None = None,
    on_chapter_start: Callable[[str, int], None] | None = None,
    on_chapter_complete: Callable[[str, int], None] | None = None,
    on_chunk_start: Callable[[str, int, str], None] | None = None,
    on_chunk_complete: Callable[[str, int, str, str], None] | None = None,
    on_chunk_refused: Callable[[str, int, str, str, str], None] | None = None,
    tm_lookup: Callable[[str], str | None] | None = None,
    preserve_original_on_refusal: bool = True,
    selected_chapter_paths: set[str] | None = None,
) -> None:

    translation_llm = translation_llm or llm
    fill_llm = fill_llm or llm
    if translation_llm is None:
        raise ValueError("Either translation_llm or llm must be provided")
    if fill_llm is None:
        raise ValueError("Either fill_llm or llm must be provided")

    translator = XMLTranslator(
        translation_llm=translation_llm,
        fill_llm=fill_llm,
        target_language=target_language,
        user_prompt=user_prompt,
        ignore_translated_error=False,
        max_retries=max_retries,
        max_fill_displaying_errors=10,
        max_group_score=max_group_tokens,
        cache_seed_content=f"{_get_version()}:{target_language}",
        tm_lookup=tm_lookup,
        on_chunk_start=on_chunk_start,
        on_chunk_complete=on_chunk_complete,
        on_chunk_refused=on_chunk_refused,
        preserve_original_on_refusal=preserve_original_on_refusal,
    )
    with Zip(
        source_path=Path(source_path).resolve(),
        target_path=Path(target_path).resolve(),
    ) as zip:
        # mimetype should be the first file in the EPUB ZIP
        zip.migrate(Path("mimetype"))

        if selected_chapter_paths is not None:
            normalized_selected = {Path(p).as_posix() for p in selected_chapter_paths}
            total_chapters = sum(
                1 for p, _ in search_spine_paths(zip)
                if p.as_posix() in normalized_selected or str(p) in normalized_selected or p.name in normalized_selected
            )
            toc_list, toc_context = [], None
            metadata_fields, metadata_context = [], None
            toc_has_items = False
            metadata_has_items = False
        else:
            normalized_selected = None
            total_chapters = sum(1 for _, _ in search_spine_paths(zip))
            toc_list, toc_context = read_toc(zip)
            metadata_fields, metadata_context = read_metadata(zip)
            toc_has_items = len(toc_list) > 0
            metadata_has_items = len(metadata_fields) > 0

        # Calculate weights: TOC (5%), Metadata (5%), Chapters (90%)
        total_items = (1 if toc_has_items else 0) + (1 if metadata_has_items else 0) + total_chapters

        if total_items == 0:
            return

        interrupter = XMLInterrupter()
        toc_weight = 0.05 if toc_has_items else 0
        metadata_weight = 0.05 if metadata_has_items else 0
        chapters_weight = 1.0 - toc_weight - metadata_weight
        progress_per_chapter = chapters_weight / total_chapters if total_chapters > 0 else 0
        current_progress = 0.0

        for translated_elem, context in translator.translate_elements(
            concurrency=concurrency,
            interrupt_source_text_segments=interrupter.interrupt_source_text_segments,
            interrupt_translated_text_segments=interrupter.interrupt_translated_text_segments,
            interrupt_block_element=interrupter.interrupt_block_element,
            on_fill_failed=on_fill_failed,
            tasks=_generate_tasks_from_book(
                zip=zip,
                toc_list=toc_list,
                toc_context=toc_context,
                metadata_fields=metadata_fields,
                metadata_context=metadata_context,
                submit=submit,
                selected_chapter_paths=normalized_selected,
            ),
        ):

            if context.element_type == _ElementType.TOC:
                translated_elem = unwrap_french_quotes(translated_elem)
                decoded_toc = decode_toc_list(translated_elem)
                if context.toc_context is not None:
                    write_toc(zip, decoded_toc, context.toc_context)

                current_progress += toc_weight
                if on_progress:
                    on_progress(current_progress)

            elif context.element_type == _ElementType.METADATA:
                translated_elem = unwrap_french_quotes(translated_elem)
                decoded_metadata = decode_metadata(translated_elem)
                if context.metadata_context is not None:
                    write_metadata(zip, decoded_metadata, context.metadata_context)

                current_progress += metadata_weight
                if on_progress:
                    on_progress(current_progress)

            elif context.element_type == _ElementType.CHAPTER:
                if context.chapter_data is not None:
                    chapter_path, xml = context.chapter_data
                    deduplicate_ids_in_element(xml.element)
                    with zip.replace(chapter_path) as target_file:
                        xml.save(target_file)
                    if on_chapter_complete:
                        on_chapter_complete(str(chapter_path), 0)

                current_progress += progress_per_chapter
                if on_progress:
                    on_progress(current_progress)


def _generate_tasks_from_book(
    zip: Zip,
    toc_list: list,
    toc_context: TocContext | None,
    metadata_fields: list,
    metadata_context: MetadataContext | None,
    submit: SubmitKind,
    selected_chapter_paths: set[str] | None = None,
) -> Generator[TranslationTask[_ElementContext], None, None]:
    head_submit = submit
    if head_submit == SubmitKind.APPEND_BLOCK:
        head_submit = SubmitKind.APPEND_TEXT

    if toc_list and toc_context is not None:
        yield TranslationTask(
            element=encode_toc_list(toc_list),
            action=head_submit,
            payload=_ElementContext(element_type=_ElementType.TOC, toc_context=toc_context),
        )

    if metadata_fields and metadata_context is not None:
        yield TranslationTask(
            element=encode_metadata(metadata_fields),
            action=head_submit,
            payload=_ElementContext(element_type=_ElementType.METADATA, metadata_context=metadata_context),
        )

    for chapter_path, media_type in search_spine_paths(zip):
        if selected_chapter_paths is not None:
            if (
                chapter_path.as_posix() not in selected_chapter_paths
                and str(chapter_path) not in selected_chapter_paths
                and chapter_path.name not in selected_chapter_paths
            ):
                continue

        with zip.read(chapter_path) as chapter_file:
            xml = XMLLikeNode(
                file=chapter_file,
                is_html_like=(media_type == "text/html"),
            )
        body_element = find_first(xml.element, "body")
        if body_element is not None:
            _split_br_paragraphs(body_element)
            yield TranslationTask(
                element=body_element,
                action=submit,
                payload=_ElementContext(
                    element_type=_ElementType.CHAPTER,
                    chapter_data=(chapter_path, xml),
                ),
            )



def _split_br_paragraphs(container: Element) -> None:
    """Split <p> blocks that use <br/> as line/paragraph separators into individual <p> elements."""
    from xml.etree.ElementTree import Element

    def local_name(tag: str) -> str:
        return tag.split("}", 1)[-1].lower()

    for parent in list(container.iter()):
        tag = local_name(parent.tag)
        if tag not in ("body", "div", "section", "article", "blockquote"):
            continue
        new_children: list[Element] = []
        changed = False
        for child in list(parent):
            if (
                local_name(child.tag) == "p"
                and len(child) > 0
                and all(local_name(grand.tag) == "br" for grand in child)
            ):
                segments: list[str] = []
                current: list[str] = []
                if child.text:
                    current.append(child.text)
                for br in child:
                    line = "".join(current).strip()
                    if line:
                        segments.append(line)
                    current = []
                    if br.tail:
                        current.append(br.tail)
                last_line = "".join(current).strip()
                if last_line:
                    segments.append(last_line)

                if len(segments) >= 2:
                    changed = True
                    base_attrib = {k: v for k, v in child.attrib.items() if k != "id"}
                    for idx, seg in enumerate(segments):
                        p_el = Element(child.tag, dict(child.attrib if idx == 0 else base_attrib))
                        p_el.text = seg
                        if idx == len(segments) - 1:
                            p_el.tail = child.tail
                        new_children.append(p_el)
                    continue
            new_children.append(child)
        if changed:
            parent[:] = new_children


def _get_version() -> str:
    try:
        return get_package_version("epub-translator")
    except Exception:
        return "development"
