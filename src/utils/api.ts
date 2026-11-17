const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, '') ?? '';

export function apiUrl(path: string): string {
  const normalized = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE}${normalized}`;
}

export async function apiJson<T = unknown>(
  path: string,
  init?: RequestInit
): Promise<{ response: Response; data: T }> {
  const response = await fetch(apiUrl(path), init);
  const contentType = response.headers.get('content-type') || '';
  const raw = await response.text();

  if (!contentType.includes('application/json')) {
    throw new Error(
      response.ok
        ? '接口返回了非 JSON 内容，请确认后端 API 已启动且代理配置正确'
        : `接口不可用 (HTTP ${response.status})，请确认后端已在 8001 端口运行`
    );
  }

  let data: T;
  try {
    data = JSON.parse(raw) as T;
  } catch {
    throw new Error('接口返回了无效 JSON');
  }

  return { response, data };
}
