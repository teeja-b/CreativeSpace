"""
Hybrid tutor ranking: wires semantic_matcher into the existing matching paths, logs which algorithm
produced each recommendation list, and exposes feedback + evaluation endpoints.

    ml_matcher (eligibility + base score)  ->  apply()  ->  semantic re-rank (eligible tutors only)
                                                        ->  RecommendationLog row (ids + scores, no text)

A/B comparison: SEMANTIC_AB_BASELINE_SHARE (0..1) of students, chosen by a stable hash of their user
id, keep receiving the original ranking so both algorithms can be compared on real feedback and
bookings. Weights are never changed automatically.
"""
import hashlib
import json
import os
import threading
from datetime import datetime, timedelta

from flask import jsonify, request

import security
import semantic_matcher as sm


class DbEmbeddingStore:
    def __init__(self, db, M):
        self.db, self.M = db, M

    def get_many(self, ids, model):
        if not ids:
            return {}
        rows = self.M.TutorEmbedding.query.filter(self.M.TutorEmbedding.tutor_profile_id.in_(ids),
                                                  self.M.TutorEmbedding.model == model).all()
        out = {}
        for r in rows:
            try:
                out[r.tutor_profile_id] = (r.text_hash, json.loads(r.vector))
            except ValueError:
                continue
        return out

    def put(self, tutor_profile_id, model, text_hash, vector):
        E = self.M.TutorEmbedding
        row = E.query.filter_by(tutor_profile_id=tutor_profile_id, model=model).first()
        payload = json.dumps([round(float(x), 6) for x in vector])
        if row:
            row.text_hash, row.vector, row.dims, row.updated_at = text_hash, payload, len(vector), datetime.utcnow()
        else:
            self.db.session.add(E(tutor_profile_id=tutor_profile_id, model=model, text_hash=text_hash,
                                  dims=len(vector), vector=payload))
        self.db.session.commit()


def _baseline_share():
    try:
        return max(0.0, min(1.0, float(os.getenv('SEMANTIC_AB_BASELINE_SHARE', '0'))))
    except ValueError:
        return 0.0


def collect_training_text():
    """Off by default. When on, the student's learning description is kept with each recommendation
    list for SEMANTIC_TRAINING_TEXT_RETENTION_DAYS, and kept longer only if the student later gives
    feedback with training_consent=true (copied into recommendation_feedback.training_text)."""
    return os.getenv('SEMANTIC_COLLECT_TRAINING_TEXT', 'false').lower() == 'true'


def _retention_days():
    try:
        return max(1, int(os.getenv('SEMANTIC_TRAINING_TEXT_RETENTION_DAYS', '30')))
    except ValueError:
        return 30


def assigned_algorithm(student_id):
    share = _baseline_share()
    if share <= 0 or student_id is None:
        return 'hybrid'
    bucket = int(hashlib.sha256(f'ab:{student_id}'.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return 'baseline' if bucket < share else 'hybrid'


def register(app, db, M, models, socketio=None, embedder=None):
    User, TutorProfile, Booking = models['User'], models['TutorProfile'], models['Booking']
    service = sm.SemanticService(DbEmbeddingStore(db, M), embedder=embedder)
    purge_state = {'last': 0.0}

    def purge_training_text(force=False):
        """Remove unconsented learning descriptions older than the retention period (at most hourly)."""
        import time as _time
        if not force and _time.time() - purge_state['last'] < 3600:
            return 0
        purge_state['last'] = _time.time()
        cutoff = datetime.utcnow() - timedelta(days=_retention_days())
        try:
            n = (M.RecommendationLog.query
                 .filter(M.RecommendationLog.student_text.isnot(None), M.RecommendationLog.created_at < cutoff)
                 .update({M.RecommendationLog.student_text: None}, synchronize_session=False))
            db.session.commit()
            return n
        except Exception as e:
            db.session.rollback()
            print(f'[SEMANTIC] training-text purge skipped: {type(e).__name__}')
            return 0

    def apply(matches, profile, mode, student_id):
        """Re-rank eligible matches; never raises. Returns (matches, meta)."""
        algo = assigned_algorithm(student_id)
        cfg = sm.config()
        if algo == 'baseline':
            for m in matches:
                m['base_score'] = m.get('match_score')
                m['semantic'] = None
            status = {'applied': False, 'model': cfg['model_id'], 'weight': cfg['weight'], 'reason': 'ab_baseline'}
        else:
            try:
                matches, status = service.rerank(matches, profile or {}, cfg)
            except Exception as e:  # defensive: rerank already guards, this guards the guard
                db.session.rollback()
                print(f'[SEMANTIC] rerank crashed, baseline kept: {type(e).__name__}')
                status = {'applied': False, 'model': cfg['model_id'], 'weight': cfg['weight'], 'reason': 'error'}
        algorithm = 'hybrid' if status.get('applied') else 'baseline'
        log_id = None
        if student_id is not None and matches:
            student_text = None
            # never keep text from a search that mentioned support needs (ADHD, dyslexia...): the app
            # tells students those are used for that search only
            if collect_training_text() and not (profile or {}).get('support_needs'):
                student_text = sm.scrub_for_training(sm.student_needs_text(profile or {}))
                purge_training_text()
            try:
                results = [{'tutor_id': m.get('tutor_id'), 'rank': i + 1, 'base': m.get('base_score'),
                            'hybrid': m.get('match_score'),
                            'similarity': (m.get('semantic') or {}).get('similarity')}
                           for i, m in enumerate(matches[:20])]
                row = M.RecommendationLog(student_user_id=int(student_id), mode=mode, algorithm=algorithm,
                                          semantic_status=status.get('reason') or 'applied',
                                          model=status.get('model'), semantic_weight=status.get('weight'),
                                          results=json.dumps(results), student_text=student_text)
                db.session.add(row)
                db.session.commit()
                log_id = row.id
            except Exception as e:
                db.session.rollback()
                print(f'[SEMANTIC] could not log recommendation: {type(e).__name__}')
        meta = {'algorithm': algorithm, 'semantic': status, 'recommendation_id': log_id}
        return matches, meta

    def precompute():
        """Compute missing / stale vectors for every verified tutor."""
        cfg = sm.config()
        rows = (db.session.query(TutorProfile).join(User, TutorProfile.user_id == User.id)
                .filter(User.user_type == 'tutor', TutorProfile.verified == True).all())  # noqa: E712
        tutors = [{'tutor_profile_id': t.id, 'teaching_style': t.teaching_style, 'teaching_philosophy': t.teaching_philosophy,
                   'bio': t.bio, 'support_needs': t.support_needs} for t in rows]
        vecs = service.tutor_vectors(tutors, cfg)
        return {'tutors': len(tutors), 'with_vector': sum(1 for v in vecs.values() if v is not None),
                'too_short': sum(1 for v in vecs.values() if v is None), 'model': cfg['model_id']}

    # ── endpoints ────────────────────────────────────────────────────────────
    @app.route('/api/match/feedback', methods=['POST'], endpoint='match_feedback')
    @security.roles_required('student')
    def match_feedback():
        """Optional feedback on a recommended tutor. Requires explicit consent."""
        me = security.current_user()
        d = request.get_json(silent=True) or {}
        if d.get('consent') is not True:
            return jsonify({'error': 'consent_required',
                            'message': 'Feedback is only stored if you agree to it being used to improve recommendations.'}), 400
        try:
            tutor_id = int(d.get('tutor_id'))
        except (TypeError, ValueError):
            return jsonify({'error': 'tutor_id is required'}), 400
        tutor = User.query.get(tutor_id)
        if not tutor or tutor.user_type != 'tutor':
            return jsonify({'error': 'Tutor not found'}), 404
        log_id = d.get('recommendation_id')
        log = None
        if log_id is not None:
            log = M.RecommendationLog.query.get(int(log_id)) if str(log_id).isdigit() else None
            if not log or log.student_user_id != me.id:
                return jsonify({'error': 'Unknown recommendation'}), 404
            if tutor_id not in {r.get('tutor_id') for r in json.loads(log.results or '[]')}:
                return jsonify({'error': 'That tutor was not in this recommendation'}), 400
            log_id = log.id

        def b(k):
            v = d.get(k)
            return v if isinstance(v, bool) else None
        sat = d.get('satisfaction')
        if sat is not None and (not isinstance(sat, int) or not 1 <= sat <= 5):
            return jsonify({'error': 'satisfaction must be an integer 1-5'}), 400
        # Separate, explicit opt-in: may the student's description of how they learn (as typed when
        # this list was produced) be used to train the matching model?
        training_consent = d.get('training_consent') is True
        training_text = log.student_text if (training_consent and log is not None) else None
        row = M.RecommendationFeedback(recommendation_log_id=log_id, student_user_id=me.id, tutor_user_id=tutor_id,
                                       suitable=b('suitable'), approach_matched=b('approach_matched'),
                                       lesson_completed=b('lesson_completed'), satisfaction=sat,
                                       would_book_again=b('would_book_again'),
                                       training_consent=training_consent, training_text=training_text)
        db.session.add(row)
        db.session.commit()
        return jsonify({'success': True, 'id': row.id}), 201

    @app.route('/api/admin/matching/evaluation', methods=['GET'])
    @security.admin_required
    def admin_matching_evaluation():
        """Baseline vs hybrid on real usage: lists shown, feedback, and bookings of a recommended tutor
        within BOOKING_WINDOW_DAYS. Descriptive only; nothing is changed automatically."""
        days = int(request.args.get('days', 90))
        since = datetime.utcnow() - timedelta(days=days)
        window = timedelta(days=int(os.getenv('EVAL_BOOKING_WINDOW_DAYS', '14')))
        out = {}
        logs = M.RecommendationLog.query.filter(M.RecommendationLog.created_at >= since).all()
        # 'all' = every recommendation list, whichever method ranked it (the pilot figures when
        # semantic matching is off and everything is 'baseline')
        for algo in ('baseline', 'hybrid', 'all'):
            L = logs if algo == 'all' else [l for l in logs if l.algorithm == algo]
            ids = [l.id for l in L]
            fb = M.RecommendationFeedback.query.filter(M.RecommendationFeedback.recommendation_log_id.in_(ids or [0])).all()
            booked = 0
            for l in L:
                top = [r.get('tutor_id') for r in json.loads(l.results or '[]')[:5]]
                if Booking.query.filter(Booking.student_id == l.student_user_id, Booking.tutor_id.in_(top or [0]),
                                        Booking.created_at >= l.created_at,
                                        Booking.created_at <= l.created_at + window).first():
                    booked += 1

            def rate(vals):
                vals = [v for v in vals if v is not None]
                return None if not vals else round(sum(1 for v in vals if v) / len(vals), 3)
            sats = [f.satisfaction for f in fb if f.satisfaction]
            out[algo] = {
                'recommendation_lists': len(L), 'students': len({l.student_user_id for l in L}),
                'feedback_count': len(fb),
                'suitable_rate': rate([f.suitable for f in fb]),
                'approach_matched_rate': rate([f.approach_matched for f in fb]),
                'lesson_completed_rate': rate([f.lesson_completed for f in fb]),
                'would_book_again_rate': rate([f.would_book_again for f in fb]),
                'avg_satisfaction': round(sum(sats) / len(sats), 2) if sats else None,
                'booked_top5_within_window': booked,
                'booking_conversion': round(booked / len(L), 3) if L else None,
            }
        # Moderation: how many flagged or reported messages were found safe on review (false alarms)
        R = M.UserReport
        reports = R.query.filter(R.created_at >= since).all()

        def mod(rows):
            reviewed = [r for r in rows if r.status in ('resolved', 'dismissed')]
            safe = [r for r in reviewed if r.status == 'dismissed']
            return {'reports': len(rows), 'reviewed': len(reviewed),
                    'open': sum(1 for r in rows if r.status in ('pending', 'under_review')),
                    'found_safe': len(safe),
                    'found_safe_rate': round(len(safe) / len(reviewed), 3) if reviewed else None}
        moderation = {'all': mod(reports), 'ai_flagged': mod([r for r in reports if r.source == 'ai']),
                      'user_reported': mod([r for r in reports if r.source == 'user'])}
        return jsonify({'period_days': days, 'algorithms': out, 'moderation': moderation,
                        'booking_window_days': window.days,
                        'config': {k: v for k, v in sm.config().items()},
                        'ab_baseline_share': _baseline_share(),
                        'note': 'Small samples are not significant. Change SEMANTIC_WEIGHT only after reviewing these numbers.'}), 200

    @app.route('/api/admin/matching/semantic-status', methods=['GET'])
    @security.admin_required
    def admin_semantic_status():
        cfg = sm.config()
        stored = M.TutorEmbedding.query.filter_by(model=cfg['model_id']).count()
        return jsonify({'config': cfg, 'stored_tutor_vectors': stored, 'last_error': service.last_error,
                        'ab_baseline_share': _baseline_share()}), 200

    @app.route('/api/admin/matching/precompute', methods=['POST'])
    @security.admin_required
    def admin_semantic_precompute():
        try:
            return jsonify(precompute()), 200
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': 'model_unavailable', 'message': f'{type(e).__name__}'}), 503

    if (os.getenv('SEMANTIC_PRECOMPUTE_ON_START', 'true').lower() == 'true' and sm.config()['enabled']
            and socketio is not None and not app.testing):
        def warm():
            try:
                with app.app_context():
                    purge_training_text(force=True)
                    print(f"[SEMANTIC] precomputed tutor vectors: {precompute()}")
            except Exception as e:
                print(f'[SEMANTIC] warm-up skipped ({type(e).__name__}); matching uses the baseline until the model loads')
        socketio.start_background_task(warm)

    def find_recommendation(student_id, tutor_id, before=None, scan=50):
        """Most recent recommendation list shown to this student that contained this tutor
        (before `before`, e.g. the booking time). None if there is none."""
        q = M.RecommendationLog.query.filter(M.RecommendationLog.student_user_id == int(student_id))
        if before is not None:
            q = q.filter(M.RecommendationLog.created_at <= before + timedelta(minutes=1))
        for log in q.order_by(M.RecommendationLog.created_at.desc()).limit(scan):
            try:
                if any(r.get('tutor_id') == tutor_id for r in json.loads(log.results or '[]')):
                    return log
            except ValueError:
                continue
        return None

    def record_rating_feedback(student_id, tutor_id, booking, d, satisfaction):
        """Called by the session-rating endpoint after a completed lesson. Stores a feedback row only with
        consent; links it to the search that led to the booking. The caller commits."""
        if d.get('consent') is not True:
            return None

        def b(k):
            v = d.get(k)
            return v if isinstance(v, bool) else None
        log = find_recommendation(student_id, tutor_id, before=getattr(booking, 'created_at', None))
        training_consent = d.get('training_consent') is True
        row = M.RecommendationFeedback(
            recommendation_log_id=log.id if log else None, student_user_id=int(student_id), tutor_user_id=tutor_id,
            suitable=b('suitable'), approach_matched=b('approach_matched'), lesson_completed=True,
            satisfaction=satisfaction, would_book_again=b('would_recommend'),
            training_consent=training_consent,
            training_text=log.student_text if (training_consent and log is not None) else None)
        db.session.add(row)
        return row

    class Api:
        pass
    api = Api()
    api.apply, api.precompute, api.service = apply, precompute, service
    api.purge_training_text = purge_training_text
    api.find_recommendation, api.record_rating_feedback = find_recommendation, record_rating_feedback
    return api
