from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.db import db
from app.services import routing
from app.services import fixtures as fx

router = APIRouter(tags=["探针/夹具"])


# ── 真源定臂声明 ─────────────────────────────────────────────────────────────

_TRUTH = {
    "臂": routing.TRUTH_ARM_NO,
    "真源": routing.TRUTH_ARM,
    "名称": routing.TRUTH_NAME,
    "说明": routing.TRUTH_STATEMENT,
    "物化列": [
        "sends.channel_id", "sends.channel_materialized", "sends.materialized_at",
        "sends.pick_mode", "sends.weight_main", "sends.weight_backup", "sends.pick_weight",
    ],
    "轨迹角色": "route_traces 仅附件/旁证；权威锚点 authoritative=1 必须等于 channel_id",
    "路况桶": "road_buckets 为可整体重建缓存，按 COALESCE(failover_channel_id, channel_id) 且 status='投递中'",
    "轧差": "按 sends 物化实际承运通道重放；reconcile_snapshot 为可纠偏缓存",
    "强制模式": "强制主路/强制备路是旁路，不参与权重真源裁决",
}


@router.get("/选路真源")
@router.get("/truth")
def truth():
    return _TRUTH


# ── 不变量 / 对读 / 主备观感 ─────────────────────────────────────────────────

@router.get("/探针/不变量")
@router.get("/invariants")
def invariants():
    with routing.routing_lock, db() as conn:
        checks = routing.invariants_conn(conn)
    return {"真源": routing.TRUTH_ARM, "ok": all(c["ok"] for c in checks), "checks": checks}


@router.get("/探针/对读")
@router.get("/probes/cross-read")
def cross_read(sid: int):
    try:
        return routing.build_cross_read(sid)
    except routing.RouteError as e:
        raise HTTPException(e.status, e.message)


@router.get("/探针/主备观感")
@router.get("/probes/primary-backup")
def primary_backup():
    return routing.primary_backup_probe()


# ── 路况在途桶 + 刷新任务 ────────────────────────────────────────────────────

@router.get("/路况/桶")
@router.get("/road/buckets")
def road_buckets_get():
    with db() as conn:
        buckets = routing.bucket_read(conn)
    drift = sum(abs(b["差额"]) for b in buckets)
    return {"真源": routing.TRUTH_ARM, "总差额绝对值": drift, "buckets": buckets}


@router.post("/路况/刷新桶")
@router.post("/road/refresh")
def road_buckets_refresh():
    with routing.routing_lock, db() as conn:
        routing.rebuild_buckets(conn)
        buckets = routing.bucket_read(conn)
    return {"结果": "路况桶已按物化真源刷新", "总差额绝对值": sum(abs(b["差额"]) for b in buckets),
            "buckets": buckets}


# ── 纠偏口（唯一落点：物化真源） ─────────────────────────────────────────────

@router.post("/真源/纠偏")
@router.post("/探针/纠偏")
@router.post("/fixtures/correct")
def correct_truth():
    return routing.correct_all()


# ── 夹具：清单 / 复位 / 准备争用 ─────────────────────────────────────────────

@router.get("/夹具/清单")
@router.get("/fixtures")
def fixture_index():
    return {
        "页面": "夹具页01",
        "真源": routing.TRUTH_ARM,
        "场景": [
            {"key": "change-first", "名称": "先改权重再投",
             "复现": "改主10/备90 → 新建 → 点投递；断言命中备路且投递当下重择"},
            {"key": "dispatch-first", "名称": "先投再改权重",
             "复现": "80/20 投递主路 → 改成0/100；断言已投单通道与快照不变"},
            {"key": "contention", "名称": "并发双写",
             "复现": "6 连同单投递 + 2 独立单 + 8 次并发改权重；单赢家、无500、无半截"},
            {"key": "half-dirty", "名称": "半截脏选路",
             "复现": "注入桶虚增/轨迹第二账/轧差快照拧花 → 调纠偏口归并物化真源"},
        ],
        "探针": [
            {"key": "contention", "名称": "权重列夹具与投递入口争用探针", "路径": "/探针/contention"},
            {"key": "order-channel", "名称": "验码单通道列旁读", "路径": "/探针/order-channel"},
            {"key": "road-bucket", "名称": "路况桶刷新任务", "路径": "/探针/road-bucket"},
            {"key": "reconcile-diff", "名称": "轧差重放差额", "路径": "/探针/reconcile-diff"},
            {"key": "audit-weight", "名称": "事件痕改权重过滤", "路径": "/探针/audit-weight"},
            {"key": "primary-backup", "名称": "主路备路观感探针", "路径": "/探针/primary-backup"},
            {"key": "trace", "名称": "回执簿选路痕迹", "路径": "/探针/trace"},
        ],
        "写口探针": "POST /api/写口/权重并投递 或 夹具页01“同笔成败探针”",
    }


@router.post("/夹具/复位")
@router.post("/fixtures/reset")
def reset_fixtures():
    return fx.reset_all()


@router.post("/夹具/准备争用")
@router.post("/fixtures/prepare-contention")
def prepare_contention():
    return fx.prepare_contention()


# ── 夹具：场景执行 ───────────────────────────────────────────────────────────

_SCENARIOS = {
    "change-first": fx.scenario_change_first,
    "dispatch-first": fx.scenario_dispatch_first,
    "contention": fx.scenario_contention,
}
_CN = {
    "先改权重再投": "change-first",
    "先改后投": "change-first",
    "dispatch-first": "dispatch-first",
    "先投再改权重": "dispatch-first",
    "先投后改": "dispatch-first",
    "contention": "contention",
    "并发双写": "contention",
    "并发": "contention",
}


@router.post("/fixtures/scenarios/{key}")
def run_scenario_key(key: str):
    fn = _SCENARIOS.get(key)
    if not fn:
        raise HTTPException(404, f"未知场景 {key}")
    return fn()


class ScenarioBody(dict):
    pass


@router.post("/夹具/场景")
def run_scenario_cn(body: dict | None = None):
    body = body or {}
    raw = body.get("场景") or body.get("key") or body.get("名称")
    key = _CN.get(raw, raw)
    if key == "half-dirty" or raw == "半截脏选路":
        return fx.inject_half_dirty(body.get("sid"))
    fn = _SCENARIOS.get(key)
    if not fn:
        raise HTTPException(404, f"未知场景 {raw}")
    return fn()


@router.post("/夹具/半截脏选路")
@router.post("/fixtures/half-dirty")
def half_dirty(body: dict | None = None):
    body = body or {}
    try:
        return fx.inject_half_dirty(body.get("sid"))
    except routing.RouteError as e:
        raise HTTPException(e.status, e.message)


# ── 写口探针：权重变更与投递同笔成败（可故意失败验整体回滚） ─────────────────

@router.post("/写口/权重并投递")
@router.post("/probes/weight-and-dispatch")
def weight_and_dispatch(body: dict | None = None):
    body = body or {}
    try:
        return fx.atomic_weight_and_dispatch(
            cid=body.get("通道编号") or body.get("cid"),
            weight=int(body.get("权重", body.get("weight", 90))),
            phone=body.get("手机掩码", "139****9911"),
            fault=bool(body.get("故意失败", body.get("fault", False))),
        )
    except routing.RouteError as e:
        raise HTTPException(e.status, e.message)
