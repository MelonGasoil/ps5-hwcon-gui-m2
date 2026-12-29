from PyQt6.QtWidgets import QPushButton, QMessageBox

from ..widgets import Card, InfoRow
from .base import Page


class SystemPage(Page):
    title = "System"

    def __init__(self, bridge, notify):
        super().__init__(bridge, notify)

        self.state = {}
        self.busy = False

        boot = self.add(Card("Boot Configuration"))
        self.mode = boot.add(InfoRow("Boot layout"))
        self.config = boot.add(InfoRow("Boot configuration"))

        kernel = self.add(Card("Kernel Management"))
        self.provider = kernel.add(InfoRow("Kernel provider"))
        self.running = kernel.add(InfoRow("Running kernel"))
        self.installed = kernel.add(InfoRow("Installed kernel"))
        self.latest = kernel.add(InfoRow("Available kernel"))
        self.previous = kernel.add(InfoRow("Backup kernel"))

        self.check_button = QPushButton("Check for Updates")
        self.check_button.clicked.connect(self.check)
        kernel.add(self.check_button)

        self.update_button = QPushButton("Update Kernel")
        self.update_button.clicked.connect(self.update_kernel)
        kernel.add(self.update_button)

        self.rollback_button = QPushButton("Rollback Kernel")
        self.rollback_button.clicked.connect(self.rollback_kernel)
        kernel.add(self.rollback_button)

        backup = self.add(Card("System Protection"))
        self.backup_status = backup.add(InfoRow("Backup directory"))
        self.backup_status.set("/var/lib/ps5-hwcon/m2-backups")

        self.backup_button = QPushButton("Backup Boot Files")
        self.backup_button.clicked.connect(self.backup)
        backup.add(self.backup_button)

        self.refresh_button = QPushButton("Refresh Status")
        self.refresh_button.clicked.connect(self.refresh)
        backup.add(self.refresh_button)

        self.finish_layout()
        self.render()

    def on_activate(self):
        self.refresh()

    def refresh(self):
        self.busy = True
        self.render()
        self.call("get_m2_system", callback=self.loaded)

    def check(self):
        self.busy = True
        self.render()
        self.call("check_m2_kernel", callback=self.loaded)

    def loaded(self, result):
        self.busy = False

        if result["success"]:
            self.state = result["data"]
        else:
            self.notify(result)

        self.render()

    def confirm(self, title, description):
        return QMessageBox.question(
            self,
            title,
            description,
            QMessageBox.StandardButton.Yes |
            QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def update_kernel(self):
        version = self.state.get("latest")
        if not version:
            return

        if self.confirm(
            "Update Kernel",
            f"Install kernel {version}?\n\n"
            "Konsole will open so you can review and confirm "
            "the official updater.",
        ):
            self.start_operation("update", version)

    def rollback_kernel(self):
        if self.confirm(
            "Rollback Kernel",
            "Restore the previous kernel and initramfs?\n\n"
            "Konsole will open for confirmation.",
        ):
            self.start_operation("rollback", "")

    def start_operation(self, mode, version):
        self.busy = True
        self.render()
        self.call(
            "launch_m2_kernel", mode, version,
            callback=self.operation_done
        )

    def operation_done(self, result):
        self.busy = False
        self.notify(result)
        self.refresh()

    def backup(self):
        self.busy = True
        self.render()
        self.call("backup_m2_boot", callback=self.operation_done)

    def render(self):
        s = self.state
        m2 = bool(s.get("m2"))
        enabled = m2 and not self.busy
        kernel_enabled = enabled and bool(s.get("kernel_enabled"))

        self.mode.set("M.2 NVMe" if m2 else "Standard / unknown")
        self.config.set("/cmdline.txt" if m2 else "Not detected")
        self.provider.set(
            "Abrocoma / PS5 CachyOS"
            if s.get("kernel_enabled") else "Not enabled"
        )
        self.running.set(s.get("running") or "Unknown")
        self.installed.set(
            s.get("installed") or "Unknown",
            "Restart pending" if s.get("pending") else None,
        )
        self.latest.set(s.get("latest") or "Not checked")
        self.previous.set(s.get("previous") or "Unavailable")

        self.check_button.setEnabled(kernel_enabled)
        self.update_button.setEnabled(
            kernel_enabled and bool(s.get("newer")) and not s.get("pending")
        )
        self.rollback_button.setEnabled(kernel_enabled and bool(s.get("rollback")))
        self.backup_button.setEnabled(enabled)
        self.refresh_button.setEnabled(not self.busy)
