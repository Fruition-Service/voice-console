"""Read a pack's knowledge/ folder (Markdown with YAML front matter) into KnowledgeDocuments."""

import hashlib
import re
from pathlib import Path
from typing import Any

import yaml

from voice_orchestrator.contracts import KnowledgeDocument, KnowledgeKind

_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def parse_markdown(text: str) -> tuple[dict[str, Any], str]:
    m = _FRONT.match(text)
    if not m:
        return {}, text.strip()
    meta = yaml.safe_load(m.group(1)) or {}
    return (meta if isinstance(meta, dict) else {}), text[m.end() :].strip()


def pack_documents(pack_dir: Path, tenant_id: str, pack_id: str) -> list[KnowledgeDocument]:
    """Every *.md in knowledge/ except README.md. Sorted, so ingest order is stable."""
    folder = pack_dir / "knowledge"
    docs: list[KnowledgeDocument] = []
    for path in sorted(folder.glob("*.md")):
        if path.name.lower() == "readme.md":
            continue
        meta, body = parse_markdown(path.read_text(encoding="utf-8"))
        if not body:
            continue
        docs.append(
            KnowledgeDocument(
                tenant_id=tenant_id,
                pack_id=pack_id,
                source="pack_folder",
                uri=f"pack://{pack_id}/knowledge/{path.name}",
                kind=KnowledgeKind(meta.get("kind", "reference")),
                category=meta.get("category"),
                title=str(meta.get("title") or path.stem.replace("-", " ").title()),
                text=body,
                content_hash=hashlib.sha256(body.encode("utf-8")).hexdigest(),
                is_placeholder=bool(meta.get("is_placeholder", False)),
            )
        )
    return docs


def chunk_text(text: str, max_chars: int = 700) -> list[str]:
    """Paragraph-first chunks of at most ~max_chars; bullet lists stay with their paragraph."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for para in paragraphs:
        while len(para) > max_chars:  # very long paragraph: split on sentence ends
            cut = para.rfind(". ", 0, max_chars)
            cut = cut + 1 if cut > max_chars // 3 else max_chars
            if current:
                chunks.append(current)
                current = ""
            chunks.append(para[:cut].strip())
            para = para[cut:].strip()
        if current and len(current) + len(para) + 2 > max_chars:
            chunks.append(current)
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        chunks.append(current)
    return chunks
