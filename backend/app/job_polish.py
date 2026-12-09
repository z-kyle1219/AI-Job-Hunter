import json
from typing import TypedDict

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .chunking import blocks_from_text
from .resume_draft import blocks_from_profile, draft_resume


class PolishAction(BaseModel):
    evidence: str | None = Field(default=None, max_length=4000)
    accept: bool | None = None


class PolishState(TypedDict, total=False):
    plan: list[str]
    evidence: str
    draft: dict
    accepted: bool


def build_graph(run, client, checkpointer):
    from langgraph.graph import END, START, StateGraph
    from langgraph.types import interrupt

    def plan(_state):
        result = run.baseline["result"]
        return {"plan": (result["must_gaps"] + result["gaps"])[:3]}

    def collect(state):
        return {"evidence": interrupt({"stage": "evidence", "plan": state["plan"]})}

    def write(state):
        blocks = blocks_from_profile(run.baseline["candidate"])
        blocks.extend(blocks_from_text(state["evidence"], source="用户确认的补充材料"))

        class TargetedWriter:
            def complete_json(self, *, system, user):
                return client.complete_json(
                    system=system.replace("不针对任何岗位", "面向目标岗位").replace(
                        "或任何针对某个 JD 的措辞，那是下一阶段的事", "或未获候选人材料支持的能力"
                    ),
                    user=user + "\n以下 JD 与缺口仅供选择表达重点，不能作为候选人事实或引用：\n"
                    + json.dumps({"jd": run.jd, "gaps": state["plan"]}, ensure_ascii=False),
                )

        result = draft_resume(blocks, TargetedWriter())
        return {"draft": {
            "content": result.content.model_dump() if result.content else None,
            "degraded": result.degraded,
            "notes": result.notes,
            "sources": [{"id": chunk.chunk_id, "text": chunk.text, "source": chunk.source} for chunk in result.cited],
        }}

    def review(state):
        draft = state["draft"]
        if draft["degraded"] or not draft["content"]:
            return {"accepted": False}
        return {"accepted": interrupt({"stage": "review", "draft": draft})}

    graph = StateGraph(PolishState)
    graph.add_node("plan", plan)
    graph.add_node("collect", collect)
    graph.add_node("write", write)
    graph.add_node("review", review)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "collect")
    graph.add_edge("collect", "write")
    graph.add_edge("write", "review")
    graph.add_edge("review", END)
    return graph.compile(checkpointer=checkpointer)


def run_polish(run, client, action: PolishAction):
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        from langgraph.types import Command
    except ImportError as exc:
        raise HTTPException(503, "请先安装 LangGraph 打磨依赖") from exc

    config = {"configurable": {"thread_id": run.id}}
    with SqliteSaver.from_conn_string("job_polish.sqlite3") as saver:
        graph = build_graph(run, client, saver)
        snapshot = graph.get_state(config)
        if not snapshot.values:
            graph.invoke({}, config)
        elif snapshot.interrupts:
            stage = snapshot.interrupts[0].value["stage"]
            value = action.evidence if stage == "evidence" else action.accept
            if value is not None:
                graph.invoke(Command(resume=value), config)
        elif snapshot.next:
            graph.invoke(None, config)
        snapshot = graph.get_state(config)
        return {
            **snapshot.values,
            "stage": snapshot.interrupts[0].value["stage"] if snapshot.interrupts else "done",
        }
