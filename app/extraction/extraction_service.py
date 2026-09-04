import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.chapter import Chapter
from app.models.project import Project
from app.models.glossary_entry import GlossaryEntry
from app.models.extraction_run import ExtractionRun
from app.models.extracted_candidate_term import ExtractedCandidateTerm
from app.extraction.glossary_extractor import GLOSSARY_EXTRACTION_PROMPT, parse_glossary_response
from app.extraction.character_extractor import CHARACTER_EXTRACTION_PROMPT, parse_character_response
from app.providers.factory import get_provider
from app.storage.local import LocalStorageBackend

logger = logging.getLogger(__name__)


def clean_html_to_text(html_content: str) -> str:
    """Strips HTML/XML tags and normalizes whitespace."""
    # Replace block-level tags (<p>, <div>, <br>, <h1>, etc.) with space
    text = re.sub(r"<(/?(p|div|br|h[1-6]|li|tr|blockquote)[^>]*)>", " ", html_content, flags=re.IGNORECASE)
    # Strip remaining inline tags without space
    text = re.sub(r"<[^>]+>", "", text)
    # Strip HTML entities
    text = re.sub(r"&[a-zA-Z0-9#]+;", " ", text)
    # Collapse multiple spaces
    text = re.sub(r"\s+", " ", text)
    return text.strip()



class ExtractionService:
    def __init__(self, storage=None):
        self._storage = storage or LocalStorageBackend()

    def collect_sample_text(self, db: Session, project_id: uuid.UUID, max_tokens: int = 4000) -> str:
        """Accumulates plain text from the earliest chapters up to the specified token budget."""
        char_limit = max_tokens * 4  # ~4 chars per token rule of thumb
        chapters = list(
            db.execute(
                select(Chapter)
                .where(Chapter.project_id == project_id)
                .order_by(Chapter.order.asc())
            ).scalars().all()
        )

        sample_parts = []
        current_len = 0

        for ch in chapters:
            if not ch.file_path:
                continue
            try:
                full_path = self._storage.get_path(ch.file_path)
                if full_path.exists():
                    raw_content = full_path.read_text(encoding="utf-8", errors="ignore")
                    clean_text = clean_html_to_text(raw_content)
                    if clean_text:
                        needed = char_limit - current_len
                        if len(clean_text) > needed:
                            sample_parts.append(clean_text[:needed])
                            break
                        else:
                            sample_parts.append(clean_text)
                            current_len += len(clean_text)
            except Exception as exc:
                logger.warning("Error reading chapter %s for sample extraction: %s", ch.id, exc)

        return "\n\n".join(sample_parts)

    def execute_extraction(self, db: Session, run_id: uuid.UUID) -> None:
        """Executes an extraction run, calling LLM to extract glossary & characters."""
        run = db.execute(select(ExtractionRun).where(ExtractionRun.id == run_id)).scalar_one_or_none()
        if not run:
            logger.error("ExtractionRun %s not found", run_id)
            return

        project = db.execute(select(Project).where(Project.id == run.project_id)).scalar_one_or_none()
        if not project:
            run.status = "FAILED"
            run.error_message = "Project not found"
            db.commit()
            return

        run.status = "RUNNING"
        run.started_at = datetime.now(timezone.utc)
        db.commit()

        try:
            sample_text = self.collect_sample_text(db, project.id, max_tokens=run.sample_budget_tokens)
            if not sample_text.strip():
                raise ValueError("No readable chapter text found in project storage to extract terms from.")

            provider = get_provider()
            llm = provider.create_llm()

            # 1. Extract Glossary Terms
            glossary_prompt = GLOSSARY_EXTRACTION_PROMPT.format(
                source_language=project.source_language,
                target_language=project.target_language,
                sample_text=sample_text,
            )
            raw_glossary_resp = llm.translate(glossary_prompt)
            glossary_items = parse_glossary_response(raw_glossary_resp)

            # 2. Extract Characters
            character_prompt = CHARACTER_EXTRACTION_PROMPT.format(
                source_language=project.source_language,
                target_language=project.target_language,
                sample_text=sample_text,
            )
            raw_character_resp = llm.translate(character_prompt)
            character_items = parse_character_response(raw_character_resp)

            # Record candidate terms
            candidates = []
            for item in glossary_items:
                candidates.append(
                    ExtractedCandidateTerm(
                        extraction_run_id=run.id,
                        project_id=project.id,
                        term_type="GLOSSARY",
                        source_term=item["source_term"],
                        suggested_translation=item["suggested_translation"],
                        category=item.get("category", "concept"),
                        confidence=item.get("confidence", 1.0),
                        context=item.get("context"),
                        notes=item.get("notes"),
                        status="PENDING_REVIEW",
                    )
                )

            for item in character_items:
                candidates.append(
                    ExtractedCandidateTerm(
                        extraction_run_id=run.id,
                        project_id=project.id,
                        term_type="CHARACTER",
                        source_term=item["name"],
                        suggested_translation=item["suggested_translation"],
                        category="character",
                        confidence=item.get("confidence", 1.0),
                        context=item.get("context"),
                        character_metadata={
                            "gender": item.get("gender", "unknown"),
                            "aliases": item.get("aliases", []),
                            "honorific": item.get("honorific"),
                            "role": item.get("role", "supporting"),
                        },
                        notes=item.get("notes"),
                        status="PENDING_REVIEW",
                    )
                )

            db.add_all(candidates)
            run.status = "COMPLETED"
            run.completed_at = datetime.now(timezone.utc)
            run.input_tokens = getattr(llm, "input_tokens", 0)
            run.output_tokens = getattr(llm, "output_tokens", 0)
            db.commit()
            logger.info("ExtractionRun %s completed: %d candidates found", run.id, len(candidates))

        except Exception as exc:
            db.rollback()
            err_str = str(exc)
            logger.error("ExtractionRun %s failed: %s", run.id, err_str)
            db.execute(
                update(ExtractionRun)
                .where(ExtractionRun.id == run.id)
                .values(
                    status="FAILED",
                    error_message=err_str,
                    completed_at=datetime.now(timezone.utc),
                )
            )
            db.commit()

    def review_candidate(
        self,
        db: Session,
        candidate_id: uuid.UUID,
        action: str,  # 'ACCEPT', 'REJECT', 'EDIT'
        edited_data: dict[str, Any] | None = None,
    ) -> ExtractedCandidateTerm | None:
        """
        Human-in-the-loop review boundary:
        Accepts, Rejects, or Edits a candidate term.
        If accepted, it is atomically registered into project's GlossaryEntry table.
        """
        candidate = db.execute(
            select(ExtractedCandidateTerm).where(ExtractedCandidateTerm.id == candidate_id)
        ).scalar_one_or_none()

        if not candidate:
            return None

        now = datetime.now(timezone.utc)

        if action == "ACCEPT":
            candidate.status = "ACCEPTED"
            candidate.reviewed_at = now

            # Atomically insert/update into GlossaryEntry
            existing = db.execute(
                select(GlossaryEntry).where(
                    GlossaryEntry.project_id == candidate.project_id,
                    GlossaryEntry.source_term == candidate.source_term,
                )
            ).scalar_one_or_none()

            desc = candidate.notes or (f"Category: {candidate.category}" if candidate.category else "")
            if existing:
                existing.target_term = candidate.suggested_translation
                existing.description = desc
                existing.enabled = True
            else:
                new_entry = GlossaryEntry(
                    project_id=candidate.project_id,
                    source_term=candidate.source_term,
                    target_term=candidate.suggested_translation,
                    description=desc,
                    enabled=True,
                )
                db.add(new_entry)

        elif action == "REJECT":
            candidate.status = "REJECTED"
            candidate.reviewed_at = now

        elif action == "EDIT" and edited_data:
            candidate.source_term = edited_data.get("source_term", candidate.source_term)
            candidate.suggested_translation = edited_data.get(
                "suggested_translation", candidate.suggested_translation
            )
            candidate.notes = edited_data.get("notes", candidate.notes)
            candidate.status = "EDITED"
            candidate.reviewed_at = now

            if edited_data.get("accept_after_edit", True):
                candidate.status = "ACCEPTED"
                existing = db.execute(
                    select(GlossaryEntry).where(
                        GlossaryEntry.project_id == candidate.project_id,
                        GlossaryEntry.source_term == candidate.source_term,
                    )
                ).scalar_one_or_none()
                if existing:
                    existing.target_term = candidate.suggested_translation
                    existing.description = candidate.notes
                else:
                    new_entry = GlossaryEntry(
                        project_id=candidate.project_id,
                        source_term=candidate.source_term,
                        target_term=candidate.suggested_translation,
                        description=candidate.notes,
                        enabled=True,
                    )
                    db.add(new_entry)

        db.commit()
        db.refresh(candidate)
        return candidate
