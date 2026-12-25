import os

class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-secret-key-vecosss')
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'sqlite:////home/vecosss/vecosss-site/portfolio.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False