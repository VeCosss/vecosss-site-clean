"""Upload storage: S3-compatible object storage (Cloudflare R2, etc.) or local disk."""
import io
import os
from pathlib import Path
from flask import abort, send_file, send_from_directory
from werkzeug.utils import secure_filename


def _s3_configured():
    return bool(os.environ.get('S3_BUCKET') and os.environ.get('S3_ENDPOINT_URL') and
                os.environ.get('S3_ACCESS_KEY_ID') and os.environ.get('S3_SECRET_ACCESS_KEY'))


def _client():
    import boto3
    return boto3.client(
        's3',
        endpoint_url=os.environ['S3_ENDPOINT_URL'],
        aws_access_key_id=os.environ['S3_ACCESS_KEY_ID'],
        aws_secret_access_key=os.environ['S3_SECRET_ACCESS_KEY'],
        region_name=os.environ.get('S3_REGION', 'auto'),
    )


def save_upload(file_storage, key, local_root):
    key = '/'.join(secure_filename(part) for part in key.split('/') if part)
    if not key:
        raise ValueError('Invalid storage key')
    if _s3_configured():
        content_type = file_storage.mimetype or 'application/octet-stream'
        _client().upload_fileobj(file_storage.stream, os.environ['S3_BUCKET'], key,
                                 ExtraArgs={'ContentType': content_type})
    else:
        target = Path(local_root).joinpath(*key.split('/'))
        target.parent.mkdir(parents=True, exist_ok=True)
        file_storage.save(str(target))
    return key


def delete_upload(key, local_root):
    if _s3_configured():
        _client().delete_object(Bucket=os.environ['S3_BUCKET'], Key=key)
        return
    target = Path(local_root).joinpath(*key.split('/'))
    try:
        target.unlink(missing_ok=True)
    except OSError:
        pass


def serve_upload(key, local_root, download_name=None):
    if _s3_configured():
        try:
            obj = _client().get_object(Bucket=os.environ['S3_BUCKET'], Key=key)
            return send_file(io.BytesIO(obj['Body'].read()),
                             download_name=download_name or Path(key).name,
                             mimetype=obj.get('ContentType') or 'application/octet-stream',
                             as_attachment=bool(download_name))
        except Exception:
            # Bundled FELIX starter plugins remain available from the source tree
            # until they are replaced through the admin panel and stored in R2.
            pass
    directory, filename = os.path.split(key)
    local_dir = os.path.join(local_root, directory)
    if not os.path.isfile(os.path.join(local_dir, filename)):
        abort(404)
    return send_from_directory(local_dir, filename,
                               as_attachment=bool(download_name), download_name=download_name)
