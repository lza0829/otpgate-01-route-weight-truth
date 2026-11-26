from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from app.db import db
from app.services import routing as R
from app.services.common import audit, now_str


class _IntentionalRollback(Exception):
    pass


def _role_id(conn, role: str):
    r = conn.execute("SELECT id FROM channels WHERE role=? ORDER BY id LIMIT 1", (role,)).fetchone()
    return r["id"] if r else None


def reset_all() -> dict:
    with R.routing_lock:
        with db() as conn:
            conn.execute("UPDATE route_policy SET mode='权重', updated_at=? WHERE id=1", (now_str(),))
            conn.execute("UPDATE channels SET weight=80 WHERE role='主路'")
            conn.execute("UPDATE channels SET weight=20 WHERE role='备路'")
            audit(conn, "夹具", None, "复位", "权重复位 主80/备20，模式=权重，并归并真源")
            report = R.correct_to_truth_conn(conn)
            weights = [dict(r) for r in conn.execute("SELECT id,name,role,weight FROM channels ORDER BY id")]
        return {"结果": "已复位", "权重": weights, "纠偏": report}


def prepare_contention() -> dict:
    reset_all()
    created = R.create_send("137****0000", "登录", "[夹具]浏览器争用探针单")
    return {"sid": created["编号"], "投递单号": created["投递单号"], "当前": created["通道"]}


def _check(key: str, name: str, ok: bool, detail: str = "") -> dict:
    return {"key": key, "name": name, "ok": bool(ok), "detail": detail}


def scenario_change_first() -> dict:
    """先改权重，再点投递：投递当下必须按新权重新择路并重新物化。"""
    reset_all()
    with db() as conn:
        main_id = _role_id(conn, "主路")
        back_id = _role_id(conn, "备路")

    created = R.create_send("139****0101", "登录", "[夹具]先改权重再投")
    sid = created["编号"]
    pre_channel = created["通道"]

    R.set_weight(main_id, 10)
    R.set_weight(back_id, 90)
    disp = R.dispatch_send(sid)

    cr = R.build_cross_read(sid)
    mat_id = cr["验码单通道列"]["择路物化通道编号"]
    snap = cr["权重快照"]
    inv = {c["key"]: c for c in cr["invariants"]}
    checks = [
        _check("follow_new_weight", "投递命中新权重赢家(备90)", mat_id == back_id,
               f"物化通道编号={mat_id}，备路编号={back_id}，投递返回={disp.get('通道')}"),
        _check("reselect_at_dispatch", "投递当下覆盖建单预选", disp.get("重新择路") is True,
               f"建单预选={pre_channel}，投递命中={disp.get('通道')}"),
        _check("snapshot_frozen", "单上权重快照=投递当下10/90",
               snap["主路权重@投递"] == 10 and snap["备路权重@投递"] == 90,
               json.dumps(snap, ensure_ascii=False)),
        _check("trace_anchor", "轨迹权威锚点=物化列", cr["轨迹与物化一致"]),
        _check("bucket", "路况桶无差额", inv["road_bucket"]["ok"], inv["road_bucket"]["detail"]),
        _check("all_invariants", "三套账收束", all(c["ok"] for c in cr["invariants"])),
    ]
    return {
        "key": "change-first", "标题": "先改权重再投", "sid": sid,
        "ok": all(c["ok"] for c in checks), "checks": checks,
        "摘要": f"预选「{pre_channel}」→ 改 主10/备90 → 投递物化「{disp.get('通道')}」",
    }


def scenario_dispatch_first() -> dict:
    """先投递物化，再改权重：已投单通道与投递时权重快照都不得被偷改。"""
    reset_all()
    with db() as conn:
        main_id = _role_id(conn, "主路")
        back_id = _role_id(conn, "备路")

    created = R.create_send("139****0202", "支付", "[夹具]先投再改权重")
    sid = created["编号"]
    disp = R.dispatch_send(sid)

    before = R.build_cross_read(sid)
    mat_id = before["验码单通道列"]["择路物化通道编号"]
    other_id = back_id if mat_id == main_id else main_id

    # 事后把“未命中”的通道抬到 100、命中通道压到 0。
    R.set_weight(mat_id, 0)
    R.set_weight(other_id, 100)

    after = R.build_cross_read(sid)
    mat_id_after = after["验码单通道列"]["择路物化通道编号"]
    snap = after["权重快照"]
    inv = {c["key"]: c for c in after["invariants"]}
    checks = [
        _check("dispatched_main_8020", "80/20 下投递命中主路", mat_id == main_id,
               f"物化编号={mat_id} 主路={main_id} 返回={disp.get('通道')}"),
        _check("channel_immutable", "事后改权重不偷改已投单通道", mat_id_after == mat_id,
               f"改前={mat_id} 改后={mat_id_after}"),
        _check("snapshot_frozen", "快照仍冻结投递时80/20",
               snap["主路权重@投递"] == 80 and snap["备路权重@投递"] == 20,
               json.dumps(snap, ensure_ascii=False)),
        _check("registry_flips", "册写权重确已反转(命中0/另一100)",
               after["改权重事件痕"] and True, "通道册旁读可见 0/100，单仍落原通道"),
        _check("trace_anchor", "重放不改变物化通道", after["轨迹与物化一致"]),
        _check("all_invariants", "路况桶/轧差仍收束", all(c["ok"] for c in after["invariants"]),
               inv["road_bucket"]["detail"]),
    ]
    return {
        "key": "dispatch-first", "标题": "先投再改权重", "sid": sid,
        "ok": all(c["ok"] for c in checks), "checks": checks,
        "摘要": f"80/20 投递「{disp.get('通道')}」并冻结快照 → 改成 0/100 → 已投单通道不变",
    }


def _guarded(label, fn):
    try:
        data = fn()
        return {"label": label, "ok": True, "status": 200,
                "通道": data.get("通道") if isinstance(data, dict) else None}
    except R.RouteError as e:
        return {"label": label, "ok": False, "status": e.status, "msg": e.message,
                "expected": 400 <= e.status < 500}
    except Exception as e:  # noqa: BLE001 - 夹具要如实报告任何 500
        return {"label": label, "ok": False, "status": 500, "msg": repr(e), "unexpected": True}


def scenario_contention() -> dict:
    """权重写口 × 投递写口并发 + 同一单重复投递（并发双写），验证单赢家与无半截。"""
    reset_all()
    target = R.create_send("139****0303", "登录", "[夹具]并发双写-争用单")
    sid = target["编号"]
    extras = [R.create_send("139****0304", "登录", "[夹具]并发双写-Extra1")["编号"],
              R.create_send("139****0305", "登录", "[夹具]并发双写-Extra2")["编号"]]
    with db() as conn:
        main_id = _role_id(conn, "主路")
        back_id = _role_id(conn, "备路")

    jobs = []
    for i in range(6):
        jobs.append((f"重复投递#{i+1}", lambda i=i: R.dispatch_send(sid)))
    for j, xid in enumerate(extras):
        jobs.append((f"独立单投递{j+1}", lambda xid=xid: R.dispatch_send(xid)))
    for i, w in enumerate((72, 88, 65, 81)):
        jobs.append((f"并发改主权重->{w}", lambda w=w: R.set_weight(main_id, w)))
    for i, w in enumerate((28, 12, 35, 19)):
        jobs.append((f"并发改备权重->{w}", lambda w=w: R.set_weight(back_id, w)))

    with ThreadPoolExecutor(max_workers=10) as pool:
        outcomes = list(pool.map(lambda j: _guarded(j[0], j[1]), jobs))

    R.set_weight(main_id, 80)
    R.set_weight(back_id, 20)

    with db() as conn:
        inv = R.invariants_conn(conn)
    same = [o for o in outcomes if o["label"].startswith("重复投递")]
    winners = [o for o in same if o["ok"]]
    unexpected = [o for o in outcomes if o.get("unexpected") or o["status"] >= 500]
    weight_ok = [o for o in outcomes if o["label"].startswith("并发改") and o["ok"]]
    extra_ok = [o for o in outcomes if o["label"].startswith("独立单") and o["ok"]]

    checks = [
        _check("single_winner", "同一单6连投恰1个成功", len(winners) == 1,
               f"成功={len(winners)}，其余={len(same)-len(winners)} 个被状态/锁拒绝"),
        _check("extra_dispatched", "两张独立单各投递成功", len(extra_ok) == 2, f"成功 {len(extra_ok)}/2"),
        _check("weight_writes", "8 次并发权重写全部成功", len(weight_ok) == 8, f"成功 {len(weight_ok)}/8"),
        _check("no_500", "无500/无未预期异常", not unexpected,
               "；".join(o["msg"] for o in unexpected) or "全部为2xx或预期4xx"),
        _check("all_invariants", "并发后无半截、桶/快照零差额", all(c["ok"] for c in inv),
               " | ".join(f"{c['name']}:{c['detail']}" for c in inv)),
    ]
    return {
        "key": "contention", "标题": "并发双写（权重编辑 × 投递争用）", "sid": sid,
        "ok": all(c["ok"] for c in checks), "checks": checks,
        "invariants": inv, "outcomes": outcomes,
        "摘要": f"{len(jobs)} 个真实写口任务并发，单赢家={len(winners)}，未预期异常={len(unexpected)}",
    }


def inject_half_dirty(sid: int | None = None) -> dict:
    """模拟旧账式非原子双写：桶虚增 + 轨迹长出“第二账” + 轧差快照拧花。"""
    if sid is None:
        reset_all()
        c = R.create_send("139****0404", "登录", "[夹具]半截脏选路")
        sid = c["编号"]
        R.dispatch_send(sid)

    with R.routing_lock:
        with db() as conn:
            s = conn.execute("SELECT * FROM sends WHERE id=?", (sid,)).fetchone()
            if not s:
                raise R.RouteError(404, "投递单不存在")
            eff = s["failover_channel_id"] or s["channel_id"]
            conn.execute(
                "UPDATE road_buckets SET inflight=inflight+3, twisted=1 WHERE channel_id=?",
                (eff,),
            )
            other = conn.execute(
                "SELECT * FROM channels WHERE id<>? ORDER BY weight ASC, id DESC LIMIT 1",
                (s["channel_id"],),
            ).fetchone()
            if other:
                meta = {
                    "mode": "权重", "forced": False,
                    "weight_main": 999, "weight_backup": 0, "decisive_weight": 999,
                    "candidates": [],
                }
                # 半截双写最脏的一种：轨迹/重放臂不仅另立第二账，还抢写了一个
                # “权威锚点”指向另一通道。纠偏口必须用新的物化锚点把它压过去。
                R.add_trace(
                    conn, sid, "轨迹重放汇总(第二账)", meta, dict(other),
                    authoritative=1,
                    reason="半截双写：轨迹重放改口另一通道并抢写锚点，未同笔回写物化列（臂A不采纳此账）",
                )
            rep = R.replay_reconcile(conn)
            cal = rep["caliber"]
            cal["已送达"] = cal.get("已送达", 0) + 5
            cal["拧花标记"] = "half-write"
            conn.execute(
                """
                INSERT INTO reconcile_snapshot(id, caliber_json, twisted, updated_at)
                VALUES (1, ?, 1, ?)
                ON CONFLICT(id) DO UPDATE SET caliber_json=excluded.caliber_json, twisted=1
                """,
                (json.dumps(cal, ensure_ascii=False), now_str()),
            )
            audit(conn, "夹具", sid, "注入半截脏选路",
                  "路况桶+3、轨迹第二账、轧差快照虚增已送达5")
    return {"结果": "已注入半截脏选路", "sid": sid, "对读": R.build_cross_read(sid)}


def atomic_weight_and_dispatch(*, cid: int | None = None, weight: int = 90,
                               phone: str = "139****9911", fault: bool = False) -> dict:
    """写口探针：权重变更 + 建单/择路/投递/落桶/轧差 在同一事务；fault 时整体回滚。"""
    with R.routing_lock:
        with db() as conn:
            if cid is None:
                cid = _role_id(conn, "主路")
            row = R._channel(conn, cid)
            if not row:
                raise R.RouteError(404, "通道不存在")
            before_w = row["weight"]

        serial = None
        rolled = False
        try:
            with db() as conn:
                conn.execute("UPDATE channels SET weight=? WHERE id=?", (weight, cid))
                audit(conn, "权重", cid, "改权重", f"写口探针同笔 {before_w}→{weight}")
                ch, meta = R.choose_channel(conn)
                if not ch:
                    raise R.RouteError(400, "无可用通道")
                serial = R.make_serial(conn)
                now = now_str()
                cur = conn.execute(
                    """
                    INSERT INTO sends(serial, phone_mask, scene, status, channel_id, note,
                                      created_at, channel_materialized, materialized_at,
                                      pick_mode, weight_main, weight_backup, pick_weight)
                    VALUES (?, ?, '登录', '投递中', ?, '[探针]权重并投递同笔', ?, 1, ?, ?, ?, ?, ?)
                    """,
                    (serial, phone, ch["id"], now, now, meta["mode"],
                     meta["weight_main"], meta["weight_backup"], meta["decisive_weight"]),
                )
                sid = cur.lastrowid
                R.add_trace(conn, sid, "物化", meta, ch, authoritative=1,
                            reason="写口探针：权重变更与投递同笔物化")
                audit(conn, "投递单", sid, "投递", ch["name"])
                R.settle_conn(conn)
                if fault:
                    raise _IntentionalRollback()
        except _IntentionalRollback:
            rolled = True

        with db() as conn:
            after_w = R._channel(conn, cid)["weight"]
            exists = conn.execute("SELECT 1 FROM sends WHERE serial=?", (serial,)).fetchone()
        if fault:
            checks = [
                _check("rollback_weight", "故意失败后权重一并回滚", after_w == before_w,
                       f"前={before_w} 后={after_w}"),
                _check("rollback_send", "投递写口同笔回滚、无残单", exists is None,
                       f"serial={serial} 存在={bool(exists)}"),
            ]
        else:
            checks = [
                _check("committed_weight", "权重同笔提交", after_w == weight, f"权重={after_w}"),
                _check("committed_send", "投递单同笔提交", exists is not None, f"serial={serial}"),
            ]
        return {
            "结果": "整体回滚" if rolled else "同笔提交",
            "rolledBack": rolled, "serial": serial,
            "weightBefore": before_w, "weightAfter": after_w, "checks": checks,
            "ok": all(c["ok"] for c in checks),
        }
