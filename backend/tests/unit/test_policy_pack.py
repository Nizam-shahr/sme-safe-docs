import copy
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.policy.loader import PolicyPackError, load_policy_pack
from app.policy.schema import PolicyPack

FOOD_RETAIL = Path(__file__).resolve().parents[3] / "policy_packs" / "food_retail.yaml"

VALID: dict[str, Any] = {
    "version": 1,
    "company": {"name": "Test Bakery Ltd", "sector": "food_retail"},
    "roles": [
        {"id": "staff", "description": "Shop staff"},
        {"id": "hr", "description": "People team"},
    ],
    "sensitivity_levels": ["internal", "restricted"],
    "document_types": [
        {
            "id": "hr_policy",
            "description": "HR policies",
            "default_sensitivity": "internal",
            "default_roles": ["staff", "hr"],
            "keywords": ["leave"],
        }
    ],
    "sensitive_data": {
        "entities": ["PERSON"],
        "patterns": [{"entity": "UK_SORT_CODE", "regex": r"\b\d{2}-\d{2}-\d{2}\b", "score": 0.5}],
    },
}


def _write(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "pack.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def _error_for(tmp_path: Path, data: object) -> str:
    with pytest.raises(PolicyPackError) as caught:
        load_policy_pack(_write(tmp_path, data))
    return str(caught.value)


def _pattern(pack: PolicyPack, entity: str) -> re.Pattern[str]:
    regex = next(p.regex for p in pack.sensitive_data.patterns if p.entity == entity)
    return re.compile(regex)


# The shipped pack ------------------------------------------------------------


def test_food_retail_pack_loads() -> None:
    pack = load_policy_pack(FOOD_RETAIL)
    assert pack.company.name == "Brindley Bakeries Ltd"
    assert [r.id for r in pack.roles] == ["staff", "hr", "finance", "management"]


def test_food_retail_keeps_payroll_and_hr_records_restricted() -> None:
    types = {t.id: t for t in load_policy_pack(FOOD_RETAIL).document_types}
    assert types["payroll"].default_sensitivity == "restricted"
    assert "staff" not in types["payroll"].default_roles
    assert "hr" not in types["payroll"].default_roles
    assert set(types["employee_record"].default_roles) == {"hr", "management"}


@pytest.mark.parametrize(
    ("entity", "fake_value"),
    [
        ("UK_NI_NUMBER", "AB 12 34 56 C"),
        ("UK_NI_NUMBER", "AB123456C"),
        ("UK_SORT_CODE", "40-11-62"),
        ("UK_PHONE_NUMBER", "07700 900123"),
        ("UK_PHONE_NUMBER", "+44 7700 900123"),
        ("UK_PHONE_NUMBER", "0121 496 0123"),
    ],
)
def test_food_retail_uk_patterns_match_fake_values(entity: str, fake_value: str) -> None:
    pattern = _pattern(load_policy_pack(FOOD_RETAIL), entity)
    assert pattern.search(f"Contact details: {fake_value}, thanks.")


@pytest.mark.parametrize(
    "text",
    ["Opening hours 07:00 to 17:00", "Order 250 loaves by 12 March 2027", "Room 101"],
)
def test_food_retail_uk_patterns_leave_normal_text_alone(text: str) -> None:
    pack = load_policy_pack(FOOD_RETAIL)
    for p in pack.sensitive_data.patterns:
        assert not re.search(p.regex, text), f"{p.entity} matched {text!r}"


def test_valid_minimal_pack_loads(tmp_path: Path) -> None:
    pack = load_policy_pack(_write(tmp_path, VALID))
    assert pack.document_types[0].default_roles == ["staff", "hr"]


# Invalid packs fail with clear errors ----------------------------------------


def _broken(change: str) -> dict[str, Any]:
    data = copy.deepcopy(VALID)
    match change:
        case "typo_key":
            data["document_types"][0]["default_role"] = ["hr"]
        case "unknown_role":
            data["document_types"][0]["default_roles"] = ["hr", "cashier"]
        case "unknown_sensitivity":
            data["document_types"][0]["default_sensitivity"] = "secret"
        case "duplicate_role":
            data["roles"].append({"id": "hr", "description": "again"})
        case "duplicate_document_type":
            data["document_types"].append(copy.deepcopy(data["document_types"][0]))
        case "bad_regex":
            data["sensitive_data"]["patterns"][0]["regex"] = "([0-9"
        case "bad_identifier":
            data["roles"][0]["id"] = "Shop Staff"
        case "no_roles_for_document_type":
            data["document_types"][0]["default_roles"] = []
        case "wrong_version":
            data["version"] = 2
        case "missing_section":
            del data["sensitivity_levels"]
    return data


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ("typo_key", "document_types.0.default_role"),
        ("unknown_role", "unknown role 'cashier'"),
        ("unknown_sensitivity", "unknown sensitivity level 'secret'"),
        ("duplicate_role", "duplicate role 'hr'"),
        ("duplicate_document_type", "duplicate document type 'hr_policy'"),
        ("bad_regex", "sensitive_data.patterns.0.regex"),
        ("bad_identifier", "roles.0.id"),
        ("no_roles_for_document_type", "document_types.0.default_roles"),
        ("wrong_version", "version"),
        ("missing_section", "sensitivity_levels"),
    ],
)
def test_invalid_pack_fails_with_a_clear_error(tmp_path: Path, change: str, expected: str) -> None:
    message = _error_for(tmp_path, _broken(change))
    assert "pack.yaml" in message
    assert expected in message


def test_malformed_yaml_reports_the_line(tmp_path: Path) -> None:
    path = tmp_path / "pack.yaml"
    path.write_text("version: 1\nroles: [staff\ncompany: x\n", encoding="utf-8")
    with pytest.raises(PolicyPackError, match=r"pack\.yaml.*line \d+"):
        load_policy_pack(path)


@pytest.mark.parametrize("content", ["", "- just\n- a list\n"])
def test_pack_must_be_a_mapping(tmp_path: Path, content: str) -> None:
    path = tmp_path / "pack.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(PolicyPackError, match="must be a YAML mapping"):
        load_policy_pack(path)


def test_missing_file_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(PolicyPackError, match="cannot read"):
        load_policy_pack(tmp_path / "nope.yaml")


def test_yaml_tags_cannot_build_python_objects(tmp_path: Path) -> None:
    path = tmp_path / "pack.yaml"
    path.write_text("!!python/object/apply:os.system ['echo pwned']\n", encoding="utf-8")
    with pytest.raises(PolicyPackError):
        load_policy_pack(path)
