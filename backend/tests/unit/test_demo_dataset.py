"""The demo dataset, its seeded PII list and the evaluation ground truth agree."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from app.ingest.docx_build import DOCX_SOURCE_DIR
from app.ingest.loaders import SUPPORTED_TYPES
from app.policy.loader import load_policy_pack

BACKEND = Path(__file__).resolve().parents[2]
REPO = BACKEND.parent
DATASET = REPO / "data" / "demo" / "brindley"
GROUND_TRUTH = BACKEND / "eval" / "ground_truth.yaml"
PACK = REPO / "policy_packs" / "food_retail.yaml"


def _yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _source_texts() -> dict[str, str]:
    """Ingested file name -> source text, with docx_src/*.md named as their .docx."""
    texts = {
        path.name: path.read_text(encoding="utf-8")
        for path in DATASET.iterdir()
        if path.is_file() and path.suffix.removeprefix(".") in SUPPORTED_TYPES
    }
    for path in (DATASET / DOCX_SOURCE_DIR).glob("*.md"):
        texts[f"{path.stem}.docx"] = path.read_text(encoding="utf-8")
    return texts


def test_dataset_has_about_25_documents_including_docx() -> None:
    names = _source_texts()
    assert len(names) == 25
    assert sum(name.endswith(".docx") for name in names) == 3


def test_ground_truth_covers_exactly_the_dataset() -> None:
    assert set(_yaml(GROUND_TRUTH)["documents"]) == set(_source_texts())


def test_ground_truth_labels_exist_in_the_policy_pack() -> None:
    pack = load_policy_pack(PACK)
    doc_types = {doc_type.id for doc_type in pack.document_types}
    roles = {role.id for role in pack.roles}
    for name, label in _yaml(GROUND_TRUTH)["documents"].items():
        assert label["doc_type"] in doc_types, name
        assert label["sensitivity"] in pack.sensitivity_levels, name
        assert label["allowed_roles"], name
        assert set(label["allowed_roles"]) <= roles, name


@pytest.mark.parametrize(
    "value", [v for values in _yaml(DATASET / "seeded_pii.yaml").values() for v in values]
)
def test_every_seeded_value_is_used_in_the_dataset(value: str) -> None:
    assert any(value in text for text in _source_texts().values())


def test_app_code_never_reads_the_ground_truth() -> None:
    for path in (BACKEND / "app").rglob("*.py"):
        assert "ground_truth" not in path.read_text(encoding="utf-8"), path
