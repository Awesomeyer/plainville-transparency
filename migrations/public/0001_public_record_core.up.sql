CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    checksum TEXT NOT NULL CHECK (length(checksum) = 64),
    applied_at TEXT NOT NULL
);

CREATE TABLE public_bodies (
    id INTEGER PRIMARY KEY,
    public_slug TEXT NOT NULL UNIQUE,
    private_body_key TEXT NOT NULL UNIQUE REFERENCES bodies(slug) ON UPDATE RESTRICT ON DELETE RESTRICT,
    display_name TEXT NOT NULL,
    description TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE public_meetings (
    id INTEGER PRIMARY KEY,
    meeting_key TEXT NOT NULL UNIQUE,
    public_body_id INTEGER NOT NULL REFERENCES public_bodies(id) ON DELETE RESTRICT,
    meeting_date TEXT NOT NULL,
    session_label TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (public_body_id, meeting_date, session_label)
);

CREATE TABLE public_meeting_legacy_links (
    id INTEGER PRIMARY KEY,
    public_meeting_id INTEGER NOT NULL REFERENCES public_meetings(id) ON DELETE RESTRICT,
    legacy_meeting_id INTEGER NOT NULL REFERENCES meetings(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    link_kind TEXT NOT NULL CHECK (link_kind IN ('exact', 'split', 'ambiguous')),
    linked_at TEXT NOT NULL,
    UNIQUE (public_meeting_id, legacy_meeting_id)
);

CREATE TABLE public_sources (
    id INTEGER PRIMARY KEY,
    source_key TEXT NOT NULL UNIQUE,
    origin_type TEXT NOT NULL CHECK (
        origin_type IN ('document', 'meeting_video', 'meeting_recording')
    ),
    origin_document_id INTEGER UNIQUE REFERENCES documents(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    origin_video_id INTEGER UNIQUE REFERENCES meeting_videos(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    origin_recording_id INTEGER UNIQUE REFERENCES meeting_recordings(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
    source_kind TEXT NOT NULL CHECK (source_kind IN ('agenda', 'packet', 'minutes', 'recording')),
    title TEXT NOT NULL,
    source_url TEXT NOT NULL,
    fingerprint_kind TEXT NOT NULL CHECK (
        fingerprint_kind IN ('content_sha256', 'metadata_sha256')
    ),
    fingerprint_sha256 TEXT NOT NULL CHECK (length(fingerprint_sha256) = 64),
    retrieved_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK (
        (origin_type = 'document'
         AND origin_document_id IS NOT NULL
         AND origin_video_id IS NULL
         AND origin_recording_id IS NULL
         AND source_kind IN ('agenda', 'packet', 'minutes')
         AND fingerprint_kind = 'content_sha256')
        OR
        (origin_type = 'meeting_video'
         AND origin_document_id IS NULL
         AND origin_video_id IS NOT NULL
         AND origin_recording_id IS NULL
         AND source_kind = 'recording'
         AND fingerprint_kind = 'metadata_sha256')
        OR
        (origin_type = 'meeting_recording'
         AND origin_document_id IS NULL
         AND origin_video_id IS NULL
         AND origin_recording_id IS NOT NULL
         AND source_kind = 'recording'
         AND fingerprint_kind = 'metadata_sha256')
    )
);

CREATE TABLE public_meeting_sources (
    public_meeting_id INTEGER NOT NULL REFERENCES public_meetings(id) ON DELETE RESTRICT,
    public_source_id INTEGER NOT NULL REFERENCES public_sources(id) ON DELETE RESTRICT,
    source_role TEXT NOT NULL CHECK (source_role IN ('primary', 'supporting')),
    matching_state TEXT NOT NULL CHECK (matching_state IN ('matched', 'ambiguous', 'rejected')),
    locator_scheme TEXT NOT NULL CHECK (locator_scheme IN ('section', 'page', 'timestamp', 'document')),
    linked_at TEXT NOT NULL,
    PRIMARY KEY (public_meeting_id, public_source_id)
);

CREATE TABLE public_record_versions (
    id INTEGER PRIMARY KEY,
    public_meeting_id INTEGER NOT NULL REFERENCES public_meetings(id) ON DELETE RESTRICT,
    record_key TEXT NOT NULL,
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    contract_version TEXT NOT NULL,
    content_json TEXT NOT NULL CHECK (json_valid(content_json)),
    content_sha256 TEXT NOT NULL CHECK (length(content_sha256) = 64),
    source_set_sha256 TEXT NOT NULL CHECK (length(source_set_sha256) = 64),
    evidence_basis TEXT NOT NULL,
    publication_state TEXT NOT NULL CHECK (
        publication_state IN ('draft', 'validated', 'published', 'superseded', 'withdrawn')
    ),
    prepared_at TEXT NOT NULL,
    prepared_by TEXT NOT NULL,
    supersedes_version_id INTEGER REFERENCES public_record_versions(id) ON DELETE RESTRICT,
    supersession_reason TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (public_meeting_id, version_number),
    UNIQUE (record_key, version_number),
    UNIQUE (public_meeting_id, content_sha256),
    UNIQUE (id, public_meeting_id, record_key),
    FOREIGN KEY (supersedes_version_id, public_meeting_id, record_key)
        REFERENCES public_record_versions(id, public_meeting_id, record_key)
        ON DELETE CASCADE,
    CHECK (
        (supersedes_version_id IS NULL AND supersession_reason IS NULL)
        OR (supersedes_version_id IS NOT NULL AND length(supersession_reason) > 0)
    )
);

CREATE TABLE topics (
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE public_record_topics (
    public_record_version_id INTEGER NOT NULL REFERENCES public_record_versions(id) ON DELETE RESTRICT,
    topic_id INTEGER NOT NULL REFERENCES topics(id) ON DELETE RESTRICT,
    PRIMARY KEY (public_record_version_id, topic_id)
);
