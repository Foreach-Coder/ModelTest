"""Contracts owned by the abilities module."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GradeResult:
    status: str
    final_answer: object
    grading_reason: str


class Question(Protocol):
    question_id: str
    factory_id: str
    version: str
    title: str
    prompt: str

    def public(self) -> dict: ...
    def grade(self, answer: str) -> GradeResult: ...


class QuestionFactory(Protocol):
    id: str
    name: str
    version: str
    parameters: list[dict]

    def create(self, params: dict) -> Question: ...
    def public(self) -> dict: ...
