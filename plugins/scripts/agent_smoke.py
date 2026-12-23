"""Exercise real DeepAgent.invoke and six real tools with an offline scripted LLM."""

import ast
import asyncio
import json
import sys
import tempfile
from pathlib import Path

from openjiuwen.core.foundation.llm import AssistantMessage, ToolCall
from openjiuwen.core.runner import Runner
from openjiuwen.core.session.agent import create_agent_session
from openjiuwen.core.single_agent.schema.agent_card import AgentCard
from openjiuwen.core.sys_operation import (
    LocalWorkConfig,
    OperationMode,
    SysOperationCard,
)
from openjiuwen.harness.deep_agent import DeepAgent
from openjiuwen.harness.schema.config import DeepAgentConfig
from openjiuwen.harness.workspace.workspace import Workspace


class ScriptedModel:
    """Only tool selection is scripted. Assertions read messages returned by ReAct."""

    def __init__(self, cases: list) -> None:
        self.cases = cases
        self.turns = 0
        self.receipts = []

    async def invoke(
        self, messages: list, tools: list, **kwargs: object
    ) -> AssistantMessage:
        """Submit all six tools in one turn, then inspect every actual observation."""
        self.turns += 1
        if self.turns == 1:
            available = {tool.name for tool in tools}
            assert {case["operation"] for case in self.cases} <= available, available
            calls = [
                ToolCall(
                    id=f"guard_{i}",
                    name=case["operation"],
                    type="function",
                    arguments=json.dumps(
                        {"payload": case["input"]}, ensure_ascii=False
                    ),
                )
                for i, case in enumerate(self.cases)
            ]
            return AssistantMessage(content="", tool_calls=calls)
        assert self.turns == 2
        answers = {
            m.tool_call_id: m.content
            for m in messages
            if getattr(m, "tool_call_id", None)
        }
        for i, case in enumerate(self.cases):
            msg = answers[f"guard_{i}"]
            # This SDK renders ToolMessage.content using str(dict) in 0.1.22.
            parsed = msg
            if isinstance(msg, str):
                try:
                    parsed = json.loads(msg)
                except json.JSONDecodeError:
                    parsed = ast.literal_eval(msg)
            assert parsed["status"] == case["expected"], (case["operation"], parsed)
            if case["operation"] == "evaluate_claim":
                assert (
                    parsed["decision"] == "block"
                    and parsed["computed_value"]["percentage_points"] == 16
                )
            self.receipts.append(
                [case["operation"], parsed["status"], parsed["decision"]]
            )
        return AssistantMessage(content="OFFLINE_CHECK_COMPLETE")


async def exercise(package: Path, cases: list) -> dict:
    """Load, dispatch via Agent and unload from a temporary workspace."""
    with tempfile.TemporaryDirectory(prefix="guard-agent-") as folder:
        op_id = "evidence-guard-local"
        Runner.resource_mgr.add_sys_operation(
            SysOperationCard(
                id=op_id,
                mode=OperationMode.LOCAL,
                work_config=LocalWorkConfig(work_dir=folder),
            )
        )
        agent = DeepAgent(
            AgentCard(
                id="guard-check", name="guard-check", description="Offline integration"
            )
        )
        try:
            agent.configure(
                DeepAgentConfig(
                    workspace=Workspace(root_path=str(Path(folder) / "workspace")),
                    sys_operation=Runner.resource_mgr.get_sys_operation(op_id),
                    language="cn",
                    auto_create_workspace=True,
                    enable_task_loop=False,
                    enable_skill_discovery=False,
                )
            )
            await agent.ensure_initialized()
            record = await agent.load_plugin(str(package.resolve()))
            assert len(record.refs) == 6
            session = create_agent_session(
                session_id="guard-direct",
                card=agent.card,
                close_stream_on_post_run=False,
            )
            await session.pre_run(inputs={"query": "direct invocation"})
            try:
                direct = {}
                for ref in record.refs:
                    tool = Runner.resource_mgr.get_tool(ref.identity, session=session)
                    direct[tool.card.name] = tool
                for case in cases:
                    tool = direct[case["operation"]]
                    payload = {"payload": case["input"]}
                    receipt = await tool.invoke(payload, session=session)
                    streamed = [r async for r in tool.stream(payload, session=session)]
                    assert receipt["status"] == case["expected"] and streamed == [
                        receipt
                    ]
            finally:
                await session.post_run()
            fake = ScriptedModel(cases)
            agent.react_agent.set_llm(fake)
            result = await agent.invoke(
                {"query": "核对这组脱敏测试数据，保留六项工具回执。"}
            )
            assert (
                "OFFLINE_CHECK_COMPLETE" in str(result) and len(fake.receipts) == 6
            ), str(result)[:260]
            unloaded = await agent.unload_extension(record)
            assert len(unloaded) == 6
            return {
                "host": "DeepAgent.invoke",
                "model": "scripted_offline",
                "real_model_calls": 0,
                "direct_and_stream_equal": len(direct),
                "model_turns": fake.turns,
                "tools": fake.receipts,
                "unloaded": len(unloaded),
            }
        finally:
            Runner.resource_mgr.remove_sys_operation(op_id)
            if hasattr(agent, "shutdown"):
                await agent.shutdown()


if __name__ == "__main__":
    base = Path(__file__).resolve().parents[1]
    rows = json.loads(
        (base / "examples" / "agent_cases.json").read_text(encoding="utf-8")
    )
    output = asyncio.run(exercise(Path(sys.argv[1]), rows))
    print("GUARD_RESULT", json.dumps(output))
