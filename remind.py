import json
import os
import smtplib
import sys
from email.mime.text import MIMEText
from datetime import datetime, timezone, timedelta

REG = {"12h": 12, "8h": 8}          # 药名 -> 间隔小时
CST = timezone(timedelta(hours=8))  # 邮件正文用北京时间


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def send_mail(subject, body, user, pwd, to, host):
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = to
    with smtplib.SMTP_SSL(host, 465, timeout=30) as s:
        s.login(user, pwd)
        s.send_message(msg)


state = load("state.json", {})
remind = load("remind.json", {})

now = datetime.now(timezone.utc)
events = state.get("events", [])

# 手动触发时置 true：跳过“到点判断”，直接发一封测试信，且不改 remind.json
force = os.environ.get("FORCE", "").strip().lower() in ("1", "true", "yes", "on")

due = []
for dose, hours in REG.items():
    times = [e["at"] for e in events if e.get("dose") == dose]
    if not times:
        continue

    last = max(datetime.fromisoformat(t.replace("Z", "+00:00")) for t in times)
    next_at = last + timedelta(hours=hours)
    iso = next_at.astimezone(timezone.utc).isoformat()

    # 关键：同一个 nextAt 只发一次，否则每 5 分钟一封
    if now >= next_at and remind.get(dose) != iso:
        due.append((dose, next_at))
        remind[dose] = iso

user = os.environ["SMTP_USER"]
pwd = os.environ["SMTP_PASS"]
to = os.environ["MAIL_TO"]
host = os.environ.get("SMTP_HOST") or "smtp.qq.com"

# ---------- 测试路径：手动强制发信，用来验证 SMTP 配置 ----------
# 临时开关：True = 每次运行都发一封运行报告（用来验证 cron 是否会自己跑）
# 验证完请改成 False，恢复正常逻辑
ALWAYS_SEND = False

if force or ALWAYS_SEND:
    lines = [
        "这是一封测试邮件，用来验证 GitHub Actions 的 SMTP 配置。",
        "",
        "发送时间（北京时间）：" + now.astimezone(CST).strftime("%Y-%m-%d %H:%M:%S"),
        "发信账号：" + user,
        "收信账号：" + to,
        "SMTP 服务器：" + host + ":465",
        "",
        "当前 remind.json：" + json.dumps(remind, ensure_ascii=False),
    ]
    if due:
        lines.append("")
        lines.append("注意：此刻本来就有到点的药 —— " + " / ".join(
            "%s（应服 %s）" % (d, t.astimezone(CST).strftime("%m-%d %H:%M")) for d, t in due))
    else:
        lines.append("")
        lines.append("本次没有任何药到点。")
    body = "\n".join(lines)

    subject = "【测试】服药提醒 · SMTP 连通性验证" if force else (
        "【运行报告】" + now.astimezone(CST).strftime("%m-%d %H:%M") + " 这次执行跑了")
    if ALWAYS_SEND and not force:
        lines.insert(0, "这是每 5 分钟一次的运行报告，用来验证 GitHub Actions 的 cron 是否在自动执行。")
        body = "\n".join(lines)

    try:
        send_mail(subject, body, user, pwd, to, host)
    except Exception as e:
        print("TEST FAILED:", type(e).__name__, e)
        sys.exit(1)

    print("test sent to:", to)
    sys.exit(0)
# ---------- 测试路径结束 ----------

if not due:
    print("nothing due")
    sys.exit(0)

body = "\n\n".join(
    "%s 那剂到点了（应服 %s）" % (d, t.astimezone(CST).strftime("%m-%d %H:%M"))
    for d, t in due
)

send_mail("该吃药了 · " + " / ".join(d for d, _ in due), body, user, pwd, to, host)

# 只有发信成功才落盘；发信失败脚本会抛异常，标记不更新，下次重试
with open("remind.json", "w", encoding="utf-8") as f:
    json.dump(remind, f, ensure_ascii=False, indent=2)

print("sent:", body)
