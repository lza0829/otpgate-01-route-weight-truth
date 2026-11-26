import React, { useEffect, useState } from 'react'
import { api } from '../api'
import { StateBox, TraceView, useApi } from '../components/probe-ui'

function ReceiptTrace({ sid, tick }) {
  const { data, err, loading } = useApi(sid ? `/投递单/${sid}/轨迹` : null, tick)
  if (!sid) return null
  return (
    <div className="receipt-trace" data-testid="receipt-trace">
      <h3>回执簿选路痕迹（与回执同单同刷）</h3>
      <StateBox loading={loading} err={err}>
        <TraceView traces={data || []} />
      </StateBox>
    </div>
  )
}

export default function Receipts() {
  const [sends, setSends] = useState([])
  const [rows, setRows] = useState([])
  const [sid, setSid] = useState('')
  const [result, setResult] = useState('成功')
  const [msg, setMsg] = useState('')
  const [tick, setTick] = useState(0)
  const load = async () => {
    try {
      const s = await api('/投递单')
      setSends(s)
      if (!sid && s[0]) setSid(String(s[0].编号))
      setRows(await api('/回执'))
      setTick((t) => t + 1)
    } catch (e) { setMsg(e.message) }
  }
  useEffect(() => { load() }, [])
  const submit = async () => {
    try {
      await api(`/投递单/${sid}/回执`, { method: 'POST', body: JSON.stringify({ 结果: result, 厂商码: 'OK' }) })
      setMsg('回执已记，路况桶/轧差已同笔对齐')
      load()
    } catch (e) { setMsg(e.message) }
  }
  return (
    <div className="panel" data-testid="receipts-page">
      <h2>回执簿</h2>
      <p className="msg">运营商送达回执写入与晚到改写；下方同单可读选路痕迹。</p>
      <div className="row">
        <select value={sid} onChange={(e) => setSid(e.target.value)} data-testid="receipt-sid-select">
          {sends.map((s) => <option key={s.编号} value={s.编号}>{s.投递单号} · {s.状态}</option>)}
        </select>
        <select value={result} onChange={(e) => setResult(e.target.value)}>
          <option value="成功">成功</option>
          <option value="失败">失败</option>
        </select>
        <button type="button" onClick={submit}>写入回执</button>
      </div>
      <ReceiptTrace sid={sid} tick={tick} />
      <div className="table-wrap">
        <table>
          <thead><tr><th>投递单号</th><th>通道</th><th>结果</th><th>厂商码</th><th>时间</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.编号}><td>{r.投递单号}</td><td>{r.通道}</td><td>{r.结果}</td><td>{r.厂商码}</td><td>{r.时间}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="row"><span className="msg">{msg}</span><button type="button" className="secondary" onClick={load}>刷新</button></div>
    </div>
  )
}
