"""
Merge every training source into train.csv and dev.csv.

Steps
  1. Read data/raw/*.csv (raw-pair format, see common.py) and kreol_pairs.csv (native-speaker pairs).
  2. Clean: remove links / emails / phone numbers, collapse spaces, drop very short or identical texts.
  3. Kreol rows must be checked by a native speaker (reviewed=yes, or reviewed_by filled in kreol_pairs.csv);
     unreviewed ones are left out unless --allow-unreviewed-kreol.
  4. Remove duplicates, and remove anything close to the evaluation sentences in
     scripts/evaluate_semantic.py, so that evaluation stays a fair test.
  5. Split by group (a whole tutor, or one made-up tutor description, goes to one side only).
     Feedback about tutors that are labelled in the evaluation set goes to dev by default
     (--train-on-eval-tutors to change that once you have plenty of real feedback).
  6. Fill missing negatives with a tutor text from a contrasting approach (same split only).

    python scripts/semantic_training/build_dataset.py
"""
import argparse
import glob
import json
import os
import random
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
from common import CONCEPTS, sm  # noqa: E402

OUT_COLUMNS = ['anchor', 'positive', 'negative', 'concept', 'lang', 'source', 'group']


def _evaluation_texts():
    import evaluate_semantic as ev
    texts = [q for langs in ev.QUERIES.values() for q in langs.values()]
    labelled = set().union(*ev.RELEVANT.values())
    return texts, labelled


def load_sources(raw_dir, kreol_file):
    rows = []
    for path in sorted(glob.glob(os.path.join(raw_dir, '*.csv'))):
        for r in common.read_rows(path):
            r['_file'] = os.path.basename(path)
            rows.append(r)
    if kreol_file and os.path.exists(kreol_file):
        for i, r in enumerate(common.read_rows(kreol_file)):
            rows.append({'anchor': r.get('kreol'), 'positive': r.get('english'), 'negative': '',
                         'concept': (r.get('concept') or '').strip(), 'lang': 'mfe', 'source': 'kreol_manual',
                         'group': f'kreol:{i}', 'reviewed': 'yes' if (r.get('reviewed_by') or '').strip() else 'no',
                         '_file': os.path.basename(kreol_file)})
    return rows


def build(rows, dev_share=0.15, seed=13, allow_unreviewed_kreol=False, train_on_eval_tutors=False,
          min_chars=12, eval_texts=None, labelled_tutors=None, fill_negatives=True):
    if eval_texts is None or labelled_tutors is None:
        et, lt = _evaluation_texts()
        eval_texts = et if eval_texts is None else eval_texts
        labelled_tutors = lt if labelled_tutors is None else labelled_tutors
    dropped = Counter()
    clean, seen = [], set()
    for r in rows:
        a = sm.scrub_for_training(r.get('anchor'))
        p = sm.scrub_for_training(r.get('positive'))
        n = sm.scrub_for_training(r.get('negative')) or ''
        lang = (r.get('lang') or 'unknown').strip()
        concept = (r.get('concept') or '').strip()
        if not a or not p or len(a) < min_chars or len(p) < min_chars:
            dropped['too_short_or_empty'] += 1
            continue
        if common.norm(a) == common.norm(p):
            dropped['anchor_equals_positive'] += 1
            continue
        if concept and concept not in CONCEPTS:
            concept = ''
        if lang == 'mfe' and (r.get('reviewed') or '').strip().lower() != 'yes' and not allow_unreviewed_kreol:
            dropped['kreol_not_reviewed'] += 1
            continue
        if any(common.similar(t, e) for t in (a, p, n) if t for e in eval_texts):
            dropped['too_close_to_evaluation_sentence'] += 1
            continue
        key = (common.norm(a), common.norm(p))
        if key in seen:
            dropped['duplicate'] += 1
            continue
        seen.add(key)
        if n and common.norm(n) == common.norm(p):
            n = ''
        clean.append({'anchor': a, 'positive': p, 'negative': n, 'concept': concept, 'lang': lang,
                      'source': (r.get('source') or 'manual').strip(), 'group': (r.get('group') or '').strip() or f'row:{len(clean)}'})

    def to_dev(g):
        if not train_on_eval_tutors and g.startswith('tutor:'):
            try:
                if int(g.split(':', 1)[1]) in labelled_tutors:
                    return True
            except ValueError:
                pass
        h = int(common.hashlib.sha256(f'{seed}:{g}'.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
        return h < dev_share
    train = [r for r in clean if not to_dev(r['group'])]
    dev = [r for r in clean if to_dev(r['group'])]

    if fill_negatives:
        rng = random.Random(seed)
        for part in (train, dev):
            pool = {}
            for r in part:
                if r['concept'] and r['source'] != 'kreol_manual' and r['source'] != 'kreol_synthetic':
                    pool.setdefault(r['concept'], []).append(r['positive'])
            for r in part:
                if r['negative']:
                    continue
                options = [c for c in CONCEPTS.get(r['concept'], {}).get('contrast', []) if pool.get(c)]
                if options:
                    r['negative'] = rng.choice(pool[rng.choice(options)])
            # every row needs a negative column value for training; fall back to another group's positive
            for r in part:
                if r['negative'] or len(part) < 2:
                    continue
                for _ in range(20):          # random tutor text from another group (cheap, no full scan)
                    o = rng.choice(part)
                    if o['group'] != r['group'] and common.norm(o['positive']) != common.norm(r['positive']):
                        r['negative'] = o['positive']
                        break
    report = {
        'input_rows': len(rows), 'kept': len(clean), 'dropped': dict(dropped),
        'train_rows': len(train), 'dev_rows': len(dev),
        'train_groups': len({r['group'] for r in train}), 'dev_groups': len({r['group'] for r in dev}),
        'group_overlap': len({r['group'] for r in train} & {r['group'] for r in dev}),
        'train_by_lang': dict(Counter(r['lang'] for r in train)), 'dev_by_lang': dict(Counter(r['lang'] for r in dev)),
        'train_by_source': dict(Counter(r['source'] for r in train)),
        'train_by_concept': dict(Counter(r['concept'] or '-' for r in train)),
        'rows_without_negative': sum(1 for r in train + dev if not r['negative']),
    }
    return train, dev, report


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--raw-dir', default=common.RAW_DIR)
    ap.add_argument('--kreol-file', default=os.path.join(common.HERE, 'kreol_pairs.csv'))
    ap.add_argument('--out-dir', default=common.DATA_DIR)
    ap.add_argument('--dev-share', type=float, default=0.15)
    ap.add_argument('--seed', type=int, default=13)
    ap.add_argument('--allow-unreviewed-kreol', action='store_true')
    ap.add_argument('--train-on-eval-tutors', action='store_true')
    a = ap.parse_args()
    rows = load_sources(a.raw_dir, a.kreol_file)
    if not rows:
        sys.exit(f'No data found in {a.raw_dir} or {a.kreol_file}. See TRAINING_GUIDE.md, step 2.')
    train, dev, report = build(rows, a.dev_share, a.seed, a.allow_unreviewed_kreol, a.train_on_eval_tutors)
    common.write_rows(os.path.join(a.out_dir, 'train.csv'), train, OUT_COLUMNS)
    common.write_rows(os.path.join(a.out_dir, 'dev.csv'), dev, OUT_COLUMNS)
    report['train_sha256'] = common.file_sha256(os.path.join(a.out_dir, 'train.csv'))
    with open(os.path.join(a.out_dir, 'dataset_report.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2)
    print(json.dumps(report, indent=2))
    if report['train_rows'] < 500:
        print(f"\nWarning: only {report['train_rows']} training pairs. Aim for 500-1,000+ before trusting a trained model.")
    if not report['dev_rows']:
        print('\nWarning: dev set is empty, so training cannot be checked on held-out data. Add more data.')
    if report['dropped'].get('kreol_not_reviewed'):
        print(f"\n{report['dropped']['kreol_not_reviewed']} Kreol rows were left out because no native speaker has "
              f"reviewed them yet (set reviewed=yes, or reviewed_by in kreol_pairs.csv).")


if __name__ == '__main__':
    main()
