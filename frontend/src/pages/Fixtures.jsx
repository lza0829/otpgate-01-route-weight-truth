import React from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import { Badge, Card, CrossRead, Checks } from '../components/probe-ui'
import {
  InvariantsBar, PrimaryBackupProbe, RoadBucketProbe, ReconcileDiffProbe,
  AuditWeightProbe, WritePortProbe, ContentionProbe, SidPicker, ChannelSideRead,
} from '../components/probes'

const SCENARIOS = [
  { key: 'change-first', label: '先改权重再投', testid: 'scenario-change-first',
    title: '80/20 建单后改成主10/备90 再投递', body: { 场景: '先改权重再投' } },
  { key: 'dispatch-first', label: '先投再改权重', testid: 'scenario-dispatch-first',
    title: '80/20 先投递主路，再把命中通道改成0', body: { 场景: '先投再改权重' } },
  { key: 'contention', label: '并发双写', testid: 'scenario-contention',
    title: '服务端写口争用场景（线程池）', path: '/fixtures/scenarios/contention' },
  { key: 'half-dirty', label: '半截脏选路', testid: 'scenario-half-dirty', half: true,
    title: '注入桶虚增 / 轨迹第二账 / 轧差快照拧花' },
]

const PROBE_LINKS = [
  ['contention', '权重列夹具与投递入口争用探针'],
  ['order-channel', '验码单通道列旁读'],
  ['road-bucket', '路况桶刷新任务'],
  ['reconcile-diff', '轧差重放差额'],
  ['audit-weight', '事件痕改权重过滤'],
  ['primary-backup', '主路备路观感探针'],
  ['trace', '回执簿选路痕迹'],
]

export default function Fixtures() {
  const [tick, setTick] = React.useState(0)
  const [crossSid, setCrossSid] = React.useState(null)
  const [busy, setBusy] = React.useState('')
  const [result, setResult] = React.useState(null)
  const [msg, setMsg] = React.useState('')
  const bump = React.useCallback(() => setTick((t) => t + 1), [])

  const run = async (sc) => {
    setBusy(sc.key); setMsg(''); setResult(null)
    try {
      let r
      if (sc.half) r = await api('/夹具/半截脏选路', { method: 'POST', body: JSON.stringify({}) })
      else if (sc.path) r = await api(sc.path, { method: 'POST' })
      else r = await api('/夹具/场景', { method: 'POST', body: JSON.stringify(sc.body) })
      setResult(r)
      if (r.sid) setCrossSid(r.sid)
      bump()
    } catch (e) {
      setMsg(e.message)
    } finally {
      setBusy('')
    }
  }

  const reset = async () => {
    setBusy('reset')
    try { await api('/夹具/复位', { method: 'POST' }); setMsg('已复位 主80/备20、权重模式，并归并真源'); bump() }
    catch (e) { setMsg(e.message) } finally { setBusy('') }
  }

  const injectAndPick = async () => {
    setBusy('inject2')
    try { const r = await api('/夹具/半截脏选路', { method: 'POST', body: '{}' }); setResult(r); if (r.sid) setCrossSid(r.sid); bump() }
    catch (e) { setMsg(e.message) } finally { setBusy('') }
  }

  return (
    <div className="panel" data-testid="fixtures-page">
      <h2>夹具页01 · 择路权重真源裁决台</h2>

      <div className="arm-banner" data-testid="truth-banner">
        <strong>已定臂（实现方择一贯彻，无确认框）：臂 A · 物化为准。</strong>
        <span> 以投递当下写入验码单的通道 + 权重快照为唯一真源；事后改权重/补轨迹/重放不偷改已投单通道。
          轨迹仅附件，路况桶与轧差跟物化字段重算；缓存拧花由纠偏口归并。强制主/备路是旁路，不参与本裁决。</span>
      </div>

      <Card testid="scenario-runner" title="四套夹具（先改后投 / 先投后改 分开复现）"
        sub="每个场景都走真实写口并回读对读；半截脏选路后请点「一键纠偏」验证只余一种真源"
        actions={<button type="button" className="secondary" data-testid="reset-fixtures" onClick={reset} disabled={!!busy}>复位种子80/20</button>}
      >
        <div className="row wrap">
          {SCENARIOS.map((sc) => (
            <button key={sc.key} type="button" data-testid={sc.testid}
              onClick={() => run(sc)} disabled={!!busy} title={sc.title}
              className={sc.key === 'half-dirty' ? 'danger-btn' : ''}>
              {busy === sc.key ? '执行中…' : sc.label}
            </button>
          ))}
          <button type="button" className="secondary" data-testid="inject-half-dirty" onClick={injectAndPick} disabled={!!busy}>
            制造半截脏选路并旁读
          </button>
          <button type="button" className="secondary" onClick={bump}>全部同刷</button>
        </div>
        {msg ? <p className="msg">{msg}</p> : null}
        {result ? (
          <div className="scenario-result" data-testid="scenario-result">
            <div className="pill-row">
              <Badge ok={result.ok}>{result.ok ? '场景断言全部通过' : '存在未过断言（半截脏选路属预期，待纠偏）'}</Badge>
              {result.标题 ? <span className="pill">{result.标题}</span> : null}
              {result.摘要 ? <span className="pill">{result.摘要}</span> : null}
            </div>
            <Checks items={result.checks || (result.对读 ? result.对读.invariants : [])} />
          </div>
        ) : null}
      </Card>

      <div className="probe-links" data-testid="probe-links">
        <span className="msg">探针均可单独打开：</span>
        {PROBE_LINKS.map(([key, label]) => (
          <Link key={key} className="probe-link" to={`/探针/${key}`} data-testid={`open-probe-${key}`}>{label} ↗</Link>
        ))}
      </div>

      <InvariantsBar tick={tick} onChanged={bump} />

      <div className="grid-2">
        <div>
          <SidPicker sid={crossSid} onSid={setCrossSid} tick={tick} />
          <CrossRead sid={crossSid} tick={tick} />
        </div>
        <div className="stack">
          <WritePortProbe onChanged={bump} />
          <ContentionProbe onPrepared={setCrossSid} onSettled={(sid) => { if (sid) setCrossSid(sid); bump() }} />
          <ChannelSideRead tick={tick} />
        </div>
      </div>

      <div className="stack">
        <PrimaryBackupProbe tick={tick} />
        <RoadBucketProbe tick={tick} onChanged={bump} />
        <ReconcileDiffProbe tick={tick} onChanged={bump} />
        <AuditWeightProbe tick={tick} />
      </div>
    </div>
  )
}
