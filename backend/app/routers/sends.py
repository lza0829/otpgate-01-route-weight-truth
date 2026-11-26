from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db
from app.services import routing

router = APIRouter(tags=["投递"])


class SendCreate(BaseModel):
    手机掩码: str = Field(min_length=3)
    场景: str = "登录"
    备注: str = ""


@router.get("/投递单")
def list_sends():
    with db() as conn:
        rows = conn.execute(
            """
            SELECT s.*, c.name AS channel_name, f.name AS failover_name
            FROM sends s
            LEFT JOIN channels c ON c.id = s.channel_id
            LEFT JOIN channels f ON f.id = s.failover_channel_id
            ORDER BY s.id DESC
            """
        ).fetchall()
        trace_counts = {
            r["send_id"]: r["n"]
            for r in conn.execute(
                "SELECT send_id, COUNT(*) n FROM route_traces GROUP BY send_id"
            ).fetchall()
        }
    out = []
    for r in rows:
        d = dict(r)
        out.append({
            "编号": d["id"],
            "投递单号": d["serial"],
            "手机掩码": d["phone_mask"],
            "场景": d["scene"],
            "状态": d["status"],
            "通道": d["channel_name"] or "-",
            "通道编号": d["channel_id"],
            "切备通道": d["failover_name"] or "-",
            "切备通道编号": d["failover_channel_id"],
            "创建时间": d["created_at"],
            "备注": d["note"],
            # ── 选路真源（臂A）旁读字段 ──
            "真源": routing.TRUTH_ARM,
            "已物化": bool(d["channel_materialized"]),
            "物化时间": d["materialized_at"],
            "择路模式": d["pick_mode"],
            "主路权重快照": d["weight_main"],
            "备路权重快照": d["weight_backup"],
            "命中权重": d["pick_weight"],
            "轨迹数": trace_counts.get(d["id"], 0),
        })
    return out


@router.post("/投递单")
def create_send(body: SendCreate):
    try:
        return routing.create_send(body.手机掩码, body.场景, body.备注)
    except routing.RouteError as e:
        raise HTTPException(e.status, e.message)


@router.post("/投递单/{sid}/投递")
def dispatch_send(sid: int):
    try:
        return routing.dispatch_send(sid)
    except routing.RouteError as e:
        raise HTTPException(e.status, e.message)


@router.get("/投递单/{sid}/轨迹")
def send_traces(sid: int):
    with db() as conn:
        s = conn.execute("SELECT id FROM sends WHERE id=?", (sid,)).fetchone()
        if not s:
            raise HTTPException(404, "投递单不存在")
        return routing.list_traces(conn, sid)


@router.get("/投递单/{sid}/重放")
def send_replay(sid: int):
    """按选定真源（臂A）重放：只宣读物化决定，轨迹仅核对/附件，绝不反写通道。"""
    try:
        cr = routing.build_cross_read(sid)
    except routing.RouteError as e:
        raise HTTPException(e.status, e.message)
    return {
        "真源": routing.TRUTH_ARM,
        "口径": routing.TRUTH_STATEMENT,
        "投递单号": cr["投递单号"],
        "状态": cr["状态"],
        "物化通道": cr["验码单通道列"],
        "权重快照": cr["权重快照"],
        "轨迹与物化一致": cr["轨迹与物化一致"],
        "轨迹汇总另一臂候选": cr["轨迹汇总另一臂候选"],
        "结论": (
            "以物化通道为准，重放不改变任何已投单字段"
            if cr["轨迹与物化一致"]
            else "轨迹存在第二账/缺锚：臂A仍以物化列为准，建议调用纠偏口补锚"
        ),
    }
