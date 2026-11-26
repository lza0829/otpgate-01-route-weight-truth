import React, { useEffect, useState } from 'react'
import { api } from '../api'
import { Badge, StateBox, TraceView, useApi } from '../components/probe-ui'

function SendTrace({ id }) {
  const rep = useApi(`/投递单/${id}/重放`)
  const tr = useApi(`/投递单/${id}/轨迹`)
  const snap = rep.data?.权重快照 || {}
  return (
    <div className="send-trace" data-testid={`send-trace-${id}`}>
      <StateBox loading={rep.loading} err={rep.err}>
        {rep.data ? (
          <p>
            <Badge ok={rep.data.轨迹与物化一致}>{rep.data.结论}</Badge>
            <span className="msg" style={{ marginLeft: 8 }}>
              真源 {rep.data.真源} · 主{snap['主路权重@投递'] ?? '—'} /
              备{snap['备路权重@投递'] ?? '—'} @投递 · 命中 {snap['命中权重'] ?? '—'}
            </span>
          </p>
        ) : null}
      </StateBox>
      <StateBox loading={tr.loading} err={tr.err}>
        <TraceView traces={tr.data || []} />
      </StateBox>
    </div>
  )
}

export default function Sends() {
  const [rows, setRows] = useState([])
  const [phone, setPhone] = useState('139****6602')
  const [scene, setScene] = useState('登录')
  const [msg, setMsg] = useState('')
  const [openId, setOpenId] = useState(null)
  const load = () => api('/投递单').then(setRows).catch((e) => setMsg(e.message))
  useEffect(() => { load() }, [])
  const create = async () => {
    try {
      await api('/投递单', { method: 'POST', body: JSON.stringify({ 手机掩码: phone, 场景: scene }) })
      setMsg('已创建（按当下权重预选，点投递时才权威物化）')
      load()
    } catch (e) { setMsg(e.message) }
  }
  const dispatch = async (id) => {
    try {
      const r = await api(`/投递单/${id}/投递`, { method: 'POST' })
      setMsg(`投递：${r.通道}${r.重新择路 ? '（投递当下按新权重新择并重新物化）' : ''}`)
      load()
    } catch (e) { setMsg(e.message) }
  }
  return (
    <div className="panel" data-testid="sends-page">
      <h2>验码单</h2>
      <p className="msg">通道列是“投递当下”物化的择路真源；事后改权重/重放不偷改已投单。可展开选路痕迹按真源重放。</p>
      <div className="row">
        <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="手机掩码" />
        <select value={scene} onChange={(e) => setScene(e.target.value)}>
          <option value="登录">登录</option>
          <option value="支付">支付</option>
          <option value="改密">改密</option>
        </select>
        <button type="button" onClick={create}>新建投递单</button>
      </div>
      <div className="table-wrap">
        <table data-testid="sends-table">
          <thead>
            <tr>
              <th>投递单号</th><th>手机掩码</th><th>场景</th><th>状态</th>
              <th>验码单通道列（物化真源）</th><th>切备通道</th><th>权重快照(主/备@投递)</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <React.Fragment key={r.编号}>
                <tr data-testid={`send-row-${r.编号}`}>
                  <td>{r.投递单号}</td>
                  <td>{r.手机掩码}</td>
                  <td>{r.场景}</td>
                  <td>{r.状态}{r.已物化 ? <span className="badge ok" style={{ marginLeft: 6 }}>已物化</span> : <span className="badge muted" style={{ marginLeft: 6 }}>预选</span>}</td>
                  <td data-testid={`send-channel-${r.编号}`}><strong>{r.通道}</strong></td>
                  <td>{r.切备通道}</td>
                  <td className="mono">{r.已物化 ? `${r.主路权重快照 ?? '?'}/${r.备路权重快照 ?? '?'} · 命中${r.命中权重 ?? '?'}` : '—'}</td>
                  <td className="row">
                    <button type="button" data-testid={`dispatch-btn-${r.编号}`} onClick={() => dispatch(r.编号)}
                      disabled={!['待投递', '已切备'].includes(r.状态)}>投递</button>
                    <button type="button" className="secondary" data-testid={`trace-toggle-${r.编号}`}
                      onClick={() => setOpenId(openId === r.编号 ? null : r.编号)}>
                      {openId === r.编号 ? '收起痕迹' : `选路痕迹(${r.轨迹数})`}
                    </button>
                  </td>
                </tr>
                {openId === r.编号 ? (
                  <tr><td colSpan={8}><SendTrace id={r.编号} /></td></tr>
                ) : null}
              </React.Fragment>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row"><span className="msg">{msg}</span><button type="button" className="secondary" onClick={load}>刷新</button></div>
    </div>
  )
}
