import os
import re
import shutil
import stat
import subprocess
import tempfile

from datetime import datetime
from pathlib import Path

from . import backend as b

UPDATER_URL = (
    "https://raw.githubusercontent.com/"
    "abrocoma/PS5-CachyOS/main/scripts/update-kernel.sh"
)

BACKUP_DIR = Path("/var/lib/ps5-hwcon/m2-backups")

KERNEL_PROVIDER_FILE = Path("/etc/ps5-hwcon-abrocoma-kernel")


def kernel_management_enabled():
    try:
        info = KERNEL_PROVIDER_FILE.lstat()

        if not stat.S_ISREG(info.st_mode):
            return False

        if info.st_uid != 0 or info.st_mode & 0o022:
            return False

        return (
            KERNEL_PROVIDER_FILE.read_text().strip()
            == "abrocoma/PS5-CachyOS"
        )

    except OSError:
        return False


def safe_boot_file(path):
    try:
        info = os.lstat(path)
        return bool(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == 0
            and not info.st_mode & 0o022
            and info.st_dev == os.stat("/").st_dev
            and info.st_size > 0
        )
    except OSError:
        return False



def kernel_version(path):
    try:
        with open(path, "rb") as f:
            data = f.read(65536)

        if data[0x202:0x206] == b"HdrS":
            offset = int.from_bytes(data[0x20e:0x210], "little")
            if offset:
                value = data[0x200 + offset:].split(b"\0", 1)[0]
                version = value.decode("ascii").split()[0]
                if re.fullmatch(r"[0-9][A-Za-z0-9._+-]*", version):
                    return version
    except (OSError, UnicodeError, IndexError):
        pass
    return None


def read_state():
    m2 = bool(b._m2_boot_mount())
    installed = kernel_version("/bzImage") if m2 else None
    previous = kernel_version("/bzImage.bak") if m2 else None
    running = os.uname().release

    rollback = bool(
        m2 and previous
        and safe_boot_file("/bzImage.bak")
        and safe_boot_file("/initrd.img.bak")
        and os.path.isdir("/usr/lib/modules/" + previous)
    )

    return {
        "m2": m2,
        "kernel_enabled": bool(
            m2 and installed and kernel_management_enabled()
        ),
        "running": running,
        "installed": installed,
        "previous": previous,
        "pending": bool(installed and installed != running),
        "rollback": rollback,
        "latest": None,
        "newer": False,
    }


def check_kernel():
    state = read_state()
    if not state["m2"]:
        raise RuntimeError("Supported M2 boot layout not detected.")

    if not state["kernel_enabled"]:
        raise RuntimeError(
            "Abrocoma kernel management has not been enabled."
        )

    result = subprocess.run(
        [
            "curl", "-fsSL",
            "--proto", "=https",
            "--proto-redir", "=https",
            "--max-time", "25",
            UPDATER_URL,
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )

    match = re.search(
        r"^KVER=([0-9][A-Za-z0-9._+-]*)\s*$",
        result.stdout, re.MULTILINE,
    )

    if not match:
        raise RuntimeError("Couldn't identify the available kernel.")

    state["latest"] = match.group(1)

    if state["installed"] and shutil.which("vercmp"):
        comparison = subprocess.run(
            ["vercmp", state["latest"], state["installed"]],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        )
        state["newer"] = int(comparison.stdout.strip()) > 0

    return state


def backup_boot():
    if not b._m2_boot_mount():
        raise RuntimeError("Supported M2 boot layout not detected.")

    BACKUP_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)

    target = Path(tempfile.mkdtemp(
        prefix=datetime.now().strftime("%Y%m%d-%H%M%S-"),
        dir=BACKUP_DIR,
    ))

    for name in ("bzImage", "initrd.img", "cmdline.txt"):
        shutil.copy2("/" + name, target / name)

    os.sync()
    return str(target)


TERMINAL_SCRIPT = r"""
set -eu

mode="$1"
expected="$2"

mkdir -p "$HOME/.cache/ps5-hwcon"
exec 9>"$HOME/.cache/ps5-hwcon/kernel.lock"

if ! flock -n 9; then
    echo "Another kernel operation is running."
    read -r -p "Press Enter to close..."
    exit 1
fi

script=$(mktemp /tmp/ps5-kernel-updater.XXXXXX)
trap 'rm -f "$script"' EXIT

curl -fsSL --proto '=https' --proto-redir '=https' \
    --max-time 60 "$3" -o "$script"

if [ "$mode" = update ]; then
    if ! grep -Fxq "KVER=$expected" "$script"; then
        echo "Available version changed. Check for updates again."
        read -r -p "Press Enter to close..."
        exit 1
    fi
fi

echo "Review the official Abrocoma updater:"
less "$script"

echo
echo "Operation: $mode"
echo "Boot directory: /"
echo "Do not close this terminal while updating."

read -r -p "Type APPLY to continue: " answer

if [ "$answer" != APPLY ]; then
    echo "Cancelled."
    exit 0
fi

if [ "$mode" = rollback ]; then
    sudo env PS5_BOOT=/ sh "$script" --rollback || {
        echo "Rollback failed."
        read -r -p "Press Enter to close..."
        exit 1
    }
else
    sudo env PS5_BOOT=/ sh "$script" || {
        echo "Update failed."
        read -r -p "Press Enter to close..."
        exit 1
    }
fi

echo
echo "Operation completed. Verify the result before restarting."
read -r -p "Press Enter to close..."
"""


def launch_kernel(mode, expected=""):
    state = read_state()

    if not state["m2"]:
        raise RuntimeError("Supported M2 boot layout not detected.")

    if not state["kernel_enabled"]:
        raise RuntimeError(
            "Abrocoma kernel management has not been enabled."
        )

    if mode == "update":
        if state["pending"]:
            raise RuntimeError("Restart with the installed kernel first.")
        current = check_kernel()
        if not current["newer"] or current["latest"] != expected:
            raise RuntimeError("Check for updates again.")
    elif mode == "rollback":
        if not state["rollback"]:
            raise RuntimeError("No complete rollback detected.")
    else:
        raise ValueError("Invalid kernel operation.")

    user = b.invoking_user()
    terminal = shutil.which("konsole")

    if user is None or not terminal:
        raise RuntimeError("A desktop user and Konsole are required.")

    if not shutil.which("less"):
        raise RuntimeError("Install less to review the updater.")

    subprocess.Popen(
        [
            terminal, "-e", "bash", "-c",
            TERMINAL_SCRIPT, "ps5-kernel",
            mode, expected, UPDATER_URL,
        ],
        env=b.user_session_env(user),
        start_new_session=True,
        **b.user_process_options(user),
    )
