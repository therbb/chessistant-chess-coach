"""Oyuncu hesapları. Sayfadaki kutulardan değiştirilir, data/accounts.json'da saklanır:
    {"chesscom": "stewikaru", "lichess": "therbb23", "history": ["stewikaru", "therbb23", ...]}
Boş ad = o site kapalı. history: şimdiye kadar kullanılan tüm adlar; eski oyunlarda hangi tarafın
"ben" olduğunu bulmak için gerekli (hesap değişse de eski oyunlar sayfada kalır).
"""
import json
import re
from pathlib import Path

ACCOUNTS = Path(__file__).resolve().parent / "data" / "accounts.json"
DEFAULTS = {"chesscom": "stewikaru", "lichess": "therbb23"}
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{2,30}$")


def load_accounts():
    try:
        a = json.loads(ACCOUNTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        a = {}
    out = {k: str(a.get(k, v) or "").strip().lower() for k, v in DEFAULTS.items()}
    out["history"] = sorted({n.lower() for n in a.get("history", [])} | set(DEFAULTS.values())
                            | {out["chesscom"], out["lichess"]} - {""})
    return out


def save_accounts(chesscom, lichess):
    a = load_accounts()
    a["chesscom"], a["lichess"] = chesscom.strip().lower(), lichess.strip().lower()
    a["history"] = sorted(set(a["history"]) | {a["chesscom"], a["lichess"]} - {""})
    tmp = ACCOUNTS.with_suffix(".tmp")
    tmp.write_text(json.dumps(a, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ACCOUNTS)
    return a


_A = load_accounts()
CHESSCOM_USER = _A["chesscom"]
LICHESS_USER = _A["lichess"]
# Bir oyunda hangi tarafın "ben" olduğunu bulmak için kullanılan adlar
MY_NAMES = set(_A["history"])


def site_of(headers):
    """'chesscom' ya da 'lichess'."""
    s = (headers.get("Site", "") + headers.get("Link", "")).lower()
    return "lichess" if "lichess" in s else "chesscom"
