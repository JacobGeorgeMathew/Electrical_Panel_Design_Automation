"""Lexical lookup over exact, server-approved source versions."""
from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Literal

from app.ai.contracts import Citation, ProviderUnavailableError, Source
from app.ai.provider import redact


@dataclass(frozen=True)
class KnowledgeExcerpt:
    source_id: str
    version: str
    kind: Literal['rule', 'catalog', 'document']
    text: str
    owner: tuple[str, str] | None = None  # Project and document, or a shared curated source.

    @property
    def identity(self):
        return self.source_id, self.version, self.kind, self.owner, sha256(self.text.encode()).hexdigest()


@dataclass(frozen=True)
class RetrievedExcerpt:
    original: KnowledgeExcerpt
    source: Source

    def citation(self) -> Citation:
        source = self.source
        return Citation(source_id=source.source_id, version=source.version,
                        sha256=source.sha256, start=0, end=len(source.text))


def lookup(query: str, entries: tuple[KnowledgeExcerpt, ...], *, owner: tuple[str, str],
           approved: frozenset[tuple], versions: dict[str, frozenset[str]],
           redactions: tuple[str, ...] = ()) -> tuple[RetrievedExcerpt, ...]:
    """Resolve only the approved exact bytes, scope and version of each excerpt."""
    if len(entries) > 500 or len(query) > 4000:
        raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
    terms = set(re.findall(r'\w+', query.casefold()))
    scored = []
    seen = set()
    for entry in entries:
        if (entry.owner not in (None, owner) or (entry.kind == 'document' and entry.owner != owner)
                or entry.version not in versions.get(entry.kind, ())
                or not 0 < len(entry.text) <= 8000 or entry.identity not in approved):
            continue
        key = (entry.source_id, entry.version)
        if key in seen:
            raise ProviderUnavailableError('CONTEXT_UNAVAILABLE')
        seen.add(key)
        text = redact(entry.text, (*owner, *redactions))
        score = len(terms & set(re.findall(r'\w+', text.casefold())))
        if score:
            scored.append((-score, *key, entry, text))
    result = []
    # The bytes cap accounts for UTF-8 and JSON overhead in context, too.
    remaining = 8192
    for _, _, _, entry, text in sorted(scored)[:20]:
        size = len(text.encode())
        if size <= remaining:
            index = len(result) + 1
            source = Source(source_id=f'source-{index}', version=f'version-{index}',
                            sha256=sha256(text.encode()).hexdigest(), text=text)
            result.append(RetrievedExcerpt(entry, source))
            remaining -= size
    return tuple(result)
