"""Keeps a busy or badly behaved visitor from wearing out the database.

Both parts live in memory, so each running instance keeps its own.
"""
import ipaddress
import threading
import time

KEEP_SECONDS = 120  # How long an answer is reused, so new uploads show up soon.
KEEP_ANSWERS = 500
QUERIES_PER_MINUTE = 120  # Per visitor. Remembered answers do not count.

lock = threading.Lock()
answers = {}  # key: (time it expires, answer)
running = {}  # key: lock held while that answer is being worked out
recent = {}  # visitor: times of their queries in the last minute


class TooManyRequests(Exception):
    pass


def visitor(forwarded_for):
    """The caller's address: the last public one, since callers can fake the rest."""
    for part in reversed((forwarded_for or "").split(",")):
        part = part.strip()
        for text in (part, part.rsplit(":", 1)[0].strip("[]")):
            try:
                if ipaddress.ip_address(text).is_global:
                    return text
            except ValueError:
                pass
    return "unknown"


def count_query(who):
    now = time.monotonic()
    with lock:
        for name in [name for name, times in recent.items() if times[-1] < now - 60]:
            del recent[name]
        times = [t for t in recent.get(who, []) if t > now - 60]
        if len(times) >= QUERIES_PER_MINUTE:
            raise TooManyRequests
        recent[who] = times + [now]


def remembered(key):
    with lock:
        expires, answer = answers.get(key, (0, None))
        return answer if expires > time.monotonic() else None


def get(key, who, work_out):
    """Returns a remembered answer, or works it out once and remembers it."""
    answer = remembered(key)
    if answer is not None:
        return answer
    with lock:
        turn = running.setdefault(key, threading.Lock())
    # Visitors who ask for the same thing at once wait here for one query.
    with turn:
        try:
            answer = remembered(key)
            if answer is None:
                count_query(who)
                answer = work_out()
                with lock:
                    while len(answers) >= KEEP_ANSWERS:
                        del answers[next(iter(answers))]
                    answers[key] = (time.monotonic() + KEEP_SECONDS, answer)
            return answer
        finally:
            with lock:
                running.pop(key, None)
