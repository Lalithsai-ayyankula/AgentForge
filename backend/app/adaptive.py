import os
import re

from pydantic import BaseModel

ADAPTIVE = "agentforge-adaptive-v1"
SENSITIVE = re.compile(
    r"\b(auth(?:entication|orization)?|permissions?|security|credentials?|"
    r"transactions?|database|migrations?|dependenc(?:y|ies)|sql|commit|rollback)\b", re.IGNORECASE,
)
MODERATE = re.compile(r"\b(concurren\w*|cach(?:e|ing)|serializ\w*|validation|compatibility)\b", re.IGNORECASE)
SENSITIVE_ADDITION = re.compile(
    r"^\+\s*(?:(?:from|import)\s+(?:jwt|sqlite3|sqlalchemy|cryptography)\b|"
    r".*\b(?:verify_password|check_permission|begin_transaction)\s*\()",
    re.MULTILINE,
)


class Decision(BaseModel):
    complexity: str
    risk: str
    workflow: str
    reasons: list[str]
    verification: str = "all configured independent checks"
    estimated_model_calls: int
    minimum_output_tokens: int
    available_tokens: int
    available_estimated_usd: float
    escalation_limit: int = 1
    escalation_rules: tuple[str, ...] = (
        "verification_failure", "scope_violation", "new_security_or_data_integrity_signal",
        "larger_implementation", "confirmed_security_or_correctness_finding",
    )


def discovered_risk(patch):
    if SENSITIVE_ADDITION.search(patch):
        return "new_security_or_data_integrity_signal"
    changed_lines = sum(line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
                        for line in patch.splitlines())
    return "larger_implementation" if changed_lines > 80 else None


def decide(spec, scope, source, coverage, router):
    requirements = " ".join(spec.get("functional_requirements", []) + spec.get("constraints", []))
    text = " ".join([requirements, spec.get("problem", ""), *scope])
    source_text = " ".join(source.values())
    sensitive = bool(SENSITIVE.search(text) or re.search(
        r"\b(?:jwt|sqlalchemy|sqlite3|oauth2|transaction)\b", source_text, re.IGNORECASE,
    ))
    multiple = len(scope) > 1
    high = sensitive or multiple or spec.get("risk") == "high" or spec.get("complexity") == "large"
    moderate = (not coverage or bool(MODERATE.search(text)) or spec.get("risk") == "medium"
                or spec.get("complexity") == "medium")
    reasons = [reason for flag, reason in (
        (sensitive, "security, dependency, or data integrity signals"),
        (multiple, "multiple approved files"),
        (not coverage, "no independent test coverage identified before execution"),
        (moderate and coverage, "moderate implementation or regression signals"),
        (high and not (sensitive or multiple), "high approved risk or complexity"),
    ) if flag]
    return Decision(
        complexity="large" if high else "medium" if moderate else "small",
        risk="high" if high else "medium" if moderate else "low",
        workflow="full" if high else "selective_review" if moderate else "fast",
        reasons=reasons or ["one scoped file, independent checks, no elevated risk signals"],
        estimated_model_calls=3 if high else 2 if moderate else 1,
        minimum_output_tokens=9000 if high else 7000 if moderate else 5000,
        available_tokens=max(0, int(os.getenv("MAX_RUN_TOKENS", "60000")) - getattr(router, "tokens", 0)),
        available_estimated_usd=round(max(
            0, float(os.getenv("MAX_RUN_COST_USD", "1")) - getattr(router, "cost", 0),
        ), 8),
    )
