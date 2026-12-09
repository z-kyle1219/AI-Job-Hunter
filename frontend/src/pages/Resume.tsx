import Top from "../components/Top";
import Band from "../components/Band";
import { useProfile } from "../store";
import type { Route } from "../App";

export default function Resume({ go }: { go: (r: Route) => void }) {
  const { profile } = useProfile();
  const hasResume = !!profile.resumeId;

  return (
    <div className="shell" id="main">
      <Top
        onHome={() => go("home")}
        back={{ label: "返回主页", onClick: () => go("home") }}
      />

      <main className="page">
        <div className="eyebrow">A 区 · 简历</div>
        <h1 className="h1 mt-16">简历</h1>
        <p className="lead">先决定：写一份新的，还是改一份已有的。</p>

        <div className="row wrap mt-32" style={{ gap: 16, alignItems: "stretch" }}>
          <section
            className="panel"
            style={{ flex: "1 1 420px", minWidth: 0, display: "flex", flexDirection: "column" }}
          >
            <div className="eyebrow">01 / Create</div>
            <h2 className="h2 mt-8">生成一份新简历</h2>
            <p className="lead">
              用项目文件、GitHub 仓库或你描述的经历生成一版简历。
            </p>
            <button
              className="pill solid panel-cta"
              onClick={() => go("resume-new")}
              type="button"
            >
              开始生成
            </button>
          </section>

          <section className="panel" style={{ flex: "1 1 420px", minWidth: 0, display: "flex", flexDirection: "column" }}>
            <div className="row between wrap" style={{ gap: 8 }}>
              <span className="eyebrow">02 / Revise</span>
              <span className={hasResume ? "tag" : "tag mute"}>
                {hasResume ? "可修改" : "还没有简历"}
              </span>
            </div>
            <h2 className={hasResume ? "h2 mt-8" : "h2 mt-8 muted"}>修改已有简历</h2>
            <p className="lead">
              使用已有简历和你选择的补充材料生成更新稿。
            </p>
            <div className="small mt-16">
              {hasResume ? (
                <>
                  使用：{profile.resume?.name ?? "已保存的简历"}
                  <br />
                  已解析 · 可直接开始
                </>
              ) : (
                <>
                  还没有可修改的简历
                  <br />
                  先去上传一份
                </>
              )}
            </div>
            {hasResume ? (
              <button
                className="pill solid panel-cta"
                onClick={() => go("resume-update")}
                type="button"
              >
                更新已有简历
              </button>
            ) : (
              <button className="pill panel-cta" onClick={() => go("upload")} type="button">
                先去上传一份 →
              </button>
            )}
          </section>
        </div>
      </main>

      <Band step={1} total={4} label="简历 · 第 1 步 · 选择方式" />
    </div>
  );
}
