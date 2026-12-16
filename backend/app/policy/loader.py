"""Load and validate a policy pack YAML file."""

from pathlib import Path

import yaml
from pydantic import ValidationError

from app.policy.schema import PolicyPack


class PolicyPackError(Exception):
    """A policy pack could not be read or is invalid; the message says where and why."""


def _describe(errors: ValidationError) -> str:
    lines = []
    for error in errors.errors():
        location = ".".join(str(part) for part in error["loc"]) or "(top level)"
        message = error["msg"].removeprefix("Value error, ")
        lines.append(f"  - {location}: {message}")
    return "\n".join(lines)


def load_policy_pack(path: Path) -> PolicyPack:
    """Read `path` with yaml.safe_load and validate it; raise PolicyPackError on any problem."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PolicyPackError(f"{path}: cannot read policy pack ({exc.strerror})") from None

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark is not None else ""
        raise PolicyPackError(f"{path}: invalid YAML{where}") from None

    if not isinstance(data, dict):
        raise PolicyPackError(f"{path}: a policy pack must be a YAML mapping of sections")

    try:
        return PolicyPack.model_validate(data)
    except ValidationError as exc:
        raise PolicyPackError(f"{path}: invalid policy pack:\n{_describe(exc)}") from None
