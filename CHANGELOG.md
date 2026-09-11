# Changelog

All notable changes to the backend service will be documented in this file.

## [1.5.0] - 2026-09-11

### Security & Hardening
- **JWT Signature Verification**: Enforced cryptographic HMAC-SHA256 signature verification and expiration validation, eliminating unverified decode fallbacks.
- **Brute Force Protection**: Integrated `slowapi` rate limiting on authentication routes (5/min login, 3/min register, 5/hour guest demo).
- **Account Lockout (`LoginGuard`)**: Implemented progressive defense locking accounts for 15 minutes after 5 consecutive failed login attempts.
- **Password Complexity**: Enforced minimum 8 characters, uppercase, lowercase, and numeric character requirement.
- **Defensive HTTP Headers**: Added `SecurityHeadersMiddleware` with `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and strict `Cache-Control` on sensitive routes.
- **Zip Bomb & XML Entity Protection**: Safeguarded EPUB parsers against Zip bombs (compression ratio > 100x, uncompressed size > 250MB, entry count > 5000) and disabled XML external entity expansion.

### Telegram Notifications & Bot Enhancements
- **Bot Command Menu**: Registered Telegram native command menu (`/projects`, `/progress`, `/help`) via `setMyCommands` on startup.
- **Interactive Inline Buttons**: Converted `/projects` into interactive inline buttons showing status icons and progress percentage.
- **In-place Message Morphing**: Handled `callback_query` to edit messages dynamically with detailed progress bars, token statistics, and navigation actions (Refresh, Retry, Back to Projects).

### Database & Tenant Management
- **Alembic Migration `0012_guest_and_expiration`**: Added `is_guest` and `expires_at` to `projects`, and `role` and `is_anonymous` to `users`.
- **Legacy Project Adoption**: Enhanced `seed_superadmin()` startup routine to automatically adopt orphan projects to the Superadmin account.
