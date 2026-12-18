"""有新的限免遊戲就發到 Threads。

只用 Python 內建函式庫(不裝第三方套件),在 GitHub Actions 的 threads 工作裡執行。
- THREADS_LIVE=1 才真的發文;其他情況只產生草稿(印在 Actions 的摘要頁),不發文也不記錄。
- 已發過的遊戲記在 threads_posted.json,不會重複發。
- 只發「現在就能領」的;跳過即將免費、已結束、台灣可能不適用(tw_warn)或第三方商店送的金鑰(常鎖地區)、DLC。
  前兩種要使用者確認後,把名稱加進 threads_approve.json 才發。
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

API = "https://graph.threads.net/v1.0"
SITE = "https://boomboomkai.github.io/game-radar/"
POSTED_FILE = "threads_posted.json"
APPROVE_FILE = "threads_approve.json"   # 使用者同意發的「台灣可能不適用」遊戲
MAX_PER_RUN = 3          # 一次最多發幾篇,避免洗版
TW = timezone(timedelta(hours=8))
WEEK = "一二三四五六日"


def parse_time(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def key_of(item):
    return (item.get("platform", "") + "|" + item.get("title", "")).strip().lower()


def load_approved():
    """台灣可能不適用的遊戲,要使用者點頭才發:把遊戲名稱加進 threads_approve.json。"""
    try:
        with open(APPROVE_FILE, encoding="utf-8") as f:
            return {t.strip().lower() for t in json.load(f)}
    except FileNotFoundError:
        return set()


def eligible(item, now, approved=frozenset()):
    # 第三方商店(例如 Fanatical)的金鑰常鎖地區,但來源資料不會寫(Breathedge 就是台灣不能啟用)
    unsure = item.get("tw_warn") or "金鑰" in (item.get("note") or "")
    if unsure and (item.get("title") or "").strip().lower() not in approved:
        return False
    title = item.get("title") or ""
    if not title or re.search(r"\(DLC\)|mystery game", title, re.I):
        return False
    start, end = parse_time(item.get("start")), parse_time(item.get("end"))
    if end and end <= now:
        return False
    if item.get("status") == "next" or (start and start > now):
        return False
    return True


def compose(item):
    plat = item.get("platform", "")
    lines = [f"🎮 限時免費｜{plat}", f"《{item['title']}》"]
    end = parse_time(item.get("end"))
    if end:
        t = end.astimezone(TW)
        lines.append(f"⏰ 免費到 {t.month}/{t.day}（{WEEK[t.weekday()]}）{t:%H:%M}（台灣時間）")
    desc = (item.get("desc") or "").strip()
    if desc.startswith("原價"):
        lines.append(f"💰 {desc}，現在 0 元")
    lines.append(f"👉 領取：{item['url']}")
    lines.append("")
    lines.append(f"每天的限免、特價整理在遊戲偵查隊：{SITE}")
    lines.append("#限免遊戲")
    return "\n".join(lines)[:500]


def api(method, path, token, **params):
    params["access_token"] = token
    data = urllib.parse.urlencode(params).encode()
    url = f"{API}/{path}"
    if method == "GET":
        req = urllib.request.Request(f"{url}?{data.decode()}")
    else:
        req = urllib.request.Request(url, data=data, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        body = body.replace(token, "***")   # 錯誤訊息裡不能出現權杖
        raise RuntimeError(f"Threads API {e.code}: {body[:300]}") from None


def publish_container(token, creation):
    time.sleep(10)   # 官方建議建立後等一下再發布,讓圖片處理完
    for attempt in range(3):
        try:
            return api("POST", "me/threads_publish", token, creation_id=creation)["id"]
        except RuntimeError:
            if attempt == 2:
                raise
            time.sleep(20)


def publish(token, item, text):
    img = item.get("image")
    creation = None
    if img:
        try:
            creation = api("POST", "me/threads", token, media_type="IMAGE", image_url=img, text=text)["id"]
        except RuntimeError as e:
            print(f"  圖片貼文失敗,改發純文字:{e}")
    if not creation:
        creation = api("POST", "me/threads", token, media_type="TEXT", text=text)["id"]
    return publish_container(token, creation)


def summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def main():
    live = os.environ.get("THREADS_LIVE") == "1"
    token = os.environ.get("THREADS_TOKEN", "").strip()
    now = datetime.now(timezone.utc)

    with open("data.json", encoding="utf-8") as f:
        data = json.load(f)
    try:
        with open(POSTED_FILE, encoding="utf-8") as f:
            posted = json.load(f)
    except FileNotFoundError:
        posted = {}

    approved = load_approved()
    todo = [i for i in data.get("free", []) if eligible(i, now, approved) and key_of(i) not in posted]
    print(f"{'正式發文' if live else '草稿模式'}:有 {len(todo)} 款新的限免")
    summary(f"## Threads {'發文' if live else '草稿(沒有真的發出去)'}:{len(todo)} 款\n")

    if live and todo and not token:
        sys.exit("缺少 THREADS_TOKEN,請到 GitHub Secrets 設定")
    if token:
        me = api("GET", "me", token, fields="id,username")   # 先確認權杖還有效(只讀,不會發文)
        print(f"權杖有效,帳號:@{me.get('username')}")
        summary(f"權杖有效,帳號:@{me.get('username')}\n")

    try:
        post_all(todo, live, token, posted, now)
    finally:
        if live:
            save(posted)


def post_all(todo, live, token, posted, now):
    done = 0
    for item in todo:
        text = compose(item)
        summary("```\n" + text + "\n```\n")
        print("-" * 40 + "\n" + text)
        if not live:
            continue
        if done >= MAX_PER_RUN:
            print("  本次已達上限,剩下的下次再發")
            break
        post_id = publish(token, item, text)
        posted[key_of(item)] = {"title": item["title"], "post": post_id, "at": now.isoformat(timespec="seconds")}
        done += 1
        print(f"  已發出:{post_id}")
        time.sleep(30)



def save(posted):
    # 中途出錯也會存檔,已發過的不會重發;只保留最近 300 筆
    keep = dict(sorted(posted.items(), key=lambda kv: kv[1].get("at", ""))[-300:])
    with open(POSTED_FILE, "w", encoding="utf-8") as f:
        json.dump(keep, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
