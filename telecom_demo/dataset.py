"""从课堂案例与固定种子的背景样本构造同一份 SQLite 数据。"""
import csv
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
OUTPUT = DATA.parent / "output"
DB = OUTPUT / "broadband.sqlite"

SCHEMA = """
CREATE TABLE access(account TEXT PRIMARY KEY, district TEXT, site TEXT, pon_id TEXT,
                    onu_id TEXT, speed_mbps INTEGER, UNIQUE(pon_id, onu_id));
CREATE TABLE calls(case_id TEXT PRIMARY KEY, account TEXT, received_at TEXT, channel TEXT,
                   verified INTEGER, transcript TEXT);
CREATE TABLE alarms(alarm_id TEXT PRIMARY KEY, pon_id TEXT, alarm_type TEXT,
                    raised_at TEXT, cleared_at TEXT);
CREATE TABLE orders(order_id TEXT PRIMARY KEY, account TEXT, opened_at TEXT,
                    closed_at TEXT, team TEXT);
CREATE TABLE callbacks(case_id TEXT, contacted_at TEXT, outcome TEXT, note TEXT,
                       PRIMARY KEY(case_id, contacted_at));
CREATE TABLE public_stats(scope TEXT, year INTEGER, metric TEXT, wan_accounts REAL, source TEXT,
                          PRIMARY KEY(scope, year, metric));
CREATE INDEX calls_time ON calls(received_at);
CREATE INDEX orders_by_account ON orders(account);
"""


def read_csv(name):
    with (DATA / f"{name}.csv").open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def build_database():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    for name in ("access", "calls", "alarms", "orders", "callbacks", "public_stats"):
        rows = read_csv(name)
        fields = [col[1] for col in db.execute(f"PRAGMA table_info({name})")]
        if list(rows[0]) != fields:
            raise ValueError(f"{name}.csv 列名或顺序有误，预期 {fields}")
        db.executemany(f"INSERT INTO {name} VALUES ({','.join('?' for _ in fields)})",
                       ([value or None for value in row.values()] for row in rows))
    add_background(db)
    db.commit()
    return db


def add_background(db):
    """补足 1,000 户台账和前六天的分析样本。抽样偏重故障，不可据此估算故障率。"""
    rng = random.Random(20260607)
    # 仅千兆档的占比参考公开的全国量级。区、站点、报障、维修及时间均为虚构。
    stats = dict(db.execute("SELECT metric, wan_accounts FROM public_stats "
                            "WHERE scope='中国移动全国' AND year=2024"))
    target = round(1000 * stats["千兆家庭宽带客户"] / stats["家庭宽带客户"])
    count, gigabit = db.execute("SELECT count(*), sum(speed_mbps >= 1000) FROM access").fetchone()
    extra_gigabit = target - gigabit
    speeds = [1000] * extra_gigabit + rng.choices([300, 500], k=1000 - count - extra_gigabit)
    rng.shuffle(speeds)
    locations = [("吴中区", "WZ"), ("苏州工业园区", "SIP"), ("姑苏区", "GS"), ("相城区", "XC")]
    accounts = []
    for i, speed in enumerate(speeds):
        port, onu = divmod(i, 32)
        district, code = locations[port % len(locations)]
        account = f"B{i+1:04}"
        accounts.append(account)
        db.execute("INSERT INTO access VALUES (?,?,?,?,?,?)",
                   (account, district, f"模拟片区{port+1:02}", f"{code}-OLT10/2/{port+1}", str(onu+1), speed))

    # 前六天的背景仅用于统计，避免把模板当成模型评测集。每天抽取若干首报，再加部分复报。
    daily = [(23, 3), (35, 5), (24, 3), (32, 6), (29, 5), (42, 9)]
    for day, (first, repeats) in enumerate(daily, start=1):
        for i, account in enumerate(rng.sample(accounts, first)):
            uid = f"{day:02}{i+1:02}"
            start = datetime(2026, 6, day, rng.choice([8, 10, 13, 18, 19, 20, 21]),
                             rng.randrange(60), rng.randrange(60))
            text = rng.choice(["家里突然断网了。", "网课一直掉线。", "光猫闪红灯。", "电视和电脑都没网。"])
            if i >= repeats and rng.random() < 0.3:
                text = rng.choice(["卧室 WiFi 卡，有线正常。", "手机连 WiFi 看视频总缓冲，电脑插线没问题。"])
            db.execute("INSERT INTO calls VALUES (?,?,?,?,1,?)",
                       (f"BG-{uid}", account, str(start), rng.choice(["热线", "在线客服"]), "用户：" + text))
            if "WiFi" in text:
                continue
            opened = start + timedelta(minutes=rng.randint(2, 8))
            end = start + timedelta(minutes=rng.randint(65, 185))
            db.execute("INSERT INTO orders VALUES (?,?,?,?,?)",
                       (f"BG-W{uid}", account, str(opened), str(end), "片区装维"))
            if i < repeats:
                repeat_at = start + timedelta(minutes=rng.randint(12, 58))
                db.execute("INSERT INTO calls VALUES (?,?,?,'热线',1,?)",
                           (f"BG-R{uid}", account, str(repeat_at), "用户：上次报过了，请催一下。"))
