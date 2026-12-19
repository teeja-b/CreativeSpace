"""
Session ratings: only students who had a completed lesson with the tutor may rate, once per lesson;
the star rating cannot be pushed with out-of-range values; consented answers also land in the
matching-feedback table, linked to the search that led to the booking.
"""
from datetime import datetime, timedelta

import pytest

from test_semantic import _seed_tutors, stub  # noqa: F401 (stub is a fixture)


def _booking(A, student_id, tutor_id, status='completed', created_at=None):
    with A.app.app_context():
        b = A.Booking(student_id=student_id, tutor_id=tutor_id, status=status, subject='Chemistry',
                      start_at=datetime.utcnow() - timedelta(days=1), end_at=datetime.utcnow() - timedelta(days=1, hours=-1),
                      created_at=created_at or datetime.utcnow() - timedelta(days=3))
        A.db.session.add(b)
        A.db.session.commit()
        return b.id


def _rate(client, h, tutor_id, stars=5, **extra):
    return client.post('/api/match/quick-feedback', headers=h,
                       json={'tutor_id': tutor_id, 'outcome': {'satisfaction_rating': stars, 'completed': True,
                                                               'would_recommend': True}, **extra})


def _rating(A, tutor_id):
    with A.app.app_context():
        return A.TutorProfile.query.filter_by(user_id=tutor_id).first().rating


def test_cannot_rate_without_a_completed_lesson(client, people, A):
    t = people['ids']['tutor']
    before = _rating(A, t)
    r = _rate(client, people['h']['student'], t, 1)
    assert r.status_code == 403 and r.get_json()['error'] == 'no_completed_lesson'
    _booking(A, people['ids']['student'], t, status='confirmed')          # booked but not taught yet
    assert _rate(client, people['h']['student'], t, 1).status_code == 403
    assert _rating(A, t) == before


def test_only_students_can_rate(client, people, A):
    _booking(A, people['ids']['student'], people['ids']['tutor'])
    assert _rate(client, people['h']['tutor2'], people['ids']['tutor']).status_code == 403   # a tutor
    assert _rate(client, {}, people['ids']['tutor']).status_code == 401


def test_one_rating_per_completed_lesson(client, people, A):
    s, t = people['ids']['student'], people['ids']['tutor']
    b1 = _booking(A, s, t)
    r = _rate(client, people['h']['student'], t, 4)
    assert r.status_code == 200 and r.get_json()['booking_id'] == b1
    again = _rate(client, people['h']['student'], t, 1)
    assert again.status_code == 409 and again.get_json()['error'] == 'already_rated'
    b2 = _booking(A, s, t)                                                  # a second lesson can be rated
    assert _rate(client, people['h']['student'], t, 5, booking_id=b2).status_code == 200
    assert _rate(client, people['h']['student'], t, 5, booking_id=b2).status_code == 409
    # another student's lesson can't be used
    assert _rate(client, people['h']['student2'], t, 1, booking_id=b1).status_code == 403
    rows = client.get('/api/bookings/mine?status=completed', headers=people['h']['student']).get_json()['bookings']
    mine = [r for r in rows if r['id'] in (b1, b2)]
    assert len(mine) == 2 and all(r['rated'] and not r['can_rate'] for r in mine)


@pytest.mark.parametrize('stars', [0, 6, 100, -1, 'five', True, None])
def test_rating_values_are_validated(client, people, A, stars):
    _booking(A, people['ids']['student'], people['ids']['tutor'])
    r = _rate(client, people['h']['student'], people['ids']['tutor'], stars)
    assert r.status_code == 400


def test_record_outcome_has_the_same_rules(client, people, A):
    t = people['ids']['tutor']
    body = {'tutor_id': t, 'outcome': {'satisfaction_rating': 5}, 'student_profile': {}}
    assert client.post('/api/match/record-outcome', json=body, headers=people['h']['student']).status_code == 403
    _booking(A, people['ids']['student'], t)
    assert client.post('/api/match/record-outcome', json=body, headers=people['h']['student']).status_code == 200
    assert client.post('/api/match/record-outcome', json=body, headers=people['h']['student']).status_code == 409


def test_consented_rating_is_linked_to_the_search_that_led_to_the_booking(client, people, stub, A, monkeypatch):  # noqa: F811
    monkeypatch.setenv('SEMANTIC_COLLECT_TRAINING_TEXT', 'true')
    _seed_tutors()
    d = client.post('/api/match/prompt', json={'message': 'I need a secondary school chemistry tutor. I understand '
                                                          'Chemistry better through diagrams.', 'use_survey_defaults': False},
                    headers=people['h']['student']).get_json()
    rec = d['matching']['recommendation_id']
    tutor_id = d['matches'][0]['tutor_id']
    _booking(A, people['ids']['student'], tutor_id, created_at=datetime.utcnow() + timedelta(seconds=5))
    r = _rate(client, people['h']['student'], tutor_id, 5, approach_matched=True, consent=True, training_consent=True)
    assert r.status_code == 200 and r.get_json()['feedback_saved'] is True
    with A.app.app_context():
        fb = A.M.RecommendationFeedback.query.one()
        assert fb.recommendation_log_id == rec and fb.approach_matched is True and fb.satisfaction == 5
        assert fb.lesson_completed is True and fb.would_book_again is True
        assert fb.training_consent is True and 'diagram' in (fb.training_text or '').lower()


def test_rating_without_consent_saves_no_feedback_row(client, people, A):
    _booking(A, people['ids']['student'], people['ids']['tutor'])
    r = _rate(client, people['h']['student'], people['ids']['tutor'], 4, approach_matched=False)
    assert r.status_code == 200 and r.get_json()['feedback_saved'] is False
    with A.app.app_context():
        assert A.M.RecommendationFeedback.query.count() == 0
