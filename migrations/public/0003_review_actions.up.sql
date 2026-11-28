CREATE TABLE public_record_actions (
    id INTEGER PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    public_meeting_id INTEGER NOT NULL REFERENCES public_meetings(id),
    candidate_version_id INTEGER NOT NULL REFERENCES public_record_versions(id),
    result_version_id INTEGER NOT NULL REFERENCES public_record_versions(id),
    payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64)
);
CREATE INDEX idx_public_record_actions_meeting ON public_record_actions(public_meeting_id, id);
CREATE TRIGGER public_record_actions_no_update
BEFORE UPDATE ON public_record_actions BEGIN
    SELECT RAISE(ABORT, 'public record actions are immutable');
END;
CREATE TRIGGER public_record_actions_no_delete
BEFORE DELETE ON public_record_actions BEGIN
    SELECT RAISE(ABORT, 'public record actions are immutable');
END;
