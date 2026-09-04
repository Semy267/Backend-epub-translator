import xml.etree.ElementTree as ET
from app.interop.tbx_handler import export_tbx, parse_tbx
from app.interop.tmx_handler import export_tmx, parse_tmx


def test_tbx_export_and_parse_roundtrip():
    entries = [
        {
            "source_term": "Shadow Realm",
            "target_term": "Alam Bayangan",
            "notes": "A dark dimension ruled by the shadow king.",
        },
        {
            "source_term": "Mana Crystal",
            "target_term": "Kristal Mana",
            "notes": "Energy source for spells.",
        },
    ]

    # Export
    xml_output = export_tbx(entries, source_lang="en", target_lang="id")
    assert "<martif" in xml_output
    assert 'type="TBX"' in xml_output
    assert "<term>Shadow Realm</term>" in xml_output
    assert "<term>Alam Bayangan</term>" in xml_output

    # Valid XML check
    root = ET.fromstring(xml_output)
    assert root.tag == "martif"

    # Parse back
    parsed = parse_tbx(xml_output)
    assert len(parsed) == 2
    assert parsed[0]["source_term"] == "Shadow Realm"
    assert parsed[0]["target_term"] == "Alam Bayangan"
    assert parsed[0]["notes"] == "A dark dimension ruled by the shadow king."
    assert parsed[1]["source_term"] == "Mana Crystal"
    assert parsed[1]["target_term"] == "Kristal Mana"


def test_tmx_export_and_parse_roundtrip():
    units = [
        {
            "id": 1,
            "source_text": "The wind howled through the ruined spires.",
            "translated_text": "Angin melolong melewati puncak-puncak menara yang hancur.",
            "source_language": "en",
            "target_language": "id",
        },
        {
            "id": 2,
            "source_text": "He held his sword firmly.",
            "translated_text": "Dia menggenggam pedangnya dengan erat.",
            "source_language": "en",
            "target_language": "id",
        },
    ]

    # Export
    xml_output = export_tmx(units, source_lang="en", target_lang="id")
    assert '<tmx version="1.4">' in xml_output
    assert "<tu" in xml_output
    assert "<seg>The wind howled through the ruined spires.</seg>" in xml_output
    assert "<seg>Angin melolong melewati puncak-puncak menara yang hancur.</seg>" in xml_output

    # Valid XML check
    root = ET.fromstring(xml_output)
    assert root.tag == "tmx"
    assert root.attrib.get("version") == "1.4"

    # Parse back
    parsed = parse_tmx(xml_output)
    assert len(parsed) == 2
    assert parsed[0]["source_text"] == "The wind howled through the ruined spires."
    assert parsed[0]["translated_text"] == "Angin melolong melewati puncak-puncak menara yang hancur."
    assert parsed[1]["source_text"] == "He held his sword firmly."
    assert parsed[1]["translated_text"] == "Dia menggenggam pedangnya dengan erat."
