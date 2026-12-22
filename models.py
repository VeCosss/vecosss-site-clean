from flask_sqlalchemy import SQLAlchemy
import json
import re

db = SQLAlchemy()


def slugify(text):
    text = text.lower().strip()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_-]+', '-', text)
    return text[:80] or 'project'


class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(100), unique=True, nullable=False)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)
    lang = db.Column(db.String(50), nullable=False)
    langColor = db.Column(db.String(7), nullable=False, default='#3b82f6')
    tags = db.Column(db.String(200), nullable=True)
    github = db.Column(db.String(200), nullable=True)
    demo = db.Column(db.String(200), nullable=True)
    status = db.Column(db.String(50), nullable=False, default='Завершён')
    icon = db.Column(db.String(20), nullable=True, default='folder')
    image = db.Column(db.String(200), nullable=True)
    readme = db.Column(db.Text, nullable=True)
    requirements = db.Column(db.Text, nullable=True)
    files_json = db.Column(db.Text, nullable=True)
    download_url = db.Column(db.String(300), nullable=True)

    def to_dict(self):
        files = []
        if self.files_json:
            try:
                files = json.loads(self.files_json)
            except Exception:
                files = []
        return {
            'id': self.id,
            'slug': self.slug,
            'title': self.title,
            'description': self.description,
            'lang': self.lang,
            'langColor': self.langColor,
            'tags': self.tags.split(',') if self.tags else [],
            'github': self.github,
            'demo': self.demo,
            'status': self.status,
            'icon': self.icon or 'folder',
            'image': self.image,
            'readme': self.readme,
            'requirements': self.requirements,
            'files': files,
            'download_url': self.download_url,
            'page_url': f'/projects/{self.slug}.html',
        }