"""设置页（SettingsTab）与使用说明页."""

from __future__ import annotations

import base64
import configparser
import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
    QScrollArea, QSpinBox, QTimeEdit, QVBoxLayout, QWidget,
)

from . import APP_VERSION, autostart, runtime
from .sites import NAV_ORDER, SITES, site_name
from .store import DEFAULTS, Settings
from .widgets import make_button, make_card, make_label, make_page_header, make_section_card


class SettingsTab(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.settings: Settings = runtime.settings()
        self._loading = False
        self.checkboxes: dict[str, QCheckBox] = {}
        self.sched_checks: dict[str, QCheckBox] = {}
        self.time_edits: dict[str, QTimeEdit] = {}
        self._build_ui()
        self._load_from_settings()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        body = QWidget()
        root = QVBoxLayout(body)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        scroll.setWidget(body)

        root.addWidget(make_page_header("设置", "通用开关、默认打开的站点页与数据保存位置"))

        # ---- 启动方式 / 托盘行为 / 登录提醒 --------------------------------
        card, lay = make_card()
        lay.addWidget(make_section_card("启动与托盘", "启动方式、托盘行为与登录提醒（默认手动查询/签到）"))
        options = [
            ("auto_start", "登录 Windows 后自动启动软件"),
            ("minimize_to_tray", "启动软件时最小化到托盘"),
            ("close_to_tray", "点击关闭按钮时最小化到托盘"),
            ("auto_query_on_open", "可选：打开签到标签页时自动查询状态"),
            ("tray_login_alert", "登录失效时托盘提醒（不弹窗）"),
            ("auto_sign_on_start", "开机自动签到（后台托盘运行）"),
            ("auto_retry", "失败自动重试（每 30 分钟）"),
        ]
        for key, label in options:
            box = QCheckBox(label)
            box.toggled.connect(lambda checked, k=key: self._on_toggle(k, checked))
            self.checkboxes[key] = box
            lay.addWidget(box)
            if key == "auto_sign_on_start":
                lay.addWidget(make_label("启动后自动签到 + 派猫猫旅行 + 成长计划领奖；失败每 30 分钟重试", "hint"))
        root.addWidget(card)

        # ---- 界面与数据 ------------------------------------------------------
        card2, lay2 = make_card()
        lay2.addWidget(make_section_card("界面与数据", "默认打开的站点页与数据保存位置"))

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        form.setColumnStretch(1, 1)

        lbl = QLabel("默认打开的站点页")
        self.start_page_combo = QComboBox()
        for site in NAV_ORDER:
            self.start_page_combo.addItem(SITES[site]["name"], site)
        self.start_page_combo.currentIndexChanged.connect(lambda _: self._save_misc())
        form.addWidget(lbl, 0, 0)
        form.addWidget(self.start_page_combo, 0, 1)

        lbl2 = QLabel("普通签到请求等待上限")
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(5, 60)
        self.timeout_spin.setSuffix(" 秒")
        self.timeout_spin.valueChanged.connect(lambda _: self._save_misc())
        form.addWidget(lbl2, 1, 0)
        form.addWidget(self.timeout_spin, 1, 1)

        lbl3 = QLabel("数据保存位置")
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.data_dir_label = QLabel(str(self.settings.data_dir))
        self.data_dir_label.setObjectName("statusText")
        self.data_dir_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.data_dir_label.setStyleSheet("background:#F8FAFD;border:1px solid #E5EAF2;border-radius:6px;padding:6px 10px;")
        btn_dir = make_button("更改目录...")
        btn_dir.clicked.connect(self._change_data_dir)
        path_row.addWidget(self.data_dir_label, 1)
        path_row.addWidget(btn_dir)
        form.addWidget(lbl3, 2, 0)
        form.addLayout(path_row, 2, 1)
        lay2.addLayout(form)

        lay2.addWidget(make_label(
            "更改目录会递归迁移现有资料及浏览器状态。登录凭据使用 Windows DPAPI 加密；默认不会在启动或切页时检查状态，"
            "请手动点击查询或签到；主动开启对应开关后才会自动刷新。",
            "hint",
        ))
        root.addWidget(card2)

        # ---- 版本与更新 ------------------------------------------------------
        card_upd, lay_upd = make_card()
        lay_upd.addWidget(make_section_card("版本与更新", "自动检测 GitHub 最新版本，一键下载并原地覆盖安装，无需重新下载安装包"))
        upd_row = QHBoxLayout()
        upd_row.setSpacing(10)
        self.update_current_label = QLabel(f"当前版本：V{APP_VERSION}")
        self.update_current_label.setStyleSheet("font-weight:600;color:#1F2937;")
        self.update_state_label = QLabel("尚未检查更新")
        self.update_state_label.setObjectName("statusText")
        self.btn_check_update = make_button("检查更新")
        self.btn_check_update.clicked.connect(self._open_update_dialog)
        upd_row.addWidget(self.update_current_label)
        upd_row.addWidget(self.update_state_label, 1)
        upd_row.addWidget(self.btn_check_update)
        lay_upd.addLayout(upd_row)
        chk_upd = QCheckBox("启动时自动检查版本更新（发现新版本时弹出更新提示）")
        chk_upd.toggled.connect(lambda checked, k="check_update_on_start": self._on_toggle(k, checked))
        self.checkboxes["check_update_on_start"] = chk_upd
        lay_upd.addWidget(chk_upd)
        lay_upd.addWidget(make_label(
            "点击左下角版本号或上方「检查更新」可随时检查：发现新版本后点「立即更新」，程序会下载安装包、"
            "自动退出并静默覆盖安装到原目录，随后重新启动，账号与配置全部保留。",
            "hint",
        ))
        root.addWidget(card_upd)

        # ---- 每日定时 --------------------------------------------------------
        card3, lay3 = make_card()
        lay3.addWidget(make_section_card("每日定时", "到达设定时间后自动执行签到，每天执行一次"))
        for site in NAV_ORDER:
            row = QHBoxLayout()
            row.setSpacing(10)
            name = QLabel(site_name(site))
            name.setMinimumWidth(150)
            chk = QCheckBox("启用")
            edit = QTimeEdit()
            edit.setDisplayFormat("HH:mm")
            edit.setWrapping(True)
            btn_save = make_button("保存定时")
            btn_off = make_button("停用定时")
            btn_save.clicked.connect(lambda checked=False, s=site: self._save_schedule(s, True))
            btn_off.clicked.connect(lambda checked=False, s=site: self._save_schedule(s, False))
            row.addWidget(name)
            row.addWidget(chk)
            row.addWidget(edit)
            row.addWidget(btn_save)
            row.addWidget(btn_off)
            row.addStretch(1)
            lay3.addLayout(row)
            self.sched_checks[site] = chk
            self.time_edits[site] = edit
        root.addWidget(card3)

        # ---- 底部操作 --------------------------------------------------------
        action_card, action_lay = make_card()
        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_save = make_button("保存设置", primary=True)
        self.btn_save.clicked.connect(self._save_clicked)
        self.btn_default = make_button("恢复默认")
        self.btn_default.clicked.connect(self._restore_defaults)
        self.btn_backup = make_button("备份配置")
        self.btn_backup.clicked.connect(self._backup)
        self.btn_restore = make_button("恢复配置")
        self.btn_restore.clicked.connect(self._restore)
        for btn in (self.btn_save, self.btn_default, self.btn_backup, self.btn_restore):
            row.addWidget(btn)
        row.addStretch(1)
        action_lay.addLayout(row)
        action_lay.addWidget(make_label(
            "修改开关后会自动保存，也可点击「保存设置」手动确认。右键托盘图标可退出软件。"
            "「恢复默认」只重置常规开关，账号、登录状态与签到记录都会保留。",
            "hint",
        ))
        self.message = QLabel("")
        self.message.setObjectName("statusText")
        self.message.setWordWrap(True)
        action_lay.addWidget(self.message)
        root.addWidget(action_card)
        root.addStretch(1)

    # ------------------------------------------------------------------ 读取
    def _load_from_settings(self) -> None:
        self._loading = True
        for key, box in self.checkboxes.items():
            box.setChecked(self.settings.get_bool(key))
        idx = self.start_page_combo.findData(self.settings.get("start_page", "workbuddy"))
        if idx >= 0:
            self.start_page_combo.setCurrentIndex(idx)
        self.timeout_spin.setValue(self.settings.timeout_sec())
        for site in NAV_ORDER:
            enabled, time_text = self.settings.schedule(site)
            self.sched_checks[site].setChecked(enabled)
            time = QTime.fromString(time_text, "HH:mm")
            if not time.isValid():
                time = QTime(8, 0)
            self.time_edits[site].setTime(time)
            self.time_edits[site].setEnabled(True)
        self._loading = False

    # ------------------------------------------------------------------ 回调
    def _on_toggle(self, key: str, checked: bool) -> None:
        if self._loading:
            return
        if key == "auto_start":
            ok, msg = autostart.set_enabled(checked)
            if not ok:
                self._loading = True
                self.checkboxes[key].setChecked(not checked)
                self._loading = False
                self._set_message(msg)
                return
        self.settings.set(key, checked)
        self._set_message("设置已自动保存")

    def _save_misc(self) -> None:
        if self._loading:
            return
        self.settings.set("start_page", self.start_page_combo.currentData() or "workbuddy")
        self.settings.set("request_timeout", self.timeout_spin.value())

    def _save_clicked(self) -> None:
        self._save_misc()
        ok, msg = autostart.set_enabled(self.settings.get_bool("auto_start"))
        self.settings.save()
        self._set_message("设置已保存" if ok else f"设置已保存；但{msg}")

    def _save_schedule(self, site: str, enable: bool) -> None:
        time_text = self.time_edits[site].time().toString("HH:mm")
        self.sched_checks[site].setChecked(enable)
        self.settings.set_schedule(site, enable, time_text)
        if enable:
            self._set_message(f"每日定时已保存并启用：{site_name(site)} 每天 {time_text}")
        else:
            self._set_message(f"每日定时已停用：{site_name(site)}")

    def _restore_defaults(self) -> None:
        self._loading = True
        for key, box in self.checkboxes.items():
            if key in DEFAULTS:
                box.setChecked(str(DEFAULTS[key]).lower() in ("1", "true", "yes", "on"))
        self.timeout_spin.setValue(20)
        idx = self.start_page_combo.findData("workbuddy")
        if idx >= 0:
            self.start_page_combo.setCurrentIndex(idx)
        self._loading = False
        for key in list(self.checkboxes.keys()):
            self.settings.set(key, self.checkboxes[key].isChecked(), save=False)
        self.settings.set("request_timeout", 20, save=False)
        self.settings.set("start_page", "workbuddy", save=False)
        self.settings.save()
        self._set_message("已恢复默认设置（账号、登录状态与签到记录均保留）")

    def _set_message(self, text: str) -> None:
        self.message.setText(text)

    # ------------------------------------------------------------------ 版本更新
    def _open_update_dialog(self) -> None:
        mw = getattr(self, "main_window", None)
        if mw is not None and hasattr(mw, "open_update_dialog"):
            mw.open_update_dialog()

    def refresh_update_status(self, manager) -> None:
        """由主窗口在更新状态变化时调用，同步设置页的版本状态文字."""
        label = getattr(self, "update_state_label", None)
        if label is None:
            return
        try:
            if manager.checking:
                label.setText("正在检查更新...")
                label.setStyleSheet("")
            elif manager.downloading:
                total = manager.total_bytes or 1
                pct = int(manager.done_bytes * 100 / total)
                label.setText(f"正在下载新版本 {pct}% ...")
                label.setStyleSheet("color:#2563EB;")
            elif manager.available():
                latest = manager.latest_version()
                if manager.installer:
                    label.setText(f"新版本 V{latest} 安装包已下载，点击「检查更新」立即安装")
                else:
                    label.setText(f"发现新版本 V{latest}（当前 V{APP_VERSION}）")
                label.setStyleSheet("color:#D97706;font-weight:600;")
            elif manager.error:
                label.setText(f"检查更新失败：{manager.error}")
                label.setStyleSheet("color:#DC2626;")
            elif manager.checked:
                label.setText(f"已是最新版本（V{manager.latest_version() or APP_VERSION}）")
                label.setStyleSheet("color:#16A34A;")
            else:
                label.setText("尚未检查更新")
                label.setStyleSheet("")
        except Exception:
            pass

    # ------------------------------------------------------------------ 数据目录
    def _change_data_dir(self) -> None:
        if runtime.accounts() is not None and any(p.is_busy() for p in self._busy_pages()):
            self._set_message("内嵌浏览器任务正在运行，请等待任务结束后再更改数据目录。")
            return
        new_dir = QFileDialog.getExistingDirectory(self, "选择新的数据保存位置", str(self.settings.data_dir.parent))
        if not new_dir:
            return
        ok, msg = self.settings.migrate_data_dir(Path(new_dir))
        if ok:
            self.data_dir_label.setText(str(self.settings.data_dir))
            self._set_message("数据目录已迁移，请退出并重新启动软件使新目录生效。")
            QMessageBox.information(self, "数据目录已迁移", f"数据已复制到新目录：\n{msg}\n\n请退出并重新启动软件以使用新目录。")
        else:
            self._set_message(msg)
            QMessageBox.warning(self, "暂时无法迁移", msg)

    def _busy_pages(self):
        pages = getattr(getattr(self, "main_window", None), "pages", []) or []
        return list(pages)

    # ------------------------------------------------------------------ 备份/恢复
    def _backup(self) -> None:
        default_name = f"CheckinAssistant-config-{datetime.now().strftime('%Y%m%d')}.ini"
        path, _ = QFileDialog.getSaveFileName(self, "备份配置", str(Path.home() / default_name), "配置文件 (*.ini)")
        if not path:
            return
        cp = configparser.ConfigParser()
        cp.optionxform = str
        cp["CheckinAssistant"] = {"version": "1", "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        config_file = self.settings.data_dir / "config.ini"
        cp["config"] = {"base64": base64.b64encode(config_file.read_bytes()).decode() if config_file.exists() else ""}
        accounts_file = self.settings.data_dir / "accounts.json"
        if accounts_file.exists():
            cp["accounts"] = {"base64": base64.b64encode(accounts_file.read_bytes()).decode()}
        try:
            with open(path, "w", encoding="utf-8") as fh:
                cp.write(fh)
            self._set_message(f"配置已备份：{path}")
        except Exception as exc:  # noqa: BLE001
            self._set_message(f"无法创建备份文件：{exc}")

    def _restore(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "恢复配置", str(Path.home()), "配置文件 (*.ini)")
        if not path:
            return
        cp = configparser.ConfigParser()
        cp.optionxform = str
        try:
            cp.read(path, encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            self._set_message(f"无法读取备份文件：{exc}")
            return
        if not cp.has_section("CheckinAssistant") or not cp.has_option("config", "base64"):
            self._set_message("备份文件不是有效的 CheckinAssistant 配置")
            return
        answer = QMessageBox.question(
            self, "恢复配置",
            "恢复会替换当前设置与已保存账号，原配置将备份为 config.ini.before-import.bak。是否继续？",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            config_bytes = base64.b64decode(cp.get("config", "base64"))
            config_file = self.settings.data_dir / "config.ini"
            if config_file.exists():
                shutil.copyfile(config_file, config_file.with_name("config.ini.before-import.bak"))
            config_file.write_bytes(config_bytes)
            if cp.has_option("accounts", "base64"):
                accounts_bytes = base64.b64decode(cp.get("accounts", "base64"))
                (self.settings.data_dir / "accounts.json").write_bytes(accounts_bytes)
            self.settings.load()
            self._load_from_settings()
            self._set_message("状态：配置已恢复，请重启软件使账号会话生效")
            QMessageBox.information(self, "恢复配置", "配置已恢复。请退出并重新启动软件，以重新加载账号会话。")
        except Exception as exc:  # noqa: BLE001
            self._set_message(f"无法读取备份文件：{exc}")


class GuidePage(QWidget):
    def __init__(self, pages: list, parent: QWidget | None = None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        body = QWidget()
        root = QVBoxLayout(body)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        scroll.setWidget(body)

        root.addWidget(make_page_header(
            "使用说明",
            "自动签到助手 V1.2 复刻版：支持多站点、多账号每日自动签到；所有登录凭据仅保存在本机（Windows DPAPI 加密）。",
        ))

        card, lay = make_card()
        lay.addWidget(make_section_card("通用操作", ""))
        general = QLabel(
            "<p>1. 左侧选择站点，点击「添加账号 / 登录账号」后在内嵌浏览器中完成登录（微信扫码 / 手机验证码 / 账号密码等），"
            "登录成功后会自动保存登录态，下次启动无需重新登录。</p>"
            "<p>2. 点击「查询 / 刷新」查看今日状态，点击「一键签到 / 自动任务」执行签到；执行过程中可等待状态栏提示。</p>"
            "<p>3. 在「设置」中可开启每日定时、开机自动签到、失败每 30 分钟自动重试、托盘提醒等；默认不会自动查询状态。</p>"
            "<p>4. 登录失效的账号会标记为「登录失效，请重新登录」，重新登录即可恢复；登录凭据仅保存在本机。</p>"
            "<p>5. 右键系统托盘图标可显示主界面或退出软件。</p>"
        )
        general.setTextFormat(Qt.TextFormat.RichText)
        general.setWordWrap(True)
        general.setStyleSheet("color:#5B6475;")
        lay.addWidget(general)
        root.addWidget(card)

        for page in pages:
            title = getattr(page, "page_title", "") or page.windowTitle()
            html = getattr(page, "guide_html", "") or getattr(page, "info_text", "")
            if not title or not html:
                continue
            card, lay = make_card()
            lay.addWidget(make_section_card(title, ""))
            label = QLabel(html)
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setWordWrap(True)
            label.setStyleSheet("color:#5B6475;")
            lay.addWidget(label)
            root.addWidget(card)
        root.addStretch(1)
