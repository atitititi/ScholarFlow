"""Login to the local DEV-01 API without displaying a password."""
import argparse
import httpx

from .app.local_config import ACCOUNTS, credential


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username", choices=ACCOUNTS)
    parser.add_argument("--copy-token", action="store_true", help="将短期令牌复制到 Windows 剪贴板")
    args = parser.parse_args()
    with httpx.Client(base_url="http://127.0.0.1:8090/api/v1/", trust_env=False) as client:
        result = client.post("auth/login", json={"username": args.username,
                                                "password": credential(args.username)})
        token = result.raise_for_status().json()["access_token"]
        client.headers["Authorization"] = "Bearer " + token
        print(client.get("auth/me").raise_for_status().json())
        print(client.get("library").raise_for_status().json())
        if args.copy_token:
            import win32clipboard
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(token)
            finally:
                win32clipboard.CloseClipboard()
            print("短期令牌已复制，请在 Swagger 的 Authorize 中粘贴，使用后清空剪贴板。")


if __name__ == "__main__":
    main()
