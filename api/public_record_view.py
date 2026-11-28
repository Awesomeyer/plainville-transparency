"""Public presentation of validated contracts, shared by persistent and prototype records."""

from datetime import date

from api.public_record_contract import PublicRecordContract


def source_anchor(source_key: str) -> str:
    """Lossless UTF-8 encoding keeps arbitrary distinct keys distinct and HTML-safe."""
    return "official-source-" + source_key.encode("utf-8", errors="surrogatepass").hex()


def view_record(record: PublicRecordContract, source_ids: dict[str, int]) -> dict:
    sources_by_key = {source.source_key: source for source in record.provenance.sources}
    citations = {
        c.citation_id: {
            **c.model_dump(),
            "anchor": source_anchor(c.source_key),
            "source_kind": sources_by_key[c.source_key].source_kind,
        }
        for c in record.citations
    }
    meeting_date = date.fromisoformat(record.meeting.meeting_date)
    date_label = f"{meeting_date:%B} {meeting_date.day}, {meeting_date.year}"
    sections = (record.decisions, record.votes, record.actions)
    agenda_items = []
    meeting_updates = []
    for item in record.important_items:
        rendered_item = {
            "title": item.title,
            "detail": item.detail,
            "citations": [citations[key] for key in item.citation_ids],
        }
        if all(
            citation["source_kind"] in {"agenda", "packet"}
            for citation in rendered_item["citations"]
        ):
            agenda_items.append(rendered_item)
        else:
            meeting_updates.append(rendered_item)
    return {
        "record_kind": f"{record.evidence_basis.kind.title()}-based public record",
        "basis": record.evidence_basis.summary,
        "body_name": record.meeting.body_name,
        "meeting_date": record.meeting.meeting_date,
        "date_label": date_label,
        "headline": record.headline,
        "overview": record.overview,
        "agenda_items": agenda_items,
        "meeting_updates": meeting_updates,
        "outcomes": [
            {
                "label": label,
                "state": section.status.replace("_", " ").capitalize(),
                "detail": section.summary,
                "items": [
                    {
                        "statement": item.statement,
                        "citations": [citations[key] for key in item.citation_ids],
                    }
                    for item in section.items
                ],
            }
            for label, section in zip(("Decisions", "Votes", "Actions"), sections, strict=True)
            if section.items
        ],
        "topics": [topic.label for topic in record.topics],
        "caveats": list(record.caveats) + list(record.evidence_basis.limitations),
        "completeness": [
            {
                "label": label,
                "state": (
                    "Not found in current records"
                    if entry.status == "not_found"
                    else entry.status.replace("_", " ").capitalize()
                ),
                "note": entry.note,
                "sources": [
                    {"source_key": key, "anchor": source_anchor(key)} for key in entry.source_keys
                ],
                "tone": "available" if entry.status == "available" else "missing",
            }
            for label, entry in (
                ("Agenda", record.completeness.agenda),
                ("Packet", record.completeness.packet),
                ("Minutes", record.completeness.minutes),
                ("Recording", record.completeness.recording),
            )
        ],
        "generated_label": record.ai_disclosure.label,
        "generated_note": record.ai_disclosure.note,
        "sources": [
            {
                "source_key": source.source_key,
                "anchor": source_anchor(source.source_key),
                "public_source_id": source_ids.get(source.source_key),
                "title": source.title,
                "source_url": source.source_url,
                "kind": source.source_kind,
                "description": f"{record.meeting.body_name} {source.source_kind} for {date_label}.",
            }
            for source in record.provenance.sources
        ],
        "corrections_url": f"/corrections?meeting={record.meeting.legacy_meeting_id}",
    }
