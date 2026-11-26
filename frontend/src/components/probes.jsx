import React from 'react'
import { Link } from 'react-router-dom'
import { api, apiSettled } from '../api'
import { Badge, Card, Checks, Kv, StateBox, useApi } from './probe-ui'

export function InvariantsBar({ tick, onChanged }) {
  const { data, err, loading, reload } = useApi('/探针/不变量', tick)
  const [busy, setBusy] = React.useState(false)
  const correct = async () => {
    setBusy(true)
    try { await api('/真源/纠偏', { method: 'POST' }) } finally { setBusy(false) }
    reload()
    onChanged?.()
  }
  return (
    <Card
      testid="invariants-bar"
      title="唯一真源不变量"
      sub="物化锚点 / 路况桶差额 / 轧差口径，三项必须同时成立"
      actions={<button type="button" onClick={correct} disabled={busy}>半截脏选路后·一键纠偏到物化真源</button>}
    >
      <StateBox loading={loading} err={err}>
        {data ? (
          <>
            <p><Badge ok={data.ok}>{data.ok ? '只此一本账成立' : '存在两账/差额'}</Badge></p>
            <Checks items={data.checks} />
          </>
        ) : null}
      </StateBox>
    </Card>
  )
}

export function PrimaryBackupProbe({ tick }) {
  const { data, err, loading } = useApi('/探针/主备观感', tick)
  return (
    <Card testid="primary-backup-probe" title="主路备路观感探针"
      sub="干跑当下择路写口（不落库），对读册写权重 / 物化单数 / 在途桶">
      <StateBox loading={loading} err={err}>
        {data ? (
          <>
            <div className="pill-row">
              <span className="pill">择路页模式：{data.模式}</span>
              <span className="pill">干跑命中：{data.干跑命中 || '—'}</span>
              <Badge ok={data.权重观感一致}>{data.结论}</Badge>
            </div>
            <p className="msg">{data.裁决理由}</p>
            <div className="table-wrap">
              <table>
                <thead><tr><th>通道</th><th>角色</th><th>状态</th><th>册写权重</th><th>当下干跑</th><th>物化择路单</th><th>在途桶</th><th>桶差额</th></tr></thead>
                <tbody>
                  {data.通道观感.map((c) => (
                    <tr key={c.通道编号}>
                      <td>{c.名称}</td><td>{c.角色}</td><td>{c.状态}</td>
                      <td data-testid={`pb-weight-${c.通道编号}`}><strong>{c.册写权重}</strong></td>
                      <td>{c.当下干跑命中 ? <Badge ok>命中</Badge> : <Badge muted>—</Badge>}</td>
                      <td>{c.物化择路单数}</td><td>{c.在途桶}</td>
                      <td className={c.桶差额 === 0 ? 'ok' : 'bad'}>{c.桶差额}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </StateBox>
    </Card>
  )
}

export function RoadBucketProbe({ tick, onChanged }) {
  const { data, err, loading, reload } = useApi('/路况/桶', tick)
  const [busy, setBusy] = React.useState(false)
  const refresh = async () => {
    setBusy(true)
    try { await api('/路况/刷新桶', { method: 'POST' }) } catch { /* state shown via reload */ } finally { setBusy(false) }
    reload()
    onChanged?.()
  }
  return (
    <Card testid="road-bucket-probe" title="路况桶刷新任务"
      sub="在途桶是按物化实际承运通道集合重算的缓存；刷新即纠偏"
      actions={<button type="button" data-testid="refresh-buckets" aria-label="路况刷新" onClick={refresh} disabled={busy}>{busy ? '刷新中…' : '路况刷新'}</button>}
    >
      <StateBox loading={loading} err={err}>
        {data ? (
          <>
            <p><Badge ok={data.总差额绝对值 === 0}>桶差额绝对值 {data.总差额绝对值}</Badge></p>
            <div className="table-wrap">
              <table data-testid="road-buckets-table">
                <thead><tr><th>通道</th><th>角色</th><th>存储桶</th><th>物化重算</th><th>差额</th><th>拧花</th></tr></thead>
                <tbody>
                  {data.buckets.map((b) => (
                    <tr key={b.通道编号}>
                      <td>{b.名称}</td><td>{b.角色}</td>
                      <td>{b.存储在途}</td><td>{b.重算在途}</td>
                      <td className={b.差额 === 0 ? 'ok' : 'bad'} data-testid={`bucket-diff-${b.通道编号}`}>{b.差额}</td>
                      <td>{b.拧花 ? <Badge ok={false}>拧花</Badge> : <Badge ok>正常</Badge>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : null}
      </StateBox>
    </Card>
  )
}

export function ReconcileDiffProbe({ tick, onChanged }) {
  const { data, err, loading, reload } = useApi('/轧差/重放', tick)
  const [busy, setBusy] = React.useState('')
  const act = async (kind) => {
    setBusy(kind)
    try {
      if (kind === 'persist') await api('/轧差/重放', { method: 'POST' })
      else await api('/真源/纠偏', { method: 'POST' })
    } finally { setBusy(''); reload(); onChanged?.() }
  }
  return (
    <Card testid="reconcile-diff-probe" title="轧差重放差额"
      sub="按物化实际承运通道重放；快照缓存可拧花，重放/纠偏后零差额"
      actions={
        <>
          <button type="button" onClick={() => act('persist')} disabled={!!busy}>按物化真源重放并落缓存</button>
          <button type="button" className="secondary" onClick={() => act('correct')} disabled={!!busy}>纠偏</button>
        </>
      }
    >
      <StateBox loading={loading} err={err}>
        {data ? (
          <>
            <Kv data={data.总览} />
            <h4>分通道重放口径</h4>
            <div className="table-wrap">
              <table>
                <thead><tr><th>通道</th><th>角色</th><th>单数</th><th>已送达</th><th>已失败</th><th>已切备</th><th>回执</th><th>回执成功</th></tr></thead>
                <tbody>
                  {data.按通道.map((b) => (
                    <tr key={b.通道编号 ?? 'none'}>
                      <td>{b.通道}</td><td>{b.角色}</td><td>{b.单数}</td><td>{b.已送达}</td>
                      <td>{b.已失败}</td><td>{b.已切备}</td><td>{b.回执}</td><td>{b.回执成功}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <h4>轧差重放差额</h4>
            {data.快照差?.差额?.length ? (
              <div className="table-wrap">
                <table data-testid="reconcile-diff-table">
                  <thead><tr><th>项</th><th>缓存快照</th><th>重放真源</th></tr></thead>
                  <tbody>
                    {data.快照差.差额.map((d, i) => (
                      <tr key={i} className="bad"><td>{d.项}</td><td>{String(d.快照)}</td><td>{String(d.重放)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="ok" data-testid="reconcile-diff-zero">快照与物化重放零差额{data.快照差?.存在 ? '' : '（尚未落缓存）'}。</p>}
          </>
        ) : null}
      </StateBox>
    </Card>
  )
}

export function AuditWeightProbe({ tick, limit = 30 }) {
  const { data, err, loading } = useApi(`/审计?动作=改权重&limit=${limit}`, tick)
  return (
    <Card testid="audit-weight-probe" title="事件痕·改权重过滤"
      sub="只看 action=改权重 的事件痕；与通道册权重编辑同写一笔审计">
      <div className="row">
        <Link className="btn-link" to="/事件痕?动作=改权重">在「事件痕」页单独打开过滤 →</Link>
      </div>
      <StateBox loading={loading} err={err}>
        {data ? (
          <div className="table-wrap">
            <table data-testid="audit-weight-table">
              <thead><tr><th>编号</th><th>时间</th><th>类别</th><th>动作</th><th>关联通道</th><th>备注</th></tr></thead>
              <tbody>
                {data.map((a) => (
                  <tr key={a.编号}><td>{a.编号}</td><td>{a.时间}</td><td>{a.类别}</td><td>{a.动作}</td><td>{a.关联 ?? '-'}</td><td>{a.备注}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </StateBox>
    </Card>
  )
}

export function WritePortProbe({ onChanged }) {
  const [res, setRes] = React.useState(null)
  const [busy, setBusy] = React.useState('')
  const run = async (fault) => {
    setBusy(fault ? 'fault' : 'commit')
    try {
      const r = await api('/写口/权重并投递', {
        method: 'POST',
        body: JSON.stringify({ 权重: 90, 故意失败: fault }),
      })
      setRes(r)
      onChanged?.()
    } catch (e) {
      setRes({ ok: false, checks: [], error: e.message })
    } finally { setBusy('') }
  }
  return (
    <Card testid="write-port-probe" title="写口探针：权重变更 × 投递推进 同笔成败"
      sub="同一事务内改权重 + 建单择路投递 + 落桶 + 轧差快照；故意失败必须整体回滚">
      <div className="row">
        <button type="button" data-testid="write-port-commit" onClick={() => run(false)} disabled={!!busy}>同笔提交（权重→90并投递）</button>
        <button type="button" className="secondary" data-testid="write-port-fault" onClick={() => run(true)} disabled={!!busy}>故意失败·验整体回滚</button>
      </div>
      {res ? (
        <>
          <p><Badge ok={res.ok}>{res.结果 || (res.error ? `异常：${res.error}` : '完成')}</Badge>
            {res.serial ? <span className="msg mono"> serial={res.serial} 权重 {res.weightBefore}→{res.weightAfter}</span> : null}
          </p>
          <Checks items={res.checks || []} />
        </>
      ) : <p className="msg">尚未运行。</p>}
    </Card>
  )
}

export function ContentionProbe({ onPrepared, onSettled }) {
  const [busy, setBusy] = React.useState(false)
  const [outcomes, setOutcomes] = React.useState([])
  const [summary, setSummary] = React.useState(null)

  const run = async () => {
    setBusy(true); setOutcomes([]); setSummary(null)
    try {
      const prep = await api('/夹具/准备争用', { method: 'POST' })
      const sid = prep.sid
      onPrepared?.(sid)
      const chans = await api('/通道')
      const main = chans.find((c) => c.角色 === '主路')
      const back = chans.find((c) => c.角色 === '备路')
      const tasks = []
      for (let i = 0; i < 6; i++) {
        tasks.push({ label: `投递按钮#${i + 1}（同单）`, req: apiSettled(`/投递单/${sid}/投递`, { method: 'POST' }) })
      }
      if (main) [72, 88, 65].forEach((w, i) => tasks.push({ label: `权重列编辑 主→${w} #${i + 1}`, req: apiSettled(`/通道/${main.编号}`, { method: 'PATCH', body: JSON.stringify({ 权重: w }) }) }))
      if (back) [28, 12, 35].forEach((w, i) => tasks.push({ label: `权重列编辑 备→${w} #${i + 1}`, req: apiSettled(`/通道/${back.编号}`, { method: 'PATCH', body: JSON.stringify({ 权重: w }) }) }))
      const rs = await Promise.all(tasks.map(async (t) => ({ label: t.label, ...(await t.req) })))
      setOutcomes(rs)
      const wins = rs.filter((r) => r.label.startsWith('投递按钮') && r.ok).length
      const errs500 = rs.filter((r) => r.status >= 500).length
      setSummary({ total: rs.length, wins, errs500 })
      // 收尾复位权重并纠偏，保证不留随机权重/差额
      await api('/夹具/复位', { method: 'POST' }).catch(() => {})
      onSettled?.(sid)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card testid="contention-probe" title="权重列夹具 × 投递入口争用探针（浏览器真实并发）"
      sub="准备一张待投递单后，同时打出 6 个投递按钮请求 + 6 个权重列 PATCH；验单赢家、无500、无半截"
      actions={<button type="button" data-testid="run-contention" onClick={run} disabled={busy}>{busy ? '并发争用中…' : '一键并发双写'}</button>}
    >
      {summary ? (
        <div className="pill-row">
          <span className="pill">请求 {summary.total}</span>
          <Badge ok={summary.wins === 1}>同单投递成功 {summary.wins}（应恰 1）</Badge>
          <Badge ok={summary.errs500 === 0}>5xx {summary.errs500}</Badge>
        </div>
      ) : <p className="msg">尚未运行。</p>}
      {outcomes.length ? (
        <div className="table-wrap">
          <table data-testid="contention-outcomes">
            <thead><tr><th>写口</th><th>HTTP</th><th>结果</th></tr></thead>
            <tbody>
              {outcomes.map((o, i) => (
                <tr key={i}>
                  <td>{o.label}</td>
                  <td className={o.status >= 500 ? 'bad' : ''}>{o.status}</td>
                  <td>{o.ok ? <span className="ok">成功 {o.data?.通道 ? `· ${o.data.通道}` : ''}</span>
                    : <span className="msg">{o.error || (o.data ? JSON.stringify(o.data) : '被拒（预期4xx）')}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </Card>
  )
}

export function ChannelSideRead({ tick, testid = 'channel-side-read' }) {
  const { data, err, loading } = useApi('/通道', tick)
  return (
    <Card testid={testid} title="通道册旁读"
      sub="通道册权重数字只读旁读；与争用/写口探针共用同一刷新节拍，不另立账本">
      <StateBox loading={loading} err={err}>
        {data ? (
          <div className="table-wrap">
            <table data-testid="channel-side-table">
              <thead><tr><th>编号</th><th>通道</th><th>角色</th><th>状态</th><th>册写权重</th><th>并发上限</th></tr></thead>
              <tbody>
                {data.map((c) => (
                  <tr key={c.编号} data-testid={`channel-side-row-${c.编号}`}>
                    <td>{c.编号}</td>
                    <td>{c.名称}</td>
                    <td>{c.角色}</td>
                    <td>{c.状态}</td>
                    <td data-testid={`channel-side-weight-${c.编号}`}><strong>{c.权重}</strong></td>
                    <td>{c.并发上限}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </StateBox>
    </Card>
  )
}

export function SidPicker({ sid, onSid, tick }) {
  const { data } = useApi('/投递单', tick)
  return (
    <div className="row" data-testid="sid-picker">
      <label>旁读投递单：</label>
      <select value={sid || ''} onChange={(e) => onSid(Number(e.target.value) || null)}>
        <option value="">— 选择 —</option>
        {(data || []).map((s) => (
          <option key={s.编号} value={s.编号}>{s.投递单号} · {s.状态} · {s.通道}</option>
        ))}
      </select>
    </div>
  )
}
