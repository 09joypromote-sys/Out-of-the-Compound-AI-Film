#!/usr/bin/env python3
"""Save a ToAPIs API key with Windows DPAPI for the current Windows user."""

import getpass
import os
from pathlib import Path


def main():
    if os.name != "nt":
        raise SystemExit("此安装方式仅支持 Windows；其他系统请使用 TOAPIS_API_KEY 环境变量")
    try:
        import win32crypt
    except ImportError as error:
        raise SystemExit("请先安装 pywin32，或使用 TOAPIS_API_KEY 环境变量") from error
    key = getpass.getpass("ToAPIs API Key: ").strip()
    if not key:
        raise SystemExit("未输入密钥")
    target = Path(os.environ.get("APPDATA", str(Path.home()))) / "novel-film-skills" / "toapis-key.dpapi"
    target.parent.mkdir(parents=True, exist_ok=True)
    encrypted = win32crypt.CryptProtectData(key.encode("utf-8"), "ToAPIs GPT-Image-2", None, None, None, 0)
    target.write_bytes(encrypted)
    print("密钥已保存到当前 Windows 用户的加密凭据文件；未写入 Skill 包。")


if __name__ == "__main__":
    main()
