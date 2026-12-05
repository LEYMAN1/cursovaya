# -*- coding: utf-8 -*-
"""
Десктопный помощник.

Возможности:
  * окно без рамки и фона - вместо него изображение персонажа;
  * выбор своего изображения персонажа (ПКМ -> «Сменить изображение»);
  * сворачивание в трей;
  * создание/редактирование/удаление «команд»
    (открыть папку, открыть файл, выключить компьютер);
  * выполнение команд из списка (двойной клик по персонажу или меню).

Управление:
  ЛКМ + перетаскивание - переместить персонажа
  Двойной клик         - окно выполнения команд
  Колесо мыши          - изменить размер
  ПКМ                  - контекстное меню
"""
import json
import os
import subprocess
import sys
import uuid
from dataclasses import dataclass, asdict, field
from typing import List, Optional

from PyQt5.QtCore import Qt, QPoint, QSize, QRectF
from PyQt5.QtGui import (QPixmap, QPainter, QColor, QIcon, QBrush, QPen,
                         QPainterPath)
from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QVBoxLayout, QHBoxLayout, QMenu,
    QSystemTrayIcon, QAction, QFileDialog, QDialog, QDialogButtonBox,
    QLineEdit, QComboBox, QPushButton, QListWidget, QListWidgetItem,
    QMessageBox, QFormLayout, QSpinBox, QToolTip, QStyle,
)

APP_NAME = "Десктопный помощник"
# Конфиг хранится рядом с программой (и для .py, и для собранного .exe)
if getattr(sys, "frozen", False):
    CONFIG_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    CONFIG_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

# ---------------------------------------------------------------- команды
CMD_FOLDER = "open_folder"
CMD_FILE = "open_file"
CMD_SHUTDOWN = "shutdown"

CMD_TYPES = {
    CMD_FOLDER: "Открыть папку",
    CMD_FILE: "Открыть файл",
    CMD_SHUTDOWN: "Выключить компьютер",
}


@dataclass
class Command:
    name: str
    type: str
    path: str = ""          # путь к папке/файлу
    delay: int = 30         # задержка выключения, сек
    id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def describe(self) -> str:
        if self.type == CMD_SHUTDOWN:
            return f"{CMD_TYPES[self.type]} (через {self.delay} с)"
        return f"{CMD_TYPES.get(self.type, self.type)}: {self.path}"


def open_path(path: str):
    """Открыть файл или папку средствами ОС."""
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def shutdown_computer(delay: int):
    delay = max(0, int(delay))
    if sys.platform.startswith("win"):
        subprocess.Popen(["shutdown", "/s", "/t", str(delay)])
    elif sys.platform == "darwin":
        subprocess.Popen(["osascript", "-e",
                          'tell app "System Events" to shut down'])
    else:
        minutes = max(1, (delay + 59) // 60)
        subprocess.Popen(["shutdown", "-h", f"+{minutes}"])


def cancel_shutdown():
    if sys.platform.startswith("win"):
        subprocess.Popen(["shutdown", "/a"])
    elif sys.platform != "darwin":
        subprocess.Popen(["shutdown", "-c"])


def execute_command(cmd: Command) -> str:
    """Выполняет команду. Возвращает текст-результат, бросает исключение при ошибке."""
    if cmd.type == CMD_FOLDER:
        if not os.path.isdir(cmd.path):
            raise FileNotFoundError(f"Папка не найдена:\n{cmd.path}")
        open_path(cmd.path)
        return f"Открываю папку «{cmd.name}»"
    if cmd.type == CMD_FILE:
        if not os.path.isfile(cmd.path):
            raise FileNotFoundError(f"Файл не найден:\n{cmd.path}")
        open_path(cmd.path)
        return f"Открываю файл «{cmd.name}»"
    if cmd.type == CMD_SHUTDOWN:
        shutdown_computer(cmd.delay)
        return f"Компьютер выключится через {cmd.delay} с"
    raise ValueError(f"Неизвестный тип команды: {cmd.type}")


# ---------------------------------------------------------------- хранилище
class Settings:
    def __init__(self):
        self.image_path: str = ""
        self.size: int = 220
        self.pos: Optional[List[int]] = None
        self.commands: List[Command] = []
        self.load()

    def load(self):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        self.image_path = data.get("image_path", "")
        self.size = int(data.get("size", 220))
        self.pos = data.get("pos")
        self.commands = []
        for c in data.get("commands", []):
            try:
                self.commands.append(Command(**c))
            except TypeError:
                continue

    def save(self):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        data = {
            "image_path": self.image_path,
            "size": self.size,
            "pos": self.pos,
            "commands": [asdict(c) for c in self.commands],
        }
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)


# ---------------------------------------------------------------- персонаж
def default_character(size: int = 400) -> QPixmap:
    """Рисует персонажа по умолчанию (если пользователь не выбрал картинку)."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size
    # тело
    p.setPen(QPen(QColor("#3b4a8a"), s * 0.015))
    p.setBrush(QBrush(QColor("#8fa8e8")))
    p.drawEllipse(QRectF(s * .08, s * .1, s * .84, s * .84))
    # уши
    for x in (.12, .68):
        path = QPainterPath()
        path.moveTo(s * (x + .02), s * .25)
        path.lineTo(s * (x + .1), s * .02)
        path.lineTo(s * (x + .22), s * .2)
        path.closeSubpath()
        p.drawPath(path)
    # глаза
    p.setBrush(QBrush(Qt.white))
    p.drawEllipse(QRectF(s * .27, s * .38, s * .17, s * .22))
    p.drawEllipse(QRectF(s * .56, s * .38, s * .17, s * .22))
    p.setBrush(QBrush(QColor("#222")))
    p.drawEllipse(QRectF(s * .33, s * .45, s * .07, s * .1))
    p.drawEllipse(QRectF(s * .60, s * .45, s * .07, s * .1))
    # румянец
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(QColor(255, 140, 160, 150)))
    p.drawEllipse(QRectF(s * .17, s * .6, s * .12, s * .07))
    p.drawEllipse(QRectF(s * .71, s * .6, s * .12, s * .07))
    # улыбка
    p.setPen(QPen(QColor("#222"), s * .015, Qt.SolidLine, Qt.RoundCap))
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(s * .4, s * .6, s * .2, s * .12), 200 * 16, 140 * 16)
    p.end()
    return pm


class CharacterWindow(QWidget):
    """Главное «окно» - только изображение персонажа."""

    def __init__(self, settings: Settings, app_ctrl: "Controller"):
        super().__init__()
        self.settings = settings
        self.ctrl = app_ctrl
        self._drag: Optional[QPoint] = None
        self._moved = False

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                            | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(APP_NAME)

        self.label = QLabel(self)
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.label)

        self.original = QPixmap()
        self.load_image(settings.image_path)
        if settings.pos:
            self.move(*settings.pos)
        else:
            geo = QApplication.primaryScreen().availableGeometry()
            self.move(geo.right() - self.settings.size - 40,
                      geo.bottom() - self.settings.size - 40)

    # --- изображение
    def load_image(self, path: str) -> bool:
        pm = QPixmap(path) if path else QPixmap()
        if pm.isNull():
            pm = default_character()
            if path:
                self.settings.image_path = ""
                ok = False
            else:
                ok = True
        else:
            ok = True
        self.original = pm
        self.apply_size()
        return ok

    def apply_size(self):
        size = max(80, min(900, self.settings.size))
        self.settings.size = size
        scaled = self.original.scaled(size, size, Qt.KeepAspectRatio,
                                      Qt.SmoothTransformation)
        self.label.setPixmap(scaled)
        self.resize(scaled.size())

    def paintEvent(self, e):
        # Windows пропускает мышь сквозь пиксели с альфа=0.
        # Рисуем почти невидимую подложку (альфа=1), чтобы окно
        # ловило клики по всей области картинки, а не только по линиям.
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))
        p.end()

    # --- события мыши
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPos() - self.frameGeometry().topLeft()
            self._moved = False
            e.accept()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPos() - self._drag)
            self._moved = True
            e.accept()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = None
            if self._moved:
                self.settings.pos = [self.x(), self.y()]
                self.settings.save()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.ctrl.show_runner()

    def wheelEvent(self, e):
        step = 10 if e.angleDelta().y() > 0 else -10
        self.settings.size += step
        self.apply_size()
        self.settings.save()

    def contextMenuEvent(self, e):
        self.ctrl.build_menu().exec_(e.globalPos())

    def say(self, text: str):
        """Короткое «облачко» над персонажем."""
        QToolTip.showText(self.mapToGlobal(QPoint(0, -10)), text, self, QRectF().toRect(), 3000)


# ---------------------------------------------------------------- диалоги
class CommandEditDialog(QDialog):
    def __init__(self, parent=None, cmd: Optional[Command] = None):
        super().__init__(parent)
        self.setWindowTitle("Команда")
        self.setMinimumWidth(420)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.cmd = cmd

        self.name_edit = QLineEdit()
        self.type_box = QComboBox()
        for key, title in CMD_TYPES.items():
            self.type_box.addItem(title, key)

        self.path_edit = QLineEdit()
        self.browse_btn = QPushButton("Обзор…")
        path_row = QHBoxLayout()
        path_row.addWidget(self.path_edit)
        path_row.addWidget(self.browse_btn)
        self.path_widget = QWidget()
        self.path_widget.setLayout(path_row)
        path_row.setContentsMargins(0, 0, 0, 0)

        self.delay_spin = QSpinBox()
        self.delay_spin.setRange(0, 3600)
        self.delay_spin.setValue(30)
        self.delay_spin.setSuffix(" с")

        self.form = QFormLayout()
        self.form.addRow("Название:", self.name_edit)
        self.form.addRow("Тип команды:", self.type_box)
        self.form.addRow("Путь:", self.path_widget)
        self.form.addRow("Задержка:", self.delay_spin)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept_checked)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addLayout(self.form)
        lay.addWidget(buttons)

        self.type_box.currentIndexChanged.connect(self.update_fields)
        self.browse_btn.clicked.connect(self.browse)

        if cmd:
            self.name_edit.setText(cmd.name)
            self.type_box.setCurrentIndex(self.type_box.findData(cmd.type))
            self.path_edit.setText(cmd.path)
            self.delay_spin.setValue(cmd.delay)
        self.update_fields()

    def current_type(self) -> str:
        return self.type_box.currentData()

    def update_fields(self):
        is_sd = self.current_type() == CMD_SHUTDOWN
        self.form.labelForField(self.path_widget).setVisible(not is_sd)
        self.path_widget.setVisible(not is_sd)
        self.form.labelForField(self.delay_spin).setVisible(is_sd)
        self.delay_spin.setVisible(is_sd)

    def browse(self):
        if self.current_type() == CMD_FOLDER:
            path = QFileDialog.getExistingDirectory(self, "Выберите папку",
                                                    self.path_edit.text())
        else:
            path, _ = QFileDialog.getOpenFileName(self, "Выберите файл",
                                                  self.path_edit.text())
        if path:
            self.path_edit.setText(path)
            if not self.name_edit.text().strip():
                self.name_edit.setText(os.path.basename(path.rstrip("/\\")) or path)

    def accept_checked(self):
        if not self.name_edit.text().strip():
            QMessageBox.warning(self, "Ошибка", "Введите название команды.")
            return
        t = self.current_type()
        if t != CMD_SHUTDOWN:
            p = self.path_edit.text().strip()
            if not p:
                QMessageBox.warning(self, "Ошибка", "Укажите путь.")
                return
            if t == CMD_FOLDER and not os.path.isdir(p):
                QMessageBox.warning(self, "Ошибка", "Такой папки не существует.")
                return
            if t == CMD_FILE and not os.path.isfile(p):
                QMessageBox.warning(self, "Ошибка", "Такого файла не существует.")
                return
        self.accept()

    def result_command(self) -> Command:
        t = self.current_type()
        cmd = self.cmd or Command(name="", type=t)
        cmd.name = self.name_edit.text().strip()
        cmd.type = t
        cmd.path = "" if t == CMD_SHUTDOWN else self.path_edit.text().strip()
        cmd.delay = self.delay_spin.value()
        return cmd


class ManagerDialog(QDialog):
    """Интерфейс создания и редактирования команд."""

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Команды помощника")
        self.setMinimumSize(520, 360)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        self.list = QListWidget()
        add = QPushButton("Добавить")
        edit = QPushButton("Изменить")
        delete = QPushButton("Удалить")
        close = QPushButton("Закрыть")
        add.clicked.connect(self.add)
        edit.clicked.connect(self.edit)
        delete.clicked.connect(self.delete)
        close.clicked.connect(self.accept)
        self.list.itemDoubleClicked.connect(lambda _: self.edit())

        btns = QVBoxLayout()
        for b in (add, edit, delete):
            btns.addWidget(b)
        btns.addStretch()
        btns.addWidget(close)

        lay = QHBoxLayout(self)
        lay.addWidget(self.list, 1)
        lay.addLayout(btns)
        self.refresh()

    def refresh(self):
        self.list.clear()
        for c in self.settings.commands:
            item = QListWidgetItem(f"{c.name}\n    {c.describe()}")
            item.setData(Qt.UserRole, c.id)
            self.list.addItem(item)

    def selected(self) -> Optional[Command]:
        item = self.list.currentItem()
        if not item:
            return None
        cid = item.data(Qt.UserRole)
        return next((c for c in self.settings.commands if c.id == cid), None)

    def add(self):
        dlg = CommandEditDialog(self)
        if dlg.exec_() == QDialog.Accepted:
            self.settings.commands.append(dlg.result_command())
            self.settings.save()
            self.refresh()

    def edit(self):
        cmd = self.selected()
        if not cmd:
            return
        dlg = CommandEditDialog(self, cmd)
        if dlg.exec_() == QDialog.Accepted:
            dlg.result_command()
            self.settings.save()
            self.refresh()

    def delete(self):
        cmd = self.selected()
        if not cmd:
            return
        if QMessageBox.question(self, "Удаление",
                                f"Удалить команду «{cmd.name}»?") == QMessageBox.Yes:
            self.settings.commands.remove(cmd)
            self.settings.save()
            self.refresh()


class RunnerDialog(QDialog):
    """Интерфейс выполнения команд."""

    def __init__(self, ctrl: "Controller", parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.setWindowTitle("Чем могу помочь?")
        self.setMinimumSize(380, 340)
        self.setWindowFlag(Qt.WindowStaysOnTopHint, True)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск команды…")
        self.search.textChanged.connect(self.refresh)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _: self.run())
        run = QPushButton("Выполнить")
        run.setDefault(True)
        run.clicked.connect(self.run)
        manage = QPushButton("Управление командами…")
        manage.clicked.connect(lambda: ctrl.show_manager(self))

        lay = QVBoxLayout(self)
        lay.addWidget(self.search)
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        row.addWidget(manage)
        row.addStretch()
        row.addWidget(run)
        lay.addLayout(row)
        self.refresh()

    def showEvent(self, e):
        self.refresh()
        self.search.setFocus()
        super().showEvent(e)

    def refresh(self):
        q = self.search.text().strip().lower()
        self.list.clear()
        for c in self.ctrl.settings.commands:
            if q and q not in c.name.lower():
                continue
            item = QListWidgetItem(f"{c.name}\n    {c.describe()}")
            item.setData(Qt.UserRole, c.id)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def run(self):
        item = self.list.currentItem()
        if not item:
            return
        cid = item.data(Qt.UserRole)
        cmd = next((c for c in self.ctrl.settings.commands if c.id == cid), None)
        if cmd:
            self.ctrl.run_command(cmd, parent=self)


# ---------------------------------------------------------------- контроллер
class Controller:
    def __init__(self, app: QApplication):
        self.app = app
        self.settings = Settings()
        self.window = CharacterWindow(self.settings, self)
        self.runner: Optional[RunnerDialog] = None
        self.manager: Optional[ManagerDialog] = None
        self.make_tray()
        self.window.show()

    # --- трей
    def make_tray(self):
        icon = self.current_icon()
        self.app.setWindowIcon(icon)
        self.tray = QSystemTrayIcon(icon, self.app)
        self.tray.setToolTip(APP_NAME)
        # меню храним в атрибуте, иначе его удалит сборщик мусора -> вылет
        self.tray_menu = QMenu()
        self.build_menu(tray=True, menu=self.tray_menu)
        self.tray_menu.aboutToShow.connect(
            lambda: self.build_menu(tray=True, menu=self.tray_menu))
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self.on_tray)
        self.tray.show()

    def current_icon(self) -> QIcon:
        """Иконка по выбранному изображению (или по умолчанию)."""
        if self.settings.image_path:
            pm = QPixmap(self.settings.image_path)
            if not pm.isNull():
                return QIcon(pm)
        return QIcon(default_character(128))

    def update_icons(self):
        icon = self.current_icon()
        self.app.setWindowIcon(icon)   # заголовки всех окон и диалогов
        self.tray.setIcon(icon)

    def on_tray(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.toggle_window()

    def toggle_window(self):
        if self.window.isVisible():
            self.window.hide()
        else:
            self.window.show()
            self.window.raise_()

    # --- меню
    def build_menu(self, tray: bool = False, menu: Optional[QMenu] = None) -> QMenu:
        if menu is None:
            m = QMenu()
        else:
            m = menu
            m.clear()
        m.addAction("Выполнить команду…", self.show_runner)

        if self.settings.commands:
            quick = m.addMenu("Быстрый запуск")
            for c in self.settings.commands:
                quick.addAction(c.name, lambda c=c: self.run_command(c))

        m.addAction("Управление командами…", lambda: self.show_manager())
        m.addSeparator()
        m.addAction("Сменить изображение…", self.change_image)
        m.addAction("Сбросить изображение", self.reset_image)
        m.addSeparator()
        if tray:
            text = "Скрыть" if self.window.isVisible() else "Показать"
            m.addAction(text, self.toggle_window)
        else:
            m.addAction("Скрыть в трей", self.window.hide)
        m.addAction("Отменить выключение", cancel_shutdown)
        m.addSeparator()
        m.addAction("Выход", self.quit)
        return m

    # --- действия
    def show_runner(self):
        if self.runner is None:
            self.runner = RunnerDialog(self)
        self.runner.show()
        self.runner.raise_()
        self.runner.activateWindow()

    def show_manager(self, parent=None):
        self.manager = ManagerDialog(self.settings, parent)
        self.manager.exec_()
        if self.runner:
            self.runner.refresh()

    def change_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self.window, "Выберите изображение персонажа", "",
            "Изображения (*.png *.jpg *.jpeg *.bmp *.gif *.webp)")
        if not path:
            return
        if self.window.load_image(path):
            self.settings.image_path = path
            self.settings.save()
            self.update_icons()
        else:
            QMessageBox.warning(self.window, "Ошибка", "Не удалось загрузить изображение.")

    def reset_image(self):
        self.settings.image_path = ""
        self.window.load_image("")
        self.settings.save()
        self.update_icons()

    def run_command(self, cmd: Command, parent=None):
        if cmd.type == CMD_SHUTDOWN:
            ans = QMessageBox.question(
                parent, "Подтверждение",
                f"Выключить компьютер через {cmd.delay} с?\n"
                f"(отменить можно через меню «Отменить выключение»)")
            if ans != QMessageBox.Yes:
                return
        try:
            msg = execute_command(cmd)
        except Exception as ex:  # noqa
            QMessageBox.critical(parent, "Ошибка выполнения", str(ex))
            return
        if self.window.isVisible():
            self.window.say(msg)
        else:
            self.tray.showMessage(APP_NAME, msg, QSystemTrayIcon.Information, 3000)

    def quit(self):
        self.settings.pos = [self.window.x(), self.window.y()]
        self.settings.save()
        self.tray.hide()
        self.app.quit()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.warning(None, APP_NAME,
                            "Системный трей недоступен. "
                            "Скрытие в трей может работать некорректно.")
    ctrl = Controller(app)  # noqa: F841 (держим ссылку)
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
