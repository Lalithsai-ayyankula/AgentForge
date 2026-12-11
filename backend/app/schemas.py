from typing import Literal

from pydantic import BaseModel, Field


class RepositoryInput(BaseModel):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+$", max_length=120)
    files: list[str] = Field(min_length=1, max_length=30)


class TicketInput(BaseModel):
    repository: str = "demo"
    title: str = Field(min_length=4, max_length=160)
    description: str = Field(min_length=10, max_length=8000)
    issue: int | None = Field(default=None, gt=0)
    max_retries: int = Field(default=3, ge=0, le=3)


class Specification(BaseModel):
    problem: str
    outcome: str
    functional_requirements: list[str]
    nonfunctional_requirements: list[str]
    acceptance_criteria: list[str] = Field(min_length=1)
    constraints: list[str]
    relevant_files: list[str]
    edge_cases: list[str]
    failure_scenarios: list[str]
    verification: list[str]
    ambiguities: list[str]
    risk: Literal["low", "medium", "high"]
    complexity: Literal["small", "medium", "large"]


class Revision(BaseModel):
    feedback: str = Field(default="", max_length=4000)
    specification: Specification | None = None


class Approval(BaseModel):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Plan(BaseModel):
    files: list[str] = Field(min_length=1)
    steps: list[str] = Field(min_length=1)
    dependencies: list[str]
    testing_strategy: str
    regressions: list[str]
    security_implications: list[str]
    scope_boundaries: list[str]


class Analysis(BaseModel):
    summary: str
    relevant_files: list[str]


class Edit(BaseModel):
    path: str
    content: str = Field(max_length=48000)


class Changes(BaseModel):
    summary: str
    edits: list[Edit] = Field(min_length=1, max_length=12)


class Finding(BaseModel):
    severity: Literal["critical", "high", "medium", "low", "informational"]
    path: str
    line: int | None
    explanation: str
    fix: str


class Review(BaseModel):
    summary: str
    findings: list[Finding]


class Correction(BaseModel):
    cause: str
    steps: list[str]
    regression_suggestion: str
