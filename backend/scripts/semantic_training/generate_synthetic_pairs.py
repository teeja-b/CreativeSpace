"""
Generate made-up training pairs with Groq (the same AI_* settings the app uses).

For every teaching approach in common.CONCEPTS it asks Groq for:
  * tutor self-descriptions (English and French), and
  * student sentences describing how they learn, in English, French and Kreol Morisien.
    Kreol sentences come with their English meaning, which also gives Kreol -> English translation pairs.

Each student sentence is paired with a tutor description of the same approach (positive) and one from a
contrasting approach (negative). Kreol rows are written with reviewed=no: a native speaker must check
them and change it to yes, because build_dataset.py leaves unreviewed Kreol out by default.

No real student or tutor data is sent to Groq.

    python scripts/semantic_training/generate_synthetic_pairs.py --dry-run          # show prompts, no calls
    python scripts/semantic_training/generate_synthetic_pairs.py --per-lang 20      # about 14 x 7 calls
"""
import argparse
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
from common import CONCEPTS, LANGS  # noqa: E402

SYSTEM = """You write realistic training examples for a tutoring platform in Mauritius.
Rules:
- Reply with a JSON object only.
- Never include real or made-up personal names, schools, phone numbers, emails, links or prices.
- Never mention medical conditions or diagnoses.
- Do not name a school subject; describe only HOW someone learns or teaches.
- Vary length (5 to 40 words), tone (casual to formal), and who is speaking (younger pupil, teenager,
  university student, parent writing for their child).
- Each item must be clearly different from the others, not a reworded copy."""

KREOL_NOTE = ("Write natural Kreol Morisien as people in Mauritius type it, using the official spelling "
              "(Lortograf Kreol Morisien, e.g. 'mo', 'bizin', 'konpran', 'aprann', 'profeser'). Do not write "
              "French or Seychellois/Reunion Creole.")


def student_prompt(concept, lang, n):
    c = CONCEPTS[concept]
    if lang == 'mfe':
        return (f"{KREOL_NOTE}\nWrite {n} different things a student might type into a tutor-search chat to say they "
                f"{c['student']}. Return {{\"items\": [{{\"kreol\": \"...\", \"english\": \"faithful English meaning\"}}]}}")
    return (f"Write {n} different things a student might type into a tutor-search chat, in {LANGS[lang]}, to say they "
            f"{c['student']}. Return {{\"items\": [\"...\"]}}")


def tutor_prompt(concept, lang, n):
    c = CONCEPTS[concept]
    return (f"Write {n} different short descriptions a tutor might write on their profile, in {LANGS[lang]}, "
            f"saying they {c['tutor']}. First person, 1 to 3 sentences each. Return {{\"items\": [\"...\"]}}")


def _items(reply):
    items = reply.get('items') if isinstance(reply, dict) else None
    return items if isinstance(items, list) else []


def generate(call, per_lang=20, tutor_per_lang=6, concepts=None, pause=1.0, seed=7, log=print):
    """call(system, user) -> dict. Returns raw-pair rows."""
    rng = random.Random(seed)
    concepts = concepts or list(CONCEPTS)
    tutor_texts = {}       # concept -> [(group, text)]
    students = []          # (concept, lang, text, english_or_None)
    for concept in concepts:
        for lang in ('en', 'fr'):
            try:
                items = [t for t in _items(call(SYSTEM, tutor_prompt(concept, lang, tutor_per_lang))) if isinstance(t, str)]
            except Exception as e:
                log(f'  tutor {concept}/{lang}: Groq failed ({type(e).__name__}), skipped')
                items = []
            for k, t in enumerate(items):
                t = common.sm.scrub_for_training(t)
                if t:
                    tutor_texts.setdefault(concept, []).append((f'syn:{concept}:{lang}{k}', t))
            time.sleep(pause)
        for lang in ('en', 'fr', 'mfe'):
            try:
                items = _items(call(SYSTEM, student_prompt(concept, lang, per_lang)))
            except Exception as e:
                log(f'  student {concept}/{lang}: Groq failed ({type(e).__name__}), skipped')
                items = []
            for it in items:
                if lang == 'mfe':
                    if isinstance(it, dict) and it.get('kreol'):
                        students.append((concept, lang, common.sm.scrub_for_training(it['kreol']),
                                         common.sm.scrub_for_training(it.get('english') or '')))
                elif isinstance(it, str):
                    students.append((concept, lang, common.sm.scrub_for_training(it), None))
            time.sleep(pause)
        log(f'  {concept}: {len(tutor_texts.get(concept, []))} tutor texts, '
            f'{sum(1 for s in students if s[0] == concept)} student sentences')

    rows = []
    for concept, lang, text, english in students:
        if not text or not tutor_texts.get(concept):
            continue
        group, pos = rng.choice(tutor_texts[concept])
        contrast = [c for c in CONCEPTS[concept]['contrast'] if tutor_texts.get(c)]
        neg = rng.choice(tutor_texts[rng.choice(contrast)])[1] if contrast else ''
        reviewed = 'no' if lang == 'mfe' else 'yes'
        rows.append({'anchor': text, 'positive': pos, 'negative': neg, 'concept': concept, 'lang': lang,
                     'source': 'synthetic', 'group': group, 'reviewed': reviewed})
        if lang == 'mfe' and english:
            rows.append({'anchor': text, 'positive': english, 'negative': '', 'concept': concept, 'lang': 'mfe',
                         'source': 'kreol_synthetic', 'group': group, 'reviewed': 'no'})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--per-lang', type=int, default=20, help='student sentences per approach and language')
    ap.add_argument('--tutor-per-lang', type=int, default=6, help='tutor descriptions per approach and language')
    ap.add_argument('--concepts', nargs='*', help=f'subset of: {", ".join(CONCEPTS)}')
    ap.add_argument('--pause', type=float, default=1.0, help='seconds between Groq calls (rate limits)')
    ap.add_argument('--out', default=os.path.join(common.RAW_DIR, 'synthetic.csv'))
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    concepts = a.concepts or list(CONCEPTS)
    unknown = set(concepts) - set(CONCEPTS)
    if unknown:
        sys.exit(f'Unknown concepts: {sorted(unknown)}')
    if a.dry_run:
        c = concepts[0]
        print('SYSTEM:\n' + SYSTEM + '\n\nTUTOR:\n' + tutor_prompt(c, 'en', a.tutor_per_lang) +
              '\n\nSTUDENT (Kreol):\n' + student_prompt(c, 'mfe', a.per_lang))
        print(f'\n{len(concepts) * 5} Groq calls would be made.')
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(common.BACKEND, '.env'))
    except ImportError:
        pass
    import ai_prompt_matcher as apm
    if not apm.ai_available():
        sys.exit('Groq is not configured (AI_PROVIDER / AI_BASE_URL / AI_API_KEY / AI_MODEL in backend/.env).')
    rows = generate(lambda s, u: apm._call_llm(s, u, max_tokens=3000), a.per_lang, a.tutor_per_lang,
                    concepts, a.pause, a.seed)
    common.write_rows(a.out, rows)
    mfe = sum(1 for r in rows if r['lang'] == 'mfe')
    print(f'Wrote {len(rows)} rows to {a.out} ({mfe} Kreol rows marked reviewed=no: ask a native speaker to '
          f'check them and set reviewed=yes, or fix/delete them).')


if __name__ == '__main__':
    main()
