export async function api(path, options = {}) {
  const res = await fetch(`/api${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  const text = await res.text()
  let data
  try { data = text ? JSON.parse(text) : null } catch { data = { 明细: text } }
  if (!res.ok) {
    const msg = (data && (data.detail || data.明细)) || res.statusText
    const err = new Error(typeof msg === 'string' ? msg : JSON.stringify(msg))
    err.status = res.status
    err.data = data
    throw err
  }
  return data
}

// 并发探针专用：永不 throw，返回 {ok,status,data,error}，便于统计单赢家/预期4xx。
export async function apiSettled(path, options = {}) {
  try {
    const data = await api(path, options)
    return { ok: true, status: 200, data }
  } catch (e) {
    return { ok: false, status: e.status || 0, error: e.message, data: e.data || null }
  }
}
