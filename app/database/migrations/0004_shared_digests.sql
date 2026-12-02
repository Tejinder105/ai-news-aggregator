CREATE TABLE shared_digests (
    id varchar PRIMARY KEY,
    article_type varchar NOT NULL,
    article_id varchar NOT NULL,
    youtube_video_id varchar GENERATED ALWAYS AS (
        CASE WHEN article_type = 'youtube' THEN article_id END
    ) STORED,
    openai_article_id varchar GENERATED ALWAYS AS (
        CASE WHEN article_type = 'openai' THEN article_id END
    ) STORED,
    anthropic_article_id varchar GENERATED ALWAYS AS (
        CASE WHEN article_type = 'anthropic' THEN article_id END
    ) STORED,
    url varchar NOT NULL,
    title varchar NOT NULL,
    summary text NOT NULL,
    created_at timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT ck_shared_digests_article_type CHECK (article_type IN ('youtube', 'openai', 'anthropic')),
    CONSTRAINT ck_shared_digests_id CHECK (id = article_type || ':' || article_id),
    CONSTRAINT fk_shared_digests_youtube_source FOREIGN KEY (youtube_video_id) REFERENCES youtube_videos (video_id),
    CONSTRAINT fk_shared_digests_openai_source FOREIGN KEY (openai_article_id) REFERENCES openai_articles (guid),
    CONSTRAINT fk_shared_digests_anthropic_source FOREIGN KEY (anthropic_article_id) REFERENCES anthropic_articles (guid)
);
