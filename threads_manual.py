"""手動發一篇 Threads(宣傳文之類),內容放在 threads_manual.json:{"text": "...", "image": "https://..."}。

由 .github/workflows/threads-manual.yml 手動觸發執行,共用 threads_post.py 的發文函式。
"""
import json
import os
import sys
import time
import urllib.request

import threads_post as tp


def wait_image(url):
    # 圖片剛推上 GitHub Pages 需要一點時間才會生效,先確認網址打得開
    for _ in range(20):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(15)
    return False


def main():
    token = os.environ.get("THREADS_TOKEN", "").strip()
    if not token:
        sys.exit("缺少 THREADS_TOKEN")
    with open("threads_manual.json", encoding="utf-8") as f:
        post = json.load(f)
    text = post["text"][:500]
    image = post.get("image")
    if image and not wait_image(image):
        sys.exit(f"圖片網址打不開:{image}")
    me = tp.api("GET", "me", token, fields="id,username")
    print(f"帳號:@{me.get('username')}\n{text}")
    post_id = tp.publish(token, {"image": image}, text)
    print(f"已發出:{post_id}")
    tp.summary(f"已發出 {post_id}\n```\n{text}\n```")


if __name__ == "__main__":
    main()
