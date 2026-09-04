import xml.etree.ElementTree as ET
from xml.dom import minidom
from typing import Sequence, Any


def export_tbx(
    entries: Sequence[Any],
    source_lang: str = "en",
    target_lang: str = "id",
) -> str:
    """
    Exports glossary entries to ISO 30042 compliant TBX (TermBase eXchange) XML format.
    """
    root = ET.Element("martif", {"type": "TBX", "xml:lang": source_lang})
    
    # Header
    header = ET.SubElement(root, "martifHeader")
    file_desc = ET.SubElement(header, "fileDesc")
    source_desc = ET.SubElement(file_desc, "sourceDesc")
    p = ET.SubElement(source_desc, "p")
    p.text = "AI EPUB Translator Terminology Base"

    # Text & Body
    text_elem = ET.SubElement(root, "text")
    body_elem = ET.SubElement(text_elem, "body")

    for i, entry in enumerate(entries):
        term_entry = ET.SubElement(body_elem, "termEntry", {"id": f"c{i+1}"})

        # Context / Notes if available
        notes = getattr(entry, "notes", None) or (entry.get("notes") if isinstance(entry, dict) else None)
        if notes:
            descrip = ET.SubElement(term_entry, "descrip", {"type": "context"})
            descrip.text = str(notes)

        # Source term
        src_term = getattr(entry, "source_term", None) or (entry.get("source_term") if isinstance(entry, dict) else "")
        lang_set_src = ET.SubElement(term_entry, "langSet", {"xml:lang": source_lang})
        tig_src = ET.SubElement(lang_set_src, "tig")
        term_src = ET.SubElement(tig_src, "term")
        term_src.text = str(src_term)

        # Target term
        tgt_term = getattr(entry, "target_term", None) or (entry.get("target_term") if isinstance(entry, dict) else "")
        lang_set_tgt = ET.SubElement(term_entry, "langSet", {"xml:lang": target_lang})
        tig_tgt = ET.SubElement(lang_set_tgt, "tig")
        term_tgt = ET.SubElement(tig_tgt, "term")
        term_tgt.text = str(tgt_term)

    xml_str = ET.tostring(root, encoding="utf-8")
    parsed = minidom.parseString(xml_str)
    return parsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


def parse_tbx(xml_content: str | bytes) -> list[dict]:
    """
    Parses TBX XML format into a list of glossary entry dicts:
    [{'source_term': '...', 'target_term': '...', 'notes': '...'}]
    """
    if isinstance(xml_content, str):
        xml_content = xml_content.encode("utf-8")

    root = ET.fromstring(xml_content)
    entries = []

    for term_entry in root.findall(".//termEntry"):
        notes = None
        descrip = term_entry.find(".//descrip")
        if descrip is not None and descrip.text:
            notes = descrip.text.strip()

        lang_sets = term_entry.findall("langSet")
        if len(lang_sets) >= 2:
            src_term_elem = lang_sets[0].find(".//term")
            tgt_term_elem = lang_sets[1].find(".//term")

            src_term = src_term_elem.text.strip() if src_term_elem is not None and src_term_elem.text else ""
            tgt_term = tgt_term_elem.text.strip() if tgt_term_elem is not None and tgt_term_elem.text else ""

            if src_term and tgt_term:
                entries.append({
                    "source_term": src_term,
                    "target_term": tgt_term,
                    "notes": notes,
                })

    return entries
