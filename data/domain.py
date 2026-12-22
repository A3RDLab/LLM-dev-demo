"""课堂规则 v1。所有工具用报障编号定位时点，只读，不访问现网。"""
from datetime import datetime, timedelta
from threading import local

from .dataset import build_database, read_csv

DEFAULT_CASE = "SZ-001"
WINDOW_MINUTES = 30
MIN_HOUSEHOLDS = 3


_thread = local()


def snapshot():
    """LangGraph 的并行工具各用本线程的只读连接，固定种子保证数据一致。"""
    if not hasattr(_thread, "db"):
        db = build_database()
        db.execute("PRAGMA query_only=ON")
        _thread.db = db
    return _thread.db


def get_case(case_id: str) -> dict:
    row = snapshot().execute("SELECT case_id, received_at, channel, verified, transcript "
                             "FROM calls WHERE case_id=? AND case_id LIKE 'SZ-%'", (case_id,)).fetchone()
    if not row:
        raise ValueError(f"请使用课堂案例编号（如 {DEFAULT_CASE}），未找到 {case_id}")
    return dict(row)


def reference_intake(case_id: str) -> dict:
    for row in read_csv("reference"):
        if row["case_id"] == case_id:
            row.pop("expected_action")
            for key in ("red_light", "wired_ok"):
                row[key] = {"": None, "0": False, "1": True}[row[key]]
            return row
    raise ValueError(f"缺少 {case_id} 参考标注")


def lookup_access(case_id: str) -> dict:
    """核验来话，返回本户资源映射。"""
    if not get_case(case_id)["verified"]:
        return {"code": 403, "message": "身份未核验，请转人工补核"}
    row = snapshot().execute("SELECT a.* FROM calls c JOIN access a USING(account) WHERE c.case_id=?",
                             (case_id,)).fetchone()
    if not row or not (row["pon_id"] or "").strip():
        return {"code": 404, "message": "未找到接入映射，请转人工核对资源"}
    return dict(row)


def lookup_outage(case_id: str) -> dict:
    """同一 PON、已核验、含本次。告警清除时刻起不再有效。"""
    access = lookup_access(case_id)
    if "code" in access:
        return access
    port, end = access["pon_id"], get_case(case_id)["received_at"]
    start = str(datetime.fromisoformat(end) - timedelta(minutes=WINDOW_MINUTES))
    db = snapshot()
    calls, households = db.execute("""
        SELECT count(*), count(DISTINCT c.account)
        FROM calls c JOIN access a USING(account)
        WHERE a.pon_id=? AND c.verified=1 AND c.received_at BETWEEN ? AND ?
    """, (port, start, end)).fetchone()
    alarms = db.execute("""
        SELECT alarm_id, alarm_type, raised_at FROM alarms
        WHERE pon_id=? AND raised_at<=? AND (cleared_at IS NULL OR cleared_at>?)
        ORDER BY raised_at
    """, (port, end, end))
    return {"from": start, "through": end, "calls": calls, "households": households,
            "active_alarms": [dict(row) for row in alarms]}


def lookup_order(case_id: str) -> dict:
    """同一账号在受理时刻仍未办结的工单，不展示未来办结时间。"""
    access = lookup_access(case_id)
    if "code" in access:
        return access
    now = get_case(case_id)["received_at"]
    orders = snapshot().execute("""
        SELECT order_id, opened_at, team FROM orders
        WHERE account=? AND opened_at<=? AND (closed_at IS NULL OR closed_at>?)
        ORDER BY opened_at
    """, (access["account"], now, now))
    return {"open_orders": [dict(row) for row in orders]}


def decide(case_id: str, intake: dict | None = None) -> dict:
    """按优先级给出建议。模型字段只能影响单户分支，不能修改核验状态和网络证据。"""
    access = lookup_access(case_id)
    if "code" in access:
        return manual(access)
    return assess(case_id, intake, access, lookup_outage(case_id), lookup_order(case_id))


def manual(access: dict) -> dict:
    return {"action": "MANUAL", "sop": "SOP-01", "reason": access["message"], "evidence": {}}


def assess(case_id: str, intake: dict | None, access: dict, outage: dict, order: dict) -> dict:
    """实验 4 直接消费本轮工具返回值，离线批量评估也用这套规则。"""
    if intake is None:
        intake = reference_intake(case_id)
    if intake["case_id"] != case_id:
        raise ValueError("抽取结果不属于当前来话")
    orders = order["open_orders"]
    if outage["active_alarms"] and outage["households"] >= MIN_HOUSEHOLDS:
        action, sop = "GROUP_REVIEW", "SOP-02"
        reason = (f"同端口有活动告警，{WINDOW_MINUTES} 分钟内 {outage['households']} 户报障。"
                  "疑似共障，建议关联告警交网络值班复核，不重复派单。")
    elif orders:
        action, sop, reason = "FOLLOW_UP", "SOP-03", "已有在途维修单，建议追加本次情况并催办原单。"
    elif intake["symptom"] == "仅无线慢" and intake["wired_ok"] is True:
        action, sop, reason = "WIFI_GUIDE", "SOP-04", "仅无线慢且有线正常，建议先做家庭网络排查。"
    else:
        action, sop, reason = "FIELD_REVIEW", "SOP-05", "单户问题，建议补齐缺失信息后交装维核查。"
    return {"action": action, "sop": sop, "reason": reason,
            "evidence": {"access": access, "outage": outage, "open_orders": orders,
                         "intake": {"source": "reference", **intake}}}
