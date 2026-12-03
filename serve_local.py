"""Sayfayı ve /api/* uçlarını tek süreçte yerelde sunar (Caddy/Docker gerekmeden denemek için).
Kullanım: python serve_local.py   ->  tarayıcıda yazdırılan adresi aç. Ctrl+C ile durur.
"""
import sys
import threading

from interact import serve

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print("Açık:", serve(), "(Ctrl+C ile durdur)", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
