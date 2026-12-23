"""B28: keep UTF-8 goal and document aliases readable in SDK history."""
import asyncio
import json
import os
from time import perf_counter
from uuid import uuid4
from .jiuwen import Runner,planner_tool,clean_investigation_message
from .meter import settings,before,record,settle


async def react_review(audit,planner=True):
    from openjiuwen.core.single_agent import AgentCard, ReActAgent, ReActAgentConfig
    from openjiuwen.core.foundation.llm import AssistantMessage
    stats=audit.model_stats
    start=perf_counter()

    class ModelAgent(ReActAgent):
        async def _call_model(self,*args,**kwargs):
            if not audit.choices():
                return AssistantMessage(content="Investigation stopped.")
            if stats["requests"] and not stats.get("usage_complete"):
                raise ValueError("Missing usage")
            stats["phase"]=audit.safe()["next_tool"]
            before(stats)
            t=perf_counter()
            try:
                msg=await super()._call_model(*args,**kwargs)
            except (Exception,asyncio.CancelledError) as error:
                record(stats,error,(perf_counter()-t)*1000)
                raise
            record(stats,msg,(perf_counter()-t)*1000)
            if len(msg.tool_calls or [])>1:
                audit.step("submit",{})
                raise ValueError("multiple_actions")
            return clean_investigation_message(msg,audit)

    agent=None
    try:
        key,base,model=(os.environ["BENCHTRUST_"+name] for name in ("API_KEY","API_BASE","MODEL"))
        limits=settings()
        stats.update(limits=limits,policy="adaptive",model=model[:100],temperature=0.0)
        if limits["session_limit"] and not limits["rates"]:
            raise ValueError("Missing price")
        config=(ReActAgentConfig().configure_model_client("OpenAI",key,base,model,verify_ssl=True)
                .configure_max_iterations(7).configure_parallel_tool_calls(False)
                .configure_prompt_template([{"role":"system","content":audit.prompt}]))
        config.model_config_obj.max_tokens=limits["max_tokens"]
        config.model_config_obj.temperature=0.0
        if limits["thinking"]!="default":
            config.model_config_obj.extra_body={"thinking":{"type":limits["thinking"]}}
        config.on_max_iterations="return_observations"
        config.model_client_config.use_shared_llm_http_client=False
        config.model_client_config.timeout=12
        config.model_client_config.stream_first_chunk_timeout=10
        agent=ModelAgent(card=AgentCard(id=uuid4().hex,name="BenchTrust decision reviewer"))
        agent.configure(config)
        for name in audit.descriptions:
            tool=planner_tool(audit,name)
            agent.ability_manager.add_ability(tool.card,tool)
        sid=uuid4().hex
        await asyncio.wait_for(Runner.run_agent(agent=agent,inputs={
            "query":json.dumps(audit.safe(),ensure_ascii=False),"conversation_id":sid},session=sid),timeout=28)
    except Exception as error:
        stats["failure"]=type(error).__name__
    finally:
        settle(stats)
        stats["ms"]=round(1000*(perf_counter()-start),2)
        if agent is not None:
            await agent.aclose()

