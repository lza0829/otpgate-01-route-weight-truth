import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'

function WeightEditor({ row, onCommit }) {
  const [w, setW] = useState(row.权重)
  useEffect(() => setW(row.权重), [row.权重])
  const commit = () => {
    const n = Number(w)
    if (Number.isNaN(n) || n < 0 || n > 100) return onCommit?.(new Error('权重须为 0..100'))
    onCommit?.(null, n)
  }
  return (
    <span className="weight-edit" data-testid={`weight-cell-${row.编号}`}>
      <input
        type="number" min="0" max="100" value={w}
        aria-label={`权重编辑-${row.名称}`}
        data-testid={`weight-input-${row.编号}`}
        onChange={(e) => setW(e.target.value)}
      />
      <button type="button" className="secondary" data-testid={`weight-save-${row.编号}`}
        onClick={commit} disabled={Number(w) === row.权重}>
        改权重
      </button>
    </span>
  )
}

export default function Channels() {
  const [rows, setRows] = useState([])
  const [msg, setMsg] = useState('')
  const load = () => api('/通道').then(setRows).catch((e) => setMsg(e.message))
  useEffect(() => { load() }, [])
  const patch = async (id, body) => {
    try {
      await api(`/通道/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
      setMsg('已更新，权重变更已写事件痕（动作=改权重）')
      load()
    } catch (e) { setMsg(e.message) }
  }
  return (
    <div className="panel" data-testid="channels-page">
      <h2>通道册</h2>
      <p className="msg">主备短信通道登记、启停与恢复。权重列可直接编辑；权重数字是择路写口的真输入，不只是百分比展示。
        <Link className="btn-link" to="/探针/primary-backup"> 主路备路观感探针 ↗</Link>
      </p>
      <div className="table-wrap">
        <table>
          <thead><tr><th>名称</th><th>角色</th><th>状态</th><th>权重列（编辑）</th><th>并发上限</th><th>连续失败</th><th>操作</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.编号} data-testid={`channel-row-${r.编号}`}>
                <td>{r.名称}</td><td>{r.角色}</td><td>{r.状态}</td>
                <td><WeightEditor row={r} onCommit={(err, n) => err ? setMsg(err.message) : patch(r.编号, { 权重: n })} /></td>
                <td>{r.并发上限}</td><td>{r.连续失败}</td>
                <td className="row">
                  <button type="button" className="secondary" onClick={() => patch(r.编号, { 状态: '启用' })}>启用</button>
                  <button type="button" className="secondary" onClick={() => patch(r.编号, { 状态: '停用' })}>停用</button>
                  <button type="button" onClick={() => api(`/通道/${r.编号}/恢复`, { method: 'POST' }).then(load).catch((e) => setMsg(e.message))}>恢复</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row"><span className="msg">{msg}</span><button type="button" className="secondary" onClick={load}>刷新</button></div>
    </div>
  )
}
