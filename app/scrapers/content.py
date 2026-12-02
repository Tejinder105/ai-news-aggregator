import logging
from functools import cached_property

logger = logging.getLogger(__name__)


class ContentRetriever:
    @cached_property
    def youtube(self):
        from .youtube import YouTubeScraper

        return YouTubeScraper()

    @cached_property
    def converter(self):
        from docling.document_converter import DocumentConverter

        return DocumentConverter()

    def enrich(self, source: str, row: dict) -> dict:
        """Return a copy with full content when available, keeping feed metadata."""
        if source == "youtube":
            transcript = (row.get("transcript") or "").strip()
            if transcript:
                return row
            try:
                result = self.youtube.get_transcript(row["video_id"])
                return {**row, "transcript": result.text} if result else row
            except Exception:
                logger.warning("Transcript unavailable for %s", row["video_id"])
        elif not (row.get("markdown") or "").strip():
            try:
                document = self.converter.convert(row["url"]).document
                return {**row, "markdown": document.export_to_markdown()}
            except Exception:
                logger.warning("Article content unavailable for %s", row["guid"])
        return row
