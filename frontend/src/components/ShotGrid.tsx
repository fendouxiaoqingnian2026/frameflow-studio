import type { Shot } from "../api";

export function ShotGrid(props: {
  shots: Shot[];
  projectId: string;
  frames: string[];
  fileUrl: (rel: string) => string;
}) {
  return (
    <div className="grid">
      {props.shots.map((shot) => {
        const frame = `${shot.id}.png`;
        const hasFrame = props.frames.includes(frame);
        return (
          <article key={shot.id} className="card">
            <header>
              <strong>{shot.id}</strong>
              <span>{fmt(shot.start)}–{fmt(shot.end)}</span>
              <span>{shot.duration.toFixed(1)}s · {shot.frames}f</span>
            </header>
            <div className="thumb">
              {hasFrame ? (
                <img src={props.fileUrl(`frames/${frame}`)} alt={shot.id} />
              ) : (
                <div className="placeholder">待生成首帧</div>
              )}
            </div>
            <dl>
              <dt>景别 / 运镜</dt>
              <dd>{shot.shot_size || "-"} / {shot.camera || "-"}</dd>
              <dt>画面</dt>
              <dd>{shot.scene || shot.prompt}</dd>
              <dt>旁白</dt>
              <dd>{shot.vo || "-"}</dd>
              <dt>转场</dt>
              <dd>{shot.transition_in || "cut"} → {shot.transition_out || "cut"}</dd>
            </dl>
          </article>
        );
      })}
    </div>
  );
}

function fmt(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const m = Math.floor(s / 60);
  return `${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}
