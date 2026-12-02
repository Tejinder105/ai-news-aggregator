from datetime import datetime
from unittest import TestCase
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.models import AnthropicArticle, Base, OpenAIArticle
from app.database.repository import Repository


class ArticleRepositoryTest(TestCase):
    def test_bulk_insert_preserves_existing_rows_and_last_input_for_new_guids(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        published_at = datetime(2026, 1, 10)

        with Session(engine) as session:
            repo = Repository(session)
            for model, insert in (
                (OpenAIArticle, repo.bulk_create_openai_articles),
                (AnthropicArticle, repo.bulk_create_anthropic_articles),
            ):
                with self.subTest(model=model.__name__):
                    base = {"url": "https://example.com/story", "published_at": published_at}
                    self.assertEqual(insert([{**base, "guid": "existing", "title": "Stored"}]), 1)
                    inputs = [
                        {**base, "guid": "existing", "title": "Replacement"},
                        {**base, "guid": "new", "title": "First", "description": "Previous", "category": "News"},
                        {**base, "guid": "new", "title": "Last"},
                        {**base, "guid": "complete", "title": "Complete", "description": "Text", "category": "Research"},
                    ]
                    with patch.object(session, "commit", wraps=session.commit) as commit:
                        self.assertEqual(insert(inputs), 2)
                        self.assertEqual(insert(inputs), 0)
                        self.assertEqual(insert([]), 0)
                        commit.assert_called_once()

                    self.assertEqual(session.get(model, "existing").title, "Stored")
                    new = session.get(model, "new")
                    self.assertEqual((new.title, new.description, new.category), ("Last", "", None))
                    complete = session.get(model, "complete")
                    self.assertEqual((complete.description, complete.category), ("Text", "Research"))
