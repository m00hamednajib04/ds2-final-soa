"""Common contract for TuniSkill skills: typed (pydantic) input → typed output."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class SkillError(RuntimeError):
    """A skill could not complete; the message is safe to show to callers."""


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Skill[In: BaseModel, Out: BaseModel](ABC):
    name: ClassVar[str]
    version: ClassVar[str] = "1.0.0"
    description: ClassVar[str]
    input_model: ClassVar[type[BaseModel]]
    output_model: ClassVar[type[BaseModel]]

    def run(self, payload: In | dict) -> Out:
        data = (
            payload if isinstance(payload, BaseModel) else self.input_model.model_validate(payload)
        )
        result = self.execute(data)
        return self.output_model.model_validate(result)

    @abstractmethod
    def execute(self, data: In) -> Out | dict: ...
