import React from 'react'
import { ReconcileDiffProbe } from '../components/probes'

export default function Reconcile() {
  const [tick, setTick] = React.useState(0)
  return (
    <div className="panel" data-testid="reconcile-page">
      <h2>轧差</h2>
      <p className="msg">
        轧差重放口径与定臂一致：按验码单物化的实际承运通道（COALESCE(切备列, 择路列)）重算，
        不按轨迹汇总另立第二账。快照缓存拧花时，重放落缓存或纠偏即可清零差额。
      </p>
      <ReconcileDiffProbe tick={tick} onChanged={() => setTick((t) => t + 1)} />
    </div>
  )
}
