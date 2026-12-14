import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(r"E:\AI PROJECT\NASA")
WORK = ROOT / ".architecture-work"
DEVICE_FILE = WORK / "github-device.json"
RESULT_FILE = WORK / "github-result.json"
REPO_NAME = "nasa-anomaly-detection"
CLIENT_ID = "178c6fc778ccc68e1d6a"


def request_json(url, *, token=None, data=None, method=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ASTRA-project-bootstrap"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
        headers["X-GitHub-Api-Version"] = "2022-11-28"
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=45) as response:
        raw = response.read().decode("utf-8")
        return response.status, json.loads(raw) if raw else {}


def oauth_poll(device_code):
    payload = urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "device_code": device_code,
        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
    }).encode("ascii")
    req = urllib.request.Request(
        "https://github.com/login/oauth/access_token",
        data=payload,
        headers={"Accept": "application/json", "User-Agent": "ASTRA-project-bootstrap"},
    )
    with urllib.request.urlopen(req, timeout=45) as response:
        return json.loads(response.read().decode("utf-8"))


def run(command):
    return subprocess.run(command, cwd=ROOT, check=True, text=True, capture_output=True)


def main():
    device = json.loads(DEVICE_FILE.read_text(encoding="utf-8"))
    interval = int(device.get("interval", 5))
    deadline = time.monotonic() + int(device.get("expires_in", 900))
    print("Waiting for GitHub device authorization", flush=True)
    token = None
    while time.monotonic() < deadline:
        time.sleep(interval)
        result = oauth_poll(device["device_code"])
        if "access_token" in result:
            token = result["access_token"]
            break
        error = result.get("error")
        if error == "authorization_pending":
            continue
        if error == "slow_down":
            interval += 5
            continue
        raise RuntimeError(f"GitHub authorization ended: {error or 'unknown error'}")
    if not token:
        raise RuntimeError("GitHub device authorization expired")

    _, user = request_json("https://api.github.com/user", token=token)
    login = user["login"]
    full_name = f"{login}/{REPO_NAME}"
    print(f"Authorized GitHub account: {login}", flush=True)

    try:
        request_json(f"https://api.github.com/repos/{full_name}", token=token)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
    else:
        raise RuntimeError(f"Repository already exists; refusing to overwrite: {full_name}")

    _, repo = request_json(
        "https://api.github.com/user/repos",
        token=token,
        method="POST",
        data={
            "name": REPO_NAME,
            "description": "ASTRA autonomous astronomy anomaly-detection architecture and project data",
            "private": True,
            "auto_init": False,
            "has_issues": True,
            "has_wiki": False,
        },
    )
    print(f"Created private repository: {repo['html_url']}", flush=True)

    credential_input = f"protocol=https\nhost=github.com\nusername={login}\npassword={token}\n\n"
    subprocess.run(
        ["git", "credential", "approve"],
        cwd=ROOT,
        input=credential_input,
        text=True,
        check=True,
        capture_output=True,
    )
    remotes = run(["git", "remote"]).stdout.splitlines()
    if "origin" not in remotes:
        run(["git", "remote", "add", "origin", f"https://github.com/{full_name}.git"])
    else:
        run(["git", "remote", "set-url", "origin", f"https://github.com/{full_name}.git"])
    pushed = run(["git", "push", "-u", "origin", "main"])
    local_head = run(["git", "rev-parse", "HEAD"]).stdout.strip()
    remote_lines = run(["git", "ls-remote", "origin", "refs/heads/main"]).stdout.strip().splitlines()
    if not remote_lines or remote_lines[0].split()[0] != local_head:
        raise RuntimeError("Remote main does not match local HEAD after push")
    _, verified = request_json(f"https://api.github.com/repos/{full_name}", token=token)
    if not verified.get("private"):
        raise RuntimeError("Repository visibility verification failed")
    output = {
        "repository": verified["full_name"],
        "url": verified["html_url"],
        "private": verified["private"],
        "default_branch": verified["default_branch"],
        "commit": local_head,
        "verified": True,
    }
    RESULT_FILE.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    DEVICE_FILE.unlink(missing_ok=True)
    print(json.dumps(output), flush=True)


if __name__ == "__main__":
    main()
