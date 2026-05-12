from enum import Enum

from pydantic import BaseModel, ConfigDict


class ExecutionType(str, Enum):
    SAFE = "safe"
    UNSAFE = "unsafe"


def to_camel(string: str) -> str:
    components = string.split("_")
    return components[0] + "".join(x.title() for x in components[1:])


class ExecuteSnippetRequest(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    job_id: str
    snippet: str
    timeout_ms: int = 30000
    stdin: str | None = None
    execution_type: ExecutionType = ExecutionType.SAFE
    reply_to: str | None = None

    def timeout_seconds(self) -> float:
        return self.timeout_ms / 1000.0


class ExecuteSnippetResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    exit_code: int
    stdout: str
    stderr: str


class SnippetExecResult(BaseModel):
    stdout: str
    stderr: str
    exit_code: int
    timeout: bool = False
