import React from 'react'
import { Link, useParams } from 'react-router-dom'
import { Card, CrossRead, StateBox, TraceView, useApi } from '../components/probe-ui'
import {
  AuditWeightProbe, ContentionProbe, PrimaryBackupProbe,
  ReconcileDiffProbe, RoadBucketProbe, SidPicker,
} from '../components/probes'

const TITLES = {
  contention: '权重列夹具与投递入口争用探针',
  'order-channel': '验码单通道列旁读',
  'road-bucket': '路况桶刷新任务',
  'reconcile-diff': '轧差重放差额',
  'audit-weight': '事件痕改权重过滤',
  'primary-backup': '主路备路观感探针',
  trace: '回执簿选路痕迹',
}

function useFirstSid() {
  const [sid, setSid] = React.useState(null)
  const { data } = useApi('/投递单', 0)
  React.useEffect(() => {
    if (!sid && Array.isArray(data) && data.length) setSid(data[0].编号)
  }, [data, sid])
  return [sid, setSid]
}

function TraceStandalone({ tick }) {
  const [sid, setSid] = useFirstSid()
  const { data, err, loading } = useApi(sid ? `/投递单/${sid}/轨迹` : null, tick)
  return (
    <Card testid="probe-trace" title="回执簿选路痕迹"
      sub="回执簿/验码单同单的选路轨迹；臂A下为附件，权重与候选在痕内冻结">
      <SidPicker sid={sid} onSid={setSid} tick={tick} />
      <StateBox loading={loading} err={err}>
        <TraceView traces={data || []} />
      </StateBox>
    </Card>
  )
}

function OrderChannelStandalone({ tick }) {
  const [sid, setSid] = useFirstSid()
  return (
    <Card testid="probe-order-channel" title="验码单通道列旁读"
      sub="通道列=投递当下物化真源；旁读权重快照、轨迹锚点与桶差额">
      <SidPicker sid={sid} onSid={setSid} tick={tick} />
      <CrossRead sid={sid} tick={tick} />
    </Card>
  )
}

export default function ProbePage() {
  const { key } = useParams()
  const [tick, setTick] = React.useState(0)
  const [contentionSid, setContentionSid] = React.useState(null)
  const bump = React.useCallback(() => setTick((t) => t + 1), [])

  let body
  switch (key) {
    case 'contention':
      body = (
        <>
          <ContentionProbe onPrepared={setContentionSid} onSettled={(sid) => { if (sid) setContentionSid(sid); bump() }} />
          {contentionSid ? <CrossRead sid={contentionSid} tick={tick} /> : null}
        </>
      )
      break
    case 'order-channel': body = <OrderChannelStandalone tick={tick} />; break
    case 'road-bucket': body = <RoadBucketProbe tick={tick} onChanged={bump} />; break
    case 'reconcile-diff': body = <ReconcileDiffProbe tick={tick} onChanged={bump} />; break
    case 'audit-weight': body = <AuditWeightProbe tick={tick} limit={200} />; break
    case 'primary-backup': body = <PrimaryBackupProbe tick={tick} />; break
    case 'trace': body = <TraceStandalone tick={tick} />; break
    default:
      body = <Card title="未知探针"><p className="bad">没有探针 {key}</p></Card>
  }

  return (
    <div className="panel" data-testid={`probe-page-${key}`}>
      <div className="row space-between">
        <h2 style={{ margin: 0 }}>{TITLES[key] || '探针'}</h2>
        <span className="row">
          <button type="button" className="secondary" onClick={bump}>刷新同读</button>
          <Link className="btn-link" to="/夹具页01">← 返回夹具页01</Link>
        </span>
      </div>
      {body}
    </div>
  )
}
