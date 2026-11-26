from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.db import db, rows_to_list
from app.services import routing

router = APIRouter(tags=["通道"])


class ChannelPatch(BaseModel):
    状态: str | None = None
    权重: int | None = Field(default=None, ge=0, le=100)
    并发上限: int | None = Field(default=None, ge=1)


@router.get("/通道")
def list_channels():
    with db() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM channels ORDER BY role, id").fetchall())
    return [
        {
            "编号": r["id"],
            "代号": r["code"],
            "名称": r["name"],
            "角色": r["role"],
            "权重": r["weight"],
            "状态": r["status"],
            "并发上限": r["concurrency_limit"],
            "失败阈值": r["fail_threshold"],
            "连续失败": r["consecutive_fails"],
        }
        for r in rows
    ]


@router.patch("/通道/{cid}")
def patch_channel(cid: int, body: ChannelPatch):
    try:
        routing.update_channel(
            cid,
            status=body.状态,
            weight=body.权重,
            concurrency_limit=body.并发上限,
        )
    except routing.RouteError as e:
        raise HTTPException(e.status, e.message)
    return {"结果": "已更新"}


@router.put("/通道/{cid}/权重")
def put_weight(cid: int, body: dict):
    """权重列编辑写口（与 PATCH 同一真源写口、同一把锁）。"""
    try:
        w = body.get("权重", body.get("weight"))
        if w is None:
            raise routing.RouteError(400, "缺少权重")
        routing.set_weight(cid, int(w))
    except routing.RouteError as e:
        raise HTTPException(e.status, e.message)
    return {"结果": "已更新", "编号": cid, "权重": int(w)}
