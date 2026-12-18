export const API_URL: string = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api${path}`, init);
  } catch {
    throw new ApiError("unreachable", `Cannot reach the API at ${API_URL}. Is uvicorn running?`);
  }
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ApiError(data?.error?.code ?? "http_error",
      data?.error?.message ?? `The server answered with status ${response.status}.`);
  }
  return response;
}

const json = <T>(response: Response) => response.json() as Promise<T>;
export const get = <T>(path: string): Promise<T> => request(path).then(json<T>);
export const post = <T>(path: string, body: unknown = {}): Promise<T> =>
  request(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .then(json<T>);
export const put = <T>(path: string, body: unknown): Promise<T> =>
  request(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
    .then(json<T>);
export const postForm = <T>(path: string, fields: Record<string, string | Blob>): Promise<T> => {
  const form = new FormData();
  Object.entries(fields).forEach(([name, value]) => form.append(name, value));
  return request(path, { method: "POST", body: form }).then(json<T>);
};
export const del = <T>(path: string): Promise<T> => request(path, { method: "DELETE" }).then(json<T>);
export const getText = (path: string): Promise<string> => request(path).then((r) => r.text());
