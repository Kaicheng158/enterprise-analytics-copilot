"""Interactive local setup. No network activity and no credentials in arguments."""
from getpass import getpass, GetPassWarning
import json
import os
import sys
from uuid import uuid4
import warnings

from backend.local_tables import brevo_delivery as brevo


def _save(config, *, replace=False):
    brevo.CONFIG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with brevo.config_dir() as directory:
        brevo.provision_budget(directory, replace=replace)
        tmp = f".setup-{uuid4().hex}"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as dest:
                json.dump({"sender": config.sender, "owner": config.owner, "api_key": config.api_key}, dest)
                dest.flush()
                os.fsync(fd)
            if replace:
                os.replace(tmp, brevo.CONFIG.name, src_dir_fd=directory, dst_dir_fd=directory)
            else:
                os.link(tmp, brevo.CONFIG.name, src_dir_fd=directory, dst_dir_fd=directory)
        finally:
            try:
                os.unlink(tmp, dir_fd=directory)
            except FileNotFoundError:
                pass
        os.fsync(directory)


def main():
    if len(sys.argv) != 1 or not sys.stdin.isatty() or not sys.stderr.isatty():
        print("请在本机终端直接运行 python -m scripts.configure_brevo，不要把密钥作为命令参数。")
        return 1
    print("仅配置本机体验。请使用 Brevo 免费账户和已验证的发件人。此步骤不会发送邮件。")
    print("本机所有项目合计每滚动 24 小时最多尝试 12 次，包含验证码和重试。")
    print("密钥将保存在本机用户专用明文文件中，请勿分享或提交。")
    print(brevo.CONFIG)
    try:
        replace = brevo.CONFIG.exists()
        if replace and input("已有配置。确认替换请键入 REPLACE，其他输入取消 > ") != "REPLACE":
            print("已取消。")
            return 1
        sender = input("Brevo 中已验证的发件邮箱 > ").strip().lower()
        owner = input("只允许发给你本人的哪个注册邮箱？ > ").strip().lower()
        with warnings.catch_warnings():
            warnings.simplefilter("error", GetPassWarning)
            key = getpass("Brevo API Key（输入隐藏，请勿使用 SMTP 密钥）> ")
        config = brevo.BrevoConfig(sender=sender, owner=owner, api_key=key)
        _save(config, replace=replace)
    except (EOFError, KeyboardInterrupt, GetPassWarning, OSError, brevo.BrevoConfigError):
        print("\n未完成配置，请检查邮箱、密钥格式、终端和本机目录权限。")
        return 1
    print("已保存。没有验证密钥或启动外发，仅在明确启用 Brevo 体验时读取。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
