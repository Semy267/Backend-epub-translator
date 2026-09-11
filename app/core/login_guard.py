import time
from dataclasses import dataclass
from threading import Lock


@dataclass
class LockoutRecord:
    failure_count: int
    locked_until: float | None = None
    last_failure_time: float = 0.0


class LoginGuard:
    """
    In-memory rate limiter & consecutive failure tracker for login attempts.
    Protects against brute force and credential stuffing attacks by locking out
    the target account/IP after 5 consecutive failed attempts for 15 minutes.
    """

    MAX_FAILED_ATTEMPTS = 5
    LOCKOUT_DURATION_SECONDS = 900  # 15 minutes
    FAILURE_WINDOW_SECONDS = 1800  # 30 minutes window to reset failures if no new attempts

    def __init__(self):
        self._records: dict[str, LockoutRecord] = {}
        self._lock = Lock()

    def _normalize_key(self, email: str, ip: str = "") -> str:
        clean_email = email.lower().strip()
        clean_ip = ip.strip()
        return f"{clean_email}::{clean_ip}" if clean_ip else clean_email

    def is_locked(self, email: str, ip: str = "") -> tuple[bool, int]:
        """
        Checks if the given email/IP is locked out.
        Returns: (is_locked: bool, seconds_remaining: int)
        """
        now = time.time()
        key = self._normalize_key(email, ip)

        with self._lock:
            record = self._records.get(key)
            if not record:
                return False, 0

            # If locked, check if lockout duration has passed
            if record.locked_until:
                if now < record.locked_until:
                    return True, int(record.locked_until - now)
                else:
                    # Lockout expired, reset
                    del self._records[key]
                    return False, 0

            # If window has expired without hitting max failures, clean up
            if now - record.last_failure_time > self.FAILURE_WINDOW_SECONDS:
                del self._records[key]
                return False, 0

            return False, 0

    def record_failure(self, email: str, ip: str = "") -> tuple[bool, int]:
        """
        Records a failed login attempt.
        Returns: (now_locked: bool, remaining_attempts_or_lockout_seconds: int)
        """
        now = time.time()
        key = self._normalize_key(email, ip)

        with self._lock:
            record = self._records.get(key)
            if not record or (now - record.last_failure_time > self.FAILURE_WINDOW_SECONDS and not record.locked_until):
                record = LockoutRecord(failure_count=1, last_failure_time=now)
                self._records[key] = record
            else:
                record.failure_count += 1
                record.last_failure_time = now

            if record.failure_count >= self.MAX_FAILED_ATTEMPTS:
                record.locked_until = now + self.LOCKOUT_DURATION_SECONDS
                return True, self.LOCKOUT_DURATION_SECONDS

            remaining = max(0, self.MAX_FAILED_ATTEMPTS - record.failure_count)
            return False, remaining

    def record_success(self, email: str, ip: str = "") -> None:
        """
        Clears any failure records for the given email and IP upon successful authentication.
        """
        key = self._normalize_key(email, ip)
        with self._lock:
            self._records.pop(key, None)
            # Also clear email-only key if any
            self._records.pop(email.lower().strip(), None)

    def reset_all(self) -> None:
        """For testing purposes."""
        with self._lock:
            self._records.clear()


login_guard = LoginGuard()
