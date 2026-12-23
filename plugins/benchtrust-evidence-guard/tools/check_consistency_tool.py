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


class CheckConsistencyTool(Tool):
    """Check agreement and conditions. Operators are eq, ge, le, gt and lt."""

    def __init__(self) -> None:
        super().__init__(
            ToolCard(
                id="check_consistency",
                name="check_consistency",
                description="检查同口径的字段冲突、适用范围和交付门槛。 Check agreement and conditions. Operators are eq, ge, le, gt and lt.",
                input_params={
                    "type": "object",
                    "properties": {
                        "payload": {
                            "type": "object",
                            "description": 'Check agreement and conditions. Operators are eq, ge, le, gt and lt. Example {"evidence":[{"id":"Q","fields":{"n":12}}],"conditions":[{"id":"Q","field":"n","op":"ge","value":10}]}',
                        }
                    },
                    "required": ["payload"],
                    "additionalProperties": False,
                },
            )
        )

    async def invoke(self, inputs: dict, **kwargs: object) -> dict:
        """Return one bounded receipt."""
        return await _run("check_consistency", inputs)

    async def stream(self, inputs: dict, **kwargs: object) -> AsyncIterator[dict]:
        """Stream one complete receipt."""
        yield await self.invoke(inputs, **kwargs)
