import { useEffect, useMemo, useState } from "react";
import { api } from "./api";
import type { ProjectView, Provider } from "./api";
import { ProviderBadges, StepRail } from "./components/StepRail";
import { ShotGrid } from "./components/ShotGrid";

const DEFAULT_BRIEF =
  "做一款免费的 AI 视频工具，一句话就能生成一条能播的片子：文案、分镜、角色、视频、配音字幕、剪辑全在一条时间轴上。";

export default function App() {
  const [providers, setProviders] = useState<Provider[]>([]);
  const [projects, setProjects] = useState<Array<{ id: string; title: string; stage: string }>>([]);
  const [pid, setPid] = useState("demo-launch-60s");
  const [view, setView] = useState<ProjectView | null>(null);
  const [brief, setBrief] = useState(DEFAULT_BRIEF);
  const [total, setTotal] = useState(60);
  const [shots, setShots] = useState(8);
  const [running, setRunning] = useState("");
  const [log, setLog] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [commands, setCommands] = useState<Array<{ name: string; note: string; shell: string }>>([]);

  useEffect(() => {
    api.health().then((h) => setProviders(h.providers)).catch((e) => setError(String(e)));
    refreshList();
  }, []);

  useEffect(() => {
    if (pid) load(pid);
  }, [pid]);

  function refreshList() {
    api.projects().then(setProjects).catch(() => undefined);
  }

  function load(id: string) {
    api
      .project(id)
      .then(setView)
      .catch((e) => {
        setView(null);
        setError(String(e));
      });
  }

  async function createProject() {
    setError("");
    try {
      await api.create(pid, pid);
      refreshList();
      load(pid);
      push(`已创建项目 ${pid}`);
    } catch (e) {
      setError(String(e));
    }
  }

  async function makeStoryboard() {
    setRunning("storyboard");
    setError("");
    try {
      const res = await api.storyboard(pid, brief, total, shots);
      push(`分镜完成：${res.storyboard.shots.length} 镜，${sum(res.storyboard.shots.map((s) => s.duration)).toFixed(2)}s`);
      load(pid);
      refreshList();
    } catch (e) {
      setError(String(e));
    } finally {
      setRunning("");
    }
  }

  async function runStage(stage: string) {
    if (stage === "subtitles") {
      try {
        await api.run(pid, "subtitles");
        push("字幕已切好");
        load(pid);
      } catch (e) {
        setError(String(e));
      }
      return;
    }
    setRunning(stage);
    setError("");
    push(`开始 ${stage}`);
    try {
      const res = await api.run(pid, stage, false);
      push(`${stage} 完成 ${JSON.stringify(res).slice(0, 160)}`);
      load(pid);
      if (stage === "render") refreshList();
    } catch (e) {
      setError(String(e));
    } finally {
      setRunning("");
    }
  }

  async function showCommands() {
    try {
      const res = await api.commands(pid);
      setCommands(res.steps);
      push(`渲染计划：${res.ready ? "素材齐了" : `缺 ${res.missing.join(", ")}`}，成片 ${res.duration}s`);
    } catch (e) {
      setError(String(e));
    }
  }

  function push(line: string) {
    setLog((prev) => [`${new Date().toLocaleTimeString()} ${line}`, ...prev].slice(0, 40));
  }

  const shotList = useMemo(() => view?.storyboard?.shots ?? [], [view]);
  const totalDur = useMemo(() => sum(shotList.map((s) => s.duration)), [shotList]);

  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <h1>FrameFlow Studio</h1>
          <span>帧流 · 一句文案，一条能播的片子</span>
        </div>
        <ProviderBadges list={providers.length ? providers : view?.meta.providers ?? []} />
      </header>

      <section className="panel">
        <div className="row">
          <label>
            项目 id
            <input value={pid} onChange={(e) => setPid(e.target.value)} />
          </label>
          <button onClick={createProject}>新建 / 打开</button>
          <select value={pid} onChange={(e) => setPid(e.target.value)}>
            <option value={pid}>{pid}</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>{p.title}（{p.stage}）</option>
            ))}
          </select>
        </div>

        <label className="block">
          产品文案（一句也行）
          <textarea value={brief} rows={3} onChange={(e) => setBrief(e.target.value)} />
        </label>

        <div className="row">
          <label>
            总时长（秒）
            <input type="number" value={total} onChange={(e) => setTotal(Number(e.target.value))} />
          </label>
          <label>
            镜头数
            <input type="number" value={shots} onChange={(e) => setShots(Number(e.target.value))} />
          </label>
          <button className="primary" onClick={makeStoryboard} disabled={running !== ""}>
            {running === "storyboard" ? "拆解中…" : "拆解分镜"}
          </button>
          <button onClick={showCommands}>看 FFmpeg 命令</button>
        </div>
      </section>

      <StepRail stage={view?.meta.stage ?? "created"} running={running} onRun={runStage} />

      {error && <div className="error">{error}</div>}

      <section className="panel">
        <div className="row between">
          <h2>{view?.storyboard?.project.title ?? "还没有分镜"}</h2>
          <span>{shotList.length} 镜 · {totalDur.toFixed(2)}s</span>
        </div>
        {view?.issues?.length ? (
          <ul className="issues">
            {view.issues.map((i, n) => (
              <li key={n} className={i.level}>[{i.level}] {i.shot}：{i.msg}</li>
            ))}
          </ul>
        ) : null}
        {shotList.length > 0 && (
          <ShotGrid
            shots={shotList}
            projectId={pid}
            frames={view?.files.frames ?? []}
            fileUrl={(rel) => api.fileUrl(pid, rel)}
          />
        )}
      </section>

      <div className="cols">
        <section className="panel">
          <h2>成片</h2>
          {view?.files.has_final ? (
            <video controls src={api.fileUrl(pid, "out/final.mp4")} />
          ) : (
            <p className="muted">还没渲染。跑完「剪辑合成」后出现在这里。</p>
          )}
        </section>
        <section className="panel">
          <h2>执行日志</h2>
          <ul className="log">
            {log.map((line, i) => <li key={i}>{line}</li>)}
          </ul>
        </section>
      </div>

      {commands.length > 0 && (
        <section className="panel">
          <h2>渲染计划（可复制去终端跑）</h2>
          {commands.map((c) => (
            <details key={c.name}>
              <summary>{c.name} — {c.note}</summary>
              <pre>{c.shell || "（跳过）"}</pre>
            </details>
          ))}
        </section>
      )}
    </div>
  );
}

function sum(nums: number[]): number {
  return nums.reduce((a, b) => a + b, 0);
}
