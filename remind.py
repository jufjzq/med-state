import json
import os
import smtplib
import sys
from datetime import datetime, timezone, timedelta

REG = {"12h": 12, "8h": 8}          # 药名 -> 间隔小时
CST = timezone(timedelta(hours=8))  # 邮件正文用北京时间


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


state = load("state.json", {})
remind = load("remind.json", {})

now = datetime.now(timezone.utc)
events = state.get("events", [])

due = []
for dose, hours in REG.items():
    times = [e["at"] for e in events if e.get("dose") == dose]
    if not times:
        continue
    last = max(datetime.fromisoformat(t.replace("Z", "+00:00")) for t in times)
    next_at = last + timedelta(hours=hours)
    iso = next_at.astimezone(timezone.utc).isoformat()

    # 关键：同一个 nextAt 只发一次
    if now >= next_at and remind.get(dose) != iso:
        due.append((dose, next_at))
        remind[dose] = iso

if not due:
    print("nothing due")
    sys.exit(0)

lines = ["%s 那剂到点了（应服 %s）" % (d, t.astimezone(CST).strftime("%m-%d %H:%M"))
         for d, t in due]
body = "\n\n".join(lines)

user = os.environ["SMTP_USER"]
pwd = os.environ["SMTP_PASS"]
to = os.environ["MAIL_TO"]
host = os.environ.get("SMTP_HOST") or "smtp.qq.com"

msg = __import__("email.mime.text", fromlist=["MIMEText"]).MIMEText(body, "plain", "utf-8")
msg["Subject"] = "该吃药了 · " + " / ".join(d for d, _ in due)
msg["From"] = user
msg["To"] = to

with smtplib.SMTP_SSL(host, 465, timeout=30) as s:
    s.login(user, pwd)
    s.send_message(msg)

# 只有发信成功才落盘，失败时脚本抛异常退出，下一次重试
with open("remind.json", "w", encoding="utf-8") as f:
    json.dump(remind, f, ensure_ascii=False, indent=2)

print("sent:", body)
