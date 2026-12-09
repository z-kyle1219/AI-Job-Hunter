import { useState, type FormEvent } from "react";
import { confirmProfile, draftFromMaterials, type ResumeDraft } from "../api";
import LoginModal from "../components/LoginModal";
import Top from "../components/Top";
import { useProfile } from "../store";
import type { Route } from "../App";

export default function NewResume({ go, updating }: { go: (route: Route) => void; updating: boolean }) {
  const { profile, patch, user } = useProfile();
  const [login, setLogin] = useState(false);
  const [experience, setExperience] = useState(profile.stories);
  const repositories = profile.projects
    .filter((item) => item.source === "github" && /^[\w-]+\/[\w.-]+$/.test(item.name))
    .sort((a, b) => Number(b.isMain) - Number(a.isMain));
  const [excluded, setExcluded] = useState<string[]>([]);
  const selectedRepos = repositories.filter((item) => !excluded.includes(item.id));
  const sourceResumeId = updating ? profile.resumeId ?? undefined : undefined;
  const [github, setGithub] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [draft, setDraft] = useState<ResumeDraft | null>(profile.pendingResumeReview ?? null);
  const [summary, setSummary] = useState(draft?.summary || draft?.headline || "");
  const [skills, setSkills] = useState(draft?.skills.join("\n") ?? "");
  const [experiences, setExperiences] = useState(draft ? experienceLines(draft) : "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function addFiles(selection: FileList | null, folder = false) {
    if (!selection) return;
    const added = Array.from(selection).filter((file) => /\.(md|txt)$/i.test(file.name));
    if (!added.length || (!folder && added.length !== selection.length)) {
      setError("请选择 .md 或 .txt 文件。");
      return;
    }
    const next = [...files, ...added];
    if (next.length > 8 || next.some((file) => file.size > 64000)) {
      setError("最多选择 8 份文件，每份最多 64 KB。");
      return;
    }
    setFiles(next);
    setError("");
  }

  async function generate(event: FormEvent) {
    event.preventDefault();
    if (!user?.id) {
      setLogin(true);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const materials = await Promise.all(files.map(async (file) => ({
        name: file.webkitRelativePath || file.name,
        text: await file.text(),
      })));
      if (materials.some((file) => file.text.length > 16000)) {
        throw new Error("每份文件最多 16000 个字符。");
      }
      const result = await draftFromMaterials({
        experience,
        github_url: github,
        github_urls: selectedRepos.map((item) => `https://github.com/${item.name}`),
        source_resume_id: sourceResumeId,
        files: materials,
      });
      if (result.degraded || !result.resumeId) {
        throw new Error(result.notes.join(" · ") || "草稿未通过校验，请补充材料后重试。");
      }
      setDraft(result);
      setSummary(result.summary || result.headline);
      setSkills(result.skills.join("\n"));
      setExperiences(experienceLines(result));
      patch({ draftResumeId: result.resumeId, draftVersion: result.version, pendingResumeReview: result });
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成失败，请重试。");
    } finally {
      setBusy(false);
    }
  }

  async function saveReview() {
    if (!draft?.resumeId || !user?.id) return;
    setBusy(true);
    setError("");
    try {
      const lines = (value: string) => value.split("\n").map((line) => line.trim()).filter(Boolean);
      const reviewed = {
        summary: summary.trim(),
        skills: lines(skills),
        experiences: lines(experiences),
        resumeId: draft.resumeId,
        recommendedRoles: [],
        missingInformation: [],
        evidence: draft.citedChunks.map((chunk) => chunk.id),
      };
      const confirmed = await confirmProfile({ ...profile, ...reviewed, backendUserId: user.id }, reviewed);
      patch({ ...reviewed, backendProfileId: confirmed.id, profileReviewed: true, pendingResumeReview: undefined });
      go("jobs");
    } catch (err) {
      setError(err instanceof Error ? err.message : "画像确认失败，请重试。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="shell" id="main">
      <Top onHome={() => go("home")} back={{ label: "返回简历", onClick: () => go("resume") }} />
      <main className="page">
        <h1 className="h2">{updating ? "更新已有简历" : "生成新简历"}</h1>
        {updating && !sourceResumeId && <p className="small mt-16">请先在档案页上传已有简历。</p>}
        <form className="mt-24" onSubmit={generate}>
          <fieldset disabled={busy}>
            {repositories.length > 0 && (
              <fieldset>
                <legend>档案中的 GitHub 项目</legend>
                {repositories.map((item) => (
                  <label className="row mt-8" key={item.id} style={{ gap: 8 }}>
                    <input type="checkbox" checked={!excluded.includes(item.id)} onChange={(event) => {
                      setExcluded(event.target.checked ? excluded.filter((id) => id !== item.id) : [...excluded, item.id]);
                    }} />
                    {item.name}
                  </label>
                ))}
              </fieldset>
            )}
            <label className="field">
              <span>个人经历与项目分工</span>
              <textarea maxLength={16000} value={experience} onChange={(event) => setExperience(event.target.value)} />
            </label>
            <label className="field">
              <span>GitHub 公开仓库链接</span>
              <input type="url" maxLength={512} value={github} onChange={(event) => setGithub(event.target.value)} />
            </label>
            <label className="field">
              <span>项目文件（.md、.txt）</span>
              <input type="file" accept=".md,.txt" multiple onChange={(event) => {
                addFiles(event.target.files);
                event.target.value = "";
              }} />
            </label>
            <label className="field">
              <span>项目文件夹（读取 .md、.txt）</span>
              <input type="file" multiple ref={(input) => input?.setAttribute("webkitdirectory", "")}
                onChange={(event) => {
                  addFiles(event.target.files, true);
                  event.target.value = "";
                }} />
            </label>
            {files.length > 0 && (
              <ul className="mt-16">
                {files.map((file, index) => (
                  <li key={index}>
                    {file.webkitRelativePath || file.name}{" "}
                    <button type="button" className="linkish" onClick={() => setFiles(files.filter((_, i) => i !== index))}>
                      移除
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <button className="pill solid mt-16" type="submit" disabled={updating ? !sourceResumeId : !experience.trim() && !github.trim() && !files.length && !selectedRepos.length}>
              {busy && !draft ? "生成中…" : updating ? "生成更新稿" : draft ? "生成新版本" : "生成简历"}
            </button>
          </fieldset>
        </form>
        {error && <p className="small warn mt-16" role="alert">{error}</p>}
        {draft && (
          <section className="mt-32">
            <h2 className="h2">简历草稿 · v{draft.version}</h2>
            <h3 className="h3 mt-16">{draft.headline}</h3>
            <p>{draft.summary}</p>
            {draft.experiences.map((item, index) => (
              <div key={index} className="mt-16">
                <h4>{item.heading}</h4>
                <ul>{item.bullets.map((bullet, i) => <li key={i}>{bullet.text}</li>)}</ul>
              </div>
            ))}
            {draft.skills.length > 0 && <p className="mt-16">技能 · {draft.skills.join("、")}</p>}
            {draft.education.map((item, index) => <p key={index}>{item}</p>)}
            {draft.suggestions.map((item, index) => <p key={index} className="small">{item}</p>)}
            <h2 className="h2 mt-32">确认更新求职画像</h2>
            <fieldset disabled={busy}>
              <label className="field"><span>摘要</span><textarea value={summary} onChange={(event) => setSummary(event.target.value)} /></label>
              <label className="field"><span>技能（每行一项）</span><textarea value={skills} onChange={(event) => setSkills(event.target.value)} /></label>
              <label className="field"><span>经历（每行一项）</span><textarea value={experiences} onChange={(event) => setExperiences(event.target.value)} /></label>
              <div className="row wrap mt-16" style={{ gap: 8 }}>
                <button className="pill solid" type="button" disabled={!summary.trim()} onClick={() => void saveReview()}>确认画像并筛选岗位</button>
                <button className="pill" type="button" onClick={() => go("jobs")}>稍后确认，先看岗位</button>
              </div>
            </fieldset>
          </section>
        )}
      </main>
      <LoginModal open={login} onClose={() => setLogin(false)} onNext={() => setLogin(false)} />
    </div>
  );
}

function experienceLines(draft: ResumeDraft) {
  return draft.experiences.map((item) =>
    [item.heading, ...item.bullets.map((bullet) => bullet.text)].join(" | ")
  ).join("\n");
}
