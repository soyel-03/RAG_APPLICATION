import json
from typing import Any, Dict, List

from app.services.document_processor import extract_document_pages
from app.services.llm_service import LLMService


class SummaryService:
    """Generates structured document summaries using Gemini (with map-reduce for large docs)."""

    def __init__(self, llm_service: LLMService):
        self.llm_service = llm_service

    def summarize_document(self, file_path: str, file_type: str, filename: str) -> Dict[str, Any]:
        pages = extract_document_pages(file_path, file_type)
        full_text = "\n\n".join(p.text for p in pages)

        # Map-reduce if document is large (> 24,000 chars)
        if len(full_text) > 24000:
            batch_size = 18000
            partials: List[str] = []
            for i in range(0, len(full_text), batch_size):
                chunk = full_text[i : i + batch_size]
                partial = self.llm_service.generate_text(
                    f"Summarize the key points, concepts, and conclusions of this section of '{filename}':\n\n{chunk}"
                )
                partials.append(partial)
            combined_text = "\n\n".join(partials)
        else:
            combined_text = full_text

        prompt = f"""Analyze the following document ('{filename}') and return a valid JSON object with these exact keys:
- "short_summary": A 2-3 sentence executive summary.
- "detailed_summary": A comprehensive 2-3 paragraph summary.
- "key_points": A list of 4-6 concise bullet strings.
- "important_concepts": A list of 3-5 key terms or concepts explained briefly.
- "conclusions": A list of 2-4 main takeaways or conclusions.
- "suggested_questions": A list of 4-5 insightful questions a user could ask about this document.

Return ONLY valid JSON without markdown code fences.

Document Content:
{combined_text[:28000]}"""

        raw = self.llm_service.generate_text(prompt)
        cleaned = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            data = json.loads(cleaned)
            return data
        except json.JSONDecodeError:
            return {
                "short_summary": raw[:500],
                "detailed_summary": raw,
                "key_points": [],
                "important_concepts": [],
                "conclusions": [],
                "suggested_questions": [
                    "Summarise this document.",
                    "What are the main points?",
                    "Explain the important concepts.",
                    "What are the important conclusions?",
                ],
            }
