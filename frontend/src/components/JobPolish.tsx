import { useState } from "react";
import { polishJobWorkflow } from "../api";

export default function JobPolish({ runId }: { runId: string }) {
  const [state, setState] = useState<Awaited<ReturnType<typeof polishJobWorkflow>>>();
  const [evidence, setEvidence] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function advance(action: Parameters<typeof polishJobWorkflow>[1] = {}) {
    setBusy(true);
    setError("");
    try {
      setState(await polishJobWorkflow(runId, action));
    } catch (err) {
      setError(err instanceof Error ? err.message : "打磨失败");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-16">
      {!state && <button className="pill solid" disabled={busy} onClick={() => void advance()}>按 JD 打磨</button>}
      {state?.stage === "evidence" && (
        <fieldset disabled={busy}>
          <legend>规划 · 待补证的岗位要求</legend>
          <ul>{state.plan.map((gap, index) => <li key={index}>{gap}</li>)}</ul>
          <label className="field">
            <span>补充真实项目经历</span>
            <textarea value={evidence} maxLength={4000} onChange={(event) => setEvidence(event.target.value)} />
          </label>
          <button className="pill solid" onClick={() => void advance({ evidence: evidence.trim() })} disabled={!evidence.trim()}>确认补充</button>
          <button className="pill" onClick={() => void advance({ evidence: "" })}>跳过补充</button>
        </fieldset>
      )}
      {state?.draft && (
        <>
          <h3 className="h3">打磨稿与证据</h3>
          <p>{state.draft.content?.summary}</p>
          {state.draft.content?.experiences.map((item, index) => (
            <div key={index}>
              <h4>{item.heading}</h4>
              <ul>{item.bullets.map((bullet, i) => <li key={i}>{bullet.text} · {bullet.sources.join("、")}</li>)}</ul>
            </div>
          ))}
          <details><summary>查看引用原文</summary>{state.draft.sources.map((source) => <p key={source.id}>{source.id} · {source.text}</p>)}</details>
          {state.draft.notes.map((note, index) => <p key={index}>{note}</p>)}
        </>
      )}
      {state?.stage === "review" && (
        <>
          <button className="pill solid" disabled={busy} onClick={() => void advance({ accept: true })}>确认打磨稿</button>
          <button className="pill" disabled={busy} onClick={() => void advance({ accept: false })}>结束打磨</button>
        </>
      )}
      {state?.stage === "done" && <p>{state.accepted ? "打磨稿已确认" : "打磨已结束"}</p>}
      {busy && <p role="status">处理中…</p>}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
