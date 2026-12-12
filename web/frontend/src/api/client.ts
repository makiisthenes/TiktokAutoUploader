import axios from "axios";

export const api = axios.create({
  baseURL: "/api",
  // Required by the API on requests that change data (blocks cross-site requests).
  headers: { "Content-Type": "application/json", "X-Requested-With": "autotok" },
});

/** Pull the most useful message out of an axios/FastAPI error. */
export function errorMessage(e: any): string {
  const detail = e?.response?.data?.detail;
  if (Array.isArray(detail)) return detail.map((d: any) => d.msg ?? String(d)).join("; ");
  return detail ?? e?.message ?? String(e);
}

export interface Account {
  id: number;
  username: string;
  display_name: string | null;
  cookie_path: string;
  has_valid_session: boolean;
  proxy: string | null; // masked, e.g. http://user:****@host:port
  created_at: string;
  updated_at: string;
  last_used_at: string | null;
}

export interface Schedule {
  id: number;
  account_id: number;
  source_type: "local" | "youtube";
  source_ref: string;
  title: string;
  options_json: string;
  scheduled_for: string;
  status: "pending" | "running" | "succeeded" | "failed" | "cancelled";
  result_text: string | null;
  /** The last attempt may have posted the video: check TikTok before retrying. */
  publish_uncertain: boolean;
  attempts: number;
  heartbeat_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface VideoFile {
  name: string;
  size_bytes: number;
  modified_at: string;
}

export interface UploadResult {
  ok: boolean;
  message: string;
  video_id: string | null;
}

export interface ProxyTestResult {
  ok: boolean;
  proxy: string | null;
  ip: string | null;
  error: string | null;
}

export const Accounts = {
  list: () => api.get<Account[]>("/accounts").then(r => r.data),
  create: (username: string, display_name?: string) =>
    api.post<Account>("/accounts", { username, display_name }).then(r => r.data),
  remove: (id: number) => api.delete(`/accounts/${id}`),
  importFromDisk: () => api.post<Account[]>("/accounts/import-from-disk").then(r => r.data),
  update: (id: number, patch: { display_name?: string; proxy?: string }) =>
    api.patch<Account>(`/accounts/${id}`, patch).then(r => r.data),
  check: (id: number) =>
    api.post<{ valid: boolean }>(`/accounts/${id}/check`).then(r => r.data),
};

/** A proxy provider the login page suggests (autotok/proxy_providers.py). */
export interface ProxyProvider {
  key: string;
  name: string;
  tagline: string;
  signup_url: string;
  proxy_format: string;
  steps: string[];
  sponsor: boolean;
  blurb: string[];
  offer: string;
  promo_code: string;
  /** A bought placement: badged "Sponsored". */
  paid_placement: boolean;
}

export const Proxies = {
  test: (payload: { proxy?: string; account_id?: number }) =>
    api.post<ProxyTestResult>("/proxy/test", payload).then(r => r.data),
  providers: () => api.get<ProxyProvider[]>("/proxy/providers").then(r => r.data),
};

export const Schedules = {
  list: () => api.get<Schedule[]>("/schedules").then(r => r.data),
  create: (payload: unknown) => api.post<Schedule>("/schedules", payload).then(r => r.data),
  cancel: (id: number) =>
    api.patch<Schedule>(`/schedules/${id}`, { status: "cancelled" }).then(r => r.data),
  remove: (id: number) => api.delete(`/schedules/${id}`),
  retry: (id: number, confirmUncertain = false) =>
    api
      .patch<Schedule>(`/schedules/${id}`, { status: "pending", confirm_uncertain: confirmUncertain })
      .then(r => r.data),
};

export const Videos = {
  list: () => api.get<VideoFile[]>("/videos").then(r => r.data),
  add: (file: File) => {
    const fd = new FormData();
    fd.append("video", file);
    return api
      .post<VideoFile>("/videos", fd, { headers: { "Content-Type": "multipart/form-data" } })
      .then(r => r.data);
  },
  remove: (name: string) => api.delete(`/videos/${encodeURIComponent(name)}`),
};

export const Uploads = {
  file: (fd: FormData) =>
    api.post<UploadResult>("/uploads/file", fd, {
      headers: { "Content-Type": "multipart/form-data" },
    }).then(r => r.data),
  youtube: (payload: unknown) =>
    api.post<UploadResult>("/uploads/youtube", payload).then(r => r.data),
  library: (payload: unknown) =>
    api.post<UploadResult>("/uploads/library", payload).then(r => r.data),
};

export const Login = {
  start: (username: string, proxy?: string) =>
    api
      .post<{ session_id: string; vnc_url: string }>("/login/browser/start", {
        username,
        proxy: proxy || null,
      })
      .then(r => r.data),
  get: (id: string) => api.get(`/login/browser/${id}`).then(r => r.data),
  cancel: (id: string) => api.delete(`/login/browser/${id}`),
  eventStreamUrl: (id: string) => `/api/login/browser/${id}/events`,
};
