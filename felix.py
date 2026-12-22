import os
import json
import secrets
from datetime import datetime
from flask import Blueprint, jsonify, request, send_from_directory, current_app
from felix_models import db, FelixPlugin, FelixRelease, FelixInstall, FelixSettings, slugify_plugin, FelixVoice

felix_bp = Blueprint('felix', __name__, url_prefix='/api/felix')

FELIX_UPLOAD_DIR = None  # установим в init_felix


def init_felix(app, upload_dir, admin_token, require_admin_fn):
    global FELIX_UPLOAD_DIR
    FELIX_UPLOAD_DIR = upload_dir
    try:
        os.makedirs(FELIX_UPLOAD_DIR, exist_ok=True)
    except OSError:
        pass


def _base_url():
    return request.host_url.rstrip('/')


def _require_admin():
    from flask import abort
    token = request.headers.get('X-Admin-Token', '')
    if token != current_app.config.get('ADMIN_TOKEN'):
        abort(403, 'Только через PyQt6-админку')


def _is_beta(version: str) -> bool:
    """Определяет, является ли версия бета-релизом."""
    v = (version or '').lower()
    return 'beta' in v or 'alpha' in v or 'rc' in v or v.startswith('0.9')


# ===== ПУБЛИЧНЫЕ (для Феликса) =====

@felix_bp.route('/catalog', methods=['GET'])
def catalog():
    """Формат catalog.json — что жрёт Феликс."""
    plugins = FelixPlugin.query.filter_by(is_approved=True).order_by(
        FelixPlugin.is_featured.desc(), FelixPlugin.name.asc()
    ).all()
    base = _base_url()
    return jsonify({
        'plugins': [p.to_catalog_dict(base) for p in plugins]
    })


@felix_bp.route('/plugins', methods=['GET'])
def list_plugins():
    """Полный список с фильтрами (для сайта и админки)."""
    q = request.args.get('q', '').strip().lower()
    category = request.args.get('category')
    query = FelixPlugin.query
    if category:
        query = query.filter_by(category=category)
    plugins = query.order_by(FelixPlugin.is_featured.desc(), FelixPlugin.name.asc()).all()
    if q:
        plugins = [p for p in plugins if q in (p.name or '').lower()
                   or q in (p.display_name or '').lower()
                   or q in (p.description or '').lower()]
    base = _base_url()
    return jsonify([p.to_catalog_dict(base) | {'downloads': p.downloads, 'id': p.id} for p in plugins])


@felix_bp.route('/plugins/<name>/download', methods=['GET'])
def download_plugin(name):
    p = FelixPlugin.query.filter_by(name=name, is_approved=True).first_or_404()

    fname = f"{p.name}.py"
    real_path = os.path.join(FELIX_UPLOAD_DIR, fname)

    if not os.path.exists(real_path):
        return jsonify({'error': f'файл не найден: {fname}'}), 404

    p.downloads = (p.downloads or 0) + 1
    inst = FelixInstall(
        plugin_id=p.id,
        ip=request.remote_addr,
        user_agent=(request.headers.get('User-Agent') or '')[:300],
    )
    db.session.add(inst)
    db.session.commit()

    return send_from_directory(
        FELIX_UPLOAD_DIR, fname,
        as_attachment=True,
        download_name=f'{p.name}.py'
    )


@felix_bp.route('/voices', methods=['GET'])
def voices_catalog():
    voices = FelixVoice.query.filter_by(is_available=True).order_by(
        FelixVoice.is_builtin.desc(), FelixVoice.display_name
    ).all()
    return jsonify({"voices": [v.to_dict() for v in voices]})


# ===== РЕЛИЗЫ =====

@felix_bp.route('/releases/latest', methods=['GET'])
def latest_release():
    """Последний стабильный релиз."""
    r = FelixRelease.query.filter(
        ~FelixRelease.version.ilike('%beta%'),
        ~FelixRelease.version.ilike('%alpha%'),
        ~FelixRelease.version.ilike('%rc%'),
    ).order_by(FelixRelease.id.desc()).first()
    if not r:
        # fallback: любой последний
        r = FelixRelease.query.order_by(FelixRelease.id.desc()).first()
    if not r:
        return jsonify({'error': 'нет релизов'}), 404
    data = r.to_dict(_base_url())
    data['is_beta'] = False
    return jsonify(data)


@felix_bp.route('/releases/beta', methods=['GET'])
def latest_beta():
    """Последний бета-релиз."""
    r = FelixRelease.query.filter(
        db.or_(
            FelixRelease.version.ilike('%beta%'),
            FelixRelease.version.ilike('%alpha%'),
            FelixRelease.version.ilike('%rc%'),
        )
    ).order_by(FelixRelease.id.desc()).first()
    if not r:
        # fallback: если нет бета-релиза, вернём заглушку
        return jsonify({
            'version': '0.9-beta',
            'exe_url': None,
            'launcher_url': None,
            'changelog': 'Бета-версия ещё не загружена. Следите за обновлениями.',
            'size': 0,
            'is_beta': True,
            'available': False,
        })
    data = r.to_dict(_base_url())
    data['is_beta'] = True
    data['available'] = True
    return jsonify(data)


@felix_bp.route('/releases', methods=['GET'])
def all_releases():
    """Все релизы (список)."""
    rs = FelixRelease.query.order_by(FelixRelease.id.desc()).all()
    base = _base_url()
    return jsonify([r.to_dict(base) | {'is_beta': _is_beta(r.version)} for r in rs])


@felix_bp.route('/releases/grouped', methods=['GET'])
def grouped_releases():
    """Группированный список: {stable, beta, all}."""
    rs = FelixRelease.query.order_by(FelixRelease.id.desc()).all()
    base = _base_url()

    stable = None
    beta = None
    for r in rs:
        if _is_beta(r.version):
            if beta is None:
                beta = r.to_dict(base) | {'is_beta': True}
        else:
            if stable is None:
                stable = r.to_dict(base) | {'is_beta': False}

    return jsonify({
        'stable': stable,
        'beta': beta,
        'all': [r.to_dict(base) | {'is_beta': _is_beta(r.version)} for r in rs],
    })


# ===== НАСТРОЙКИ (sync) =====

@felix_bp.route('/settings/<client_id>', methods=['GET'])
def get_settings(client_id):
    s = FelixSettings.query.filter_by(client_id=client_id).first()
    if not s:
        return jsonify({'settings': None})
    try:
        data = json.loads(s.settings_json or '{}')
    except Exception:
        data = {}
    return jsonify({'settings': data, 'updated_at': s.updated_at.isoformat() if s.updated_at else None})


@felix_bp.route('/settings/<client_id>', methods=['PUT'])
def put_settings(client_id):
    data = request.json or {}
    settings = data.get('settings', data)
    s = FelixSettings.query.filter_by(client_id=client_id).first()
    if not s:
        s = FelixSettings(client_id=client_id)
        db.session.add(s)
    s.settings_json = json.dumps(settings, ensure_ascii=False)
    db.session.commit()
    return jsonify({'ok': True})


# ===== АДМИН-API (PyQt6) =====

@felix_bp.route('/admin/plugins', methods=['GET'])
def admin_plugins():
    _require_admin()
    return jsonify([p.to_dict() for p in FelixPlugin.query.order_by(FelixPlugin.id.asc()).all()])


@felix_bp.route('/admin/plugins', methods=['POST'])
def admin_create_plugin():
    _require_admin()
    data = request.json or {}
    if not data.get('name') or not data.get('display_name'):
        return jsonify({'error': 'name и display_name обязательны'}), 400
    if FelixPlugin.query.filter_by(name=data['name']).first():
        return jsonify({'error': 'name занят'}), 400

    p = FelixPlugin(
        name=slugify_plugin(data['name']),
        display_name=data['display_name'],
        description=data.get('description', ''),
        version=data.get('version', '1.0.0'),
        author=data.get('author', 'vecosss'),
        category=data.get('category', 'Утилиты'),
        is_approved=data.get('is_approved', True),
        is_featured=data.get('is_featured', False),
    )
    db.session.add(p)
    db.session.commit()
    return jsonify(p.to_dict()), 201


@felix_bp.route('/admin/plugins/<int:pid>', methods=['PUT'])
def admin_update_plugin(pid):
    _require_admin()
    p = FelixPlugin.query.get_or_404(pid)
    data = request.json or {}
    for k in ['display_name', 'description', 'version', 'author', 'category', 'is_approved', 'is_featured']:
        if k in data:
            setattr(p, k, data[k])
    db.session.commit()
    return jsonify(p.to_dict())


@felix_bp.route('/admin/plugins/<int:pid>', methods=['DELETE'])
def admin_delete_plugin(pid):
    _require_admin()
    p = FelixPlugin.query.get_or_404(pid)
    if p.file_path:
        fname = f"{p.name}.py"
        fp = os.path.join(FELIX_UPLOAD_DIR, fname)
        if os.path.exists(fp):
            os.remove(fp)
    db.session.delete(p)
    db.session.commit()
    return jsonify({'ok': True})


@felix_bp.route('/admin/plugins/<int:pid>/upload', methods=['POST'])
def admin_upload_plugin_file(pid):
    _require_admin()
    p = FelixPlugin.query.get_or_404(pid)
    if 'file' not in request.files:
        return jsonify({'error': 'нет файла'}), 400
    f = request.files['file']
    if not f.filename.endswith('.py'):
        return jsonify({'error': 'только .py'}), 400
    if f.content_length and f.content_length > 100 * 1024:
        return jsonify({'error': 'файл больше 100 КБ'}), 400

    filename = f'{p.name}.py'
    path = os.path.join(FELIX_UPLOAD_DIR, filename)
    f.save(path)
    p.file_path = f'/api/felix/plugins/{p.name}/download'
    db.session.commit()
    return jsonify({'ok': True, 'file_path': p.file_path})


# --- Админ: релизы ---

@felix_bp.route('/admin/releases', methods=['GET'])
def admin_releases():
    _require_admin()
    base = _base_url()
    return jsonify([
        r.to_dict(base) | {'is_beta': _is_beta(r.version)}
        for r in FelixRelease.query.order_by(FelixRelease.id.desc()).all()
    ])


@felix_bp.route('/admin/releases', methods=['POST'])
def admin_create_release():
    _require_admin()
    data = request.json or {}
    if not data.get('version'):
        return jsonify({'error': 'version обязателен'}), 400
    r = FelixRelease(
        version=data['version'],
        exe_url=data.get('exe_url'),
        launcher_url=data.get('launcher_url'),
        size=data.get('size'),
        changelog=data.get('changelog', ''),
    )
    db.session.add(r)
    db.session.commit()
    return jsonify(r.to_dict(_base_url()) | {'is_beta': _is_beta(r.version)}), 201


@felix_bp.route('/admin/releases/<int:rid>/upload/<string:which>', methods=['POST'])
def admin_upload_release_file(rid, which):
    _require_admin()
    r = FelixRelease.query.get_or_404(rid)
    if which not in ('exe', 'launcher'):
        return jsonify({'error': 'which = exe | launcher'}), 400
    if 'file' not in request.files:
        return jsonify({'error': 'нет файла'}), 400
    f = request.files['file']
    if not f.filename.endswith('.exe'):
        return jsonify({'error': 'только .exe'}), 400

    safe_name = f'Felix_{r.version}.exe' if which == 'exe' else f'FelixLauncher_{r.version}.exe'
    path = os.path.join(FELIX_UPLOAD_DIR, safe_name)
    f.save(path)
    if which == 'exe':
        r.exe_url = f'/uploads/felix/{safe_name}'
    else:
        r.launcher_url = f'/uploads/felix/{safe_name}'
    r.size = os.path.getsize(path)
    db.session.commit()
    return jsonify({'ok': True, 'url': r.exe_url if which == 'exe' else r.launcher_url})


@felix_bp.route('/admin/releases/<int:rid>', methods=['DELETE'])
def admin_delete_release(rid):
    _require_admin()
    r = FelixRelease.query.get_or_404(rid)
    db.session.delete(r)
    db.session.commit()
    return jsonify({'ok': True})


# ===== СТАТИКА ДЛЯ ФАЙЛОВ ФЕЛИКСА =====

def register_felix_static(app, upload_dir):
    @app.route('/uploads/felix/<path:filename>')
    def felix_static(filename):
        return send_from_directory(upload_dir, filename)