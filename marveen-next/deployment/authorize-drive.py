"""Authorize the Marveen Coordinator on your desktop using a Google Desktop OAuth client."""

import argparse
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import secrets
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import webbrowser

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def authorize(client: dict, *, headless: bool = False, callback_port: int = 0) -> dict:
    client_id = client["client_id"]
    client_secret = client["client_secret"]
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,250}\.apps\.googleusercontent\.com", client_id):
        raise ValueError("Invalid Google Desktop OAuth client ID")
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    callback = {}

    class Receiver(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            request = urlsplit(self.path)
            params = parse_qs(request.query)
            candidate = params.get("state", [""])[0]
            if request.path != "/callback" or not candidate.isascii() or not secrets.compare_digest(candidate, state):
                self.send_error(400)
                return
            callback.update(params)
            message = b"Authorization response received. Return to the Marveen terminal."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(message)

    with HTTPServer(("127.0.0.1", callback_port), Receiver) as listener:
        listener.timeout = 1
        redirect = f"http://127.0.0.1:{listener.server_port}/callback"
        url = AUTH_URL + "?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
            "scope": DRIVE_SCOPE, "state": state, "code_challenge": challenge,
            "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent",
        })
        if headless:
            print("Open this link in the browser on the machine that started the SSH tunnel:", flush=True)
            print(url, flush=True)
        else:
            if not webbrowser.open(url):
                raise ValueError("Open the command on a desktop or use --headless with an SSH tunnel.")
            print("Finish the Google authorization in your browser.", flush=True)
        deadline = time.monotonic() + 180
        while not callback and time.monotonic() < deadline:
            listener.handle_request()
    if "code" not in callback:
        raise ValueError("Google authorization was declined or timed out.")
    request = Request(TOKEN_URL, data=urlencode({
        "grant_type": "authorization_code", "code": callback["code"][0], "redirect_uri": redirect,
        "client_id": client_id, "client_secret": client_secret, "code_verifier": verifier,
    }).encode(), headers={"Content-Type": "application/x-www-form-urlencoded"})
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        payload = json.load(response)
    if DRIVE_SCOPE not in payload.get("scope", "").split() or not payload.get("refresh_token"):
        raise ValueError("Google did not grant offline access with the Drive scope.")
    return {"type": "authorized_user", "client_id": client_id, "client_secret": client_secret,
            "refresh_token": payload["refresh_token"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("desktop_client_json", type=Path)
    parser.add_argument("output_json", type=Path)
    parser.add_argument("--headless", action="store_true", help="print the link for a tunneled browser")
    parser.add_argument("--callback-port", type=int, default=0, help="loopback port, required for --headless")
    args = parser.parse_args()
    if not 0 <= args.callback_port <= 65535 or (args.headless and args.callback_port < 1024):
        parser.error("--headless requires a fixed --callback-port between 1024 and 65535")
    try:
        if args.output_json.exists():
            raise ValueError("Choose a new output file.")
        client = json.loads(args.desktop_client_json.read_text())["installed"]
        credential = authorize(client, headless=args.headless, callback_port=args.callback_port)
        with args.output_json.open("x", encoding="utf-8") as file:
            args.output_json.chmod(0o600)
            json.dump(credential, file)
    except HTTPError as error:
        parser.exit(1, f"Google rejected the authorization exchange (HTTP {error.code}).\n")
    except (OSError, KeyError, TypeError, URLError, ValueError):
        parser.exit(1, "Could not finish authorization. Use a valid Google Desktop OAuth client and a new output file.\n")
    print("Upload the generated JSON file in the Coordinator Google Drive settings.")


if __name__ == "__main__":
    main()
