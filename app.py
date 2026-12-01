import sqlite3
import uuid
from datetime import date
import streamlit as st
import os
import ollama
from openai import OpenAI

SYSTEM_PROMPT = "You are NovaAI, a helpful, clear, and concise AI assistant. Give accurate, structured, and practical answers."
FREE_DAILY_LIMIT = 10
VALID_PRO_KEYS = {"NOVA-PRO-2026"}

st.set_page_config(page_title="NovaAI", page_icon="🤖")

conn = sqlite3.connect("novaai.db", check_same_thread=False)
cur = conn.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, title TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
cur.execute("CREATE TABLE IF NOT EXISTS chat_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT)")
cur.execute("CREATE TABLE IF NOT EXISTS usage_stats (usage_date TEXT PRIMARY KEY, msg_count INTEGER)")
cur.execute("CREATE TABLE IF NOT EXISTS pro_status (id INTEGER PRIMARY KEY, is_pro INTEGER, license_key TEXT)")
cur.execute("INSERT OR IGNORE INTO pro_status (id, is_pro, license_key) VALUES (1, 0, '')")
conn.commit()

def get_today_count():
    today = str(date.today())
    cur.execute("SELECT msg_count FROM usage_stats WHERE usage_date = ?", (today,))
    row = cur.fetchone()
    return row[0] if row else 0

def increment_today_count():
    today = str(date.today())
    count = get_today_count() + 1
    cur.execute("INSERT OR REPLACE INTO usage_stats (usage_date, msg_count) VALUES (?, ?)", (today, count))
    conn.commit()

def is_pro_user():
    cur.execute("SELECT is_pro FROM pro_status WHERE id = 1")
    row = cur.fetchone()
    return bool(row and row[0] == 1)

def activate_pro_key(key):
    if key.strip().upper() in VALID_PRO_KEYS:
        cur.execute("UPDATE pro_status SET is_pro = 1, license_key = ? WHERE id = 1", (key.strip().upper(),))
        conn.commit()
        return True
    return False

def get_sessions():
    cur.execute("SELECT session_id, title FROM sessions ORDER BY created_at DESC")
    return cur.fetchall()

def create_session(title="New Chat"):
    sid = str(uuid.uuid4())
    cur.execute("INSERT INTO sessions (session_id, title) VALUES (?, ?)", (sid, title))
    conn.commit()
    return sid

def load_messages(sid):
    cur.execute("SELECT role, content FROM chat_messages WHERE session_id = ? ORDER BY id ASC", (sid,))
    return [{"role": r, "content": c} for r, c in cur.fetchall()]

def save_message(sid, role, content):
    cur.execute("INSERT INTO chat_messages (session_id, role, content) VALUES (?, ?, ?)", (sid, role, content))
    conn.commit()

def delete_session(sid):
    cur.execute("DELETE FROM chat_messages WHERE session_id = ?", (sid,))
    cur.execute("DELETE FROM sessions WHERE session_id = ?", (sid,))
    conn.commit()

sessions = get_sessions()
if "current_session" not in st.session_state:
    st.session_state.current_session = sessions[0][0] if sessions else create_session()

pro_active = is_pro_user()
used_today = get_today_count()

with st.sidebar:
    st.title("🤖 NovaAI")
    if st.button("+ New Chat", use_container_width=True):
        st.session_state.current_session = create_session()
        st.rerun()
    st.divider()
    st.caption("Recent Chats")
    for sid, title in get_sessions():
        if st.button(title, key=sid, use_container_width=True):
            st.session_state.current_session = sid
            st.rerun()
    st.divider()
    if st.button("Delete Current Chat", use_container_width=True):
        delete_session(st.session_state.current_session)
        rem = get_sessions()
        st.session_state.current_session = rem[0][0] if rem else create_session()
        st.rerun()
    st.divider()
    if pro_active:
        st.success("Plan: NovaAI Pro (Unlimited)")
    else:
        st.info(f"Plan: Free ({used_today}/{FREE_DAILY_LIMIT} today)")
        key_input = st.text_input("Pro License Key", type="password")
        if st.button("Unlock Pro", use_container_width=True):
            if activate_pro_key(key_input):
                st.rerun()
            else:
                st.error("Invalid key. Try NOVA-PRO-2026")
    st.caption("Engine: Groq Cloud (Fallback: Ollama llama3.2:3b)" if os.getenv("GROQ_API_KEY") else "Engine: llama3.2:3b (Local)")

st.title("NovaAI")
messages = load_messages(st.session_state.current_session)

for msg in messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

def stream_reply(chat_history):
    payload = [{"role": "system", "content": SYSTEM_PROMPT}] + chat_history
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key:
        client = OpenAI(api_key=groq_key, base_url="https://api.groq.com/openai/v1")
        stream = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=payload,
            stream=True,
        )
        for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta
    else:
        stream = ollama.chat(model="llama3.2:3b", messages=payload, stream=True)
        for chunk in stream:
            yield chunk["message"]["content"]

if not pro_active and used_today >= FREE_DAILY_LIMIT:
    st.warning(f"Daily free limit of {FREE_DAILY_LIMIT} messages reached. Enter Pro license key `NOVA-PRO-2026` in the sidebar to continue.")
else:
    prompt = st.chat_input("Ask NovaAI anything...")
    if prompt:
        if len(messages) == 0:
            short_title = prompt[:28] + ("..." if len(prompt) > 28 else "")
            cur.execute("UPDATE sessions SET title = ? WHERE session_id = ?", (short_title, st.session_state.current_session))
            conn.commit()
        increment_today_count()
        save_message(st.session_state.current_session, "user", prompt)
        messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            reply = st.write_stream(stream_reply(messages))
        save_message(st.session_state.current_session, "assistant", reply)
        st.rerun()
