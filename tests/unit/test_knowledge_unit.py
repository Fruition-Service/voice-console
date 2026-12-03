"""Knowledge helpers: front matter, chunking, embedder selection (ADR-024)."""

from pathlib import Path

from pydantic import SecretStr

from voice_orchestrator.knowledge.embed import embedder_from_settings
from voice_orchestrator.knowledge.pack_source import chunk_text, pack_documents, parse_markdown
from voice_orchestrator.settings import Settings

ROOT = Path(__file__).resolve().parents[2]


def test_front_matter_and_pack_documents() -> None:
    meta, body = parse_markdown("---\ntitle: T\nis_placeholder: true\n---\nHello\n")
    assert meta == {"title": "T", "is_placeholder": True} and body == "Hello"
    assert parse_markdown("no front matter") == ({}, "no front matter")
    docs = pack_documents(ROOT / "packs" / "fruition" / "sales", "fruition", "fruition-sales")
    assert [d.title for d in docs] == [
        "Case studies",
        "Company overview",
        "Frequently asked questions",
        "Services",
    ]
    assert all(d.is_placeholder and d.uri.startswith("pack://fruition-sales/") for d in docs)
    assert len({d.content_hash for d in docs}) == 4


def test_chunk_text_bounds() -> None:
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 40 for i in range(10))
    chunks = chunk_text(text, max_chars=500)
    assert all(len(c) <= 500 for c in chunks)
    assert "".join(chunks).count("Paragraph") == 10
    long = "Sentence one is here. " * 100
    assert all(len(c) <= 700 for c in chunk_text(long))


def test_embedder_selection() -> None:
    base = {"app_env": "test", "_env_file": None}
    off, why = embedder_from_settings(Settings(**base))  # type: ignore[arg-type]
    assert off is None and why is not None and "EMBEDDING_API_KEY" in why
    voyage = Settings(  # type: ignore[call-arg]
        **base, embedding_api_key=SecretStr("k"), embedding_model="voyage-4-lite"
    )
    assert embedder_from_settings(voyage)[0] is None
    wrong_dims = Settings(  # type: ignore[call-arg]
        **base, embedding_api_key=SecretStr("k"), embedding_dimensions=1024
    )
    assert embedder_from_settings(wrong_dims)[0] is None
    ok, why = embedder_from_settings(
        Settings(**base, embedding_api_key=SecretStr("k"))  # type: ignore[arg-type]
    )
    assert ok is not None and why is None and ok.model == "text-embedding-3-small"
