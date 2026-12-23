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


class RecalculateMetricsTool(Tool):
    """Use truth/predictions rows with id and label/prediction, or part/total or before/after."""

    def __init__(self) -> None:
        super().__init__(
            ToolCard(
                id="recalculate_metrics",
                name="recalculate_metrics",
                description="独立复算准确率、精确率、召回率、F1、宏 F1、比例及增幅。 Use truth/predictions rows with id and label/prediction, or part/total or before/after.",
                input_params={
                    "type": "object",
                    "properties": {
                        "payload": {
                            "type": "object",
                            "description": 'Use truth/predictions rows with id and label/prediction, or part/total or before/after. Example {"data":{"before":0.64,"after":0.8},"expected":{"relative_percent":25}}',
                        }
                    },
                    "required": ["payload"],
                    "additionalProperties": False,
                },
            )
        )

    async def invoke(self, inputs: dict, **kwargs: object) -> dict:
        """Return one bounded receipt."""
        return await _run("recalculate_metrics", inputs)

    async def stream(self, inputs: dict, **kwargs: object) -> AsyncIterator[dict]:
        """Stream one complete receipt."""
        yield await self.invoke(inputs, **kwargs)
