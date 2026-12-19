"""
Semantic (embedding) signal for EduConnect tutor matching.

Role in the hybrid system
-------------------------
  Groq (ai_prompt_matcher)  understands the chat and extracts structured requirements, including
                            `learning_needs`: a short description of HOW the student learns best.
  ml_matcher                decides ELIGIBILITY (hard filters) and the BASE score (fixed weights).
  this module               measures how close the student's learning needs are to each ELIGIBLE
                            tutor's teaching approach (cosine similarity of sentence embeddings)
                            and blends that into the final ranking.

Hybrid formula (applied only to tutors that already passed every hard filter)
-----------------------------------------------------------------------------
    sim         = cosine(student_vector, tutor_vector)                       # in [-1, 1]
    semantic    = clip((sim - SIM_FLOOR) / (SIM_CEIL - SIM_FLOOR), 0, 1)     # model-calibrated, in [0, 1]
    base        = ml_matcher match_score / 100                               # in [0, 1]
    hybrid      = (1 - W) * base + W * semantic                              # W = SEMANTIC_WEIGHT
    match_score = round(hybrid * 100)

  * The semantic term is skipped (hybrid = base) when the student gave no learning-needs text,
    when the tutor's teaching-approach text is too short to judge (so short profiles are not
    penalised), or when the model is unavailable. The response says which case applied.
  * Ineligible tutors never reach this module, so similarity can never override a filter.
  * Verified tutors stay ahead of tutors whose requirements are only inferred (ml_matcher's rule).

Model choice, calibration and weight are configuration (SEMANTIC_MODEL, SEMANTIC_SIM_FLOOR,
SEMANTIC_SIM_CEIL, SEMANTIC_WEIGHT), chosen by scripts/evaluate_semantic.py, not guessed here.

This module has no Flask or database code: storage is injected (see SemanticService).
"""
import hashlib
import json
import math
import os
import re
import threading
from collections import OrderedDict

# ─────────────────────────────────────────────────────────────── configuration

MODEL_PRESETS = {
    # name: (query prefix, passage prefix, sim floor, sim ceiling)
    # Floor = median cosine of NON-matching tutor/learner pairs, ceiling = 90th percentile of matching
    # pairs, measured by scripts/evaluate_semantic.py on EduConnect's tutors (see semantic_eval.md).
    'intfloat/multilingual-e5-base': ('query: ', 'passage: ', 0.796, 0.850),
    'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2': ('', '', 0.355, 0.581),
}
# e5-base: best on all three languages in the evaluation, and clearly better on Kreol Morisien.
DEFAULT_MODEL = 'intfloat/multilingual-e5-base'


def _env_float(name, default):
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# A model trained with scripts/semantic_training/train_semantic.py is a folder containing this file
# (prefixes, calibrated floor/ceiling, a short model_id used as the storage key). Point SEMANTIC_MODEL
# at the folder to use it; point it back at the original name to roll back.
METADATA_FILE = 'educonnect_model.json'
_metadata_cache = {}


def load_model_metadata(model):
    """Metadata of a locally trained model folder, or None for a hub model name."""
    if not model or not os.path.isdir(model):
        return None
    path = os.path.join(model, METADATA_FILE)
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    cached = _metadata_cache.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    try:
        with open(path, encoding='utf-8') as f:
            meta = json.load(f)
    except (OSError, ValueError):
        return None
    _metadata_cache[path] = (mtime, meta)
    return meta


def config():
    model = os.getenv('SEMANTIC_MODEL', DEFAULT_MODEL)
    meta = load_model_metadata(model)
    if meta:
        qp, pp = meta.get('query_prefix', ''), meta.get('passage_prefix', '')
        floor, ceil = meta.get('sim_floor', 0.10), meta.get('sim_ceil', 0.70)
        model_id = str(meta.get('model_id') or os.path.basename(os.path.normpath(model)))[:120]
    else:
        qp, pp, floor, ceil = MODEL_PRESETS.get(model, ('', '', 0.10, 0.70))
        model_id = model[:120]
    return {
        'enabled': os.getenv('SEMANTIC_MATCHING_ENABLED', 'true').lower() == 'true',
        'model': model,            # what is loaded (hub name or local folder)
        'model_id': model_id,      # what vectors are stored and logged under
        'query_prefix': qp,
        'passage_prefix': pp,
        # 0.20 = smallest weight reaching >= 90% of the best nDCG@5 gain without the new #1 losing more
        # than 8 base points (semantic_eval.md). Capped at 0.5 so requirements always dominate.
        'weight': max(0.0, min(0.5, _env_float('SEMANTIC_WEIGHT', 0.20))),
        'floor': _env_float('SEMANTIC_SIM_FLOOR', floor),
        'ceil': _env_float('SEMANTIC_SIM_CEIL', ceil),
        'min_tutor_chars': int(_env_float('SEMANTIC_MIN_TUTOR_CHARS', 40)),
        'min_student_chars': int(_env_float('SEMANTIC_MIN_STUDENT_CHARS', 12)),
    }


def _mid(cfg):
    return cfg.get('model_id') or cfg['model']


# ─────────────────────────────────────────────────────── controlled text building

STYLE_PHRASES = {
    'visual': 'teaches visually with diagrams, drawings, mind maps and illustrations',
    'auditory': 'teaches through talking, discussion and verbal explanation',
    'kinesthetic': 'teaches hands-on with practical activities, experiments and building things',
    'reading_writing': 'teaches through reading, written notes and writing practice',
    'adaptive': 'adapts the teaching method to each student',
}
STUDENT_STYLE_PHRASES = {
    'visual': 'I learn best when things are shown visually with diagrams and pictures',
    'auditory': 'I learn best when things are explained out loud and discussed',
    'kinesthetic': 'I learn best by doing practical, hands-on activities',
    'reading_writing': 'I learn best by reading and writing notes',
}
METHOD_PHRASES = {
    'step-by-step': 'step-by-step explanations', 'practice-based': 'lots of practice exercises',
    'project-based': 'learning through projects', 'discussion-based': 'discussion',
    'exam-focused': 'exam technique and past papers', 'visual explanations': 'visual explanations and diagrams',
    'hands-on': 'hands-on activities',
}


def _clean(s, limit):
    s = re.sub(r'\s+', ' ', str(s or '')).strip()
    return s[:limit]


def _as_list(v):
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.strip().startswith('['):
        try:
            x = json.loads(v)
            return x if isinstance(x, list) else []
        except ValueError:
            return []
    return [v] if v else []


def tutor_approach_text(t):
    """Teaching approach only, from tutor-written profile fields. No name, price, location, rating,
    contact details or subjects (subjects are a hard filter, not a semantic signal)."""
    parts = []
    style = str(t.get('teaching_style') or '').lower()
    if style in STYLE_PHRASES:
        parts.append(STYLE_PHRASES[style] + '.')
    for key, limit in (('teaching_philosophy', 400), ('bio', 600)):
        v = _clean(t.get(key), limit)
        if v:
            parts.append(v if v.endswith('.') else v + '.')
    needs = [str(n) for n in _as_list(t.get('support_needs')) if n]
    if needs:
        parts.append('Experienced supporting learners with ' + ', '.join(needs[:4]) + '.')
    return ' '.join(parts)


def tutor_has_enough_text(t, min_chars):
    """Free text written by the tutor (style label alone is not enough to judge an approach)."""
    own = ' '.join(_clean(t.get(k), 1000) for k in ('teaching_philosophy', 'bio'))
    return len(own) >= min_chars


def student_needs_text(profile):
    """How the student says they learn. Support needs are deliberately excluded (sensitive, and
    already handled exactly by the 'support' ranking factor)."""
    parts = []
    needs = _clean(profile.get('learning_needs'), 400)
    if needs:
        parts.append(needs)
    style = str(profile.get('learning_style') or '').lower()
    if style in STUDENT_STYLE_PHRASES and not needs:
        parts.append(STUDENT_STYLE_PHRASES[style] + '.')
    methods = [METHOD_PHRASES.get(str(m).lower(), str(m)) for m in _as_list(profile.get('preferred_teaching_methods'))]
    if methods:
        parts.append('I prefer ' + ', '.join(methods[:4]) + '.')
    goals = _clean(profile.get('learning_goals'), 300)
    if goals:
        parts.append(goals)
    return ' '.join(parts)


_TRAINING_SCRUB = re.compile(r'(https?://\S+|www\.\S+|\S+@\S+|\+?\d[\d\s().-]{6,}\d)')


def scrub_for_training(text, limit=400):
    """Text kept for model training: no links, emails or phone numbers; one line; capped."""
    if not isinstance(text, str):
        return None
    text = _TRAINING_SCRUB.sub(' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text[:limit] or None


def text_hash(model, text):
    return hashlib.sha256(f'{model}\n{text}'.encode('utf-8')).hexdigest()


# ─────────────────────────────────────────────────────────────── maths

def cosine(a, b):
    """(a · b) / (‖a‖ ‖b‖). Returns None for empty / zero vectors or length mismatch."""
    if not a or not b or len(a) != len(b):
        return None
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return None
    return max(-1.0, min(1.0, dot / (na * nb)))


def normalise_similarity(sim, floor, ceil):
    if sim is None or ceil <= floor:
        return None
    return max(0.0, min(1.0, (sim - floor) / (ceil - floor)))


def hybrid_score(base_0_100, semantic_0_1, weight):
    base = max(0.0, min(1.0, (base_0_100 or 0) / 100.0))
    if semantic_0_1 is None or weight <= 0:
        return base
    return (1 - weight) * base + weight * semantic_0_1


# ─────────────────────────────────────────────────────────────── embedding model

class EmbeddingUnavailable(RuntimeError):
    pass


def available_memory_mb():
    """Memory this process can still use (container limit aware). None when it can't be told."""
    vals = []
    try:
        with open('/proc/meminfo') as f:
            for line in f:
                if line.startswith('MemAvailable:'):
                    vals.append(int(line.split()[1]) / 1024)
    except OSError:
        pass
    for limit_f, usage_f in (('/sys/fs/cgroup/memory.max', '/sys/fs/cgroup/memory.current'),
                             ('/sys/fs/cgroup/memory/memory.limit_in_bytes', '/sys/fs/cgroup/memory/memory.usage_in_bytes')):
        try:
            with open(limit_f) as f:
                raw = f.read().strip()
            if raw == 'max' or int(raw) > 1 << 50:
                continue
            with open(usage_f) as f:
                vals.append((int(raw) - int(f.read().strip())) / (1024 * 1024))
            break
        except (OSError, ValueError):
            continue
    return min(vals) if vals else None


class SentenceTransformerEmbedder:
    """Local model (sentence-transformers), loaded once per process, thread-safe.

    Loading takes ~1.3 GB of RAM and several seconds, so a search never waits for it: the app calls
    start_background_load() and ranks with the baseline until is_loaded(). If the machine lacks the
    memory (SEMANTIC_MIN_FREE_MB, default 1500) the model is not loaded at all, rather than risking
    the whole backend being killed for running out of memory."""
    _lock = threading.Lock()
    _models = {}
    _loading = set()
    _errors = {}

    def __init__(self, model_name, query_prefix='', passage_prefix=''):
        self.model_name, self.qp, self.pp = model_name, query_prefix, passage_prefix

    def is_loaded(self):
        return self.model_name in self._models

    def unavailable_reason(self):
        return self._errors.get(self.model_name)

    def start_background_load(self):
        """Begin loading in a daemon thread (once). Returns immediately."""
        with self._lock:
            if self.model_name in self._models or self.model_name in self._loading or self.model_name in self._errors:
                return
            self._loading.add(self.model_name)

        def run():
            try:
                self._model()
                print(f'[SEMANTIC] model loaded: {self.model_name}')
            except EmbeddingUnavailable as e:
                print(f'[SEMANTIC] model not loaded, baseline ranking stays in use ({e})')
            finally:
                with self._lock:
                    self._loading.discard(self.model_name)
        threading.Thread(target=run, name='semantic-model-load', daemon=True).start()

    def _model(self):
        with self._lock:
            if self.model_name in self._models:
                return self._models[self.model_name]
            if self.model_name in self._errors:
                raise EmbeddingUnavailable(self._errors[self.model_name])
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as e:  # package not installed
                self._errors[self.model_name] = 'not_installed'
                raise EmbeddingUnavailable('sentence-transformers is not installed') from e
            need = _env_float('SEMANTIC_MIN_FREE_MB', 1500)
            free = available_memory_mb()
            if need > 0 and free is not None and free < need:
                self._errors[self.model_name] = 'insufficient_memory'
                raise EmbeddingUnavailable(f'only {free:.0f} MB free, {need:.0f} MB needed '
                                           f'(give the server >= 2 GB or set SEMANTIC_MATCHING_ENABLED=false)')
            try:
                self._models[self.model_name] = SentenceTransformer(
                    self.model_name, device=os.getenv('SEMANTIC_DEVICE', 'cpu'),
                    cache_folder=os.getenv('SEMANTIC_CACHE_DIR') or None)
            except Exception as e:  # download / load failure
                raise EmbeddingUnavailable(f'could not load {self.model_name}: {type(e).__name__}') from e
            return self._models[self.model_name]

    def embed(self, texts, kind='passage'):
        prefix = self.qp if kind == 'query' else self.pp
        model = self._model()
        vecs = model.encode([prefix + t for t in texts], normalize_embeddings=True,
                            batch_size=32, show_progress_bar=False)
        return [[float(x) for x in v] for v in vecs]


# ─────────────────────────────────────────────────────────────── service

class SemanticService:
    """
    store: object with
        get_many(tutor_profile_ids, model) -> {id: (text_hash, vector)}
        put(tutor_profile_id, model, text_hash, vector)
    embedder: object with embed(texts, kind) -> list of vectors (defaults to SentenceTransformerEmbedder)
    """

    def __init__(self, store, embedder=None, student_cache_size=256):
        self.store = store
        self._embedder = embedder
        self._student_cache = OrderedDict()
        self._cache_size = student_cache_size
        self._cache_lock = threading.Lock()
        self.last_error = None

    def embedder(self, cfg):
        if self._embedder is None:
            self._embedder = SentenceTransformerEmbedder(cfg['model'], cfg['query_prefix'], cfg['passage_prefix'])
        return self._embedder

    # tutor vectors: stored, regenerated when the text (or model) changes
    def tutor_vectors(self, tutors, cfg):
        """tutors: [{'tutor_profile_id', ...profile fields}] -> {tutor_profile_id: vector | None}"""
        ids = [t['tutor_profile_id'] for t in tutors]
        stored = self.store.get_many(ids, _mid(cfg))
        out, todo = {}, []
        for t in tutors:
            tid = t['tutor_profile_id']
            if not tutor_has_enough_text(t, cfg['min_tutor_chars']):
                out[tid] = None
                continue
            text = tutor_approach_text(t)
            h = text_hash(_mid(cfg), text)
            if tid in stored and stored[tid][0] == h:
                out[tid] = stored[tid][1]
            else:
                todo.append((tid, h, text))
        if todo:
            vecs = self.embedder(cfg).embed([x[2] for x in todo], kind='passage')
            for (tid, h, _), v in zip(todo, vecs):
                self.store.put(tid, _mid(cfg), h, v)
                out[tid] = v
        return out

    def student_vector(self, text, cfg):
        key = text_hash(_mid(cfg), text)
        with self._cache_lock:
            if key in self._student_cache:
                self._student_cache.move_to_end(key)
                return self._student_cache[key]
        vec = self.embedder(cfg).embed([text], kind='query')[0]
        with self._cache_lock:
            self._student_cache[key] = vec
            while len(self._student_cache) > self._cache_size:
                self._student_cache.popitem(last=False)
        return vec

    def warm(self, cfg=None):
        """Load the model now, in this thread (startup task, admin precompute, scripts, tests)."""
        cfg = cfg or config()
        self.embedder(cfg).embed(['warm up'], kind='query')

    def rerank(self, matches, profile, cfg=None):
        """Adds semantic fields to each (already eligible, already scored) match and re-orders by the
        hybrid score inside the verified and unverified groups. Never raises: on any failure the
        baseline order and scores are returned unchanged, with 'semantic_status' explaining why."""
        cfg = cfg or config()
        status = {'applied': False, 'model': _mid(cfg), 'weight': cfg['weight'], 'reason': None}
        for m in matches:
            m['base_score'] = m.get('match_score')
            m.setdefault('semantic', None)
        if not cfg['enabled'] or cfg['weight'] <= 0:
            status['reason'] = 'disabled'
            return matches, status
        if not matches:
            status['reason'] = 'no_eligible_tutors'
            return matches, status
        s_text = student_needs_text(profile)
        if len(s_text) < cfg['min_student_chars']:
            status['reason'] = 'no_learning_preferences'
            return matches, status
        emb = self.embedder(cfg)
        if hasattr(emb, 'is_loaded') and not emb.is_loaded():
            # never make a search wait for (or crash on) the model: rank with the baseline meanwhile
            emb.start_background_load()
            status['reason'] = emb.unavailable_reason() or 'model_loading'
            return matches, status
        try:
            s_vec = self.student_vector(s_text, cfg)
            t_vecs = self.tutor_vectors(matches, cfg)
        except Exception as e:  # model missing, download failure, storage error
            self.last_error = f'{type(e).__name__}: {e}'
            print(f'[SEMANTIC] unavailable, using baseline ranking ({self.last_error})')
            status['reason'] = 'model_unavailable'
            return matches, status

        for m in matches:
            v = t_vecs.get(m['tutor_profile_id'])
            sim = cosine(s_vec, v) if v is not None else None
            sem = normalise_similarity(sim, cfg['floor'], cfg['ceil'])
            hyb = hybrid_score(m['base_score'], sem, cfg['weight'])
            m['semantic'] = {
                'similarity': None if sim is None else round(sim, 4),       # raw cosine
                'score': None if sem is None else round(sem * 100),          # calibrated 0-100
                'applied': sem is not None,
                'reason': None if sem is not None else 'tutor_profile_too_short',
            }
            m['match_score'] = int(round(hyb * 100))
            bd = m.setdefault('breakdown', {})
            if sem is not None:
                bd['teaching_approach'] = int(round(sem * 100))
        verified = [m for m in matches if (m.get('verification') or {}).get('status') != 'unverified']
        unverified = [m for m in matches if (m.get('verification') or {}).get('status') == 'unverified']

        def key(m):
            return (-m['match_score'], -(m['base_score'] or 0), str(m.get('tutor_name') or '').casefold(),
                    str(m.get('tutor_id')))
        status.update(applied=True, reason=None, student_text_chars=len(s_text))
        return sorted(verified, key=key) + sorted(unverified, key=key), status
