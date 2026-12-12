"""Prints fresh random secrets. Copy them into .env AND into Render's environment."""
import secrets

for name in ("UNSUBSCRIBE_SECRET", "ADMIN_API_KEY", "WEBHOOK_SECRET"):
    print(f"{name}={secrets.token_urlsafe(32)}")
print("\nUse the SAME three values locally (.env) and on Render (Environment tab).")
