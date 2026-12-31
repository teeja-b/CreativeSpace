"""Tutors reorder sections and materials; new items go to the end."""
import io

import pytest


@pytest.fixture
def course(people, A):
    with A.app.app_context():
        tp = A.TutorProfile.query.filter_by(user_id=people['ids']['tutor']).first()
        c = A.Course(tutor_id=tp.id, title='Algebra', description='x', published=True)
        A.db.session.add(c)
        A.db.session.commit()
        return c.id


def section_ids(client, course_id):
    return [s['id'] for s in client.get(f'/api/courses/{course_id}/sections').get_json()['sections']]


def material_ids(client, course_id, index=0):
    return [m['id'] for m in client.get(f'/api/courses/{course_id}/sections').get_json()['sections'][index]['materials']]


def add_section(client, h, course_id, title):
    r = client.post(f'/api/courses/{course_id}/sections', headers=h, json={'title': title})
    assert r.status_code == 201, r.get_json()
    return r.get_json()['section']['id']


def add_material(client, h, course_id, section_id, title, A, monkeypatch):
    monkeypatch.setattr(A.cloudinary.uploader, 'upload',
                        lambda f, **kw: {'public_id': f"{kw['folder']}/{kw['public_id']}", 'format': 'mp4'})
    r = client.post('/api/upload/material', headers=h, content_type='multipart/form-data',
                    data={'course_id': str(course_id), 'section_id': str(section_id), 'title': title,
                          'file': (io.BytesIO(b'x'), f'{title}.pdf', 'application/pdf')})
    assert r.status_code == 201, r.get_json()
    return r.get_json()['material']['id']


def test_new_sections_and_materials_go_to_the_end(client, people, course, A, monkeypatch):
    h = people['h']['tutor']
    s1, s2, s3 = (add_section(client, h, course, t) for t in ('One', 'Two', 'Three'))
    assert section_ids(client, course) == [s1, s2, s3]
    m1, m2, m3 = (add_material(client, h, course, s1, t, A, monkeypatch) for t in ('a', 'b', 'c'))
    assert material_ids(client, course) == [m1, m2, m3]


def test_tutor_reorders_sections_and_materials(client, people, course, A, monkeypatch):
    h = people['h']['tutor']
    s1, s2, s3 = (add_section(client, h, course, t) for t in ('One', 'Two', 'Three'))
    r = client.put(f'/api/courses/{course}/sections/order', headers=h, json={'ids': [s3, s1, s2]})
    assert r.status_code == 200, r.get_json()
    assert section_ids(client, course) == [s3, s1, s2]

    m1, m2, m3 = (add_material(client, h, course, s1, t, A, monkeypatch) for t in ('a', 'b', 'c'))
    r = client.put(f'/api/sections/{s1}/materials/order', headers=h, json={'ids': [m2, m3, m1]})
    assert r.status_code == 200
    assert material_ids(client, course, index=1) == [m2, m3, m1]   # s1 is now the second section
    # a new material still lands at the end
    m4 = add_material(client, h, course, s1, 'd', A, monkeypatch)
    assert material_ids(client, course, index=1) == [m2, m3, m1, m4]


def test_only_the_course_tutor_can_reorder(client, people, course):
    s1 = add_section(client, people['h']['tutor'], course, 'One')
    s2 = add_section(client, people['h']['tutor'], course, 'Two')
    for who in ('tutor2', 'student2'):
        r = client.put(f'/api/courses/{course}/sections/order', headers=people['h'][who], json={'ids': [s2, s1]})
        assert r.status_code == 404, who
        r = client.put(f'/api/sections/{s1}/materials/order', headers=people['h'][who], json={'ids': []})
        assert r.status_code == 404, who
    assert client.put(f'/api/courses/{course}/sections/order', json={'ids': [s2, s1]}).status_code == 401
    assert section_ids(client, course) == [s1, s2]


def test_reorder_needs_the_complete_current_list(client, people, course):
    h = people['h']['tutor']
    s1, s2 = add_section(client, h, course, 'One'), add_section(client, h, course, 'Two')
    url = f'/api/courses/{course}/sections/order'
    assert client.put(url, headers=h, json={'ids': [s1]}).status_code == 409            # one missing
    assert client.put(url, headers=h, json={'ids': [s1, s2, 999]}).status_code == 409   # unknown id
    assert client.put(url, headers=h, json={'ids': [s1, s1]}).status_code == 409        # duplicate
    assert client.put(url, headers=h, json={'ids': 'nope'}).status_code == 400
    assert client.put(url, headers=h, json={'ids': [s1, True]}).status_code == 400
    assert section_ids(client, course) == [s1, s2]
