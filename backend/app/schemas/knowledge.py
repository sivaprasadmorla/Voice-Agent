from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints

Topic = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]


class CallFollowUp(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic: Topic
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=140)]


class CallAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Literal["en", "te"]
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=600)]
    aliases: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]] = Field(default_factory=list, max_length=20)
    source_url: HttpUrl | None = None
    topic: Topic | None = None
    follow_up: CallFollowUp | None = None
    required_values: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]] = Field(default_factory=list, max_length=12)


class CallAnswers(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: list[CallAnswer] = Field(max_length=300)
