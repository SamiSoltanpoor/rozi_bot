import re
import sqlite3
import threading
from difflib import SequenceMatcher
from typing import Optional, List, Tuple
from config import DB_PATH

_db_lock = threading.Lock()


def normalize_persian(text: str) -> str:
    if not text:
        return ""
    replacements = {
        "ي": "ی",
        "ك": "ک",
        "ة": "ه",
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "\u200c": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    text = re.sub(r"[؟?!.،,:؛\-_]", " ", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


def init_db() -> None:
    with _db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS custom_qa (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    question TEXT NOT NULL,
                    normalized_question TEXT NOT NULL,
                    answer TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.commit()


def add_qa(question: str, answer: str) -> int:
    norm_q = normalize_persian(question)
    with _db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.execute(
                "INSERT INTO custom_qa (question, normalized_question, answer) VALUES (?, ?, ?)",
                (question.strip(), norm_q, answer.strip()),
            )
            conn.commit()
            return cursor.lastrowid


def list_qa() -> List[Tuple[int, str, str]]:
    with _db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.execute("SELECT id, question, answer FROM custom_qa ORDER BY id DESC")
            return cursor.fetchall()


def delete_qa(qa_id: int) -> bool:
    with _db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.execute("DELETE FROM custom_qa WHERE id = ?", (qa_id,))
            conn.commit()
            return cursor.rowcount > 0


def find_custom_answer(user_speech: str, threshold: float = 0.72) -> Optional[str]:
    norm_input = normalize_persian(user_speech)
    if not norm_input:
        return None

    with _db_lock:
        with sqlite3.connect(DB_PATH) as conn:
            rows = conn.execute("SELECT normalized_question, answer FROM custom_qa").fetchall()

    best_score = 0.0
    best_answer = None

    for norm_q, ans in rows:
        if norm_input == norm_q or (len(norm_q) > 4 and norm_q in norm_input):
            return ans
        score = SequenceMatcher(None, norm_input, norm_q).ratio()
        if score > best_score:
            best_score = score
            best_answer = ans

    if best_score >= threshold:
        return best_answer
    return None
