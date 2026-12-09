export const API_URL: string = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}

async function request(path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api${path}`, body === undefined ? undefined : {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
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

export const get = <T>(path: string): Promise<T> => request(path).then((r) => r.json() as Promise<T>);
export const post = <T>(path: string, body: unknown = {}): Promise<T> =>
  request(path, body).then((r) => r.json() as Promise<T>);
export const getText = (path: string): Promise<string> => request(path).then((r) => r.text());
