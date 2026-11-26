import React from 'react'
import { api } from '../api'

export function Badge({ ok, muted, children, ...rest }) {
  const cls = muted ? 'badge muted' : ok ? 'badge ok' : 'badge bad'
  return (
    <span className={cls} data-ok={muted ? 'na' : ok ? '1' : '0'} {...rest}>
      {children ?? (muted ? '—' : ok ? '一致' : '偏差')}
    </span>
  )
}

export function Card({ testid, title, sub, actions, children, className = '' }) {
  return (
    <section className={`pcard ${className}`} data-testid={testid}>
      <header className="pcard-head">
        <div className="pcard-titles">
          <h3>{title}</h3>
          {sub ? <p className="msg">{sub}</p> : null}
        </div>
        {actions ? <div className="pcard-actions">{actions}</div> : null}
      </header>
      {children}
    </section>
  )
}

export function Checks({ items = [] }) {
  if (!items.length) return <p className="msg">暂无检查项</p>
  return (
    <ul className="checks">
      {items.map((c, i) => (
        <li key={c.key || i} className={c.ok ? 'check ok' : 'check bad'}>
          <Badge ok={c.ok}>{c.ok ? '通过' : '未过'}</Badge>
          <span className="check-name">{c.name}</span>
          {c.detail ? <span className="check-detail" title={c.detail}>{c.detail}</span> : null}
        </li>
      ))}
    </ul>
  )
}

export function useApi(path, tick = 0) {
  const [data, setData] = React.useState(null)
  const [err, setErr] = React.useState('')
  const [loading, setLoading] = React.useState(!!path)
  const reload = React.useCallback(() => {
    if (!path) return
    let alive = true
    setLoading(true)
    api(path)
      .then((d) => { if (alive) { setData(d); setErr('') } })
      .catch((e) => { if (alive) setErr(e.message) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [path, tick]) // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => reload(), [reload])
  return { data, err, loading, reload }
}

export function StateBox({ loading, err, children }) {
  if (err) return <p className="bad">读取失败：{err}</p>
  if (loading) return <p className="msg">读取中…</p>
  return children || null
}

export function Kv({ data, keys }) {
  let rows
  if (keys) {
    rows = keys.map(([k, label]) => [label || k, data ? data[k] : null])
  } else {
    rows = Object.entries(data || {}).map(([k, v]) => [k, v])
  }
  return (
    <dl className="kv">
      {rows.map(([label, val], i) => (
        <React.Fragment key={i}>
          <dt>{label}</dt>
          <dd>{val === null || val === undefined || val === '' ? '—' : String(val)}</dd>
        </React.Fragment>
      ))}
    </dl>
  )
}

export function TraceView({ traces = [] }) {
  if (!traces.length) return <p className="msg">暂无选路痕迹（旧单未物化/未补痕）。</p>
  return (
    <ol className="trace">
      {traces.map((t) => (
        <li key={t.id} className={t.authoritative ? 'trace auth' : 'trace attach'}>
          <div className="trace-line">
            <span className="trace-stage">{t.stage}</span>
            {t.authoritative ? <Badge ok>权威锚点</Badge> : <Badge muted>附件痕迹</Badge>}
            {t.forced ? <span className="badge muted">强制旁路</span> : null}
            <span className="trace-ch">{t.channel_name || '—'}{t.role ? ` · ${t.role}` : ''}</span>
            <span className="msg mono">{t.created_at}</span>
          </div>
          <div className="trace-meta msg">
            模式 {t.policy_mode || '—'} · 主权重 {t.weight_main ?? '—'} · 备权重 {t.weight_backup ?? '—'} · 命中 {t.decisive_weight ?? '—'}
          </div>
          {t.reason ? <div className="trace-reason">{t.reason}</div> : null}
          {Array.isArray(t.candidates) && t.candidates.length ? (
            <details className="cand">
              <summary>候选通道快照（{t.candidates.length}）</summary>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>通道</th><th>角色</th><th>权重</th><th>状态</th></tr></thead>
                  <tbody>
                    {t.candidates.map((c) => (
                      <tr key={c.通道编号}>
                        <td>{c.名称}</td><td>{c.角色}</td><td>{c.权重}</td><td>{c.状态}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          ) : null}
        </li>
      ))}
    </ol>
  )
}

export function CrossRead({ sid, tick = 0, testid = 'cross-read' }) {
  const q = sid ? `/探针/对读?sid=${sid}` : null
  const { data, err, loading } = useApi(q, tick)
  if (!sid) return <p className="msg">选择或运行一个夹具单后，这里同刷对读。</p>
  return (
    <div data-testid={testid}>
      <StateBox loading={loading} err={err}>
        {data ? (
          <>
            <div className="pill-row">
              <span className="pill">单号 {data.投递单号}</span>
              <span className="pill">状态 {data.状态}</span>
              <span className="pill">真源 {data.真源}</span>
              <Badge ok={data.轨迹与物化一致} data-testid="cross-trace-agree">
                {data.轨迹与物化一致 ? '轨迹锚点=物化列' : '轨迹/物化有两账'}
              </Badge>
            </div>

            <h4>验码单通道列（物化真源）</h4>
            <Kv data={data.验码单通道列} keys={[
              ['择路物化通道', '择路通道'], ['角色', '角色'], ['切备通道', '切备通道'],
              ['已物化', '已物化'], ['物化时间', '物化时间'],
            ]} />

            <h4>投递当下权重快照</h4>
            <Kv data={data.权重快照} keys={[
              ['择路模式', '模式'], ['主路权重@投递', '主路权重@投递'],
              ['备路权重@投递', '备路权重@投递'], ['命中权重', '命中权重'],
            ]} />

            {data.本单通道桶差额 ? (
              <p className={data.本单通道桶差额.差额 === 0 && !data.本单通道桶差额.拧花 ? 'ok' : 'bad'}>
                路况桶「{data.本单通道桶差额.名称}」存储 {data.本单通道桶差额.存储在途} /
                重算 {data.本单通道桶差额.重算在途} / 差额 {data.本单通道桶差额.差额}
                {data.本单通道桶差额.拧花 ? '（已拧花）' : ''}
              </p>
            ) : null}

            <h4>收束检查</h4>
            <Checks items={data.invariants} />

            <h4>投递轨迹里的选路痕迹（臂A：附件）</h4>
            <TraceView traces={data.轨迹} />

            {data.轧差快照差 && data.轧差快照差.存在 ? (
              <>
                <h4>轧差重放差额（{data.轧差快照差.差额.length} 项{data.轧差快照差.拧花 ? '，快照拧花' : ''}）</h4>
                {data.轧差快照差.差额.length ? (
                  <div className="table-wrap">
                    <table>
                      <thead><tr><th>项</th><th>快照</th><th>重放真源</th></tr></thead>
                      <tbody>
                        {data.轧差快照差.差额.map((d, i) => (
                          <tr key={i}><td>{d.项}</td><td>{String(d.快照)}</td><td>{String(d.重放)}</td></tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : <p className="ok">轧差快照与物化重放零差额。</p>}
              </>
            ) : <p className="msg">轧差快照尚未建立（无长期双账）。</p>}

            <h4>事件痕·改权重记录</h4>
            <div className="table-wrap">
              <table>
                <thead><tr><th>时间</th><th>动作</th><th>备注</th></tr></thead>
                <tbody>
                  {data.改权重事件痕.map((a) => (
                    <tr key={a.编号}><td>{a.时间}</td><td>{a.类别}/{a.动作}</td><td>{a.备注}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </StateBox>
    </div>
  )
}
