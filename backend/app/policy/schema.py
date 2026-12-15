"""Pydantic schema for a policy pack: one YAML file that configures one business.

Unknown keys are rejected, so a typo fails loudly instead of being ignored, and
every reference (a role, a sensitivity level) must be defined in the same pack.
"""

import re
from collections import Counter
from collections.abc import Iterable
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


def _compiles(value: str) -> str:
    try:
        re.compile(value)
    except re.error as exc:
        raise ValueError(f"invalid regular expression: {exc}") from None
    return value


Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]
EntityName = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]*$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Regex = Annotated[str, AfterValidator(_compiles)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Company(_Strict):
    """The business this pack describes."""

    name: Text
    sector: Identifier


class Role(_Strict):
    """A role users can hold; documents and chunks list the roles allowed to see them."""

    id: Identifier
    description: Text


class DocumentType(_Strict):
    """A kind of document, with the labels suggested for it on upload."""

    id: Identifier
    description: Text
    default_sensitivity: Identifier
    default_roles: list[Identifier] = Field(min_length=1)
    keywords: list[Text] = []


class PiiPattern(_Strict):
    """A sector-specific personal-data pattern for the masking step."""

    entity: EntityName
    regex: Regex
    score: float = Field(gt=0, le=1)
    context: list[Text] = []


class SensitiveData(_Strict):
    """Personal data to mask: built-in detector names plus custom patterns."""

    entities: list[EntityName]
    patterns: list[PiiPattern] = []


def _duplicates(values: Iterable[str]) -> list[str]:
    return [value for value, count in Counter(values).items() if count > 1]


class PolicyPack(_Strict):
    """A complete, cross-checked policy pack."""

    version: Literal[1]
    company: Company
    roles: list[Role] = Field(min_length=1)
    sensitivity_levels: list[Identifier] = Field(min_length=1)
    document_types: list[DocumentType] = Field(min_length=1)
    sensitive_data: SensitiveData

    @model_validator(mode="after")
    def _references_are_defined(self) -> Self:
        errors: list[str] = []
        for kind, values in [
            ("role", [r.id for r in self.roles]),
            ("sensitivity level", self.sensitivity_levels),
            ("document type", [t.id for t in self.document_types]),
            ("pattern entity", [p.entity for p in self.sensitive_data.patterns]),
        ]:
            errors += [f"duplicate {kind} '{value}'" for value in _duplicates(values)]

        roles = {r.id for r in self.roles}
        for doc_type in self.document_types:
            if doc_type.default_sensitivity not in self.sensitivity_levels:
                errors.append(
                    f"document type '{doc_type.id}': unknown sensitivity level"
                    f" '{doc_type.default_sensitivity}'"
                )
            errors += [
                f"document type '{doc_type.id}': unknown role '{role}'"
                for role in doc_type.default_roles
                if role not in roles
            ]
        if errors:
            raise ValueError("; ".join(errors))
        return self
