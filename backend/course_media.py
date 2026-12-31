"""Course materials: PDF and video only, viewed in the app, never downloaded.

How it works
------------
* Upload (app.py: POST /api/upload/material) accepts only PDF and video files and stores
  new files as *authenticated* (private) assets on Cloudinary. The database keeps a
  reference, not a public link:  ``cld|authenticated|<resource_type>|<public_id>|<format>``.
  Older materials still hold a public https URL; they keep working the same way.
* No API response contains a file link. The app asks
      GET /api/materials/<id>/view            (logged in; tutor owner, enrolled student or admin)
  and gets a short-lived, signed link to this server:
      /api/materials/<id>/content?t=...       streams the file through this server
      /api/materials/<id>/pdf-viewer?t=...    in-app PDF viewer page (pdf.js, no download / print)
  The link names one material and one user and expires (MATERIAL_LINK_TTL_MINUTES, default 180).
* The old download routes refuse (app.py).

Limits (be honest about them): anything shown on a screen can be screen-recorded or
photographed. This removes the download buttons and direct links and makes casual
copying hard; it cannot make copying impossible.
"""
import os
import re

import requests
from flask import Response, jsonify, request, stream_with_context
from flask_jwt_extended import get_jwt_identity, jwt_required
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

PDF_EXTS = {'pdf'}
VIDEO_EXTS = {'mp4', 'mov', 'm4v', 'webm', 'mkv'}
VIDEO_MIME = {'mp4': 'video/mp4', 'm4v': 'video/mp4', 'mov': 'video/quicktime',
              'webm': 'video/webm', 'mkv': 'video/x-matroska'}
PDFJS = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174'


def _ttl_seconds():
    try:
        return max(5, int(os.getenv('MATERIAL_LINK_TTL_MINUTES', '180'))) * 60
    except ValueError:
        return 180 * 60


def ext_of(name):
    name = (name or '').split('?')[0].split('#')[0]
    return name.rsplit('.', 1)[1].lower() if '.' in name.rsplit('/', 1)[-1] else ''


def kind_for_upload(filename, mimetype):
    """'pdf' | 'video' | None for a file the tutor is uploading."""
    ext = ext_of(filename)
    mime = (mimetype or '').lower()
    if ext in PDF_EXTS and mime in ('', 'application/pdf', 'application/octet-stream'):
        return 'pdf'
    if ext in VIDEO_EXTS and (mime.startswith('video/') or mime in ('', 'application/octet-stream')):
        return 'video'
    return None


def make_ref(resource_type, public_id, fmt=''):
    return f'cld|authenticated|{resource_type}|{public_id}|{fmt or ""}'


def parse_ref(file_path):
    """(type, resource_type, public_id, format) for a stored private reference, else None."""
    if not (file_path or '').startswith('cld|'):
        return None
    parts = file_path.split('|')
    if len(parts) != 5:
        return None
    return parts[1], parts[2], parts[3], parts[4]


def material_kind(material):
    """'pdf' | 'video' | None (older materials of other types can no longer be opened)."""
    mt = (material.material_type or '').lower()
    if mt in ('pdf', 'video'):
        return mt
    ref = parse_ref(material.file_path)
    ext = (ref[3] or ext_of(ref[2])) if ref else ext_of(material.file_path)
    if ext in PDF_EXTS:
        return 'pdf'
    if ext in VIDEO_EXTS:
        return 'video'
    return None


def destroy_asset(cloudinary, file_path):
    """Delete the stored file from Cloudinary (private references and old public URLs)."""
    ref = parse_ref(file_path)
    if ref:
        typ, resource_type, public_id, _ = ref
        cloudinary.uploader.destroy(public_id, resource_type=resource_type, type=typ)
        return True
    if 'cloudinary.com' in (file_path or ''):
        parts = file_path.split('/')
        if 'upload' in parts:
            i = parts.index('upload')
            resource_type = 'video' if '/video/' in file_path else 'image' if '/image/' in file_path else 'raw'
            public_id = '/'.join(parts[i + 2:])
            if resource_type != 'raw':
                public_id = public_id.rsplit('.', 1)[0]
            cloudinary.uploader.destroy(public_id, resource_type=resource_type)
            return True
    return False


def register(app, db, models, cloudinary, is_admin):
    Course = models['Course']
    CourseMaterial = models['CourseMaterial']
    Enrollment = models['Enrollment']
    User = models['User']
    signer = URLSafeTimedSerializer(app.config['SECRET_KEY'], salt='course-material-view')

    def can_view(user, material):
        course = Course.query.get(material.course_id)
        if not course or not user:
            return False
        if is_admin(user.id):
            return True
        if course.tutor and course.tutor.user_id == user.id:
            return True
        return Enrollment.query.filter_by(student_id=user.id, course_id=course.id).first() is not None

    def read_token(material_id):
        try:
            data = signer.loads(request.args.get('t', ''), max_age=_ttl_seconds())
        except SignatureExpired:
            return None, ('This link has expired. Close and open the material again.', 401)
        except BadSignature:
            return None, ('Invalid link.', 403)
        if data.get('m') != material_id:
            return None, ('Invalid link.', 403)
        return data, None

    def source_urls(material):
        """URLs this server can fetch the file from, best first."""
        ref = parse_ref(material.file_path)
        if not ref:
            return [material.file_path] if (material.file_path or '').startswith('http') else []
        typ, resource_type, public_id, fmt = ref
        opts = dict(resource_type=resource_type, type=typ, sign_url=True, secure=True)
        if fmt and resource_type != 'raw':
            opts['format'] = fmt
        urls = []
        try:
            urls.append(cloudinary.utils.cloudinary_url(public_id, **opts)[0])
        except Exception as e:  # e.g. CLOUDINARY_API_SECRET missing
            print(f'[MATERIAL] cannot sign storage link: {type(e).__name__}')
        try:
            # Admin-API download link: works even where the account blocks PDF delivery.
            urls.append(cloudinary.utils.private_download_url(
                public_id, fmt if resource_type != 'raw' else '', resource_type=resource_type, type=typ))
        except Exception:
            pass
        return urls

    def no_store(resp):
        resp.headers['Cache-Control'] = 'private, no-store, max-age=0'
        resp.headers['Pragma'] = 'no-cache'
        return resp

    # ── 1. Ask for a viewing link ────────────────────────────────────────────
    @app.route('/api/materials/<int:material_id>/view', methods=['GET'])
    @jwt_required()
    def material_view_link(material_id):
        user = User.query.get(int(get_jwt_identity()))
        material = CourseMaterial.query.get(material_id)
        if not material:
            return jsonify({'error': 'not_found', 'message': 'Material not found.'}), 404
        if not can_view(user, material):
            return jsonify({'error': 'not_enrolled', 'message': 'Enrol in this course to view its materials.'}), 403
        kind = material_kind(material)
        if not kind:
            return jsonify({'error': 'unsupported',
                            'message': 'This file type can no longer be opened. Only PDFs and videos are supported.'}), 415
        token = signer.dumps({'m': material.id, 'u': user.id})
        base = f'/api/materials/{material.id}'
        out = {'kind': kind, 'title': material.title, 'expires_in': _ttl_seconds(),
               'content_url': f'{base}/content?t={token}'}
        if kind == 'pdf':
            out['viewer_url'] = f'{base}/pdf-viewer?t={token}'
        return no_store(jsonify(out)), 200

    # ── 2. Stream the file (inline only, never as a download) ────────────────
    @app.route('/api/materials/<int:material_id>/content', methods=['GET'])
    def material_content(material_id):
        _, err = read_token(material_id)
        if err:
            return jsonify({'error': 'link', 'message': err[0]}), err[1]
        material = CourseMaterial.query.get(material_id)
        kind = material_kind(material) if material else None
        if not kind:
            return jsonify({'error': 'not_found', 'message': 'Material not found.'}), 404

        fwd = {}
        if request.headers.get('Range'):
            fwd['Range'] = request.headers['Range']
        upstream = None
        for url in source_urls(material):
            try:
                r = requests.get(url, headers=fwd, stream=True, timeout=(10, 120))
            except requests.RequestException as e:
                print(f'[MATERIAL] fetch failed for material {material_id}: {type(e).__name__}')
                continue
            if r.status_code in (200, 206):
                upstream = r
                break
            print(f'[MATERIAL] storage returned HTTP {r.status_code} for material {material_id}')
            r.close()
        if upstream is None:
            return jsonify({'error': 'unavailable', 'message': 'The file could not be loaded. Please try again later.'}), 502

        ref = parse_ref(material.file_path)
        ext = (ref[3] or ext_of(ref[2])) if ref else ext_of(material.file_path)
        ctype = 'application/pdf' if kind == 'pdf' else VIDEO_MIME.get(ext) or \
            upstream.headers.get('Content-Type', 'video/mp4')

        def body():
            try:
                for chunk in upstream.iter_content(64 * 1024):
                    if chunk:
                        yield chunk
            finally:
                upstream.close()

        resp = Response(stream_with_context(body()), status=upstream.status_code, content_type=ctype)
        for h in ('Content-Length', 'Content-Range'):
            if upstream.headers.get(h):
                resp.headers[h] = upstream.headers[h]
        resp.headers['Accept-Ranges'] = upstream.headers.get('Accept-Ranges', 'bytes' if kind == 'video' else 'none')
        resp.headers['Content-Disposition'] = 'inline'
        return no_store(resp)

    # ── 3. In-app PDF viewer page ────────────────────────────────────────────
    @app.route('/api/materials/<int:material_id>/pdf-viewer', methods=['GET'])
    def material_pdf_viewer(material_id):
        data, err = read_token(material_id)
        if err:
            return Response(f'<p style="font-family:sans-serif;padding:24px">{err[0]}</p>',
                            status=err[1], content_type='text/html; charset=utf-8')
        material = CourseMaterial.query.get(material_id)
        if not material or material_kind(material) != 'pdf':
            return Response('<p style="font-family:sans-serif;padding:24px">Not found.</p>',
                            status=404, content_type='text/html; charset=utf-8')
        content = f'/api/materials/{material.id}/content?t={request.args.get("t", "")}'
        title = re.sub(r'[<>&"\']', '', material.title or 'Course material')
        html = VIEWER_HTML.replace('__CONTENT__', content).replace('__TITLE__', title).replace('__PDFJS__', PDFJS)
        resp = Response(html, content_type='text/html; charset=utf-8')
        resp.headers['Content-Security-Policy'] = (
            f"default-src 'none'; script-src 'unsafe-inline' {PDFJS}/; worker-src blob: {PDFJS}/; "
            "connect-src 'self'; img-src 'self' data: blob:; style-src 'unsafe-inline'; "
            "base-uri 'none'; form-action 'none'; frame-ancestors *")
        resp.headers['X-EduConnect-Allow-Framing'] = '1'   # security.py: lets the web app show it in a frame
        return no_store(resp)

    return {'kind_for_upload': kind_for_upload, 'make_ref': make_ref, 'destroy_asset': destroy_asset}


VIEWER_HTML = r"""<!doctype html>
<html><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=4">
<title>__TITLE__</title>
<style>
  html,body{margin:0;background:#525659;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none}
  #pages{display:flex;flex-direction:column;align-items:center;gap:10px;padding:10px 0 24px}
  canvas{background:#fff;box-shadow:0 1px 4px rgba(0,0,0,.4);max-width:100%;height:auto!important}
  #msg{color:#eee;font:15px -apple-system,Roboto,sans-serif;text-align:center;padding:40px 20px}
</style>
</head><body oncontextmenu="return false">
<div id="msg">Loading…</div>
<div id="pages"></div>
<script src="__PDFJS__/pdf.min.js"></script>
<script>
(function () {
  var post = function (m) { try { window.ReactNativeWebView && window.ReactNativeWebView.postMessage(JSON.stringify(m)); } catch (e) {}
                            try { window.parent && window.parent !== window && window.parent.postMessage(m, '*'); } catch (e) {} };
  // Block the usual save / print shortcuts.
  document.addEventListener('keydown', function (e) {
    if ((e.ctrlKey || e.metaKey) && ['s', 'p'].indexOf((e.key || '').toLowerCase()) >= 0) { e.preventDefault(); }
  });
  window.print = function () {};
  var msg = document.getElementById('msg'), pages = document.getElementById('pages');
  if (!window.pdfjsLib) { msg.textContent = 'The viewer could not load. Check your connection.'; post({type: 'error'}); return; }
  pdfjsLib.GlobalWorkerOptions.workerSrc = '__PDFJS__/pdf.worker.min.js';
  pdfjsLib.getDocument({ url: '__CONTENT__', disableRange: true, disableStream: true }).promise.then(function (pdf) {
    msg.style.display = 'none';
    post({type: 'loaded', pages: pdf.numPages});
    var width = Math.min(window.innerWidth, 1000) - 12, n = 1;
    var next = function () {
      if (n > pdf.numPages) return;
      pdf.getPage(n++).then(function (page) {
        var base = page.getViewport({ scale: 1 });
        var scale = width / base.width, ratio = window.devicePixelRatio || 1;
        var vp = page.getViewport({ scale: scale * ratio });
        var c = document.createElement('canvas');
        c.width = vp.width; c.height = vp.height; c.style.width = (vp.width / ratio) + 'px';
        pages.appendChild(c);
        page.render({ canvasContext: c.getContext('2d'), viewport: vp }).promise.then(next, next);
      }, next);
    };
    next();
  }, function () {
    msg.textContent = 'This document could not be loaded. Close it and try again.';
    post({type: 'error'});
  });
})();
</script>
</body></html>"""
