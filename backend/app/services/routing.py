from __future__ import annotations

import json
import threading
from collections import Counter
from datetime import datetime

from app.db import db
from app.services.common import audit, now_str

# ─────────────────────────────────────────────────────────────────────────────
# 选路真源定臂（实现方自行择定，不向用户弹确认框）：
#   臂 A = materialized：以“投递当下”物化进 sends 的通道 + 权重快照为唯一真源。
#   route_traces 仅为附件/旁证；路况在途桶、轧差重放快照都是可由物化字段
#   整体重建的读模型缓存，拧花后由纠偏口归并回物化真源，禁止长期两套账。
# ─────────────────────────────────────────────────────────────────────────────
TRUTH_ARM = "materialized"
TRUTH_ARM_NO = "A"
TRUTH_NAME = "投递当下物化通道为准"
TRUTH_STATEMENT = (
    "臂A·物化为准：投递当下按当时权重/策略择路，并把命中通道与权重快照物化进验码单；"
    "事后改权重、补轨迹或重放都不偷改已投单通道。轨迹仅附件，路况桶与轧差一律跟物化字段重算。"
)

# 单进程单 uvicorn worker 部署下，串行化“权重写口 × 投递写口”，
# 杜绝 check-then-act 竞态与半截选路；DB 事务本身保证多表同笔成败。
routing_lock = threading.RLock()


class RouteError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# ── 基础工具 ─────────────────────────────────────────────────────────────────

def make_serial(conn) -> str:
    base = f"验{datetime.now().strftime('%Y%m%d%H%M%S')}"
    serial = base
    i = 1
    while conn.execute("SELECT 1 FROM sends WHERE serial=?", (serial,)).fetchone():
        serial = f"{base}{i:02d}"
        i += 1
    return serial


def effective_channel_id(row) -> int | None:
    """实际承载通道：熔断切备后是备通道，否则是物化择路通道。"""
    return row["failover_channel_id"] or row["channel_id"]


def _channel(conn, cid):
    return conn.execute("SELECT * FROM channels WHERE id=?", (cid,)).fetchone()


# ── 择路写口（读当下权重/策略，产出唯一决定 + 完整候选快照） ──────────────────

def choose_channel(conn):
    policy = conn.execute("SELECT mode FROM route_policy WHERE id=1").fetchone()
    mode = policy["mode"] if policy else "权重"
    rows = [dict(r) for r in conn.execute("SELECT * FROM channels ORDER BY id").fetchall()]
    main = next((r for r in rows if r["role"] == "主路"), None)
    backup = next((r for r in rows if r["role"] == "备路"), None)
    wm = main["weight"] if main else None
    wb = backup["weight"] if backup else None
    candidates = [
        {
            "通道编号": r["id"], "名称": r["name"], "角色": r["role"],
            "权重": r["weight"], "状态": r["status"],
        }
        for r in rows
    ]
    meta = {
        "mode": mode,
        "forced": mode in ("强制主路", "强制备路"),
        "weight_main": wm,
        "weight_backup": wb,
        "candidates": candidates,
    }
    enabled = [r for r in rows if r["status"] == "启用"]
    if mode == "强制主路":
        ch = next((r for r in enabled if r["role"] == "主路"), None)
        reason = "强制主路旁路：直接指定主路，不进入权重真源裁决"
    elif mode == "强制备路":
        ch = next((r for r in enabled if r["role"] == "备路"), None)
        reason = "强制备路旁路：直接指定备路，不进入权重真源裁决"
    else:
        ch = sorted(enabled, key=lambda r: (-r["weight"], r["id"]))[0] if enabled else None
        reason = "权重模式：启用通道中最高权重命中（同权按编号），权重数字真正决定写口"
    if ch is None:
        meta.update(channel=None, decisive_weight=None, reason=reason)
        return None, meta
    meta.update(channel=ch, decisive_weight=ch["weight"], reason=reason)
    return ch, meta


def add_trace(conn, send_id: int, stage: str, meta: dict, ch, *,
              authoritative: int = 0, reason: str | None = None) -> int:
    seq = conn.execute(
        "SELECT COALESCE(MAX(seq),0)+1 AS s FROM route_traces WHERE send_id=?",
        (send_id,),
    ).fetchone()["s"]
    cur = conn.execute(
        """
        INSERT INTO route_traces(
          send_id, seq, stage, policy_mode, truth_arm, weight_main, weight_backup,
          decisive_weight, candidates_json, channel_id, channel_name, role,
          forced, authoritative, reason, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            send_id, seq, stage, meta.get("mode", ""), TRUTH_ARM,
            meta.get("weight_main"), meta.get("weight_backup"),
            meta.get("decisive_weight"),
            json.dumps(meta.get("candidates", []), ensure_ascii=False),
            ch["id"] if ch else None,
            ch["name"] if ch else "",
            ch["role"] if ch else "",
            1 if meta.get("forced") else 0,
            authoritative,
            reason if reason is not None else meta.get("reason", ""),
            now_str(),
        ),
    )
    return cur.lastrowid


def list_traces(conn, send_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM route_traces WHERE send_id=? ORDER BY seq ASC, id ASC",
        (send_id,),
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["candidates"] = json.loads(d.pop("candidates_json") or "[]")
        except json.JSONDecodeError:
            d["candidates"] = []
        out.append(d)
    return out


# ── 路况在途桶（可整体重建的读模型） ─────────────────────────────────────────

def rebuild_buckets(conn) -> None:
    ts = now_str()
    conn.execute("UPDATE road_buckets SET inflight=0, twisted=0")
    conn.execute(
        """
        INSERT INTO road_buckets(channel_id, inflight, twisted, updated_at)
        SELECT COALESCE(failover_channel_id, channel_id) AS cid, COUNT(*), 0, ?
        FROM sends
        WHERE status='投递中'
          AND COALESCE(failover_channel_id, channel_id) IS NOT NULL
        GROUP BY cid
        ON CONFLICT(channel_id) DO UPDATE
          SET inflight=excluded.inflight, twisted=0, updated_at=excluded.updated_at
        """,
        (ts,),
    )
    conn.execute(
        "INSERT OR IGNORE INTO road_buckets(channel_id, inflight, twisted, updated_at) "
        "SELECT id, 0, 0, ? FROM channels",
        (ts,),
    )


def bucket_read(conn) -> list[dict]:
    channels = conn.execute("SELECT * FROM channels ORDER BY role, id").fetchall()
    stored = {
        r["channel_id"]: r
        for r in conn.execute("SELECT * FROM road_buckets").fetchall()
    }
    live = {
        r["cid"]: r["n"]
        for r in conn.execute(
            """
            SELECT COALESCE(failover_channel_id, channel_id) AS cid, COUNT(*) AS n
            FROM sends
            WHERE status='投递中'
              AND COALESCE(failover_channel_id, channel_id) IS NOT NULL
            GROUP BY cid
            """
        ).fetchall()
    }
    out = []
    for c in channels:
        rb = stored.get(c["id"])
        s_n = rb["inflight"] if rb else 0
        l_n = live.get(c["id"], 0)
        out.append({
            "通道编号": c["id"],
            "名称": c["name"],
            "角色": c["role"],
            "状态": c["status"],
            "存储在途": s_n,
            "重算在途": l_n,
            "差额": s_n - l_n,
            "拧花": bool(rb["twisted"]) if rb else False,
        })
    return out


# ── 轧差按物化字段重放（绝不按轨迹汇总改账） ─────────────────────────────────

def replay_reconcile(conn) -> dict:
    sends = conn.execute("SELECT * FROM sends ORDER BY id").fetchall()
    channels = {c["id"]: dict(c) for c in conn.execute("SELECT * FROM channels").fetchall()}

    status_count = Counter(s["status"] for s in sends)
    receipt_total = conn.execute("SELECT COUNT(*) c FROM receipts").fetchone()["c"]
    receipt_ok = conn.execute("SELECT COUNT(*) c FROM receipts WHERE result='成功'").fetchone()["c"]
    breaks = conn.execute("SELECT COUNT(*) c FROM break_events WHERE action='切备'").fetchone()["c"]

    per: dict[int, dict] = {}

    def bucket(cid):
        if cid not in per:
            c = channels.get(cid) if cid is not None else None
            per[cid] = {
                "通道编号": cid,
                "通道": c["name"] if c else "未物化",
                "角色": c["role"] if c else "-",
                "单数": 0, "待投递": 0, "投递中": 0, "已送达": 0,
                "已失败": 0, "已切备": 0, "回执": 0, "回执成功": 0,
            }
        return per[cid]

    for s in sends:
        cid = effective_channel_id(s)
        b = bucket(cid)
        b["单数"] += 1
        b[s["status"]] = b.get(s["status"], 0) + 1

    for r in conn.execute("SELECT * FROM receipts").fetchall():
        b = bucket(r["channel_id"])
        b["回执"] += 1
        if r["result"] == "成功":
            b["回执成功"] += 1

    per_channel = [per[k] for k in sorted(per, key=lambda x: (x is None, x or 0))]

    # 仅按原始择路物化列 channel_id 的分布（权重真源对读用），不参与实际承运轧差。
    selection_dist = Counter(s["channel_id"] for s in sends if s["channel_id"] is not None)
    selection_rows = [
        {
            "通道编号": cid,
            "通道": channels[cid]["name"] if cid in channels else str(cid),
            "角色": channels[cid]["role"] if cid in channels else "-",
            "物化择路单数": n,
        }
        for cid, n in sorted(selection_dist.items(), key=lambda kv: -kv[1])
    ]

    ok_n = status_count.get("已送达", 0)
    headline = {
        "投递申请数": len(sends),
        "已送达": ok_n,
        "已失败": status_count.get("已失败", 0),
        "已切备在途": status_count.get("已切备", 0),
        "回执条数": receipt_total,
        "回执成功": receipt_ok,
        "切备次数": breaks,
        "送达与回执差": ok_n - receipt_ok,
    }
    caliber = dict(headline)
    caliber["by_channel"] = {
        str(b["通道编号"]): {
            "单数": b["单数"], "送达": b["已送达"], "失败": b["已失败"],
            "回执": b["回执"], "回执成功": b["回执成功"],
        }
        for b in per_channel if b["通道编号"] is not None
    }
    return {
        "真源": TRUTH_ARM,
        "口径": "按 sends 物化的实际承运通道 COALESCE(切备列, 择路列) 重放，轨迹不汇总改账",
        "总览": headline,
        "按通道": per_channel,
        "择路物化分布": selection_rows,
        "caliber": caliber,
    }


def persist_snapshot(conn, rep: dict | None = None) -> None:
    rep = rep or replay_reconcile(conn)
    conn.execute(
        """
        INSERT INTO reconcile_snapshot(id, caliber_json, twisted, updated_at)
        VALUES (1, ?, 0, ?)
        ON CONFLICT(id) DO UPDATE SET
          caliber_json=excluded.caliber_json, twisted=0, updated_at=excluded.updated_at
        """,
        (json.dumps(rep["caliber"], ensure_ascii=False), now_str()),
    )


def _diff_caliber(old, new, prefix=""):
    diffs = []
    if isinstance(old, dict) and isinstance(new, dict):
        for k in sorted(set(old) | set(new)):
            p = f"{prefix}.{k}" if prefix else k
            if k not in old:
                diffs.append({"项": p, "快照": None, "重放": new[k]})
            elif k not in new:
                diffs.append({"项": p, "快照": old[k], "重放": None})
            else:
                diffs += _diff_caliber(old[k], new[k], p)
    elif old != new:
        diffs.append({"项": prefix or "值", "快照": old, "重放": new})
    return diffs


def snapshot_diff(conn, rep: dict | None = None):
    row = conn.execute("SELECT * FROM reconcile_snapshot WHERE id=1").fetchone()
    rep = rep or replay_reconcile(conn)
    if not row:
        return {"存在": False, "拧花": False, "差额": []}
    try:
        old = json.loads(row["caliber_json"] or "{}")
    except json.JSONDecodeError:
        old = {}
    diffs = _diff_caliber(old, rep["caliber"])
    return {"存在": True, "拧花": bool(row["twisted"]), "差额": diffs, "更新时间": row["updated_at"]}


def settle_conn(conn) -> None:
    """状态推进同笔收束读模型：路况桶 + 轧差快照在同一事务内对齐物化真源。"""
    rebuild_buckets(conn)
    persist_snapshot(conn)


# ── 不变量 / 纠偏 ───────────────────────────────────────────────────────────

def invariants_conn(conn) -> list[dict]:
    # 1) 已物化的单必须有与 channel_id 一致的权威锚点，且权重快照齐全。
    bad_sel = []
    rows = conn.execute(
        "SELECT * FROM sends WHERE materialized_at IS NOT NULL OR channel_materialized=1"
    ).fetchall()
    for s in rows:
        if not s["channel_id"]:
            bad_sel.append(f"{s['serial']}:已物化但无通道")
            continue
        if not s["pick_mode"] or s["weight_main"] is None or s["weight_backup"] is None:
            bad_sel.append(f"{s['serial']}:权重快照残缺(半截)")
        a = conn.execute(
            "SELECT channel_id FROM route_traces WHERE send_id=? AND authoritative=1 "
            "ORDER BY id DESC LIMIT 1",
            (s["id"],),
        ).fetchone()
        if not a:
            bad_sel.append(f"{s['serial']}:缺权威物化锚点")
        elif a["channel_id"] != s["channel_id"]:
            bad_sel.append(f"{s['serial']}:锚点与物化通道两账")
    sel_ok = not bad_sel

    # 2) 路况桶不得有差额。
    buckets = bucket_read(conn)
    bucket_drift = [b for b in buckets if b["差额"] != 0 or b["拧花"]]
    bucket_ok = not bucket_drift

    # 3) 轧差快照若存在，必须与重放一致。
    sd = snapshot_diff(conn)
    snap_ok = (not sd["存在"]) or (not sd["差额"] and not sd["拧花"])

    return [
        {
            "key": "materialized_anchor",
            "name": "物化列↔权威轨迹锚点",
            "ok": sel_ok,
            "detail": "全部一致" if sel_ok else "；".join(bad_sel[:8]),
        },
        {
            "key": "road_bucket",
            "name": "路况在途桶差额",
            "ok": bucket_ok,
            "detail": "桶与物化集合一致" if bucket_ok
            else "；".join(f"{b['名称']}差{b['差额']:+d}" for b in bucket_drift),
        },
        {
            "key": "reconcile_snapshot",
            "name": "轧差重放口径",
            "ok": snap_ok,
            "detail": "快照与物化重放一致" if snap_ok
            else ("快照被拧花；" if sd["拧花"] else "") + f"{len(sd['差额'])} 项差额",
        },
    ]


def correct_to_truth_conn(conn) -> dict:
    actions: list[str] = []
    before = invariants_conn(conn)

    sends = conn.execute("SELECT * FROM sends").fetchall()
    for s in sends:
        if not s["channel_id"]:
            continue
        anchor = conn.execute(
            "SELECT channel_id FROM route_traces WHERE send_id=? AND authoritative=1 "
            "ORDER BY id DESC LIMIT 1",
            (s["id"],),
        ).fetchone()
        need = (not anchor) or (anchor["channel_id"] != s["channel_id"])
        if need:
            ch = _channel(conn, s["channel_id"])
            meta = {
                "mode": s["pick_mode"] or "权重",
                "weight_main": s["weight_main"],
                "weight_backup": s["weight_backup"],
                "decisive_weight": s["pick_weight"],
                "candidates": [],
                "forced": (s["pick_mode"] or "") in ("强制主路", "强制备路"),
            }
            add_trace(
                conn, s["id"], "纠偏", meta, ch, authoritative=1,
                reason="半截双写纠偏：以验码单物化通道为唯一真源补立权威锚点；既有轨迹保留为附件，不删历史",
            )
            actions.append(f"{s['serial']} 归并到物化通道「{ch['name'] if ch else s['channel_id']}」")

    rebuild_buckets(conn)
    rep = replay_reconcile(conn)
    persist_snapshot(conn, rep)
    audit(conn, "真源纠偏", None, "归并物化真源",
          f"补锚 {len(actions)} 单；路况桶重建；轧差快照按物化重放")
    after = invariants_conn(conn)
    return {
        "真源": TRUTH_ARM,
        "动作": actions,
        "纠偏前检查": before,
        "纠偏后检查": after,
        "全部收敛": all(c["ok"] for c in after),
    }


def correct_all() -> dict:
    with routing_lock:
        with db() as conn:
            return correct_to_truth_conn(conn)


# ── 对读聚合（验码单旁读 / 探针共用） ────────────────────────────────────────

def build_cross_read(sid: int) -> dict:
    with db() as conn:
        s = conn.execute("SELECT * FROM sends WHERE id=?", (sid,)).fetchone()
        if not s:
            raise RouteError(404, "投递单不存在")
        s = dict(s)
        ch = _channel(conn, s["channel_id"]) if s["channel_id"] else None
        fo = _channel(conn, s["failover_channel_id"]) if s["failover_channel_id"] else None
        traces = list_traces(conn, sid)
        anchor = next((t for t in reversed(traces) if t["authoritative"]), None)
        traj_alt = None
        for t in reversed(traces):
            if str(t["stage"]).startswith("轨迹重放"):
                traj_alt = t
                break
        if traj_alt is None and traces:
            traj_alt = traces[-1]
        sd = snapshot_diff(conn)
        weight_audits = [
            dict(r) for r in conn.execute(
                "SELECT * FROM audit_events WHERE kind='权重' OR action='改权重' "
                "ORDER BY id DESC LIMIT 8"
            ).fetchall()
        ]
        buckets = bucket_read(conn)
        eff_id = s["failover_channel_id"] or s["channel_id"]
        return {
            "sid": sid,
            "投递单号": s["serial"],
            "状态": s["status"],
            "真源": TRUTH_ARM,
            "验码单通道列": {
                "择路物化通道编号": s["channel_id"],
                "择路物化通道": ch["name"] if ch else "-",
                "角色": ch["role"] if ch else "-",
                "实际承运通道编号": eff_id,
                "切备通道": fo["name"] if fo else "-",
                "已物化": bool(s["channel_materialized"]),
                "物化时间": s["materialized_at"],
            },
            "权重快照": {
                "择路模式": s["pick_mode"],
                "主路权重@投递": s["weight_main"],
                "备路权重@投递": s["weight_backup"],
                "命中权重": s["pick_weight"],
            },
            "轨迹": traces,
            "轨迹汇总另一臂候选": (
                None if not traj_alt else {
                    "stage": traj_alt["stage"],
                    "通道": traj_alt["channel_name"],
                    "通道编号": traj_alt["channel_id"],
                    "authoritative": bool(traj_alt["authoritative"]),
                }
            ),
            "轨迹与物化一致": bool(anchor and anchor["channel_id"] == s["channel_id"]),
            "路况桶": buckets,
            "本单通道桶差额": next(
                (b for b in buckets if b["通道编号"] == eff_id), None
            ),
            "轧差快照差": sd,
            "改权重事件痕": [
                {"编号": a["id"], "类别": a["kind"], "关联": a["ref_id"],
                 "动作": a["action"], "时间": a["created_at"], "备注": a["note"]}
                for a in weight_audits
            ],
            "invariants": invariants_conn(conn),
        }


# ── 主路 / 备路观感探针（干跑择路，不写库） ──────────────────────────────────

def primary_backup_probe() -> dict:
    with routing_lock:
        with db() as conn:
            mode_row = conn.execute("SELECT * FROM route_policy WHERE id=1").fetchone()
            mode = mode_row["mode"] if mode_row else "权重"
            ch, meta = choose_channel(conn)
            buckets = {b["通道编号"]: b for b in bucket_read(conn)}
            rows = conn.execute("SELECT * FROM channels ORDER BY role, id").fetchall()
            cards = []
            for r in rows:
                mat = conn.execute(
                    "SELECT COUNT(*) c FROM sends WHERE channel_id=?", (r["id"],)
                ).fetchone()["c"]
                cards.append({
                    "通道编号": r["id"],
                    "名称": r["name"],
                    "角色": r["role"],
                    "状态": r["status"],
                    "册写权重": r["weight"],
                    "当下干跑命中": bool(ch and ch["id"] == r["id"]),
                    "物化择路单数": mat,
                    "在途桶": buckets.get(r["id"], {}).get("重算在途", 0),
                    "桶差额": buckets.get(r["id"], {}).get("差额", 0),
                })
            expected = None
            if mode == "权重":
                en = [r for r in rows if r["status"] == "启用"]
                if en:
                    expected = sorted(en, key=lambda r: (-r["weight"], r["id"]))[0]["id"]
            consistent = True
            verdict = ""
            if mode == "权重":
                consistent = bool(ch and ch["id"] == expected)
                verdict = (
                    "权重数字与择路观感一致：最高权重启用通道即被命中"
                    if consistent else "观感错位：册写权重与实际择路不符"
                )
            else:
                verdict = f"当前为{mode}强制旁路，不参与权重真源裁决；权重数字仅登记"
            return {
                "真源": TRUTH_ARM,
                "模式": mode,
                "强制旁路": meta["forced"],
                "干跑命中": ch["name"] if ch else None,
                "干跑命中编号": ch["id"] if ch else None,
                "裁决理由": meta["reason"],
                "通道观感": cards,
                "权重观感一致": consistent,
                "结论": verdict,
            }


# ── 自包含写口（路由薄封装 + 夹具并发直接打这些同一写口） ────────────────────

def update_channel(cid: int, status=None, weight=None, concurrency_limit=None) -> dict:
    with routing_lock:
        with db() as conn:
            row = _channel(conn, cid)
            if not row:
                raise RouteError(404, "通道不存在")
            new_status = status if status is not None else row["status"]
            if new_status not in ("启用", "熔断中", "停用"):
                raise RouteError(400, "状态非法")
            new_weight = weight if weight is not None else row["weight"]
            if not (0 <= new_weight <= 100):
                raise RouteError(400, "权重须在 0..100")
            new_lim = concurrency_limit if concurrency_limit is not None else row["concurrency_limit"]
            if new_lim < 1:
                raise RouteError(400, "并发上限须 ≥1")
            conn.execute(
                "UPDATE channels SET status=?, weight=?, concurrency_limit=? WHERE id=?",
                (new_status, new_weight, new_lim, cid),
            )
            if weight is not None and weight != row["weight"]:
                audit(conn, "权重", cid, "改权重",
                      f"{row['name']} 权重 {row['weight']}→{new_weight}")
            audit(conn, "通道", cid, "变更", f"{new_status}/{new_weight}")
            return {"结果": "已更新", "编号": cid, "权重": new_weight, "状态": new_status}


def set_weight(cid: int, weight: int) -> dict:
    return update_channel(cid, weight=weight)


def create_send(phone_mask: str, scene: str = "登录", note: str = "") -> dict:
    with routing_lock:
        with db() as conn:
            ch, meta = choose_channel(conn)
            if not ch:
                raise RouteError(400, "无可用通道")
            serial = make_serial(conn)
            now = now_str()
            cur = conn.execute(
                """
                INSERT INTO sends(serial, phone_mask, scene, status, channel_id, note, created_at)
                VALUES (?, ?, ?, '待投递', ?, ?, ?)
                """,
                (serial, phone_mask, scene, ch["id"], note, now),
            )
            sid = cur.lastrowid
            add_trace(conn, sid, "预选", meta, ch, authoritative=0,
                       reason="建单时按当下权重预选；投递点击时才权威物化")
            audit(conn, "投递单", sid, "创建", serial)
            return {"编号": sid, "投递单号": serial, "通道": ch["name"]}


def dispatch_send(sid: int) -> dict:
    with routing_lock:
        with db() as conn:
            s = conn.execute("SELECT * FROM sends WHERE id=?", (sid,)).fetchone()
            if not s:
                raise RouteError(404, "投递单不存在")
            if s["status"] not in ("待投递", "已切备"):
                raise RouteError(409, f"当前状态不可投递：{s['status']}")
            now = now_str()

            if s["status"] == "已切备" and s["failover_channel_id"]:
                ch = _channel(conn, s["failover_channel_id"])
                if not ch or ch["status"] != "启用":
                    raise RouteError(400, "切备目标通道不可用")
                ch = dict(ch)
                ch_id = ch["id"]
                inflight = conn.execute(
                    "SELECT COUNT(*) c FROM sends WHERE status='投递中' "
                    "AND COALESCE(failover_channel_id, channel_id)=?",
                    (ch_id,),
                ).fetchone()["c"]
                if inflight >= ch["concurrency_limit"]:
                    raise RouteError(409, "通道并发已满")
                conn.execute(
                    "UPDATE sends SET status='投递中', sent_at=? WHERE id=?",
                    (now, sid),
                )
                meta = {
                    "mode": s["pick_mode"] or "权重", "forced": False,
                    "weight_main": s["weight_main"], "weight_backup": s["weight_backup"],
                    "decisive_weight": s["pick_weight"], "candidates": [],
                }
                add_trace(conn, sid, "切备投递", meta, ch, authoritative=0,
                           reason="按熔断已择备通道重投（熔断切备另立，不参与权重真源裁决）")
                audit(conn, "投递单", sid, "投递", ch["name"])
                settle_conn(conn)
                return {"结果": "投递中", "通道": ch["name"], "真源": TRUTH_ARM, "切备重投": True}

            # 待投递：在“投递当下”重新读权重并权威物化（即使建单时预选过）。
            ch, meta = choose_channel(conn)
            if not ch:
                raise RouteError(400, "无可用通道")
            inflight = conn.execute(
                "SELECT COUNT(*) c FROM sends WHERE status='投递中' "
                "AND COALESCE(failover_channel_id, channel_id)=?",
                (ch["id"],),
            ).fetchone()["c"]
            if inflight >= ch["concurrency_limit"]:
                raise RouteError(409, "通道并发已满")

            prev_id = s["channel_id"]
            reselected = bool(prev_id and prev_id != ch["id"])
            conn.execute(
                """
                UPDATE sends SET status='投递中', channel_id=?, sent_at=?,
                  channel_materialized=1, materialized_at=?, pick_mode=?,
                  weight_main=?, weight_backup=?, pick_weight=?
                WHERE id=?
                """,
                (
                    ch["id"], now, now, meta["mode"],
                    meta["weight_main"], meta["weight_backup"],
                    meta["decisive_weight"], sid,
                ),
            )
            add_trace(
                conn, sid, "物化", meta, ch, authoritative=1,
                reason=meta["reason"] + (
                    "；投递当下权重新政，覆盖建单预选" if reselected else ""
                ),
            )
            audit(conn, "投递单", sid, "投递", ch["name"])
            settle_conn(conn)
            return {
                "结果": "投递中", "通道": ch["name"], "真源": TRUTH_ARM,
                "重新择路": reselected,
                "权重快照": {
                    "主路": meta["weight_main"], "备路": meta["weight_backup"],
                    "命中": meta["decisive_weight"],
                },
            }
