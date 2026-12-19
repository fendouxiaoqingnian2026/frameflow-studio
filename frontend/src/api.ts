export type Provider = {
  capability: string;
  provider: string;
  mode: "real" | "demo";
  reason?: string;
  model?: string;
};

export type Shot = {
  id: string;
  index: number;
  duration: number;
  start: number;
  end: number;
  frames: number;
  prompt: string;
  scene?: string;
  shot_size?: string;
  camera?: string;
  vo?: string;
  subtitle?: string;
  transition_in?: string;
  transition_out?: string;
  character_state?: string;
};

export type Storyboard = {
  schema_version: string;
  project: {
    id: string;
    title: string;
    logline?: string;
    total_duration: number;
    width: number;
    height: number;
    fps: number;
    aspect_ratio: string;
  };
  character: { id: string; name: string; wardrobe?: string; style?: string; lens?: string } | null;
  shots: Shot[];
};

export type Issue = { level: string; shot: string; msg: string };

export type ProjectView = {
  meta: { id: string; title: string; stage: string; providers?: Provider[] };
  storyboard: Storyboard | null;
  issues: Issue[];
  files: { frames: string[]; clips: string[]; voice: string[]; subs: string[]; has_final: boolean };
};

const BASE = import.meta.env.VITE_API_BASE || "";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!resp.ok) {
    const detail = await resp.text();
    throw new Error(`${resp.status} ${detail}`);
  }
  return (await resp.json()) as T;
}

export const api = {
  health: () => req<{ ok: boolean; providers: Provider[] }>("/api/health"),
  projects: () => req<Array<{ id: string; title: string; stage: string }>>("/api/projects"),
  project: (id: string) => req<ProjectView>(`/api/projects/${id}`),
  create: (id: string, title: string) =>
    req(`/api/projects`, { method: "POST", body: JSON.stringify({ id, title }) }),
  storyboard: (id: string, brief: string, total: number, shots: number) =>
    req<{ storyboard: Storyboard; issues: Issue[] }>(`/api/projects/${id}/storyboard`, {
      method: "POST",
      body: JSON.stringify({ brief, total_duration: total, shot_count: shots, overwrite: true }),
    }),
  run: (id: string, stage: string, force = false) =>
    req<Record<string, unknown>>(`/api/projects/${id}/run`, {
      method: "POST",
      body: JSON.stringify({ stage, force }),
    }),
  commands: (id: string) =>
    req<{ ready: boolean; missing: string[]; duration: number; steps: Array<{ name: string; note: string; shell: string }> }>(
      `/api/projects/${id}/render/commands`
    ),
  fileUrl: (id: string, rel: string) => `${BASE}/api/projects/${id}/files/${rel}`,
};
