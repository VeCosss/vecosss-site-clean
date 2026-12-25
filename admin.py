import sys
import re
import webbrowser
import requests
from pathlib import Path
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QTableWidget, QTableWidgetItem, QDialog, QLabel,
    QLineEdit, QTextEdit, QComboBox, QMessageBox, QHeaderView, QFileDialog
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

API = "http://localhost:5000"
TOKEN_FILE = Path(__file__).parent / "backend" / ".admin_token"


def get_token():
    if TOKEN_FILE.exists():
        return TOKEN_FILE.read_text().strip()
    QMessageBox.critical(None, "Ошибка", f"Нет файла токена: {TOKEN_FILE}\nЗапусти backend/app.py")
    sys.exit(1)


TOKEN = get_token()
HEADERS = {"X-Admin-Token": TOKEN}


class ProjectDialog(QDialog):
    def __init__(self, parent=None, project=None):
        super().__init__(parent)
        self.project = project or {}
        self.image_url = self.project.get("image") or ""
        self.files = self.project.get("files") or []
        self.init_ui()

    def init_ui(self):
        title = "Редактировать проект" if self.project else "Новый проект"
        self.setWindowTitle(title)
        self.setGeometry(100, 100, 700, 900)
        self.setStyleSheet(self.style())

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(20, 20, 20, 20)

        def add(label, widget):
            l = QLabel(label)
            l.setStyleSheet("color:#e9ebef;font-weight:600;")
            layout.addWidget(l)
            layout.addWidget(widget)

        self.title_input = QLineEdit(self.project.get("title", ""))
        self.title_input.setPlaceholderText("Название проекта")
        add("Название *", self.title_input)

        self.slug_input = QLineEdit(self.project.get("slug", ""))
        self.slug_input.setPlaceholderText("telegram-bot (оставь пустым — сгенерится из названия)")
        add("Slug (URL)", self.slug_input)

        self.desc_input = QTextEdit(self.project.get("description", ""))
        self.desc_input.setMaximumHeight(80)
        add("Описание", self.desc_input)

        row1 = QHBoxLayout()
        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["Python", "Java", "JavaScript", "HTML/CSS/JS"])
        idx = self.lang_combo.findText(self.project.get("lang", "Python"))
        if idx >= 0: self.lang_combo.setCurrentIndex(idx)
        row1.addWidget(QLabel("Язык:"))
        row1.addWidget(self.lang_combo)

        self.color_input = QLineEdit(self.project.get("langColor", "#3b82f6"))
        row1.addWidget(QLabel("Цвет:"))
        row1.addWidget(self.color_input)
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.icon_combo = QComboBox()
        self.icon_combo.addItems(["folder", "github", "zap", "mail", "user"])
        idx = self.icon_combo.findText(self.project.get("icon", "folder"))
        if idx >= 0: self.icon_combo.setCurrentIndex(idx)
        row2.addWidget(QLabel("Иконка:"))
        row2.addWidget(self.icon_combo)

        self.status_combo = QComboBox()
        self.status_combo.addItems(["Завершён", "В разработке", "Архив"])
        idx = self.status_combo.findText(self.project.get("status", "Завершён"))
        if idx >= 0: self.status_combo.setCurrentIndex(idx)
        row2.addWidget(QLabel("Статус:"))
        row2.addWidget(self.status_combo)
        layout.addLayout(row2)

        self.tags_input = QLineEdit(", ".join(self.project.get("tags", [])))
        self.tags_input.setPlaceholderText("aiogram, SQLite, Python")
        add("Теги (через запятую)", self.tags_input)

        self.github_input = QLineEdit(self.project.get("github", ""))
        self.github_input.setPlaceholderText("https://github.com/VeCosss/repo")
        add("GitHub", self.github_input)

        self.demo_input = QLineEdit(self.project.get("demo", ""))
        add("Demo URL", self.demo_input)

        img_row = QHBoxLayout()
        self.image_label = QLabel(self.image_url or "не загружена")
        self.image_label.setStyleSheet("color:#a4a9b3;")
        img_btn = QPushButton("Загрузить картинку")
        img_btn.clicked.connect(self.upload_image)
        img_row.addWidget(QLabel("Превью:"))
        img_row.addWidget(self.image_label)
        img_row.addWidget(img_btn)
        layout.addLayout(img_row)

        self.req_input = QTextEdit(self.project.get("requirements", ""))
        self.req_input.setMaximumHeight(80)
        self.req_input.setPlaceholderText("fastapi\nuvicorn\njinja2")
        add("requirements.txt", self.req_input)

        self.readme_input = QTextEdit(self.project.get("readme", ""))
        self.readme_input.setMaximumHeight(100)
        add("README (markdown)", self.readme_input)

        self.download_input = QLineEdit(self.project.get("download_url", ""))
        self.download_input.setPlaceholderText("https://github.com/.../releases/download/v1.0/project.zip")
        add("Ссылка на скачивание", self.download_input)

        gh_row = QHBoxLayout()
        pull_btn = QPushButton("Подтянуть README + requirements с GitHub")
        pull_btn.clicked.connect(self.pull_from_github)
        gh_row.addWidget(pull_btn)
        zip_btn = QPushButton("Скачать zip с GitHub")
        zip_btn.clicked.connect(self.download_github_zip)
        gh_row.addWidget(zip_btn)
        layout.addLayout(gh_row)

        btn_row = QHBoxLayout()
        save = QPushButton("Сохранить")
        save.clicked.connect(self.accept)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(save)
        btn_row.addWidget(cancel)
        layout.addLayout(btn_row)

    def upload_image(self):
        fname, _ = QFileDialog.getOpenFileName(self, "Картинка", "", "Images (*.png *.jpg *.jpeg *.webp *.gif)")
        if not fname:
            return
        with open(fname, "rb") as f:
            r = requests.post(f"{API}/api/upload", headers=HEADERS, files={"file": f})
        if r.ok:
            self.image_url = r.json()["url"]
            self.image_label.setText(self.image_url)
        else:
            QMessageBox.warning(self, "Ошибка", r.text)

    def pull_from_github(self):
        gh = self.github_input.text().strip()
        m = re.match(r"https://github\.com/([^/]+)/([^/]+)", gh)
        if not m:
            QMessageBox.warning(self, "Ошибка", "Укажи корректный GitHub URL")
            return
        user, repo = m.group(1), m.group(2).rstrip("/")
        for branch in ["main", "master"]:
            for fname, target in [("README.md", self.readme_input), ("requirements.txt", self.req_input)]:
                url = f"https://raw.githubusercontent.com/{user}/{repo}/{branch}/{fname}"
                r = requests.get(url)
                if r.ok:
                    target.setPlainText(r.text)
                    break
        QMessageBox.information(self, "Готово", "README и requirements подтянуты (если были)")

    def download_github_zip(self):
        gh = self.github_input.text().strip()
        m = re.match(r"https://github\.com/([^/]+)/([^/]+)", gh)
        if not m:
            QMessageBox.warning(self, "Ошибка", "Укажи GitHub URL")
            return
        user, repo = m.group(1), m.group(2).rstrip("/")
        url = f"https://github.com/{user}/{repo}/archive/refs/heads/main.zip"
        r = requests.get(url)
        if not r.ok:
            url = url.replace("main", "master")
            r = requests.get(url)
        if not r.ok:
            QMessageBox.warning(self, "Ошибка", "Не удалось скачать zip")
            return
        fname, _ = QFileDialog.getSaveFileName(self, "Сохранить zip", f"{repo}.zip", "ZIP (*.zip)")
        if fname:
            with open(fname, "wb") as f:
                f.write(r.content)
            QMessageBox.information(self, "Готово", f"Сохранено: {fname}")

    def get_data(self):
        return {
            "title": self.title_input.text().strip(),
            "slug": self.slug_input.text().strip() or None,
            "description": self.desc_input.toPlainText().strip(),
            "lang": self.lang_combo.currentText(),
            "langColor": self.color_input.text().strip() or "#3b82f6",
            "icon": self.icon_combo.currentText(),
            "status": self.status_combo.currentText(),
            "tags": [t.strip() for t in self.tags_input.text().split(",") if t.strip()],
            "github": self.github_input.text().strip(),
            "demo": self.demo_input.text().strip(),
            "image": self.image_url,
            "requirements": self.req_input.toPlainText(),
            "readme": self.readme_input.toPlainText(),
            "download_url": self.download_input.text().strip(),
            "files": self.files,
        }

    def style(self):
        return """
        QDialog { background:#0f1115; }
        QLineEdit, QTextEdit, QComboBox {
            background:#181b21; color:#e9ebef; border:1px solid rgba(255,255,255,0.08);
            border-radius:8px; padding:8px; font-size:13px;
        }
        QPushButton {
            background:#2a2f3a; color:#e9ebef; border:1px solid rgba(255,255,255,0.1);
            border-radius:8px; padding:8px 16px; font-weight:600;
        }
        QPushButton:hover { background:#3a4050; }
        """


class AdminPanel(QMainWindow):
    def __init__(self):
        super().__init__()
        self.projects = []
        self.init_ui()
        self.load_projects()

    def init_ui(self):
        self.setWindowTitle("Vecosss Admin — проекты")
        self.setGeometry(50, 50, 1300, 700)
        self.setStyleSheet("""
        QMainWindow { background:#0f1115; }
        QTableWidget { background:#181b21; color:#e9ebef; gridline-color:#2a2f3a; border:1px solid #2a2f3a; }
        QHeaderView::section { background:#181b21; color:#a4a9b3; padding:8px; border:none; border-bottom:1px solid #2a2f3a; font-weight:600; }
        QPushButton { background:#2a2f3a; color:#e9ebef; border:1px solid rgba(255,255,255,0.1); border-radius:8px; padding:8px 16px; font-weight:600; }
        QPushButton:hover { background:#3a4050; }
        """)

        w = QWidget()
        self.setCentralWidget(w)
        layout = QVBoxLayout(w)

        title = QLabel("Управление проектами")
        title.setFont(QFont("Inter", 18, QFont.Weight.Bold))
        title.setStyleSheet("color:#e9ebef;")
        layout.addWidget(title)

        self.table = QTableWidget()
        self.table.setColumnCount(7)
        self.table.setHorizontalHeaderLabels(["ID", "Slug", "Название", "Язык", "Статус", "Картинка", "Действия"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)

        btn_row = QHBoxLayout()
        add_btn = QPushButton("➕ Добавить")
        add_btn.clicked.connect(self.add_project)\
        
        felix_btn = QPushButton("🎙 Феликс")
        felix_btn.clicked.connect(lambda: FelixAdminWindow().show())
        btn_row.addWidget(felix_btn)
        
        refresh_btn = QPushButton("🔄 Обновить")
        refresh_btn.clicked.connect(self.load_projects)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(refresh_btn)
        layout.addLayout(btn_row)

    def api(self, method, path, **kwargs):
        r = requests.request(method, f"{API}{path}", headers=HEADERS, **kwargs)
        if not r.ok:
            QMessageBox.warning(self, "API", f"{r.status_code}: {r.text}")
            return None
        return r.json()

    def load_projects(self):
        data = self.api("GET", "/api/projects")
        if data is None:
            return
        self.projects = data
        self.render()

    def render(self):
        self.table.setRowCount(len(self.projects))
        for row, p in enumerate(self.projects):
            self.table.setItem(row, 0, QTableWidgetItem(str(p["id"])))
            self.table.setItem(row, 1, QTableWidgetItem(p.get("slug", "")))
            self.table.setItem(row, 2, QTableWidgetItem(p["title"]))
            self.table.setItem(row, 3, QTableWidgetItem(p["lang"]))
            self.table.setItem(row, 4, QTableWidgetItem(p["status"]))
            self.table.setItem(row, 5, QTableWidgetItem(p.get("image") or "—"))

            actions = QWidget()
            h = QHBoxLayout(actions)
            h.setContentsMargins(0, 0, 0, 0)
            open_btn = QPushButton("🌐")
            open_btn.setToolTip("Открыть страницу проекта")
            open_btn.clicked.connect(lambda _, s=p.get("slug", ""): webbrowser.open(f"{API}/projects/{s}.html"))
            edit = QPushButton("✏️")
            edit.clicked.connect(lambda _, r=row: self.edit_project(r))
            delete = QPushButton("🗑️")
            delete.clicked.connect(lambda _, r=row: self.delete_project(r))
            h.addWidget(open_btn)
            h.addWidget(edit)
            h.addWidget(delete)
            self.table.setCellWidget(row, 6, actions)

    def add_project(self):
        d = ProjectDialog(self)
        if d.exec() == QDialog.DialogCode.Accepted:
            data = d.get_data()
            if not data["title"]:
                QMessageBox.warning(self, "Ошибка", "Название обязательно")
                return
            self.api("POST", "/api/projects", json=data)
            self.load_projects()

    def edit_project(self, row):
        p = self.projects[row]
        d = ProjectDialog(self, p)
        if d.exec() == QDialog.DialogCode.Accepted:
            data = d.get_data()
            self.api("PUT", f"/api/projects/{p['id']}", json=data)
            self.load_projects()

    def delete_project(self, row):
        p = self.projects[row]
        if QMessageBox.question(self, "Удалить?", f"Удалить '{p['title']}'?") == QMessageBox.StandardButton.Yes:
            self.api("DELETE", f"/api/projects/{p['id']}")
            self.load_projects()

class FelixPluginDialog(QDialog):
    def __init__(self, parent=None, plugin=None):
        super().__init__(parent)
        self.plugin = plugin or {}
        self.setWindowTitle("Плагин Феликса")
        self.setGeometry(120, 120, 500, 500)
        self.setStyleSheet("QDialog { background:#0f1115; } QLineEdit, QTextEdit, QComboBox { background:#181b21; color:#e9ebef; border:1px solid rgba(255,255,255,0.08); border-radius:8px; padding:8px; } QPushButton { background:#2a2f3a; color:#e9ebef; border-radius:8px; padding:8px 16px; }")
        layout = QVBoxLayout(self)

        def add(label, widget):
            layout.addWidget(QLabel(label))
            layout.addWidget(widget)

        self.name_input = QLineEdit(self.plugin.get('name', ''))
        self.name_input.setPlaceholderText('timer (машинное имя, латиница)')
        add('Name *', self.name_input)

        self.display_input = QLineEdit(self.plugin.get('display_name', ''))
        self.display_input.setPlaceholderText('Таймер')
        add('Display name *', self.display_input)

        self.desc_input = QTextEdit(self.plugin.get('description', ''))
        self.desc_input.setMaximumHeight(60)
        add('Описание', self.desc_input)

        self.version_input = QLineEdit(self.plugin.get('version', '1.0.0'))
        add('Версия', self.version_input)

        self.author_input = QLineEdit(self.plugin.get('author', 'vecosss'))
        add('Автор', self.author_input)

        self.cat_combo = QComboBox()
        self.cat_combo.addItems(['Утилиты', 'Система', 'Медиа', 'Разработка', 'Игры', 'Другое'])
        idx = self.cat_combo.findText(self.plugin.get('category', 'Утилиты'))
        if idx >= 0: self.cat_combo.setCurrentIndex(idx)
        add('Категория', self.cat_combo)

        self.featured_check = QComboBox()
        self.featured_check.addItems(['Обычный', 'Featured'])
        idx = 1 if self.plugin.get('is_featured') else 0
        self.featured_check.setCurrentIndex(idx)
        add('Featured', self.featured_check)

        btn_row = QHBoxLayout()
        save = QPushButton("Сохранить")
        save.clicked.connect(self.accept)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        btn_row.addWidget(save)
        btn_row.addWidget(cancel)
        layout.addLayout(btn_row)

    def get_data(self):
        return {
            'name': self.name_input.text().strip(),
            'display_name': self.display_input.text().strip(),
            'description': self.desc_input.toPlainText().strip(),
            'version': self.version_input.text().strip() or '1.0.0',
            'author': self.author_input.text().strip() or 'vecosss',
            'category': self.cat_combo.currentText(),
            'is_featured': self.featured_check.currentIndex() == 1,
        }


class FelixAdminWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Феликс — плагины и релизы")
        self.setGeometry(80, 80, 1100, 650)
        self.setStyleSheet("QMainWindow { background:#0f1115; } QTableWidget { background:#181b21; color:#e9ebef; gridline-color:#2a2f3a; } QHeaderView::section { background:#181b21; color:#a4a9b3; padding:8px; border:none; } QPushButton { background:#2a2f3a; color:#e9ebef; border-radius:8px; padding:8px 16px; }")
        self.plugins = []
        self.init_ui()
        self.load_plugins()

    def init_ui(self):
        w = QWidget()
        self.setCentralWidget(w)
        layout = QVBoxLayout(w)

        title = QLabel("🎙 Плагины Феликса")
        title.setFont(QFont("Inter", 16, QFont.Weight.Bold))
        title.setStyleSheet("color:#e9ebef;")
        layout.addWidget(title)

        self.table = QTableWidget()
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(["ID", "Name", "Display", "Версия", "Категория", "Действия"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        row = QHBoxLayout()
        add = QPushButton("➕ Добавить")
        add.clicked.connect(self.add_plugin)
        refresh = QPushButton("🔄")
        refresh.clicked.connect(self.load_plugins)
        row.addWidget(add)
        row.addWidget(refresh)
        layout.addLayout(row)

    def api(self, method, path, **kwargs):
        r = requests.request(method, f"{API}{path}", headers=HEADERS, **kwargs)
        if not r.ok:
            QMessageBox.warning(self, "API", f"{r.status_code}: {r.text[:300]}")
            return None
        return r.json()

    def load_plugins(self):
        data = self.api("GET", "/api/felix/admin/plugins")
        if data is None: return
        self.plugins = data
        self.render()

    def render(self):
        self.table.setRowCount(len(self.plugins))
        for row, p in enumerate(self.plugins):
            self.table.setItem(row, 0, QTableWidgetItem(str(p['id'])))
            self.table.setItem(row, 1, QTableWidgetItem(p['name']))
            self.table.setItem(row, 2, QTableWidgetItem(p['display_name']))
            self.table.setItem(row, 3, QTableWidgetItem(p['version']))
            self.table.setItem(row, 4, QTableWidgetItem(p['category']))
            actions = QWidget()
            h = QHBoxLayout(actions); h.setContentsMargins(0,0,0,0)
            upload = QPushButton("📤 .py")
            upload.clicked.connect(lambda _, pid=p['id']: self.upload_plugin(pid))
            edit = QPushButton("✏️")
            edit.clicked.connect(lambda _, r=row: self.edit_plugin(r))
            delete = QPushButton("🗑️")
            delete.clicked.connect(lambda _, pid=p['id']: self.delete_plugin(pid))
            h.addWidget(upload); h.addWidget(edit); h.addWidget(delete)
            self.table.setCellWidget(row, 5, actions)

    def add_plugin(self):
        d = FelixPluginDialog(self)
        if d.exec() == QDialog.DialogCode.Accepted:
            data = d.get_data()
            if not data['name'] or not data['display_name']:
                QMessageBox.warning(self, "Ошибка", "name и display_name обязательны")
                return
            self.api("POST", "/api/felix/admin/plugins", json=data)
            self.load_plugins()

    def edit_plugin(self, row):
        p = self.plugins[row]
        d = FelixPluginDialog(self, p)
        if d.exec() == QDialog.DialogCode.Accepted:
            data = d.get_data()
            self.api("PUT", f"/api/felix/admin/plugins/{p['id']}", json=data)
            self.load_plugins()

    def upload_plugin(self, pid):
        fname, _ = QFileDialog.getOpenFileName(self, "Плагин .py", "", "Python (*.py)")
        if not fname: return
        with open(fname, "rb") as f:
            self.api("POST", f"/api/felix/admin/plugins/{pid}/upload", files={"file": f})
        self.load_plugins()

    def delete_plugin(self, pid):
        if QMessageBox.question(self, "Удалить?", "Удалить плагин?") == QMessageBox.StandardButton.Yes:
            self.api("DELETE", f"/api/felix/admin/plugins/{pid}")
            self.load_plugins()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = AdminPanel()
    w.show()
    sys.exit(app.exec())