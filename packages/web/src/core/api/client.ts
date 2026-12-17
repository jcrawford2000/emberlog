const DEFAULT_API_BASE_URL = 'http://localhost:8000';

type ApiErrorOptions = {
  message: string;
  status: number;
};

export class ApiError extends Error {
  readonly status: number;

  constructor({ message, status }: ApiErrorOptions) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

function trimTrailingSlash(value: string): string {
  return value.replace(/\/+$/, '');
}

function getApiBaseUrl(): string {
  const envBase = import.meta.env.VITE_API_BASE_URL || import.meta.env.VITE_API_BASE;
  if (!envBase) {
    return DEFAULT_API_BASE_URL;
  }

  return trimTrailingSlash(envBase);
}

export const API_BASE_URL = getApiBaseUrl();

async function get(path: string, accept: string, init?: RequestInit): Promise<Response> {
  const url = new URL(path, API_BASE_URL);

  const response = await fetch(url.toString(), {
    ...init,
    headers: {
      Accept: accept,
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    const errorText = await response.text().catch(() => '');
    throw new ApiError({
      status: response.status,
      message: errorText || `Request failed (${response.status})`,
    });
  }

  return response;
}

export async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await get(path, 'application/json', init);
  return (await response.json()) as T;
}

/** For binary media such as dispatch audio clips. */
export async function getBlob(path: string, init?: RequestInit): Promise<Blob> {
  const response = await get(path, '*/*', init);
  return response.blob();
}
