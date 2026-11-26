import React, { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api'

const KINDS = ['全部', '权重', '通道', '选路', '投递单', '回执', '熔断', '真源纠偏', '夹具', '系统']
const ACTIONS = ['全部', '改权重', '变更', '投递', '创建', '纠偏']

export default function Audit() {
  const [searchParams] = useSearchParams()
  const [kind, setKind] = useState(searchParams.get('类别') || searchParams.get('kind') || '全部')
  const [action, setAction] = useState(searchParams.get('动作') || searchParams.get('action') || '全部')
  const [rows, setRows] = useState([])
  const [err, setErr] = useState('')

  // 从探针深链 /事件痕?动作=改权重 打开时同步过滤条件。
  useEffect(() => {
    const k = searchParams.get('类别') || searchParams.get('kind')
    const a = searchParams.get('动作') || searchParams.get('action')
    if (k) setKind(k)
    if (a) setAction(a)
  }, [searchParams])

  const load = useCallback(() => {
    const q = new URLSearchParams()
    if (kind !== '全部') q.set('类别', kind)
    if (action !== '全部') q.set('动作', action)
    api(`/审计?${q.toString()}`).then(setRows).catch((e) => setErr(e.message))
  }, [kind, action])

  useEffect(() => { load() }, [load])

  const onlyWeight = () => { setKind('全部'); setAction('改权重') }
  const clearFilter = () => { setKind('全部'); setAction('全部') }

  return (
    <div className="panel" data-testid="audit-page">
      <h2>事件痕</h2>
      <div className="row wrap" data-testid="audit-filters">
        <label>类别
          <select value={kind} onChange={(e) => setKind(e.target.value)} data-testid="audit-kind-select">
            {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
          </select>
        </label>
        <label>动作
          <select value={action} onChange={(e) => setAction(e.target.value)} data-testid="audit-action-select">
            {ACTIONS.map((a) => <option key={a} value={a}>{a}</option>)}
          </select>
        </label>
        <button type="button" data-testid="audit-weight-filter" onClick={onlyWeight}>只看改权重</button>
        <button type="button" className="secondary" onClick={clearFilter}>清除过滤</button>
        <span className="msg" data-testid="audit-filter-count">命中 {rows.length} 条</span>
      </div>
      {err ? <p className="bad">{err}</p> : null}
      <div className="table-wrap">
        <table data-testid="audit-table">
          <thead><tr><th>类别</th><th>关联</th><th>动作</th><th>时间</th><th>备注</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.编号} data-testid={`audit-row-${r.编号}`}
                className={r.动作 === '改权重' ? 'row-weight' : ''}>
                <td>{r.类别}</td><td>{r.关联 ?? '-'}</td><td>{r.动作}</td><td>{r.时间}</td><td>{r.备注}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row"><button type="button" className="secondary" onClick={load}>刷新</button></div>
    </div>
  )
}
