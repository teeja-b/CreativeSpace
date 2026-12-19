"""
Export training pairs from real, consented student feedback.

Only rows where the student ticked the separate training opt-in (recommendation_feedback.training_consent)
and a learning description was collected (SEMANTIC_COLLECT_TRAINING_TEXT=true when they searched) are used.

    positive pair  approach_matched = yes, or (not answered and satisfaction >= 4 and not marked unsuitable)
    negative       approach_matched = no, or satisfaction <= 2, or marked unsuitable

The tutor side is the tutor's CURRENT teaching-approach text, built exactly as the app builds it.
The database is only read (PostgreSQL: read-only transaction). No names, emails or ids of students
are written; tutor_profile ids are kept only as split groups.

    python scripts/semantic_training/export_feedback_pairs.py                 # uses DATABASE_URL from .env
    python scripts/semantic_training/export_feedback_pairs.py --out data/raw/feedback.csv
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
from common import sm  # noqa: E402

QUERY = """
SELECT f.training_text, f.approach_matched, f.suitable, f.satisfaction,
       tp.id AS tutor_profile_id, tp.teaching_style, tp.teaching_philosophy, tp.bio, tp.support_needs
FROM recommendation_feedback f
JOIN tutor_profile tp ON tp.user_id = f.tutor_user_id
WHERE f.training_consent = TRUE AND f.training_text IS NOT NULL
ORDER BY f.id
"""


def label(row, min_sat=4, max_bad_sat=2):
    """'pos', 'neg' or None for one feedback row."""
    def b(v):  # SQLite returns 0/1, PostgreSQL True/False
        return None if v is None else bool(v)
    am, suitable, sat = b(row['approach_matched']), b(row['suitable']), row['satisfaction']
    if am is True:
        return 'pos'
    if am is False or suitable is False or (sat is not None and sat <= max_bad_sat):
        return 'neg'
    if am is None and sat is not None and sat >= min_sat:
        return 'pos'
    return None


def export_pairs(conn, min_sat=4, min_tutor_chars=None):
    """conn: SQLAlchemy connection. Returns (rows, stats)."""
    from sqlalchemy import text
    min_tutor_chars = min_tutor_chars or sm.config()['min_tutor_chars']
    by_anchor = {}
    stats = {'feedback_rows': 0, 'unlabelled': 0, 'tutor_text_too_short': 0, 'anchors_without_positive': 0}
    for r in conn.execute(text(QUERY)).mappings():
        stats['feedback_rows'] += 1
        r = dict(r)
        lab = label(r, min_sat)
        anchor = sm.scrub_for_training(r['training_text'])
        if not lab or not anchor:
            stats['unlabelled'] += 1
            continue
        tutor = {k: r[k] for k in ('teaching_style', 'teaching_philosophy', 'bio', 'support_needs')}
        if not sm.tutor_has_enough_text(tutor, min_tutor_chars):
            stats['tutor_text_too_short'] += 1
            continue
        entry = by_anchor.setdefault(anchor, {'pos': [], 'neg': []})
        entry[lab].append((r['tutor_profile_id'], sm.tutor_approach_text(tutor)))
    rows = []
    for anchor, e in by_anchor.items():
        if not e['pos']:
            stats['anchors_without_positive'] += 1
            continue
        lang = common.guess_lang(anchor)
        for i, (tid, ptext) in enumerate(e['pos']):
            neg = e['neg'][i % len(e['neg'])][1] if e['neg'] else ''
            rows.append({'anchor': anchor, 'positive': ptext, 'negative': neg, 'concept': '', 'lang': lang,
                         'source': 'feedback', 'group': f'tutor:{tid}', 'reviewed': 'yes' if lang != 'mfe' else 'no'})
    stats['pairs'] = len(rows)
    return rows, stats


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--database-url', help='defaults to DATABASE_URL (from the environment or backend/.env)')
    ap.add_argument('--out', default=os.path.join(common.RAW_DIR, 'feedback.csv'))
    ap.add_argument('--min-satisfaction', type=int, default=4)
    a = ap.parse_args()
    url = a.database_url
    if not url:
        try:
            from dotenv import load_dotenv
            load_dotenv(os.path.join(common.BACKEND, '.env'))
        except ImportError:
            pass
        url = os.getenv('DATABASE_URL')
    if not url:
        sys.exit('DATABASE_URL is not set (pass --database-url or add it to backend/.env).')
    if url.startswith('postgres://'):
        url = 'postgresql://' + url[len('postgres://'):]
    from sqlalchemy import create_engine, text
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            if engine.dialect.name == 'postgresql':
                conn.execute(text('SET TRANSACTION READ ONLY'))
            rows, stats = export_pairs(conn, a.min_satisfaction)
    except Exception as e:  # never echo the URL (it contains the password)
        sys.exit(f'Could not read feedback: {type(e).__name__}. Check DATABASE_URL and that the hybrid-matching '
                 f'migration has been run.')
    common.write_rows(a.out, rows)
    print(f'{stats}\nWrote {len(rows)} pairs to {a.out}')
    if len(rows) < 200:
        print('Note: fewer than 200 real pairs. Combine with synthetic and Kreol pairs, or keep collecting.')


if __name__ == '__main__':
    main()
