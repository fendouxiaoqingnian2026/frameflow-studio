import type { Provider } from "../api";

const STEPS = [
  { key: "storyboard", label: "文案分镜" },
  { key: "character", label: "角色基准" },
  { key: "images", label: "首帧" },
  { key: "clips", label: "图生视频" },
  { key: "voice", label: "配音" },
  { key: "subtitles", label: "字幕" },
  { key: "render", label: "剪辑合成" },
];

export function StepRail(props: {
  stage: string;
  running: string;
  onRun: (stage: string) => void;
}) {
  const done = stageRank(props.stage);
  return (
    <ol className="rail">
      {STEPS.map((s, i) => {
        const state = i < done ? "done" : i === done ? "current" : "todo";
        return (
          <li key={s.key} className={`rail-item ${state} ${props.running === s.key ? "busy" : ""}`}>
            <button onClick={() => props.onRun(s.key)} disabled={props.running !== ""}>
              <span className="rail-index">{i + 1}</span>
              <span>{s.label}</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

function stageRank(stage: string): number {
  const order = [
    "created",
    "script_ready",
    "storyboard_ready",
    "character_ready",
    "images_ready",
    "clips_ready",
    "voice_ready",
    "rendered",
  ];
  const idx = order.indexOf(stage);
  if (idx < 0) return 0;
  // storyboard→1, character→2 ... render→6
  return Math.max(0, Math.min(6, idx - 1));
}

export function ProviderBadges({ list }: { list: Provider[] }) {
  return (
    <div className="badges">
      {list.map((p) => (
        <span key={p.capability} className={`badge ${p.mode}`} title={p.reason || p.model || ""}>
          {p.capability}: {p.provider}
          {p.mode === "demo" ? " · 演示" : ""}
        </span>
      ))}
    </div>
  );
}
