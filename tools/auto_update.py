import io
import json
import os
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHA_FILE = os.path.join(ROOT, "data", "update_sha.txt")
REPO = "fopifo/pribluda-python"
BRANCH = "clean-no-ethalon"
API_URL = "https://" + "https://github.com" + REPO + "/commits/" + BRANCH
ZIP_URL = "https://" + "https://github.com" + REPO + "/archive/refs/heads/" + BRANCH + ".zip"


def main():
    if os.path.isdir(os.path.join(ROOT, ".git")):
        return
    try:
        req = urllib.request.Request(API_URL, headers={"User-Agent": "pribluda-updater"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            remote_sha = json.loads(resp.read().decode("utf-8")).get("sha", "").strip()
        if not remote_sha:
            return
        local_sha = ""
        if os.path.isfile(SHA_FILE):
            with open(SHA_FILE, "r", encoding="utf-8") as f:
                local_sha = f.read().strip()
        if remote_sha == local_sha:
            return
        print("Найдено обновление репозитория. Скачиваю свежие файлы...")
        with urllib.request.urlopen(ZIP_URL, timeout=20) as resp:
            raw = resp.read()
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            prefix = zf.namelist()[0].split("/")[0] + "/"
            for member in zf.infolist():
                if member.is_dir() or not member.filename.startswith(prefix):
                    continue
                rel = member.filename[len(prefix):]
                if not rel or rel == ".env" or rel.startswith("data/"):
                    continue
                dst = os.path.join(ROOT, rel.replace("/", os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with zf.open(member) as src, open(dst, "wb") as out:
                    out.write(src.read())
        os.makedirs(os.path.dirname(SHA_FILE), exist_ok=True)
        with open(SHA_FILE, "w", encoding="utf-8") as f:
            f.write(remote_sha)
        print("Обновление успешно установлено.")
    except Exception as e:
        print(f"Проверка обновлений пропущена: {e}")


if __name__ == "__main__":
    main()
