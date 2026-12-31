"""Course materials: PDF and video only, viewed in the app through short-lived links, never downloaded."""
import io

import pytest

from conftest import make_user, login, auth


class FakeUpstream:
    def __init__(self, status=200, body=b'%PDF-1.4 test', headers=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {'Content-Type': 'application/octet-stream', 'Content-Length': str(len(body))}
        self.closed = False

    def iter_content(self, n):
        yield self._body

    def close(self):
        self.closed = True


@pytest.fixture
def course(people, A):
    with A.app.app_context():
        tp = A.TutorProfile.query.filter_by(user_id=people['ids']['tutor']).first()
        c = A.Course(tutor_id=tp.id, title='Algebra', description='x', offline_available=True, published=True)
        A.db.session.add(c)
        A.db.session.flush()
        s = A.CourseSection(course_id=c.id, title='Week 1', order=0)
        A.db.session.add(s)
        A.db.session.flush()
        pdf = A.CourseMaterial(course_id=c.id, section_id=s.id, title='Notes', material_type='pdf',
                               file_path='cld|authenticated|raw|course-materials/1/1_notes.pdf|', order=0)
        vid = A.CourseMaterial(course_id=c.id, section_id=s.id, title='Lesson', material_type='video',
                               file_path='cld|authenticated|video|course-materials/1/2_lesson|mp4', order=1)
        old = A.CourseMaterial(course_id=c.id, section_id=s.id, title='Old slides', material_type='presentation',
                               file_path='https://res.cloudinary.com/demo/raw/upload/v1/x/slides.pptx', order=2)
        A.db.session.add_all([pdf, vid, old])
        A.db.session.add(A.Enrollment(student_id=people['ids']['student2'], course_id=c.id))
        A.db.session.commit()
        return {'id': c.id, 'section': s.id, 'pdf': pdf.id, 'video': vid.id, 'old': old.id}


def test_upload_accepts_only_pdf_and_video(client, people, course, A, monkeypatch):
    uploaded = []

    def fake_upload(file, **kw):
        uploaded.append(kw)
        return {'public_id': f"{kw['folder']}/{kw['public_id']}", 'format': 'mp4'}

    monkeypatch.setattr(A.cloudinary.uploader, 'upload', fake_upload)

    def up(name, mime):
        return client.post('/api/upload/material', headers=people['h']['tutor'], content_type='multipart/form-data',
                           data={'course_id': str(course['id']), 'section_id': str(course['section']),
                                 'title': name, 'type': 'document', 'file': (io.BytesIO(b'data'), name, mime)})

    for name, mime in [('notes.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
                       ('photo.jpg', 'image/jpeg'), ('slides.pptx', 'application/vnd.ms-powerpoint'),
                       ('fake.pdf', 'image/png')]:
        r = up(name, mime)
        assert r.status_code == 400, name
        assert 'Only PDF and video' in r.get_json()['error']
    assert uploaded == []

    r = up('chapter.pdf', 'application/pdf')
    assert r.status_code == 201, r.get_json()
    assert r.get_json()['material']['kind'] == 'pdf'
    assert 'file_url' not in r.get_json()['material']
    assert uploaded[-1]['type'] == 'authenticated' and uploaded[-1]['resource_type'] == 'raw'

    r = up('lesson.mp4', 'video/mp4')
    assert r.status_code == 201
    assert uploaded[-1]['type'] == 'authenticated' and uploaded[-1]['resource_type'] == 'video'
    with A.app.app_context():
        m = A.CourseMaterial.query.get(r.get_json()['material']['id'])
        assert m.material_type == 'video'
        assert m.file_path.startswith('cld|authenticated|video|') and 'http' not in m.file_path


def test_course_content_list_has_no_file_links(client, course):
    r = client.get(f"/api/courses/{course['id']}/sections")
    assert r.status_code == 200
    mats = r.get_json()['sections'][0]['materials']
    assert all('file_path' not in m for m in mats)
    assert [m['kind'] for m in mats] == ['pdf', 'video', None]
    assert 'cloudinary' not in r.get_data(as_text=True)


def test_view_link_only_for_enrolled_students_owner_and_admin(client, people, course):
    url = f"/api/materials/{course['pdf']}/view"
    assert client.get(url).status_code == 401                                # not logged in
    assert client.get(url, headers=people['h']['student']).status_code == 403  # not enrolled
    assert client.get(url, headers=people['h']['tutor2']).status_code == 403   # another tutor
    for who in ('student2', 'tutor'):
        r = client.get(url, headers=people['h'][who])
        assert r.status_code == 200, who
        body = r.get_json()
        assert body['kind'] == 'pdf' and body['viewer_url'].startswith(f"/api/materials/{course['pdf']}/pdf-viewer?t=")
        assert 'cloudinary' not in r.get_data(as_text=True)
        assert 'no-store' in r.headers['Cache-Control']
    r = client.get(f"/api/materials/{course['old']}/view", headers=people['h']['student2'])
    assert r.status_code == 415


def test_content_streams_inline_with_valid_link_only(client, people, course, monkeypatch):
    import course_media
    calls = []

    def fake_get(url, headers=None, stream=None, timeout=None):
        calls.append((url, headers))
        return FakeUpstream(206, b'part', {'Content-Range': 'bytes 0-3/100', 'Content-Length': '4',
                                           'Accept-Ranges': 'bytes', 'Content-Type': 'video/mp4'})

    monkeypatch.setattr(course_media.requests, 'get', fake_get)
    import cloudinary
    cfg = cloudinary.config()
    monkeypatch.setattr(cfg, 'cloud_name', 'demo', raising=False)
    monkeypatch.setattr(cfg, 'api_key', '123', raising=False)
    monkeypatch.setattr(cfg, 'api_secret', 'test-secret', raising=False)
    link = client.get(f"/api/materials/{course['video']}/view", headers=people['h']['student2']).get_json()

    r = client.get(link['content_url'], headers={'Range': 'bytes=0-3'})
    assert r.status_code == 206 and r.data == b'part'
    assert r.headers['Content-Type'] == 'video/mp4'
    assert r.headers['Content-Disposition'] == 'inline'
    assert r.headers['Content-Range'] == 'bytes 0-3/100'
    assert calls[0][1] == {'Range': 'bytes=0-3'}
    assert 'authenticated' in calls[0][0] and '/s--' in calls[0][0]   # signed private URL, server side only

    # no token, tampered token, token for another material
    assert client.get(f"/api/materials/{course['video']}/content").status_code == 403
    assert client.get(link['content_url'] + 'x').status_code == 403
    tok = link['content_url'].split('t=')[1]
    assert client.get(f"/api/materials/{course['pdf']}/content?t={tok}").status_code == 403


def test_expired_link_is_refused(client, people, course, monkeypatch):
    link = client.get(f"/api/materials/{course['pdf']}/view", headers=people['h']['student2']).get_json()
    monkeypatch.setenv('MATERIAL_LINK_TTL_MINUTES', '5')
    import course_media
    real = course_media.URLSafeTimedSerializer.loads

    def expired(self, s, max_age=None, **kw):
        raise course_media.SignatureExpired('expired')

    monkeypatch.setattr(course_media.URLSafeTimedSerializer, 'loads', expired)
    r = client.get(link['content_url'])
    assert r.status_code == 401 and 'expired' in r.get_json()['message']
    monkeypatch.setattr(course_media.URLSafeTimedSerializer, 'loads', real)


def test_pdf_viewer_page_has_no_download_and_can_be_framed(client, people, course):
    link = client.get(f"/api/materials/{course['pdf']}/view", headers=people['h']['student2']).get_json()
    r = client.get(link['viewer_url'])
    assert r.status_code == 200 and r.content_type.startswith('text/html')
    html = r.get_data(as_text=True)
    assert 'pdf.min.js' in html and f"/api/materials/{course['pdf']}/content?t=" in html
    assert 'download' not in html.lower()
    assert 'X-Frame-Options' not in r.headers
    assert 'X-EduConnect-Allow-Framing' not in r.headers
    assert "frame-ancestors *" in r.headers['Content-Security-Policy']
    # Other API responses still refuse framing
    assert client.get(f"/api/courses/{course['id']}/sections").headers['X-Frame-Options'] == 'DENY'


def test_download_routes_are_switched_off(client, people, course):
    r = client.get(f"/api/materials/{course['pdf']}/download", headers=people['h']['student2'])
    assert r.status_code == 403 and r.get_json()['error'] == 'downloads_disabled'
    r = client.post(f"/api/courses/{course['id']}/download", headers=people['h']['student2'])
    assert r.status_code == 403 and r.get_json()['error'] == 'downloads_disabled'
    assert client.get(f"/api/materials/{course['pdf']}/stream").status_code == 410


def test_delete_removes_private_asset(client, people, course, A, monkeypatch):
    destroyed = []
    monkeypatch.setattr(A.cloudinary.uploader, 'destroy', lambda pid, **kw: destroyed.append((pid, kw)))
    r = client.delete(f"/api/materials/{course['video']}", headers=people['h']['tutor'])
    assert r.status_code == 200
    assert destroyed == [('course-materials/1/2_lesson', {'resource_type': 'video', 'type': 'authenticated'})]
