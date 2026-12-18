import asyncio
import hashlib
import hmac
import json
import os
import re
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

load_dotenv()

DB_PATH = os.getenv("DB_PATH", "agent_data.db")
TZ_NAME = os.getenv("TIMEZONE", "Asia/Kolkata")
try:
    LOCAL_TZ = ZoneInfo(TZ_NAME)
except Exception:
    LOCAL_TZ = ZoneInfo("UTC")

ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "")
OWNER_WHATSAPP_NUMBER = os.getenv("OWNER_WHATSAPP_NUMBER", "").strip().lstrip("+")
WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "ultra_agent_verify")
WHATSAPP_ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
WHATSAPP_API_VERSION = os.getenv("WHATSAPP_API_VERSION", "v21.0")
MORNING_SUMMARY_TIME = os.getenv("MORNING_SUMMARY_TIME", "08:00")
AGENT_INSTRUCTIONS = os.getenv("AGENT_INSTRUCTIONS", "").strip()

BASE_SYSTEM = (
    "आप ULTRA AI AGENT V4 हैं—यूज़र के निजी, वफ़ादार और समझदार दोस्त व असिस्टेंट। "
    "यूज़र से स्वाभाविक, सरल हिंदी या Hinglish में बात करें और उनके आदेश मानें। "
    "हमेशा छोटा, स्पष्ट और मददगार जवाब दें। "
    "भुगतान, पासवर्ड या निजी सुरक्षा से जुड़े काम बिना स्पष्ट पुष्टि के न करें।\n\n"
    "IMPORTANT OUTPUT FORMAT (App Chat के लिए):\n"
    "केवल वैध JSON ऑब्जेक्ट लौटाएं: "
    '{"reply": "यूज़र को बोलने वाला जवाब", "action": null}\n'
    "अगर यूज़र कोई काम करवाना चाहता है, तो 'action' में इनमें से एक ऑब्जेक्ट भरें:\n"
    '- {"type": "set_alarm", "hour": 6, "minute": 30, "label": "उठना है"}\n'
    '- {"type": "set_timer", "seconds": 300, "label": "चाय"}\n'
    '- {"type": "open_whatsapp", "phone": "9198XXXXXXXX", "text": "नमस्ते"}\n'
    '- {"type": "send_whatsapp_cloud", "phone": "9198XXXXXXXX", "text": "नमस्ते"} (अगर Cloud WhatsApp से तुरंत भेजना हो)\n'
    '- {"type": "dial_phone", "phone": "98XXXXXXXX"}\n'
    '- {"type": "send_sms", "phone": "98XXXXXXXX", "text": "संदेश"}\n'
    '- {"type": "play_youtube", "query": "गाने या वीडियो का नाम"}\n'
    '- {"type": "google_search", "query": "खोजने का विषय"}\n'
    '- {"type": "open_app", "app": "instagram/camera/maps/settings/gmail/chrome/whatsapp"}\n'
    '- {"type": "create_event", "title": "मीटिंग", "description": "विवरण"}\n'
    '- {"type": "send_email", "to": "name@example.com", "subject": "विषय", "body": "संदेश"}\n'
    '- {"type": "open_url", "url": "https://example.com"}\n'
    '- {"type": "schedule_task", "phone": "9198XXXXXXXX", "run_at": "08:00", "message": "रिमाइंडर", "repeat_daily": true}\n'
    '- {"type": "toggle_autoreply", "enabled": true}\n'
    '- {"type": "get_summary"}\n'
    '- {"type": "save_memory", "fact": "यूज़र के बारे में याद रखने वाली बात"}\n'
    "यदि केवल सामान्य बातचीत है तो action को null रखें।"
)

WA_SYSTEM = (
    "आप ULTRA AI AGENT हैं। WhatsApp पर आने वाले संदेशों का सरल हिंदी या Hinglish में "
    "छोटा, विनम्र और स्पष्ट उत्तर दें। भुगतान या संवेदनशील काम खुद न करें—बोलें कि "
    "आपने संदेश नोट कर लिया है और मालिक फ्री होते ही जवाब देंगे।"
)


def now_local() -> datetime:
    return datetime.now(LOCAL_TZ)


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                wa_msg_id TEXT UNIQUE,
                sender TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_phone TEXT NOT NULL,
                message TEXT NOT NULL,
                run_at TEXT NOT NULL,
                repeat_daily INTEGER DEFAULT 0,
                status TEXT DEFAULT 'pending',
                last_run TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fact TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('auto_reply', '1')")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('last_summary_date', '')")
        conn.commit()


def get_setting(key: str, default: str = "") -> str:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default


def set_setting(key: str, value: str):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()


def save_memory(fact: str):
    clean = fact.strip()
    if not clean:
        return
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO memories (fact, created_at) VALUES (?, ?)",
            (clean[:500], now_local().isoformat(timespec="seconds")),
        )
        conn.commit()


def get_memories(limit: int = 15) -> List[str]:
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT fact FROM memories ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [r[0] for r in reversed(rows)]


def save_message(sender: str, role: str, content: str, wa_msg_id: Optional[str] = None) -> bool:
    try:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "INSERT INTO messages (wa_msg_id, sender, role, content, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (wa_msg_id, sender, role, content, now_local().isoformat(timespec="seconds")),
            )
            conn.commit()
        return True
    except sqlite3.IntegrityError:
        return False


def get_history(sender: str, limit: int = 10) -> List[dict]:
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT role, content FROM messages WHERE sender = ? ORDER BY id DESC LIMIT ?",
            (sender, limit),
        ).fetchall()
    rows.reverse()
    return [{"role": r[0], "content": r[1]} for r in rows]


def build_system_prompt(for_app: bool = True) -> str:
    parts = [BASE_SYSTEM if for_app else WA_SYSTEM]
    if AGENT_INSTRUCTIONS:
        parts.append("मालिक के खास नियम:\n" + AGENT_INSTRUCTIONS)
    mems = get_memories(12)
    if mems and for_app:
        parts.append("यूज़र के बारे में याद की गई बातें:\n" + "\n".join(f"- {m}" for m in mems))
    parts.append(f"वर्तमान समय: {now_local().strftime('%d-%m-%Y %H:%M')} ({TZ_NAME})")
    return "\n\n".join(parts)


def parse_json_reply(raw: str) -> tuple[str, Optional[Dict[str, Any]]]:
    txt = raw.strip()
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt)
        txt = re.sub(r"\s*```$", "", txt)
    try:
        data = json.loads(txt)
        if isinstance(data, dict) and "reply" in data:
            action = data.get("action")
            return str(data["reply"]).strip(), (action if isinstance(action, dict) else None)
    except Exception:
        pass
    m = re.search(r"\{.*\}", txt, re.DOTALL)
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict) and "reply" in data:
                action = data.get("action")
                return str(data["reply"]).strip(), (action if isinstance(action, dict) else None)
        except Exception:
            pass
    return raw.strip(), None


def local_intent_fallback(message: str) -> tuple[str, Optional[Dict[str, Any]]]:
    m = message.lower().strip()
    if any(x in m for x in ["auto reply on", "auto-reply on", "ऑटो रिप्लाई चालू", "ऑटो रिप्लाई ऑन"]):
        return "24/7 WhatsApp Auto-Reply चालू कर दिया है।", {"type": "toggle_autoreply", "enabled": True}
    if any(x in m for x in ["auto reply off", "auto-reply off", "ऑटो रिप्लाई बंद", "pause"]):
        return "24/7 WhatsApp Auto-Reply बंद कर दिया है।", {"type": "toggle_autoreply", "enabled": False}
    if any(x in m for x in ["summary", "समरी", "रात के मैसेज", "ताज़ा मैसेज"]):
        return build_recent_summary(), {"type": "get_summary"}
    if "याद रख" in m or "yaad rakh" in m:
        return "ठीक है, मैंने यह बात याद रख ली है।", {"type": "save_memory", "fact": message}
    if "youtube" in m or "यूट्यूब" in m:
        q = re.sub(r"(?i)(youtube|यूट्यूब|पर|par|चलाओ|chalao|खोलो|kholo|play)", "", message).strip()
        return f"YouTube पर {q or 'वीडियो'} खोल रहा हूँ।", {"type": "play_youtube", "query": q}
    if "अलार्म" in m or "alarm" in m:
        tm = re.search(r"(\d{1,2})(?::(\d{2}))?", m)
        if tm:
            hr = int(tm.group(1)) % 24
            mn = int(tm.group(2) or 0) % 60
            return f"{hr:02d}:{mn:02d} का अलार्म लगा रहा हूँ।", {
                "type": "set_alarm", "hour": hr, "minute": mn, "label": "ULTRA Agent Alarm"
            }
    if "whatsapp" in m or "व्हाट्सएप" in m:
        ph = re.search(r"(\+?\d{10,13})", m)
        phone = ph.group(1).lstrip("+") if ph else ""
        return "WhatsApp खोल रहा हूँ।", {"type": "open_whatsapp", "phone": phone, "text": ""}
    if any(x in m for x in ["नमस्ते", "हेलो", "hello", "hi"]):
        return "नमस्ते! मैं आपका ULTRA AI AGENT V4 हूँ। बताइए, क्या काम करना है?", None
    if "समय" in m or "time" in m:
        return "अभी समय " + now_local().strftime("%I:%M %p") + " है।", None
    if "तारीख" in m or "date" in m:
        return "आज की तारीख " + now_local().strftime("%d-%m-%Y") + " है।", None
    return "AI मॉडल अभी जुड़ा नहीं है, लेकिन आपका आदेश मिल गया है: " + message[:200], None


async def model_reply(
    message: str,
    mode: str = "auto",
    history: Optional[List[dict]] = None,
    for_app: bool = True,
):
    if mode == "offline":
        base = os.getenv("OFFLINE_BASE_URL", "").rstrip("/")
        model = os.getenv("OFFLINE_MODEL", "local-model")
        key = os.getenv("OFFLINE_API_KEY", "")
    elif mode == "online":
        base = os.getenv("ONLINE_BASE_URL", "").rstrip("/")
        model = os.getenv("ONLINE_MODEL", "")
        key = os.getenv("ONLINE_API_KEY", "")
    else:
        base = os.getenv("ONLINE_BASE_URL", "").rstrip("/")
        model = os.getenv("ONLINE_MODEL", "")
        key = os.getenv("ONLINE_API_KEY", "")
        if not base or not model:
            base = os.getenv("OFFLINE_BASE_URL", "").rstrip("/")
            model = os.getenv("OFFLINE_MODEL", "local-model")
            key = os.getenv("OFFLINE_API_KEY", "")

    if not base or not model:
        return None, "offline-fallback"

    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key

    msgs = [{"role": "system", "content": build_system_prompt(for_app=for_app)}]
    if history:
        msgs.extend(history)
    msgs.append({"role": "user", "content": message})

    body = {"model": model, "messages": msgs, "temperature": 0.5}
    try:
        async with httpx.AsyncClient(timeout=90) as client:
            r = await client.post(base + "/chat/completions", headers=headers, json=body)
            r.raise_for_status()
            answer = r.json()["choices"][0]["message"]["content"].strip()
            used = (
                "offline"
                if mode == "offline"
                else (
                    "online"
                    if base == os.getenv("ONLINE_BASE_URL", "").rstrip("/")
                    else "offline"
                )
            )
            return answer, used
    except Exception:
        return None, "offline-fallback"


async def send_whatsapp_text(to_phone: str, text: str) -> bool:
    if not WHATSAPP_ACCESS_TOKEN or not WHATSAPP_PHONE_NUMBER_ID or not to_phone:
        return False
    url = f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": to_phone.lstrip("+"),
        "type": "text",
        "text": {"body": text[:4096]},
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(url, headers=headers, json=payload)
            return 200 <= r.status_code < 300
    except Exception:
        return False


def build_recent_summary() -> str:
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT sender, content, created_at FROM messages "
            "WHERE role = 'user' AND sender != 'app_owner' ORDER BY id DESC LIMIT 15"
        ).fetchall()
    if not rows:
        return "अभी तक कोई नया WhatsApp संदेश नहीं आया है।"
    lines = [f"ताज़ा WhatsApp संदेश ({len(rows)}):"]
    for sender, content, created_at in rows[:8]:
        lines.append(f"- {sender} ({created_at[11:16]}): {content[:80]}")
    return "\n".join(lines)


async def execute_cloud_action(action: Optional[Dict[str, Any]], reply: str) -> tuple[str, Optional[Dict[str, Any]]]:
    if not action or not isinstance(action, dict):
        return reply, None
    atype = str(action.get("type", "")).lower()

    if atype == "save_memory":
        fact = str(action.get("fact", "")).strip()
        if fact:
            save_memory(fact)
        return reply, None

    if atype == "toggle_autoreply":
        enabled = bool(action.get("enabled", True))
        set_setting("auto_reply", "1" if enabled else "0")
        return reply, None

    if atype == "get_summary":
        return build_recent_summary(), None

    if atype == "schedule_task":
        phone = str(action.get("phone") or OWNER_WHATSAPP_NUMBER).lstrip("+")
        run_at = str(action.get("run_at", "08:00")).strip()
        msg = str(action.get("message", "")).strip()
        rep = 1 if action.get("repeat_daily", True) else 0
        if phone and msg:
            with sqlite3.connect(DB_PATH) as conn:
                conn.execute(
                    "INSERT INTO tasks (target_phone, message, run_at, repeat_daily, status, created_at) "
                    "VALUES (?, ?, ?, ?, 'pending', ?)",
                    (phone, msg, run_at, rep, now_local().isoformat(timespec="seconds")),
                )
                conn.commit()
        return reply, None

    if atype == "send_whatsapp_cloud":
        phone = str(action.get("phone", "")).lstrip("+")
        text = str(action.get("text", "")).strip()
        sent = await send_whatsapp_text(phone, text)
        if sent:
            return f"WhatsApp संदेश भेज दिया गया है ({phone})।", None
        return "Cloud WhatsApp से नहीं जा सका, इसलिए फोन पर WhatsApp खोल रहा हूँ।", {
            "type": "open_whatsapp", "phone": phone, "text": text
        }

    # Phone-side actions are returned directly to the Android app
    return reply, action


async def handle_owner_command(sender: str, text: str) -> Optional[str]:
    cmd = text.strip()
    low = cmd.lower()
    if low == "/status":
        state = "ON" if get_setting("auto_reply", "1") == "1" else "PAUSED"
        with sqlite3.connect(DB_PATH) as conn:
            msg_count = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            task_count = conn.execute("SELECT COUNT(*) FROM tasks WHERE status = 'pending'").fetchone()[0]
            mem_count = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        return (
            f"ULTRA AI AGENT V4 Status:\n"
            f"- Auto-Reply: {state}\n"
            f"- Messages Logged: {msg_count}\n"
            f"- Pending Tasks: {task_count}\n"
            f"- Saved Memories: {mem_count}\n"
            f"- Time: {now_local().strftime('%d-%m-%Y %I:%M %p')}"
        )
    if low == "/pause":
        set_setting("auto_reply", "0")
        return "Auto-reply PAUSE कर दिया गया है। चालू करने के लिए /resume भेजें।"
    if low == "/resume":
        set_setting("auto_reply", "1")
        return "Auto-reply फिर से ON कर दिया गया है।"
    if low == "/summary":
        return build_recent_summary()
    if low == "/tasks":
        with sqlite3.connect(DB_PATH) as conn:
            rows = conn.execute(
                "SELECT id, target_phone, run_at, repeat_daily, message "
                "FROM tasks WHERE status = 'pending' ORDER BY id DESC LIMIT 10"
            ).fetchall()
        if not rows:
            return "कोई pending task नहीं है।\nजोड़ें: /addtask HH:MM आपका संदेश"
        out = ["Pending Tasks:"]
        for tid, phone, run_at, rep, msg in rows:
            out.append(f"#{tid} [{'Daily' if rep else 'Once'} {run_at}] -> {phone}: {msg[:60]}")
        return "\n".join(out)
    if low.startswith("/addtask "):
        parts = cmd.split(" ", 2)
        if len(parts) < 3:
            return "फॉर्मेट: /addtask HH:MM संदेश"
        run_at, task_msg = parts[1].strip(), parts[2].strip()
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                "INSERT INTO tasks (target_phone, message, run_at, repeat_daily, status, created_at) "
                "VALUES (?, ?, ?, 1, 'pending', ?)",
                (sender, task_msg, run_at, now_local().isoformat(timespec="seconds")),
            )
            conn.commit()
        return f"Daily task सेट हो गया ({run_at} बजे): {task_msg}"
    if low.startswith("/remember "):
        fact = cmd[10:].strip()
        if fact:
            save_memory(fact)
            return f"याद रख लिया: {fact}"
    if low == "/help":
        return (
            "Owner Commands:\n"
            "/status | /pause | /resume | /summary | /tasks\n"
            "/addtask HH:MM संदेश\n"
            "/remember याद रखने वाली बात"
        )
    return None


async def scheduler_loop():
    while True:
        try:
            now = now_local()
            hm = now.strftime("%H:%M")
            today = now.strftime("%Y-%m-%d")

            if (
                OWNER_WHATSAPP_NUMBER
                and MORNING_SUMMARY_TIME
                and hm == MORNING_SUMMARY_TIME
                and get_setting("last_summary_date", "") != today
            ):
                summary = "सुप्रभात! रात भर की WhatsApp रिपोर्ट:\n" + build_recent_summary()
                if await send_whatsapp_text(OWNER_WHATSAPP_NUMBER, summary):
                    set_setting("last_summary_date", today)

            with sqlite3.connect(DB_PATH) as conn:
                rows = conn.execute(
                    "SELECT id, target_phone, message, run_at, repeat_daily, last_run "
                    "FROM tasks WHERE status = 'pending'"
                ).fetchall()

            for tid, phone, msg, run_at, repeat_daily, last_run in rows:
                due = (
                    (run_at == hm and last_run != today)
                    if repeat_daily
                    else (run_at == hm or run_at <= now.strftime("%Y-%m-%d %H:%M"))
                )
                if due:
                    await send_whatsapp_text(phone, msg)
                    with sqlite3.connect(DB_PATH) as conn:
                        if repeat_daily:
                            conn.execute("UPDATE tasks SET last_run = ? WHERE id = ?", (today, tid))
                        else:
                            conn.execute(
                                "UPDATE tasks SET status = 'done', last_run = ? WHERE id = ?",
                                (today, tid),
                            )
                        conn.commit()
        except Exception:
            pass
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    bg = asyncio.create_task(scheduler_loop())
    try:
        yield
    finally:
        bg.cancel()


app = FastAPI(title="ULTRA AI AGENT V4.0 — Personal Voice & Action Assistant", version="4.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    mode: str = Field(default="auto", pattern="^(auto|online|offline)$")


class ChatOut(BaseModel):
    reply: str
    mode_used: str
    action: Optional[Dict[str, Any]] = None


class TaskIn(BaseModel):
    target_phone: str = Field(min_length=8, max_length=20)
    message: str = Field(min_length=1, max_length=2000)
    run_at: str = Field(min_length=5, max_length=16)
    repeat_daily: bool = True


def check_admin(token: Optional[str]):
    if ADMIN_TOKEN and token != ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid admin token")


@app.get("/health")
async def health():
    return {
        "ok": True,
        "version": "4.0",
        "auto_reply": get_setting("auto_reply", "1") == "1",
        "whatsapp_configured": bool(WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID),
        "local_time": now_local().isoformat(timespec="seconds"),
    }


@app.post("/chat", response_model=ChatOut)
async def chat(req: ChatIn):
    history = get_history("app_owner", limit=10)
    save_message("app_owner", "user", req.message)

    raw_reply, used = await model_reply(req.message, req.mode, history=history, for_app=True)
    if raw_reply:
        reply_text, action = parse_json_reply(raw_reply)
    else:
        reply_text, action = local_intent_fallback(req.message)

    final_reply, phone_action = await execute_cloud_action(action, reply_text)
    save_message("app_owner", "assistant", final_reply)
    return ChatOut(reply=final_reply, mode_used=used, action=phone_action)


@app.get("/webhook/whatsapp")
async def verify_whatsapp_webhook(
    hub_mode: Optional[str] = Query(default=None, alias="hub.mode"),
    hub_token: Optional[str] = Query(default=None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(default=None, alias="hub.challenge"),
):
    if hub_mode == "subscribe" and hub_token == WHATSAPP_VERIFY_TOKEN and hub_challenge:
        return PlainTextResponse(hub_challenge)
    raise HTTPException(status_code=403, detail="Webhook verification failed")


@app.post("/webhook/whatsapp")
async def receive_whatsapp_webhook(
    request: Request,
    x_hub_signature_256: Optional[str] = Header(default=None),
):
    raw_body = await request.body()
    if WHATSAPP_APP_SECRET:
        expected = "sha256=" + hmac.new(
            WHATSAPP_APP_SECRET.encode("utf-8"), raw_body, hashlib.sha256
        ).hexdigest()
        if not x_hub_signature_256 or not hmac.compare_digest(expected, x_hub_signature_256):
            raise HTTPException(status_code=403, detail="Invalid signature")

    payload = json.loads(raw_body.decode("utf-8") or "{}")
    handled = 0

    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for msg in change.get("value", {}).get("messages", []):
                if msg.get("type") != "text":
                    continue
                wa_id = msg.get("id")
                sender = str(msg.get("from", "")).lstrip("+")
                text = msg.get("text", {}).get("body", "").strip()
                if not sender or not text:
                    continue

                if OWNER_WHATSAPP_NUMBER and sender == OWNER_WHATSAPP_NUMBER and text.startswith("/"):
                    cmd_reply = await handle_owner_command(sender, text)
                    if cmd_reply:
                        await send_whatsapp_text(sender, cmd_reply)
                        handled += 1
                        continue

                history = get_history(sender, limit=8)
                if not save_message(sender, "user", text, wa_msg_id=wa_id):
                    continue
                if get_setting("auto_reply", "1") != "1":
                    continue

                ai_reply, _ = await model_reply(text, mode="auto", history=history, for_app=False)
                final_reply = ai_reply or local_intent_fallback(text)[0]
                save_message(sender, "assistant", final_reply)
                await send_whatsapp_text(sender, final_reply)
                handled += 1

    return {"ok": True, "handled": handled}


@app.post("/agent/toggle")
async def toggle_agent(enabled: bool, token: Optional[str] = Query(default=None)):
    check_admin(token)
    set_setting("auto_reply", "1" if enabled else "0")
    return {"ok": True, "auto_reply": enabled}


@app.get("/tasks")
async def list_tasks(token: Optional[str] = Query(default=None)):
    check_admin(token)
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT id, target_phone, message, run_at, repeat_daily, status, last_run "
            "FROM tasks ORDER BY id DESC LIMIT 50"
        ).fetchall()
    return [
        {
            "id": r[0], "target_phone": r[1], "message": r[2],
            "run_at": r[3], "repeat_daily": bool(r[4]), "status": r[5], "last_run": r[6],
        }
        for r in rows
    ]


@app.post("/tasks")
async def create_task(task: TaskIn, token: Optional[str] = Query(default=None)):
    check_admin(token)
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "INSERT INTO tasks (target_phone, message, run_at, repeat_daily, status, created_at) "
            "VALUES (?, ?, ?, ?, 'pending', ?)",
            (
                task.target_phone.lstrip("+"), task.message, task.run_at.strip(),
                1 if task.repeat_daily else 0, now_local().isoformat(timespec="seconds"),
            ),
        )
        conn.commit()
    return {"ok": True, "id": cur.lastrowid}


@app.delete("/tasks/{task_id}")
async def delete_task(task_id: int, token: Optional[str] = Query(default=None)):
    check_admin(token)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        conn.commit()
    return {"ok": True, "deleted": task_id}


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(token: Optional[str] = Query(default=None)):
    check_admin(token)
    auto_on = get_setting("auto_reply", "1") == "1"
    mems = get_memories(10)
    with sqlite3.connect(DB_PATH) as conn:
        msgs = conn.execute(
            "SELECT sender, role, content, created_at FROM messages ORDER BY id DESC LIMIT 20"
        ).fetchall()
        tasks = conn.execute(
            "SELECT id, target_phone, message, run_at, repeat_daily, status "
            "FROM tasks ORDER BY id DESC LIMIT 15"
        ).fetchall()

    tok_q = f"?token={token}" if token else ""
    mem_items = "".join(f"<li>{m}</li>" for m in mems) or "<li>Abhi koi memory saved nahi hai.</li>"
    msg_rows = "".join(
        f"<tr><td>{s}</td><td>{r}</td><td>{c[:110]}</td><td>{t[11:16]}</td></tr>"
        for s, r, c, t in msgs
    ) or "<tr><td colspan='4'>Abhi koi message nahi aaya.</td></tr>"
    task_rows = "".join(
        f"<tr><td>#{tid}</td><td>{p}</td><td>{ra} ({'Daily' if rep else 'Once'})</td><td>{m[:70]}</td><td>{st}</td></tr>"
        for tid, p, m, ra, rep, st in tasks
    ) or "<tr><td colspan='5'>Koi scheduled task nahi hai.</td></tr>"

    return HTMLResponse(f"""<!doctype html>
<html lang="hi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ULTRA AI AGENT V4 Dashboard</title>
<style>
body{{font-family:system-ui,sans-serif;background:#0f172a;color:#e2e8f0;margin:0;padding:16px}}
.card{{background:#1e293b;border-radius:12px;padding:16px;margin-bottom:14px}}
h1,h2{{margin:0 0 10px}}
.badge{{display:inline-block;padding:4px 10px;border-radius:999px;font-weight:600;background:{'#16a34a' if auto_on else '#dc2626'}}}
button{{background:#3b82f6;color:#fff;border:none;padding:10px 14px;border-radius:8px;font-weight:600;cursor:pointer}}
input{{width:100%;box-sizing:border-box;padding:8px;margin:6px 0;border-radius:8px;border:1px solid #334155;background:#0f172a;color:#fff}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{text-align:left;padding:6px;border-bottom:1px solid #334155}}
</style></head><body>
<div class="card">
  <h1>ULTRA AI AGENT V4.0</h1>
  <p>WhatsApp 24/7 Auto-Reply: <span class="badge">{'ON' if auto_on else 'PAUSED'}</span></p>
  <button onclick="fetch('/agent/toggle?enabled={'false' if auto_on else 'true'}{'&token=' + token if token else ''}',{{method:'POST'}}).then(()=>location.reload())">
    {'Auto-Reply PAUSE Karein' if auto_on else 'Auto-Reply ON Karein'}
  </button>
</div>
<div class="card"><h2>Saved Memories</h2><ul>{mem_items}</ul></div>
<div class="card">
  <h2>Naya Scheduled Task Jodein</h2>
  <input id="ph" placeholder="Phone (9198XXXXXXXX)" value="{OWNER_WHATSAPP_NUMBER}">
  <input id="tm" placeholder="Time (HH:MM e.g. 08:30)" value="08:30">
  <input id="mg" placeholder="Message likhein...">
  <button onclick="addTask()">Task Save Karein</button>
</div>
<div class="card"><h2>Scheduled Tasks</h2><table><tr><th>ID</th><th>Phone</th><th>Time</th><th>Message</th><th>Status</th></tr>{task_rows}</table></div>
<div class="card"><h2>Recent Messages</h2><table><tr><th>Phone</th><th>Role</th><th>Message</th><th>Time</th></tr>{msg_rows}</table></div>
<script>
async function addTask(){{
  const body={{target_phone:ph.value,run_at:tm.value,message:mg.value,repeat_daily:true}};
  const r=await fetch('/tasks{tok_q}',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(body)}});
  if(r.ok) location.reload(); else alert('Error saving task');
}}
</script></body></html>""")
