"""Mask personal data with Presidio before any text is stored or sent to a model.

Each detected value is replaced by a typed, numbered placeholder such as <PERSON_1>.
The same value always gets the same placeholder, within one call and, when a
`placeholders` map is shared, across calls (all chunks of one document, or one
request). The replacements are returned so originals can be stored encrypted (the
PII vault) and shown again only to roles allowed to see them.

Which data counts as personal comes from the policy pack: Presidio's built-in
detectors named in `sensitive_data.entities`, plus the pack's own regex patterns.
"""

from dataclasses import dataclass

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerResult
from presidio_analyzer.nlp_engine import NlpEngineProvider

from app.policy.schema import PolicyPack

SPACY_MODEL = "en_core_web_lg"
LANGUAGE = "en"

# Presidio's own email detector drops addresses whose domain is not a public internet
# domain (e.g. name@company.local or our fictional @brindley.example), and its domain
# check can download the public suffix list. Any address-shaped text is masked instead.
EMAIL_PATTERN = Pattern(
    name="EMAIL_ADDRESS",
    regex=r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\b",
    score=0.9,
)

# (entity type, original value) -> placeholder
PlaceholderMap = dict[tuple[str, str], str]


@dataclass(frozen=True)
class Replacement:
    """One masked value: never log or return `original` to a user without a role check."""

    placeholder: str
    entity_type: str
    original: str


@dataclass(frozen=True)
class MaskedText:
    """Text with personal data replaced, plus what was replaced."""

    text: str
    replacements: list[Replacement]


def _build_analyzer(pack: PolicyPack, model_name: str) -> AnalyzerEngine:
    provider = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": LANGUAGE, "model_name": model_name}],
        }
    )
    analyzer = AnalyzerEngine(nlp_engine=provider.create_engine(), supported_languages=[LANGUAGE])
    analyzer.registry.remove_recognizer("EmailRecognizer")
    analyzer.registry.add_recognizer(
        PatternRecognizer(
            supported_entity="EMAIL_ADDRESS",
            patterns=[EMAIL_PATTERN],
            supported_language=LANGUAGE,
        )
    )
    for pattern in pack.sensitive_data.patterns:
        analyzer.registry.add_recognizer(
            PatternRecognizer(
                supported_entity=pattern.entity,
                patterns=[Pattern(name=pattern.entity, regex=pattern.regex, score=pattern.score)],
                context=list(pattern.context),
                supported_language=LANGUAGE,
            )
        )
    return analyzer


def _non_overlapping(results: list[RecognizerResult]) -> list[RecognizerResult]:
    """Keep the strongest, then longest, detection wherever detections overlap."""
    kept: list[RecognizerResult] = []
    for result in sorted(results, key=lambda r: (-r.score, -(r.end - r.start), r.start)):
        if all(result.end <= k.start or result.start >= k.end for k in kept):
            kept.append(result)
    return sorted(kept, key=lambda r: r.start)


class Masker:
    """Masks text using one policy pack; build once, as loading the model is slow."""

    def __init__(self, pack: PolicyPack, model_name: str = SPACY_MODEL) -> None:
        self._analyzer = _build_analyzer(pack, model_name)
        self._entities = list(pack.sensitive_data.entities) + [
            p.entity for p in pack.sensitive_data.patterns
        ]

    def mask(self, text: str, placeholders: PlaceholderMap | None = None) -> MaskedText:
        """Replace personal data in `text`; pass `placeholders` to keep numbering across calls."""
        if not text or not self._entities:
            return MaskedText(text, [])
        mapping = placeholders if placeholders is not None else {}
        results = self._analyzer.analyze(text=text, language=LANGUAGE, entities=self._entities)

        pieces: list[str] = []
        replacements: dict[str, Replacement] = {}
        cursor = 0
        for result in _non_overlapping(results):
            original = text[result.start : result.end]
            key = (result.entity_type, original)
            if key not in mapping:
                number = 1 + sum(1 for entity, _ in mapping if entity == result.entity_type)
                mapping[key] = f"<{result.entity_type}_{number}>"
            placeholder = mapping[key]
            replacements.setdefault(
                placeholder, Replacement(placeholder, result.entity_type, original)
            )
            pieces += [text[cursor : result.start], placeholder]
            cursor = result.end
        pieces.append(text[cursor:])
        return MaskedText("".join(pieces), list(replacements.values()))
