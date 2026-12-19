"""
Shared definitions for the semantic-model training scripts (see TRAINING_GUIDE.md).

Every data source is written in the same "raw pair" CSV format, then build_dataset.py merges,
cleans and splits them:

    anchor     student-side text: how the student says they learn (or a Kreol sentence)
    positive   tutor-side text that suits it (or the English meaning of the Kreol sentence)
    negative   optional tutor-side text that does NOT suit it
    concept    teaching-approach label from CONCEPTS (optional, used to pick negatives)
    lang       en | fr | mfe | unknown            (mfe = Kreol Morisien)
    source     feedback | synthetic | kreol_synthetic | kreol_manual | manual
    group      rows sharing a group always land in the same split (e.g. tutor:27)
    reviewed   yes | no   (Kreol rows must be checked by a native speaker: yes)
"""
import csv
import hashlib
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, '..', '..'))
SCRIPTS = os.path.join(BACKEND, 'scripts')
for p in (BACKEND, SCRIPTS):
    if p not in sys.path:
        sys.path.insert(0, p)

import semantic_matcher as sm  # noqa: E402

DATA_DIR = os.path.join(HERE, 'data')
RAW_DIR = os.path.join(DATA_DIR, 'raw')
COLUMNS = ['anchor', 'positive', 'negative', 'concept', 'lang', 'source', 'group', 'reviewed']
LANGS = {'en': 'English', 'fr': 'French', 'mfe': 'Kreol Morisien (Mauritian Creole)'}

# Teaching approaches the model should learn to tell apart. 'student' and 'tutor' describe the concept
# to Groq; 'contrast' lists approaches whose tutor text makes a reasonable "does not suit" example.
CONCEPTS = {
    'visual': {
        'student': 'learns best from diagrams, drawings, pictures, colours and seeing things shown',
        'tutor': 'teaches with diagrams, drawings, mind maps, colour-coded notes and visual examples',
        'contrast': ['auditory', 'independent_practice'],
    },
    'auditory': {
        'student': 'learns best when things are explained out loud and talked through',
        'tutor': 'explains everything verbally, talks ideas through and uses discussion',
        'contrast': ['visual', 'reading_writing'],
    },
    'hands_on': {
        'student': 'learns by doing practical activities, experiments and building things',
        'tutor': 'uses practical activities, experiments, models and learning by doing',
        'contrast': ['reading_writing', 'auditory'],
    },
    'reading_writing': {
        'student': 'learns best by reading texts and writing their own notes and summaries',
        'tutor': 'works through reading material, written notes, summaries and writing practice',
        'contrast': ['hands_on', 'auditory'],
    },
    'patient_step_by_step': {
        'student': 'gets lost easily and needs slow, patient, step-by-step explanations with checks for understanding',
        'tutor': 'is patient, breaks every topic into small steps and checks understanding before moving on',
        'contrast': ['challenge_fast', 'exam_focused'],
    },
    'exam_focused': {
        'student': 'has exams soon and wants past papers, mark schemes and exam technique',
        'tutor': 'focuses on past papers, mark schemes, timing and exam technique',
        'contrast': ['real_world', 'encouraging'],
    },
    'real_world': {
        'student': 'understands better when lessons are linked to real-life examples and everyday situations',
        'tutor': 'connects every topic to real-life examples, everyday situations and why it matters',
        'contrast': ['exam_focused', 'structured'],
    },
    'structured': {
        'student': 'likes clear structure, a plan for each lesson and organised notes',
        'tutor': 'runs well-structured lessons with a clear plan, objectives and organised notes',
        'contrast': ['real_world', 'discussion'],
    },
    'discussion': {
        'student': 'learns by debating, asking lots of questions and discussing ideas',
        'tutor': 'teaches through discussion, debate and open questions',
        'contrast': ['independent_practice', 'structured'],
    },
    'independent_practice': {
        'student': 'wants lots of exercises to practise alone, with the tutor correcting afterwards',
        'tutor': 'sets plenty of practice exercises and gives detailed corrections and feedback',
        'contrast': ['discussion', 'visual'],
    },
    'encouraging': {
        'student': 'has low confidence, is afraid of making mistakes and needs encouragement',
        'tutor': 'is warm and encouraging, builds confidence and treats mistakes as normal',
        'contrast': ['challenge_fast', 'exam_focused'],
    },
    'challenge_fast': {
        'student': 'is ahead of the class, gets bored easily and wants harder problems at a fast pace',
        'tutor': 'moves at a fast pace with challenging, stretch-level problems for strong students',
        'contrast': ['patient_step_by_step', 'encouraging'],
    },
    'short_focused_sessions': {
        'student': 'loses focus in long lessons and works better with short activities and regular breaks',
        'tutor': 'keeps lessons in short focused activities with regular breaks and variety',
        'contrast': ['structured', 'reading_writing'],
    },
    'language_support': {
        'student': 'understands better when hard ideas are first explained in Kreol or French before English',
        'tutor': 'explains difficult ideas in Kreol or French first, then moves to the exam language',
        'contrast': ['challenge_fast', 'independent_practice'],
    },
}


def norm(text):
    """Whitespace-normalised, lower-cased: used for de-duplication and leakage checks."""
    return re.sub(r'\s+', ' ', (text or '').strip().lower())


def tokens(text):
    return set(re.findall(r'\w+', norm(text)))


def similar(a, b, threshold=0.8):
    """Near-duplicate test (token Jaccard), used to keep evaluation sentences out of training."""
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return False
    return len(ta & tb) / len(ta | tb) >= threshold


_FR = re.compile(r"\b(je|j'|tu|il|elle|nous|vous|les|des|est|suis|avec|pour|quand|mieux|comprends|apprends|très|beaucoup)\b|[éèêàçù]", re.I)
_MFE = re.compile(r"\b(mo|bizin|konpran|aprann|kan|ek|pa|ki|zis|bann|enn|dimounn|profeser|kitsoz|pli|fer|mwa|li)\b", re.I)


def guess_lang(text):
    """Rough language guess for feedback rows (good enough for reporting, not for labels)."""
    t = text or ''
    mfe, fr = len(_MFE.findall(t)), len(_FR.findall(t))
    if mfe >= 3 and mfe > fr:
        return 'mfe'
    if fr >= 2:
        return 'fr'
    return 'en' if re.search(r'[a-z]', t, re.I) else 'unknown'


def read_rows(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def write_rows(path, rows, columns=None):
    columns = columns or COLUMNS
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, '') if r.get(c) is not None else '' for c in columns})


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 16), b''):
            h.update(chunk)
    return h.hexdigest()


def model_prefixes(model):
    """(query prefix, passage prefix) for a hub model name or a trained model folder."""
    meta = sm.load_model_metadata(model)
    if meta:
        return meta.get('query_prefix', ''), meta.get('passage_prefix', '')
    qp, pp, _, _ = sm.MODEL_PRESETS.get(model, ('', '', 0, 0))
    return qp, pp
