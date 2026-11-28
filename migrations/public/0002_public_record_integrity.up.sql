CREATE INDEX idx_public_record_versions_meeting_state
ON public_record_versions (public_meeting_id, publication_state, version_number);

CREATE INDEX idx_public_meeting_sources_source
ON public_meeting_sources (public_source_id, public_meeting_id);

CREATE TRIGGER public_record_versions_no_update
BEFORE UPDATE ON public_record_versions
BEGIN
    SELECT RAISE(ABORT, 'public_record_versions are immutable');
END;

CREATE TRIGGER public_record_versions_no_delete
BEFORE DELETE ON public_record_versions
BEGIN
    SELECT RAISE(ABORT, 'public_record_versions are immutable');
END;

CREATE TRIGGER public_sources_no_update
BEFORE UPDATE ON public_sources
BEGIN
    SELECT RAISE(ABORT, 'public_sources are immutable');
END;

CREATE TRIGGER public_sources_no_delete
BEFORE DELETE ON public_sources
BEGIN
    SELECT RAISE(ABORT, 'public_sources are immutable');
END;
