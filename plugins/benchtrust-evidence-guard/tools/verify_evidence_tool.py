"""Native openJiuwen tools. File access is an explicit host capability."""

import asyncio
import os
from collections.abc import AsyncIterator

from openjiuwen.core.foundation.tool import Tool, ToolCard

from .engine import check


async def _run(operation: str, inputs: dict) -> dict:
    payload = (
        inputs["payload"]
        if type(inputs) is dict and set(inputs) == {"payload"}
        else None
    )
    return await asyncio.to_thread(
        check, operation, payload, os.getenv("EVIDENCE_GUARD_ROOT")
    )


class VerifyEvidenceTool(Tool):
    """Check cited fields or file digests against independent references."""

    def __init__(self) -> None:
        super().__init__(
            ToolCard(
                id="verify_evidence",
                name="verify_evidence",
                description="核对引用、结构化字段和文件 SHA-256，不能证明事实真实。 Check cited fields or file digests against independent references.",
                input_params={
                    "type": "object",
                    "properties": {
                        "payload": {
                            "type": "object",
                            "description": 'Check cited fields or file digests against independent references. Example {"evidence":[{"id":"A","fields":{"lot":2}}],"refs":[{"id":"A","fields":{"lot":2}}]}',
                        }
                    },
                    "required": ["payload"],
                    "additionalProperties": False,
                },
            )
        )

    async def invoke(self, inputs: dict, **kwargs: object) -> dict:
        """Return one bounded receipt."""
        return await _run("verify_evidence", inputs)

    async def stream(self, inputs: dict, **kwargs: object) -> AsyncIterator[dict]:
        """Stream one complete receipt."""
        yield await self.invoke(inputs, **kwargs)
