"""Detached, bounded context for a server-authorized synthetic document."""
from dataclasses import dataclass
import json

from app.ai.contracts import Citation, ProviderUnavailableError
from app.ai.provider import redact
from app.ai.retrieval import KnowledgeExcerpt, RetrievedExcerpt, lookup
from app.models.document import ResolvedDocument, snapshot_sha256
from app.persistence.assets import content_hash

UNITS = frozenset({'V', 'A', 'W', 'kW', 'Hz', 'mm', 'count', '%'})


@dataclass(frozen=True)
class ContextApproval:
    """Trusted caller's approval for one exact synthetic document and corpus."""

    project_id: str
    document_id: str
    sequence: int
    requirement_sha256: str
    requirement_ids: frozenset[str]
    source_identities: frozenset[tuple]
    rule_versions: frozenset[str] = frozenset()
    redactions: tuple[str, ...] = ()


@dataclass(frozen=True)
class DocumentContext:
    data_json: str
    excerpts: tuple[RetrievedExcerpt, ...]
    requirement_ids: tuple[str, ...]  # Server-side alias registry in projection order.
    scope: tuple[str, str, int]

    def require_document(self, base: ResolvedDocument) -> None:
        doc = base.document
        if self.scope != (doc.project_id, doc.document_id, doc.document_sequence):
            raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')

    def resolve(self, citation: Citation) -> KnowledgeExcerpt:
        for excerpt in self.excerpts:
            source = excerpt.source
            if ((citation.source_id, citation.version, citation.sha256)
                    == (source.source_id, source.version, source.sha256)
                    and 0 <= citation.start < citation.end <= len(source.text)):
                return excerpt.original
        raise ProviderUnavailableError('INVALID_OUTPUT')


def build_context(base: ResolvedDocument, approval: ContextApproval, query: str,
                  entries: tuple[KnowledgeExcerpt, ...], *, manifest: dict | None = None) -> DocumentContext:
    doc = base.document
    if ((doc.project_id, doc.document_id, doc.document_sequence, doc.models.requirements.sha256)
            != (approval.project_id, approval.document_id, approval.sequence, approval.requirement_sha256)
            or len(approval.requirement_ids) > 50 or len(query) > 4000
            or snapshot_sha256(base.snapshots.requirements) != approval.requirement_sha256):
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    owner = (doc.project_id, doc.document_id)
    versions = {
        'catalog': frozenset(doc.pins.catalog_versions.values()) | (
            component_versions(base, manifest) if manifest is not None else frozenset()),
        'rule': approval.rule_versions | {doc.pins.validation_policy_version},
        'document': frozenset(ref.sha256 for ref in (doc.models.requirements, doc.models.cem,
                                                    doc.models.pdm, doc.models.schematic) if ref),
    }
    clean_query = redact(query, (*owner, *approval.redactions))
    excerpts = lookup(clean_query, entries, owner=owner, approved=approval.source_identities,
                      versions=versions, redactions=approval.redactions)
    requirements = [
        item for item in base.snapshots.requirements.items
        if item.id in approval.requirement_ids and type(item.value) in (int, float, bool, type(None))
    ]
    data = json.dumps({
        'query': clean_query,
        'requirements': [
            {'id': f'requirement-{index}', 'value': item.value,
             'unit': item.unit if item.unit in UNITS else None, 'state': item.state.value}
            for index, item in enumerate(requirements, start=1)
        ],
        'excerpts': [entry.source.model_dump() for entry in excerpts],
    }, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    if len(data.encode()) > 16384:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    return DocumentContext(data, excerpts, tuple(item.id for item in requirements),
                           (*owner, doc.document_sequence))


def component_versions(base: ResolvedDocument, manifest: dict) -> frozenset[str]:
    if content_hash(manifest) != base.document.pins.catalog_manifest_sha256:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    return frozenset(version for version in (
        *manifest.get('component_versions', {}).values(), manifest.get('enclosure_component_version_id'),
    ) if version)
