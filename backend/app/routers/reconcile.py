from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services import routing

router = APIRouter(tags=["对账"])


@router.get("/对账")
def reconcile():
    with routing.routing_lock:
        with db() as conn:
            rep = routing.replay_reconcile(conn)
            sd = routing.snapshot_diff(conn, rep)
    # 顶层保留既有标量口径，避免破坏旧读取方；另附真源重放结构。
    return {
        **rep["总览"],
        "真源": routing.TRUTH_ARM,
        "重放口径": rep["口径"],
        "按通道": rep["按通道"],
        "择路物化分布": rep["择路物化分布"],
        "快照差": sd,
    }


@router.get("/轧差/重放")
def replay_get():
    with routing.routing_lock:
        with db() as conn:
            rep = routing.replay_reconcile(conn)
            sd = routing.snapshot_diff(conn, rep)
    return {"真源": routing.TRUTH_ARM, **rep, "快照差": sd}


@router.post("/轧差/重放")
def replay_persist():
    """按物化真源重放并把结果落为快照缓存（清掉轧差重放差额）。"""
    with routing.routing_lock:
        with db() as conn:
            rep = routing.replay_reconcile(conn)
            routing.persist_snapshot(conn, rep)
            sd = routing.snapshot_diff(conn, rep)
    return {"结果": "已按物化真源重放并落缓存", "真源": routing.TRUTH_ARM, **rep, "快照差": sd}


@router.post("/轧差/纠偏")
def reconcile_correct():
    return routing.correct_all()
