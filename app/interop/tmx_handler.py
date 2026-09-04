import xml.etree.ElementTree as ET
from xml.dom import minidom
from datetime import datetime, timezone
from typing import Sequence, Any


def export_tmx(
    entries: Sequence[Any],
    source_lang: str = "en",
    target_lang: str = "id",
) -> str:
    """
    Exports Translation Memory units to OSCAR TMX 1.4b compliant XML format.
    """
    now_iso = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = ET.Element("tmx", {"version": "1.4"})

    header = ET.SubElement(
        root,
        "header",
        {
            "creationtool": "AI EPUB Translator",
            "creationtoolversion": "1.0",
            "datatype": "PlainText",
            "segtype": "paragraph",
            "adminlang": "en",
            "srclang": source_lang,
            "o-tmf": "ATM",
            "creationdate": now_iso,
        },
    )

    body_elem = ET.SubElement(root, "body")

    for i, entry in enumerate(entries):
        tu = ET.SubElement(body_elem, "tu", {"tuid": str(getattr(entry, "id", i + 1))})

        # Source segment
        src_text = getattr(entry, "source_text", None) or (entry.get("source_text") if isinstance(entry, dict) else "")
        tuv_src = ET.SubElement(tu, "tuv", {"xml:lang": getattr(entry, "source_language", source_lang)})
        seg_src = ET.SubElement(tuv_src, "seg")
        seg_src.text = str(src_text)

        # Target segment
        tgt_text = getattr(entry, "translated_text", None) or (entry.get("translated_text") if isinstance(entry, dict) else "")
        tuv_tgt = ET.SubElement(tu, "tuv", {"xml:lang": getattr(entry, "target_language", target_lang)})
        seg_tgt = ET.SubElement(tuv_tgt, "seg")
        seg_tgt.text = str(tgt_text)

    xml_str = ET.tostring(root, encoding="utf-8")
    parsed = minidom.parseString(xml_str)
    return parsed.toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")


def parse_tmx(xml_content: str | bytes) -> list[dict]:
    """
    Parses TMX XML format into a list of translation memory pairs:
    [{'source_text': '...', 'translated_text': '...', 'source_lang': '...', 'target_lang': '...'}]
    """
    if isinstance(xml_content, str):
        xml_content = xml_content.encode("utf-8")

    root = ET.fromstring(xml_content)
    entries = []

    for tu in root.findall(".//tu"):
        tuv_elements = tu.findall("tuv")
        if len(tuv_elements) >= 2:
            src_tuv = tuv_elements[0]
            tgt_tuv = tuv_elements[1]

            src_lang = src_tuv.attrib.get("{http://www.w3.org/XML/1998/namespace}lang", src_tuv.attrib.get("xml:lang", "en"))
            tgt_lang = tgt_tuv.attrib.get("{http://www.w3.org/XML/1998/namespace}lang", tgt_tuv.attrib.get("xml:lang", "id"))

            src_seg = src_tuv.find("seg")
            tgt_seg = tgt_tuv.find("seg")

            src_text = src_seg.text.strip() if src_seg is not None and src_seg.text else ""
            tgt_text = tgt_seg.text.strip() if tgt_seg is not None and tgt_seg.text else ""

            if src_text and tgt_text:
                entries.append({
                    "source_text": src_text,
                    "translated_text": tgt_text,
                    "source_language": src_lang,
                    "target_language": tgt_lang,
                })

    return entries
