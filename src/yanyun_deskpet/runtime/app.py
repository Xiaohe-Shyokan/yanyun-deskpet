from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ..packages.petgen_manifest import FrameAtlas, PetManifest
from .desktop_window import PetWindow


def run(manifest: PetManifest, atlas: FrameAtlas) -> int:
    app = QApplication.instance() or QApplication(["yanyun-deskpet"])
    app.setApplicationDisplayName("燕云桌宠")

    window = PetWindow(manifest, atlas)
    menu = QMenu(window)
    if QSystemTrayIcon.isSystemTrayAvailable():
        show_action = menu.addAction("显示桌宠")
        show_action.setCheckable(True)
        show_action.setChecked(True)
        show_action.toggled.connect(window.setVisible)

        tray = QSystemTrayIcon(window.windowIcon(), window)
        tray.setToolTip(app.applicationDisplayName())
        tray.setContextMenu(menu)
        app.aboutToQuit.connect(tray.hide)
        tray.show()

    menu.addAction("退出", app.quit)
    window.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    window.customContextMenuRequested.connect(
        lambda position: menu.popup(window.mapToGlobal(position))
    )
    window.show()
    return app.exec()
