import os
import re
import time
import requests
from pathlib import Path

# ============ CONFIG ============
BOT_TOKEN = os.environ.get("BOT_TOKEN", "ILAGAY_MO_TOKEN_DITO")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "7266947118"))
OUTDIR = Path("split_logs")
SEEN_FILE = Path(".seen_lines.txt")
# ================================

API = f"https://api.telegram.org/bot{BOT_TOKEN}"
OUTDIR.mkdir(exist_ok=True)

BUCKETS = [
    "gmail", "yahoo", "hotmail", "outlook", "rocketmail", "ymail",
    "live", "icloud", "protonmail", "garena", "email_other",
    "phone", "none", "username"
]

def send_msg(chat_id, text):
    try:
        requests.post(f"{API}/sendMessage", data={
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML"
        }, timeout=15)
    except Exception as e:
        print(f"send_msg error: {e}")

def send_doc(chat_id, filepath, caption=""):
    try:
        with open(filepath, "rb") as f:
            requests.post(f"{API}/sendDocument", data={
                "chat_id": chat_id,
                "caption": caption
            }, files={"document": f}, timeout=60)
    except Exception as e:
        print(f"send_doc error: {e}")

def download_file(file_id, dest):
    try:
        r = requests.get(f"{API}/getFile", params={"file_id": file_id}, timeout=15).json()
        if not r.get("ok"):
            return False
        path = r["result"]["file_path"]
        url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{path}"
        with requests.get(url, stream=True, timeout=60) as res:
            res.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in res.iter_content(8192):
                    f.write(chunk)
        return True
    except Exception as e:
        print(f"download_file error: {e}")
        return False

def load_seen():
    if not SEEN_FILE.exists():
        return set()
    with open(SEEN_FILE, "r", errors="replace") as f:
        return set(line.rstrip("\n") for line in f)

def save_seen(line):
    with open(SEEN_FILE, "a", errors="replace") as f:
        f.write(line + "\n")

def classify(line):
    low = line.lower()
    if "@gmail.com" in low: return "gmail"
    if "@yahoo." in low: return "yahoo"
    if "@hotmail." in low: return "hotmail"
    if "@outlook." in low: return "outlook"
    if "@rocketmail." in low: return "rocketmail"
    if "@ymail." in low: return "ymail"
    if "@live." in low: return "live"
    if "@icloud." in low: return "icloud"
    if "@protonmail." in low: return "protonmail"
    if "@garena." in low: return "garena"
    if re.search(r"@[a-z0-9.-]+\.[a-z]{2,}", low): return "email_other"
    if re.match(r"^\+?[0-9]{7,15}:", line): return "phone"
    if line.endswith(":*none*"): return "none"
    return "username"

def do_split(src_path):
    seen = load_seen()
    new_count = 0
    dup_count = 0

    for b in BUCKETS:
        (OUTDIR / f"{b}.txt").touch()

    with open(src_path, "r", errors="replace") as f:
        for raw in f:
            line = raw.rstrip("\r\n")
            if not line.strip():
                continue
            if line in seen:
                dup_count += 1
                continue
            seen.add(line)
            save_seen(line)
            new_count += 1
            bucket = classify(line)
            with open(OUTDIR / f"{bucket}.txt", "a", errors="replace") as bf:
                bf.write(line + "\n")

    return new_count, dup_count

def build_stats():
    text = "<b>📊 Stats</b>\n\n"
    total = 0
    for b in BUCKETS:
        p = OUTDIR / f"{b}.txt"
        if p.exists():
            c = sum(1 for _ in open(p, errors="replace"))
            total += c
            text += f"• {b}.txt: {c} lines\n"
    text += f"\n<b>Total unique: {total}</b>"
    return text

def send_menu(chat_id):
    send_msg(chat_id,
        "<b>LOG SPLITTER — ADMIN PANEL</b>\n\n"
        "Send a <code>.txt</code> file (user:pass lines).\n"
        "Duplicates are <b>skipped globally</b> — kahit magkaibang file, "
        "hindi na madadagdag ulit.\n\n"
        "<b>Buckets:</b>\n"
        "gmail • yahoo • hotmail • outlook • rocketmail • ymail • live • "
        "icloud • protonmail • garena • email_other • phone • none • username\n\n"
        "<b>Commands:</b>\n"
        "/stats — show stats\n"
        "/list — list outputs\n"
        "/clear — delete outputs & reset dedup\n"
        "/get &lt;name&gt; — send specific output\n"
        "/help — this menu"
    )

def handle_clear(chat_id):
    for b in BUCKETS:
        p = OUTDIR / f"{b}.txt"
        if p.exists():
            p.unlink()
    if SEEN_FILE.exists():
        SEEN_FILE.unlink()
    send_msg(chat_id, "🗑️ Outputs + dedup table cleared.")

def handle_get(chat_id, name):
    p = OUTDIR / f"{name}.txt"
    if not p.exists():
        send_msg(chat_id, f"❌ <code>{name}.txt</code> not found.")
        return
    c = sum(1 for _ in open(p, errors="replace"))
    send_doc(chat_id, p, f"{name}.txt ({c} lines)")

def main():
    print("🤖 Bot started. Admin ID:", ADMIN_ID)
    offset = 0
    while True:
        try:
            r = requests.get(
                f"{API}/getUpdates",
                params={"offset": offset, "timeout": 30},
                timeout=40
            ).json()
            for upd in r.get("result", []):
                offset = upd["update_id"] + 1
                msg = upd.get("message") or upd.get("edited_message")
                if not msg:
                    continue
                chat_id = msg["chat"]["id"]
                if chat_id != ADMIN_ID:
                    send_msg(chat_id, "⛔ Unauthorized.")
                    continue

                if "document" in msg:
                    doc = msg["document"]
                    fname = doc.get("file_name", "upload.txt")
                    send_msg(chat_id, f"⏳ Downloading <code>{fname}</code>...")
                    tmp = f"upload_{int(time.time())}.txt"
                    if not download_file(doc["file_id"], tmp):
                        send_msg(chat_id, "❌ Download failed.")
                        continue
                    send_msg(chat_id, "⚙️ Splitting (with global dedup)...")
                    new_c, dup_c = do_split(tmp)
                    summary = (
                        f"<b>✅ Done!</b>\n\n"
                        f"🆕 New unique: <b>{new_c}</b>\n"
                        f"♻️ Duplicates skipped: <b>{dup_c}</b>\n\n"
                    )
                    for b in BUCKETS:
                        p = OUTDIR / f"{b}.txt"
                        if p.exists():
                            c = sum(1 for _ in open(p, errors="replace"))
                            if c > 0:
                                summary += f"• {b}.txt: {c} lines\n"
                    send_msg(chat_id, summary)
                    try:
                        os.remove(tmp)
                    except Exception:
                        pass
                    continue

                text = msg.get("text", "").strip()
                if not text:
                    continue

                if text in ("/start", "/menu", "/help"):
                    send_menu(chat_id)
                elif text == "/stats":
                    send_msg(chat_id, build_stats())
                elif text == "/list":
                    send_msg(chat_id, build_stats())
                elif text == "/clear":
                    handle_clear(chat_id)
                elif text.startswith("/get"):
                    parts = text.split(maxsplit=1)
                    if len(parts) < 2:
                        send_msg(chat_id, "Usage: /get gmail")
                    else:
                        handle_get(chat_id, parts[1].strip())
                else:
                    send_msg(chat_id, "Unknown command. Try /menu")
        except Exception as e:
            print(f"Error: {e}")
            time.sleep(3)
        time.sleep(1)

if __name__ == "__main__":
    main()