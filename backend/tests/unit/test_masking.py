"""privacy masking with Presidio and the food retail pack (all names and numbers are fake)."""

import re
from pathlib import Path

import pytest

from app.policy.loader import load_policy_pack
from app.privacy.masking import Masker

FOOD_RETAIL = Path(__file__).resolve().parents[3] / "policy_packs" / "food_retail.yaml"

SEEDED = (
    "Sarah Thompson (NI number AB 12 34 56 C) asked about parental leave. "
    "Email sarah.thompson@brindley.example or call 07700 900123. "
    "Her pay goes to sort code 40-11-62. James Patel approved it, and Sarah Thompson "
    "starts leave in May."
)
SEEDED_VALUES = [
    "Sarah Thompson",
    "AB 12 34 56 C",
    "sarah.thompson@brindley.example",
    "07700 900123",
    "40-11-62",
    "James Patel",
]
NORMAL_TEXT = [
    "Bake 200 loaves before the shop opens at 6am on Monday.",
    "Brindley Bakeries in Birmingham closes early on Christmas Eve.",
    "Allergen labels must list wheat, milk, eggs and sesame.",
    "The oven temperature log is checked every two hours.",
]


@pytest.fixture(scope="module")
def masker() -> Masker:
    """Loading the spaCy model takes a few seconds, so share one masker."""
    return Masker(load_policy_pack(FOOD_RETAIL))


def test_seeded_pii_is_removed(masker: Masker) -> None:
    masked = masker.mask(SEEDED).text
    for value in SEEDED_VALUES:
        assert value not in masked, f"{value!r} leaked"


def test_each_kind_of_pii_gets_a_typed_placeholder(masker: Masker) -> None:
    masked = masker.mask(SEEDED).text
    assert "<UK_NI_NUMBER_1>" in masked
    assert "<EMAIL_ADDRESS_1>" in masked
    assert "<UK_SORT_CODE_1>" in masked
    assert re.search(r"<(UK_)?PHONE_NUMBER_1>", masked)


def test_the_same_person_gets_the_same_placeholder(masker: Masker) -> None:
    masked = masker.mask(SEEDED).text
    assert masked.startswith("<PERSON_1> ")
    assert masked.count("<PERSON_1>") == 2
    assert "<PERSON_2> approved it" in masked


def test_replacements_record_what_was_masked(masker: Masker) -> None:
    replacements = {r.original: r for r in masker.mask(SEEDED).replacements}
    assert replacements["Sarah Thompson"].placeholder == "<PERSON_1>"
    assert replacements["Sarah Thompson"].entity_type == "PERSON"
    assert replacements["40-11-62"].placeholder == "<UK_SORT_CODE_1>"
    assert len(replacements) == len(SEEDED_VALUES)


@pytest.mark.parametrize("text", NORMAL_TEXT)
def test_normal_text_is_untouched(masker: Masker, text: str) -> None:
    result = masker.mask(text)
    assert result.text == text
    assert result.replacements == []


@pytest.mark.parametrize(
    "value",
    [
        "0121 496 0123",
        "+44 7700 900123",
        "GB33BUKB20201555555555",
        "4111 1111 1111 1111",
        "ops@bakery.local",
        "s.thompson@brindley.co.uk",
    ],
    ids=["birmingham-landline", "international-mobile", "iban", "card", "internal-email", "email"],
)
def test_other_pack_identifiers_are_masked(masker: Masker, value: str) -> None:
    masked = masker.mask(f"Details on file: {value}.").text
    assert value not in masked
    assert re.fullmatch(r"Details on file: <[A-Z_]+_1>\.", masked)


def test_placeholders_stay_consistent_across_chunks(masker: Masker) -> None:
    placeholders: dict[tuple[str, str], str] = {}
    first = masker.mask("Sarah Thompson booked leave.", placeholders)
    second = masker.mask("James Patel covers for Sarah Thompson.", placeholders)
    assert first.text == "<PERSON_1> booked leave."
    assert second.text == "<PERSON_2> covers for <PERSON_1>."


def test_each_call_starts_numbering_afresh_without_a_shared_map(masker: Masker) -> None:
    masker.mask("Sarah Thompson booked leave.")
    assert masker.mask("James Patel booked leave.").text == "<PERSON_1> booked leave."


def test_empty_text_stays_empty(masker: Masker) -> None:
    assert masker.mask("").text == ""


def test_only_the_packs_entities_are_masked() -> None:
    pack = load_policy_pack(FOOD_RETAIL)
    no_people = pack.model_copy(
        update={"sensitive_data": pack.sensitive_data.model_copy(update={"entities": []})}
    )
    masked = Masker(no_people).mask("Sarah Thompson, sort code 40-11-62.").text
    assert masked == "Sarah Thompson, sort code <UK_SORT_CODE_1>."
