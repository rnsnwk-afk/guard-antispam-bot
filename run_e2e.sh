#!/usr/bin/env bash
# Local e2e helper: admin = lotbot userbot session (group owner), member = second test account.
set -euo pipefail
cd "$(dirname "$0")"
eval "$(python3 - <<'PY'
import json, shlex
from dotenv import dotenv_values
lot = dotenv_values('/root/lotbot/.env'); acc = json.load(open('.sessions/voter.json'))
print(f"export API_ID={lot['API_ID']} API_HASH={shlex.quote(lot['API_HASH'])}")
print(f"export MEMBER_API_ID={acc['app_id']} MEMBER_API_HASH={shlex.quote(acc['app_hash'])}")
PY
)"
export ADMIN_SESSION=.sessions/admin MEMBER_SESSION=.sessions/voter
export BOT_USERNAME="${BOT_USERNAME:-$(cat .bot_username)}"
python3 -m tests.e2e_telethon
