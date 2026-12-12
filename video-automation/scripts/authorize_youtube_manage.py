#!/usr/bin/env python3
"""Gera o refresh token com o escopo youtube.force-ssl (playlists + legendas).

Rode no SEU computador (abre o navegador para autorizar com a conta dona do canal VivaLeve):
    pip install google-auth-oauthlib
    python video-automation/scripts/authorize_youtube_manage.py --client-id ... --client-secret ...
Copie o refresh token impresso para o segredo YOUTUBE_MANAGE_REFRESH_TOKEN do repositório.
O cliente OAuth precisa ser do tipo "App para computador" (Desktop) no Google Cloud.
"""
import argparse

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--client-secret", required=True)
    args = parser.parse_args()
    flow = InstalledAppFlow.from_client_config({"installed": {
        "client_id": args.client_id, "client_secret": args.client_secret,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": ["http://localhost"],
    }}, SCOPES)
    credentials = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    print("\nYOUTUBE_MANAGE_REFRESH_TOKEN =", credentials.refresh_token)


if __name__ == "__main__":
    main()
