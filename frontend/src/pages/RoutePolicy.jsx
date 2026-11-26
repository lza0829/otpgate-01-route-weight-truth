import React, { useEffect, useState } from 'react'
import { api } from '../api'

export default function RoutePolicy() {
  const [mode, setMode] = useState('权重')
  const [updated, setUpdated] = useState('')
  const [truth, setTruth] = useState(null)
  const [msg, setMsg] = useState('')
  const load = () => {
    api('/选路').then((d) => { setMode(d.模式); setUpdated(d.更新时间) }).catch((e) => setMsg(e.message))
    api('/选路真源').then(setTruth).catch(() => {})
  }
  useEffect(() => { load() }, [])
  const save = async () => {
    try {
      await api('/选路', { method: 'PUT', body: JSON.stringify({ 模式: mode }) })
      setMsg('已保存')
      load()
    } catch (e) { setMsg(e.message) }
  }
  return (
    <div className="panel" data-testid="route-policy-page">
      <h2>择路</h2>

      <div className="arm-banner" data-testid="truth-banner-route">
        <strong>选路真源已定臂：{truth ? `${truth.臂} · ${truth.名称}` : '臂A · 物化为准'}</strong>
        <p style={{ margin: '6px 0 0' }}>{truth?.说明 || '投递当下把通道与权重快照物化进验码单，轨迹仅附件，路况桶与轧差跟物化字段重算。'}</p>
      </div>

      <div className="row">
        <select value={mode} onChange={(e) => setMode(e.target.value)} data-testid="policy-mode-select">
          <option value="权重">权重（最高权重启用通道命中）</option>
          <option value="强制主路">强制主路</option>
          <option value="强制备路">强制备路</option>
        </select>
        <button type="button" onClick={save}>保存</button>
        <span className="msg">更新时间 {updated || '-'}</span>
      </div>
      <p className="msg">
        注意：强制主路 / 强制备路是<strong>旁路</strong>，直接指定角色、不按权重裁决，
        不混入“择路权重真源”的一致性判定；权重真源夹具请保持在「权重」模式。
      </p>
      <p className="msg">{msg}</p>
    </div>
  )
}
