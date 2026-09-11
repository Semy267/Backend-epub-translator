import uuid
from typing import Sequence
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.models.translation_memory import TranslationMemory
from app.services.tm_service import compute_source_hash
from app.services.embedding_service import EmbeddingService, cosine_similarity


class SemanticTMService:
    def __init__(self, embedding_service: EmbeddingService | None = None):
        self.embedding_service = embedding_service or EmbeddingService()

    def save_semantic_entry(
        self,
        session: Session,
        project_id: uuid.UUID | None,
        source_language: str,
        target_language: str,
        source_text: str,
        translated_text: str,
        embedding: list[float] | None = None,
    ) -> TranslationMemory:
        """
        Stores or updates a Translation Memory entry along with its vector embedding.
        """
        if embedding is None:
            embedding = self.embedding_service.generate_embedding(source_text)

        source_hash = compute_source_hash(source_text)

        # Lookup existing entry
        existing = (
            session.query(TranslationMemory)
            .filter(
                TranslationMemory.project_id == project_id,
                TranslationMemory.source_language == source_language,
                TranslationMemory.target_language == target_language,
                TranslationMemory.source_hash == source_hash,
            )
            .first()
        )

        if existing:
            existing.translated_text = translated_text
            existing.embedding_json = embedding
            if hasattr(existing, "embedding") and existing.embedding is not None:
                existing.embedding = embedding
            existing.use_count += 1
            session.commit()
            return existing

        new_entry = TranslationMemory(
            id=uuid.uuid4(),
            project_id=project_id,
            source_language=source_language,
            target_language=target_language,
            source_hash=source_hash,
            source_text=source_text,
            translated_text=translated_text,
            embedding_json=embedding,
            use_count=1,
        )
        if hasattr(new_entry, "embedding"):
            try:
                new_entry.embedding = embedding
            except Exception:
                pass

        session.add(new_entry)
        session.commit()
        return new_entry

    def find_similar(
        self,
        session: Session,
        project_id: uuid.UUID | None,
        source_language: str,
        target_language: str,
        query_text: str,
        limit: int = 3,
        min_similarity: float = 0.70,
        global_tm_enabled: bool = True,
    ) -> list[dict]:
        """
        Finds Top-K semantically similar translation memory entries.
        Uses native pgvector <=> cosine distance if available, otherwise computes
        in-memory cosine similarity over embedding_json.
        """
        if not query_text or not query_text.strip():
            return []

        # Clamp limit to prevent excessive memory/query load (DoS protection)
        limit = min(max(1, int(limit)), 50)
        source_language = source_language.strip()[:20]
        target_language = target_language.strip()[:20]

        query_vec = self.embedding_service.generate_embedding(query_text)

        # 1. Attempt native PGVector SQL search if dialect is postgresql
        is_postgres = session.bind is not None and session.bind.dialect.name == "postgresql"
        if is_postgres:
            try:
                proj_filter = (
                    "AND (project_id = :project_id OR project_id IS NULL)"
                    if global_tm_enabled
                    else "AND project_id = :project_id"
                )
                sql = f"""
                    SELECT source_text, translated_text, 1 - (embedding <=> CAST(:query_vec AS vector)) AS similarity
                    FROM translation_memory
                    WHERE source_language = :source_language
                      AND target_language = :target_language
                      AND embedding IS NOT NULL
                      {proj_filter}
                    ORDER BY embedding <=> CAST(:query_vec AS vector) ASC
                    LIMIT :limit;
                """
                params = {
                    "query_vec": str(query_vec),
                    "source_language": source_language,
                    "target_language": target_language,
                    "project_id": str(project_id) if project_id else None,
                    "limit": limit,
                }
                res = session.execute(text(sql), params).fetchall()
                matches = []
                for row in res:
                    score = float(row[2])
                    if score >= min_similarity:
                        matches.append({
                            "source_text": row[0],
                            "translated_text": row[1],
                            "similarity": round(score, 3),
                        })
                if matches:
                    return matches
            except Exception:
                # Fallback to Python cosine calculation below
                pass

        # 2. Python Fallback (JSON embedding list)
        query = session.query(TranslationMemory).filter(
            TranslationMemory.source_language == source_language,
            TranslationMemory.target_language == target_language,
        )
        if global_tm_enabled:
            query = query.filter(
                (TranslationMemory.project_id == project_id) | (TranslationMemory.project_id.is_(None))
            )
        else:
            query = query.filter(TranslationMemory.project_id == project_id)

        candidates = query.all()
        scored = []

        for cand in candidates:
            cand_vec = cand.embedding_json
            if not cand_vec:
                continue
            sim = cosine_similarity(query_vec, cand_vec)
            if sim >= min_similarity:
                scored.append({
                    "source_text": cand.source_text,
                    "translated_text": cand.translated_text,
                    "similarity": round(sim, 3),
                })

        scored.sort(key=lambda x: x["similarity"], reverse=True)
        return scored[:limit]
