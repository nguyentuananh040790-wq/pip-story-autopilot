"""Chạy 1 lần trên máy cá nhân để lấy YT_REFRESH_TOKEN cho GitHub Secrets."""
import json
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
]

def main():
    flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    print("\n=== COPY VÀO GITHUB SECRETS ===")
    print("YT_CLIENT_ID     :", creds.client_id)
    print("YT_CLIENT_SECRET :", creds.client_secret)
    print("YT_REFRESH_TOKEN :", creds.refresh_token)

if __name__ == "__main__":
    main()
