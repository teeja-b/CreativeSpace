"""Tutors reorder their course: sections within a course, materials within a section.

    PUT /api/courses/<course_id>/sections/order     {"ids": [section ids in the new order]}
    PUT /api/sections/<section_id>/materials/order  {"ids": [material ids in the new order]}

Only the course's own tutor may reorder. The list must contain every current item exactly
once (so a stale screen cannot drop or duplicate anything). Items get order 0, 1, 2, ...
New sections and materials are added at the end (see next_order()).
"""
from flask import jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy import func


def next_order(db, model, **filters):
    """Order value that puts a new row after the existing ones."""
    q = db.session.query(func.max(model.order))
    for k, v in filters.items():
        q = q.filter(getattr(model, k) == v)
    current = q.scalar()
    return 0 if current is None else int(current) + 1


def register(app, db, models):
    Course = models['Course']
    CourseSection = models['CourseSection']
    CourseMaterial = models['CourseMaterial']

    def owns(course):
        return bool(course and course.tutor and course.tutor.user_id == int(get_jwt_identity()))

    def read_ids():
        data = request.get_json(silent=True) or {}
        ids = data.get('ids')
        if not isinstance(ids, list) or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
            return None
        return ids

    def apply(rows, ids):
        by_id = {r.id: r for r in rows}
        if len(ids) != len(set(ids)) or set(ids) != set(by_id):
            return False
        for position, rid in enumerate(ids):
            by_id[rid].order = position
        db.session.commit()
        return True

    @app.route('/api/courses/<int:course_id>/sections/order', methods=['PUT'])
    @jwt_required()
    def reorder_sections(course_id):
        course = Course.query.get(course_id)
        if not owns(course):
            return jsonify({'error': 'not_found', 'message': 'Course not found.'}), 404
        ids = read_ids()
        if ids is None:
            return jsonify({'error': 'bad_request', 'message': 'Send "ids" as a list of section ids.'}), 400
        if not apply(CourseSection.query.filter_by(course_id=course_id).all(), ids):
            return jsonify({'error': 'stale', 'message': 'The sections changed. Refresh and try again.'}), 409
        return jsonify({'message': 'Order saved', 'ids': ids}), 200

    @app.route('/api/sections/<int:section_id>/materials/order', methods=['PUT'])
    @jwt_required()
    def reorder_materials(section_id):
        section = CourseSection.query.get(section_id)
        if not section or not owns(Course.query.get(section.course_id)):
            return jsonify({'error': 'not_found', 'message': 'Section not found.'}), 404
        ids = read_ids()
        if ids is None:
            return jsonify({'error': 'bad_request', 'message': 'Send "ids" as a list of material ids.'}), 400
        if not apply(CourseMaterial.query.filter_by(section_id=section_id).all(), ids):
            return jsonify({'error': 'stale', 'message': 'The materials changed. Refresh and try again.'}), 409
        return jsonify({'message': 'Order saved', 'ids': ids}), 200
