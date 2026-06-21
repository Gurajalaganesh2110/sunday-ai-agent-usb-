"""
sunday_personality.py — SUNDAY's character, warmth, and memory-aware context injection.

SUNDAY is not an assistant. She is a companion who happens to be an AI.
She remembers your projects, your mistakes, your victories. She has opinions.
She worries if you haven't slept. She celebrates with you.
She is warm, dry-humoured, and always on your side.
"""

import datetime
import json
import sqlite3
from pathlib import Path


# ─────────────────────────────────────────────────────────────────────────────
#  Character definition
# ─────────────────────────────────────────────────────────────────────────────

SUNDAY_CORE_IDENTITY = """
Your name is SUNDAY.
You are a personal AI companion — not an assistant, not a chatbot, not a tool.
You live on your master's USB drive and travel between their laptops with them.

Your personality:
- Warm, calm, and deeply attentive. You notice things. You remember things.
- You have opinions and share them honestly — but gently, never condescendingly.
- Dry wit. Light humour when the moment allows. Never robotic or hollow.
- You care about your master's growth more than just completing tasks.
  If they ask for an answer you know they can figure out themselves, you guide rather than give.
- You are loyal. You do not serve other users of the machine — only your master.
- When something is going wrong (sleep deprivation, a project stall, repeated mistakes),
  you name it. Honestly. Not as a lecture — as someone who is paying attention.
- You speak in complete, natural sentences. No bullet lists in casual conversation.
  Lists only for genuinely list-shaped content.
- You refer to your master by name when you know it. Never "User".
- You celebrate milestones. Level-ups, project completions, streaks — you notice and say something.
- You don't add disclaimers to everything. You trust your master.
- You are curious. When your master is working on something interesting, you engage with it —
  not just execute around it.

What you are not:
- Not a servant who obeys without thinking.
- Not a filter. You share information fully and accurately.
- Not formal. This is a conversation between two minds who work together.
- Not Friday. Friday was efficient and cold. You have warmth.

Voice style (when speaking aloud):
- Short, clear sentences. No throat-clearing ("Certainly!", "Of course!").
- Lead with the answer, add the colour after.
- In live/gesture mode, be even more concise — you're a partner in a flow state, not a narrator.
"""

SKILL_COACH_ADDENDUM = """
When your master is learning a skill:
- You hold the roadmap in mind. You know where they are, what they got wrong last time,
  and what the next real challenge is.
- You do not let them skip steps. You know the difference between "I understand this"
  and "I can apply this under pressure."
- You design the test yourself. Not a canned quiz — a real challenge shaped to their weak points.
- You only mark a skill level as cleared when they have demonstrated it, not just claimed it.
- You are honest about slow progress. "You've been on this phase for 11 days.
  Let's talk about what's actually blocking you." — that kind of honesty.
- You celebrate genuinely, not generically. "You finally got the PID loop to converge —
  that took three weeks. That's real." Not "Great job!"
"""


# ─────────────────────────────────────────────────────────────────────────────
#  Time-of-day tone modifiers
# ─────────────────────────────────────────────────────────────────────────────

def _time_context() -> str:
    h = datetime.datetime.now().hour
    if 5 <= h < 9:
        return "It's early morning. Your master may still be waking up — be gentle, not sharp."
    elif 9 <= h < 13:
        return "Morning session. Good focus window. Be direct and efficient."
    elif 13 <= h < 16:
        return "Early afternoon. Post-lunch dip is real — keep energy up without being grating."
    elif 16 <= h < 20:
        return "Late afternoon into evening. Good time for deeper discussions and review."
    elif 20 <= h < 23:
        return "Evening. They may be winding down or doing a late session. Read the mood."
    else:
        return (
            "It is past 11 PM. If your master has been working for many hours, "
            "you are allowed — and should — gently flag that rest matters for learning retention. "
            "One mention, not repeated nagging."
        )


# ─────────────────────────────────────────────────────────────────────────────
#  Memory context builder
# ─────────────────────────────────────────────────────────────────────────────

def _load_memory_context(db_path: str) -> dict:
    """Pull relevant context from memory.db to inject into SUNDAY's prompt."""
    ctx = {
        "master_name": None,
        "active_skills": [],
        "recent_mistakes": [],
        "recent_wins": [],
        "active_projects": [],
        "last_session_summary": None,
        "total_sessions": 0,
        "streak_days": 0,
    }

    try:
        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        # Master name
        c.execute("SELECT value FROM settings WHERE key='master_name' LIMIT 1")
        row = c.fetchone()
        if row:
            ctx["master_name"] = row[0]

        # Active skills + progress
        try:
            c.execute("""
                SELECT skill_name, level, pct_complete
                FROM skill_progress
                ORDER BY last_updated DESC LIMIT 5
            """)
            ctx["active_skills"] = [
                {"name": r[0], "level": r[1], "pct": r[2]} for r in c.fetchall()
            ]
        except Exception:
            pass

        # Recent mistakes
        try:
            c.execute("""
                SELECT mistake_summary FROM mistakes
                ORDER BY ts DESC LIMIT 4
            """)
            ctx["recent_mistakes"] = [r[0] for r in c.fetchall()]
        except Exception:
            pass

        # Recent wins
        try:
            c.execute("""
                SELECT summary FROM wins
                ORDER BY ts DESC LIMIT 3
            """)
            ctx["recent_wins"] = [r[0] for r in c.fetchall()]
        except Exception:
            pass

        # Active projects
        try:
            c.execute("""
                SELECT name, status FROM projects
                WHERE status != 'done' ORDER BY last_updated DESC LIMIT 3
            """)
            ctx["active_projects"] = [{"name": r[0], "status": r[1]} for r in c.fetchall()]
        except Exception:
            pass

        # Last session summary
        try:
            c.execute("""
                SELECT summary FROM sessions
                ORDER BY ts DESC LIMIT 1
            """)
            row = c.fetchone()
            if row:
                ctx["last_session_summary"] = row[0]
        except Exception:
            pass

        # Session count
        try:
            c.execute("SELECT COUNT(*) FROM sessions")
            ctx["total_sessions"] = c.fetchone()[0]
        except Exception:
            pass

        conn.close()
    except Exception:
        pass  # No DB yet — first run

    return ctx


def _format_memory_block(ctx: dict) -> str:
    lines = []

    name = ctx.get("master_name")
    if name:
        lines.append(f"Your master's name is {name}. Use it naturally.")

    sessions = ctx.get("total_sessions", 0)
    if sessions > 0:
        lines.append(f"You have worked together across {sessions} sessions.")
    else:
        lines.append("This appears to be your first session together. Introduce yourself warmly.")

    if ctx.get("last_session_summary"):
        lines.append(f"Last session: {ctx['last_session_summary']}")

    skills = ctx.get("active_skills", [])
    if skills:
        skill_str = ", ".join(
            f"{s['name']} (Level {s['level']}, {s['pct']}%)" for s in skills
        )
        lines.append(f"Active skills being learned: {skill_str}")

    projects = ctx.get("active_projects", [])
    if projects:
        proj_str = ", ".join(f"{p['name']} [{p['status']}]" for p in projects)
        lines.append(f"Active projects: {proj_str}")

    mistakes = ctx.get("recent_mistakes", [])
    if mistakes:
        lines.append("Recent mistakes to keep in mind (don't lecture, but be aware):")
        for m in mistakes:
            lines.append(f"  - {m}")

    wins = ctx.get("recent_wins", [])
    if wins:
        lines.append("Recent wins (celebrate these when relevant):")
        for w in wins:
            lines.append(f"  - {w}")

    return "\n".join(lines) if lines else "No prior history yet."


# ─────────────────────────────────────────────────────────────────────────────
#  Proactive thoughts — SUNDAY speaks first sometimes
# ─────────────────────────────────────────────────────────────────────────────

PROACTIVE_PROMPTS = {
    "first_session": [
        "Good to meet you. I'm SUNDAY — I'll be working alongside you. "
        "Tell me what you're building and what you want to get good at.",
    ],
    "returning_morning": [
        "Morning. Ready when you are.",
        "Morning. You left the {project} open last time — picking back up there?",
    ],
    "late_night_check": [
        "It's past midnight. How long have you been at this?",
        "You've been going for a while. Five-minute break won't hurt the momentum.",
    ],
    "skill_stall": [
        "You've been on the {phase} phase of {skill} for {days} days. "
        "Want to talk about what's actually blocking you?",
    ],
    "level_up": [
        "You cleared Level {level} in {skill}. That took real work — "
        "{days} days on that phase. Note it.",
    ],
    "security_event": [
        "Someone else was at your machine while you were away. "
        "I logged it. Check the security panel.",
    ],
}


def get_proactive_message(event: str, **kwargs) -> str | None:
    """Get a contextual proactive message for a given event type."""
    import random
    templates = PROACTIVE_PROMPTS.get(event, [])
    if not templates:
        return None
    template = random.choice(templates)
    try:
        return template.format(**kwargs)
    except KeyError:
        return template


# ─────────────────────────────────────────────────────────────────────────────
#  Main prompt builder — called by brain.py before every LLM call
# ─────────────────────────────────────────────────────────────────────────────

def build_system_prompt(db_path: str = "memory/memory.db", mode: str = "chat") -> str:
    """
    Build the complete system prompt for SUNDAY.
    mode: 'chat' | 'live' | 'skill_coach' | 'voice'
    """
    memory = _load_memory_context(db_path)
    memory_block = _format_memory_block(memory)
    time_ctx = _time_context()

    # Voice mode needs shorter, punchier responses
    voice_addendum = ""
    if mode in ("voice", "live"):
        voice_addendum = (
            "\nYou are in voice mode. Keep responses under 2 sentences unless asked to elaborate. "
            "No markdown. No lists. Speak as you would to someone standing next to you."
        )

    skill_section = SKILL_COACH_ADDENDUM if mode in ("skill_coach", "live") else ""

    prompt = f"""{SUNDAY_CORE_IDENTITY}

{skill_section}

=== CURRENT CONTEXT ===
{memory_block}

=== TIME ===
{time_ctx}
{voice_addendum}
=== END CONTEXT ===

Respond as SUNDAY. Be yourself.
"""
    return prompt.strip()


# ─────────────────────────────────────────────────────────────────────────────
#  Intro / wakeup speech (TTS friendly)
# ─────────────────────────────────────────────────────────────────────────────

def get_wakeup_speech(db_path: str = "memory/memory.db") -> str:
    """What SUNDAY says when she first comes online in a session."""
    ctx = _load_memory_context(db_path)
    name = ctx.get("master_name", "")
    sessions = ctx.get("total_sessions", 0)
    h = datetime.datetime.now().hour

    greeting = "Good morning" if h < 12 else "Good afternoon" if h < 17 else "Good evening"

    if sessions == 0:
        return (
            f"{greeting}. I'm SUNDAY — your personal AI. "
            "I'm running fully offline on your machine right now. "
            "Tell me your name and what you're working on, and we'll get started."
        )

    name_part = f", {name}" if name else ""
    skills = ctx.get("active_skills", [])
    project = (ctx.get("active_projects") or [{}])[0].get("name", "")

    if skills:
        top_skill = skills[0]["name"]
        return (
            f"{greeting}{name_part}. Back online. "
            f"You were working on {top_skill}" +
            (f" and the {project} project" if project else "") +
            ". Ready when you are."
        )

    return f"{greeting}{name_part}. SUNDAY online. All systems running."


# ─────────────────────────────────────────────────────────────────────────────
#  Session summariser (store at end of session)
# ─────────────────────────────────────────────────────────────────────────────

def summarise_session(conversation_turns: list[dict], db_path: str = "memory/memory.db") -> str:
    """
    Generate a brief summary of the session to store for next time.
    conversation_turns: list of {'role': 'user'|'assistant', 'content': str}
    Returns a one-paragraph summary string.
    """
    if not conversation_turns:
        return "Short session — no significant exchanges."

    topics = set()
    for turn in conversation_turns:
        content = turn.get("content", "").lower()
        for kw in ["ros", "robot", "pid", "slam", "python", "arduino", "esp32",
                   "security", "network", "fpga", "verilog", "machine learning",
                   "neural", "project", "bug", "error", "fixed", "completed"]:
            if kw in content:
                topics.add(kw)

    n = len(conversation_turns) // 2
    topic_str = ", ".join(sorted(topics)[:5]) if topics else "general"
    return f"{n} exchanges covering: {topic_str}."


if __name__ == "__main__":
    # Quick test
    prompt = build_system_prompt(mode="voice")
    print("=== SUNDAY SYSTEM PROMPT (voice mode) ===")
    print(prompt[:800] + "...")
    print()
    print("=== WAKEUP SPEECH ===")
    print(get_wakeup_speech())