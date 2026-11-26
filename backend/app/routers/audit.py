from __future__ import annotations
from fastapi import APIRouter, Query
from app.db import db, rows_to_list

router = APIRouter(tags=["审计"])


@router.get("/审计")
@router.get("/audit")
def list_audit(
    类别: str | None = None,
    动作: str | None = None,
    q: str | None = Query(default=None, description="备注/动作模糊词"),
    kind: str | None = None,
    action: str | None = None,
    limit: int = 200,
):
    # 兼容英文查询参数
    类别 = 类别 or kind
    动作 = 动作 or action
    where, params = [], []
    if 类别 and 类别 != "全部":
        where.append("kind = ?")
        params.append(类别)
    if 动作 and 动作 != "全部":
        where.append("action = ?")
        params.append(动作)
    if q:
        where.append("(note LIKE ? OR action LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]
    sql = "SELECT * FROM audit_events"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, min(limit, 1000)))
    with db() as conn:
        rows = rows_to_list(conn.execute(sql, params).fetchall())
    return [
        {
            "编号": r["id"],
            "类别": r["kind"],
            "关联": r["ref_id"],
            "动作": r["action"],
            "时间": r["created_at"],
            "备注": r["note"],
        }
        for r in rows
    ]
