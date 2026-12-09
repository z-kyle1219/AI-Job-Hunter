import { useState } from "react";
import { extractJobScreenshot, getToken, type ScreenshotJD } from "../api";
import LoginModal from "./LoginModal";

const FIELDS = {
  title: "岗位名称",
  company: "公司",
  location: "地点",
  description: "岗位职责",
  requirements: "任职要求",
} satisfies Record<keyof ScreenshotJD, string>;

export default function JobScreenshot() {
  const [file, setFile] = useState<File | null>(null);
  const [draft, setDraft] = useState<ScreenshotJD | null>(null);
  const [busy, setBusy] = useState(false);
  const [login, setLogin] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  async function extract() {
    if (!file) return;
    if (!getToken()) {
      setLogin(true);
      return;
    }
    setBusy(true);
    setError("");
    setDraft(null);
    setCopied(false);
    try {
      if (file.size > 5 * 1024 * 1024) throw new Error("截图不能超过 5 MB");
      setDraft(await extractJobScreenshot(file));
    } catch (err) {
      setError(err instanceof Error ? err.message : "识别失败，请重新上传。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="mt-16">
      <summary>上传 JD 截图</summary>
      <label className="field">
        <span>岗位截图（PNG、JPEG 或 WebP，最多 5 MB）</span>
        <input type="file" accept="image/png,image/jpeg,image/webp" disabled={busy}
          onChange={(event) => {
            setFile(event.target.files?.[0] ?? null);
            setDraft(null);
            setError("");
            setCopied(false);
          }} />
      </label>
      <button className="pill solid mt-8" type="button" disabled={!file || busy} onClick={() => void extract()}>
        {busy ? "识别中…" : "提取 JD"}
      </button>
      {draft && (
        <section className="mt-16">
          <h2 className="h3">核对提取结果</h2>
          {(Object.keys(FIELDS) as (keyof ScreenshotJD)[]).map((field) => {
            const props = {
              value: draft[field],
              onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
                setDraft({ ...draft, [field]: event.target.value });
                setCopied(false);
              },
            };
            return (
              <label className="field" key={field}>
                <span>{FIELDS[field]}</span>
                {field === "description" || field === "requirements" ? <textarea rows={5} {...props} /> : <input {...props} />}
              </label>
            );
          })}
          <button className="pill mt-8" type="button" onClick={async () => {
            try {
              const text = (Object.keys(FIELDS) as (keyof ScreenshotJD)[])
                .filter((field) => draft[field].trim())
                .map((field) => [FIELDS[field], draft[field]].join("\n"))
                .join("\n\n");
              await navigator.clipboard.writeText(text);
              setError("");
              setCopied(true);
            } catch {
              setError("复制失败，请手动选择文本。");
            }
          }}>
            {copied ? "已复制" : "复制 JD"}
          </button>
        </section>
      )}
      {error && <p className="small warn mt-8" role="alert">{error}</p>}
      <LoginModal open={login} onClose={() => setLogin(false)} onNext={() => setLogin(false)} />
    </details>
  );
}
