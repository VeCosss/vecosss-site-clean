
from datetime import datetime
import json
import re
from models import db


def slugify_plugin(text):
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_-]+', '-', text)
    return text[:60] or 'plugin'


class FelixPlugin(db.Model):
    __tablename__ = 'felix_plugin'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False)  # машинное имя: timer
    display_name = db.Column(db.String(100), nullable=False)       # Таймер
    description = db.Column(db.Text, nullable=True)
    version = db.Column(db.String(20), nullable=False, default='1.0.0')
    author = db.Column(db.String(100), nullable=False, default='vecosss')
    category = db.Column(db.String(50), nullable=False, default='Утилиты')
    file_path = db.Column(db.String(300), nullable=True)            # /uploads/felix/timer.py
    downloads = db.Column(db.Integer, default=0)
    rating_avg = db.Column(db.Float, default=0.0)
    is_approved = db.Column(db.Boolean, default=True)
    is_featured = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_catalog_dict(self, base_url=''):
        """Формат, который жрёт Феликс (catalog.json)."""
        url = self.file_path or ''
        if base_url and url.startswith('/'):
            url = base_url.rstrip('/') + url
        return {
            'name': self.name,
            'display_name': self.display_name,
            'description': self.description or '',
            'version': self.version,
            'author': self.author,
            'category': self.category,
            'url': url,
        }

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'display_name': self.display_name,
            'description': self.description,
            'version': self.version,
            'author': self.author,
            'category': self.category,
            'file_path': self.file_path,
            'downloads': self.downloads,
            'rating_avg': self.rating_avg,
            'is_approved': self.is_approved,
            'is_featured': self.is_featured,
        }


class FelixRelease(db.Model):
    __tablename__ = 'felix_release'

    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.String(20), nullable=False)              # 1.4.2
    exe_url = db.Column(db.String(300), nullable=True)              # /uploads/felix/Felix_1.4.2.exe
    launcher_url = db.Column(db.String(300), nullable=True)
    size = db.Column(db.Integer, nullable=True)                     # байт
    changelog = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self, base_url=''):
        def full(u):
            if not u:
                return ''
            if base_url and u.startswith('/'):
                return base_url.rstrip('/') + u
            return u
        return {
            'version': self.version,
            'exe_url': full(self.exe_url),
            'launcher_url': full(self.launcher_url),
            'size': self.size,
            'changelog': self.changelog,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class FelixInstall(db.Model):
    __tablename__ = 'felix_install'

    id = db.Column(db.Integer, primary_key=True)
    plugin_id = db.Column(db.Integer, db.ForeignKey('felix_plugin.id'), nullable=False)
    ip = db.Column(db.String(64), nullable=True)
    user_agent = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class FelixSettings(db.Model):
    __tablename__ = 'felix_settings'

    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.String(64), unique=True, nullable=False)  # uuid от клиента
    settings_json = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class FelixVoice(db.Model):
    __tablename__ = "felix_voice"
    id = db.Column(db.Integer, primary_key=True)
    voice_id = db.Column(db.String(128), unique=True, nullable=False)
    provider = db.Column(db.String(32), default="edge")   # edge / piper / silero
    display_name = db.Column(db.String(128))
    language = db.Column(db.String(8), default="ru")
    gender = db.Column(db.String(16), default="unknown")
    size_mb = db.Column(db.Integer, default=0)
    url = db.Column(db.String(512))
    description = db.Column(db.Text)
    is_builtin = db.Column(db.Boolean, default=False)
    is_available = db.Column(db.Boolean, default=True)

    def to_dict(self):
        return {
            "id": self.voice_id,
            "provider": self.provider,
            "display_name": self.display_name,
            "language": self.language,
            "gender": self.gender,
            "size_mb": self.size_mb,
            "url": self.url,
            "description": self.description or "",
            "is_builtin": self.is_builtin,
        }
