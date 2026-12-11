"""Each set's vocabulary: what its fields are, and the prefix that asks it alone."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

VENDOR = "v"
"""The prefix that asks a level's own column, never a set: ``v:q_value``."""


class FrozenModel(BaseModel):
    """An immutable catalog record that rejects undeclared fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class SetVocabulary(FrozenModel):
    """What one set's fields are; ``prefix`` asks the set alone, as ``c:q_value``."""

    prefix: str
    definition: str
