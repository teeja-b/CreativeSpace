"""
Fine-tune the embedding model on train.csv, check it on dev.csv and on the labelled evaluation set,
and save it as a folder the app can load with SEMANTIC_MODEL=<folder>.

What it does
  1. Loads the ORIGINAL model (always start from it, not from an earlier trained copy).
  2. Measures it: dev set (held-out pairs) and the labelled evaluation set (EN / FR / Kreol).
  3. Trains with MultipleNegativesRankingLoss: each student text should be closer to its suitable tutor
     text than to every other tutor text in the batch (and to its "negative").
  4. Measures again, works out the new similarity floor / ceiling and a suggested weight.
  5. Saves the model + educonnect_model.json + training_report.md and prints a verdict.
     Nothing in the app changes until you point SEMANTIC_MODEL at the folder yourself.

    python scripts/semantic_training/train_semantic.py                        # defaults
    python scripts/semantic_training/train_semantic.py --epochs 3 --batch-size 32
"""
import argparse
import json
import os
import random
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
from common import sm  # noqa: E402

# A labelled-set language may drop by at most this much nDCG@5 before the verdict says "do not use".
MAX_LANGUAGE_DROP = 0.03


class _InMemoryEmbedder:
    """Adapter: lets evaluate_semantic score a SentenceTransformer object that is still in memory."""

    def __init__(self, model, qp, pp):
        self.model, self.qp, self.pp = model, qp, pp

    def embed(self, texts, kind='passage'):
        prefix = self.qp if kind == 'query' else self.pp
        vecs = self.model.encode([prefix + t for t in texts], normalize_embeddings=True, show_progress_bar=False)
        return [list(map(float, v)) for v in vecs]


def _st_imports():
    """New module locations (sentence-transformers 6+), falling back to the old ones (3.x - 5.x)."""
    try:
        from sentence_transformers import SentenceTransformer, SentenceTransformerTrainer, SentenceTransformerTrainingArguments
    except ImportError:
        sys.exit('Training libraries missing. Run: pip install -r requirements-training.txt')
    try:
        from sentence_transformers.sentence_transformer import losses
        from sentence_transformers.sentence_transformer.training_args import BatchSamplers
        from sentence_transformers.sentence_transformer.evaluation import InformationRetrievalEvaluator
    except ImportError:
        from sentence_transformers import losses
        from sentence_transformers.training_args import BatchSamplers
        from sentence_transformers.evaluation import InformationRetrievalEvaluator
    return SentenceTransformer, SentenceTransformerTrainer, SentenceTransformerTrainingArguments, losses, BatchSamplers, InformationRetrievalEvaluator


def _warmup_args(ratio=0.1):
    """Transformers 5+ takes the warm-up share as a float in warmup_steps; 4.x uses warmup_ratio."""
    try:
        import transformers
        major = int(transformers.__version__.split('.')[0])
    except (ImportError, ValueError):
        major = 4
    return {'warmup_steps': ratio} if major >= 5 else {'warmup_ratio': ratio}


def freeze_word_embeddings(model):
    """Stop training the token-embedding table. Returns the number of frozen weights."""
    frozen = 0
    for name, module in model.named_modules():
        if name.endswith('embeddings') and hasattr(module, 'word_embeddings'):
            for p in module.parameters():
                if p.requires_grad:
                    p.requires_grad = False
                    frozen += p.numel()
    return frozen


def load_pairs(path, qp, pp):
    rows = [r for r in common.read_rows(path) if r.get('anchor') and r.get('positive')] if os.path.exists(path) else []
    with_neg = all(r.get('negative') for r in rows) and rows
    data = []
    for r in rows:
        d = {'anchor': qp + r['anchor'], 'positive': pp + r['positive']}
        if with_neg:
            d['negative'] = pp + r['negative']
        data.append(d)
    return rows, data


def ir_evaluator(rows, qp, pp, IRE, name='dev'):
    """Each dev student text must find its suitable tutor text among all dev tutor texts."""
    if not rows:
        return None
    corpus, cid = {}, {}
    for r in rows:
        for t in (r['positive'], r.get('negative')):
            if t and t not in cid:
                cid[t] = f'd{len(cid)}'
                corpus[cid[t]] = pp + t
    queries, relevant, qids = {}, {}, {}
    for r in rows:
        key = qids.setdefault(r['anchor'], f'q{len(qids)}')
        queries[key] = qp + r['anchor']
        relevant.setdefault(key, set()).add(cid[r['positive']])
    return IRE(queries=queries, corpus=corpus, relevant_docs=relevant, name=name, ndcg_at_k=[5], mrr_at_k=[10],
               accuracy_at_k=[1, 5], precision_recall_at_k=[5], map_at_k=[10], show_progress_bar=False)


def _dev_summary(evaluator, model):
    if evaluator is None:
        return None
    res = evaluator(model)
    pick = {}
    for k, v in res.items():
        for short in ('ndcg@5', 'mrr@10', 'accuracy@1', 'recall@5'):
            if k.endswith(short):
                pick[short] = round(float(v), 4)
    return pick


def labelled_eval(embedder, name):
    import evaluate_semantic as ev
    tutors = ev.load_tutors()
    res, tvec = ev.evaluate_model(name, embedder, tutors, sm.config()['min_tutor_chars'])
    d = res['distribution']
    rows, best = ev.weight_study(name, embedder, tutors, tvec, d['suggested_floor'], d['suggested_ceil'])
    res['weights'], res['recommended'] = rows, best
    res['comparison'] = ev.compare_rankings(embedder, tutors, tvec, d['suggested_floor'], d['suggested_ceil'],
                                            best['weight'] if best else 0.2)
    return res


def verdict(before, after, dev_before, dev_after):
    reasons, ok = [], True
    if dev_before and dev_after:
        diff = dev_after['ndcg@5'] - dev_before['ndcg@5']
        reasons.append(f"held-out pairs nDCG@5 {dev_before['ndcg@5']} -> {dev_after['ndcg@5']} ({diff:+.3f})")
        if diff <= 0:
            ok = False
    else:
        reasons.append('no dev set: improvement on unseen data could not be checked')
        ok = False
    improved = False
    for lang in ('en', 'fr', 'mfe'):
        b, a = before['per_language'][lang]['ndcg5'], after['per_language'][lang]['ndcg5']
        reasons.append(f'labelled set {lang} nDCG@5 {b} -> {a} ({a - b:+.3f})')
        if a < b - MAX_LANGUAGE_DROP:
            ok = False
        if a > b:
            improved = True
    if not improved:
        ok = False
    return ('USE: better than the original on held-out data and no language got clearly worse' if ok else
            'DO NOT USE YET: keep the original model (see the numbers below)'), reasons


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--train', default=os.path.join(common.DATA_DIR, 'train.csv'))
    ap.add_argument('--dev', default=os.path.join(common.DATA_DIR, 'dev.csv'))
    ap.add_argument('--base-model', default=sm.DEFAULT_MODEL)
    ap.add_argument('--model-id', help='short name stored with the vectors, e.g. educonnect-e5-v1')
    ap.add_argument('--out', help='output folder (default backend/models/<model-id>)')
    ap.add_argument('--epochs', type=int, default=2)
    ap.add_argument('--learning-rate', type=float, default=2e-5)
    ap.add_argument('--batch-size', type=int, default=16)
    ap.add_argument('--max-seq-length', type=int, default=128)
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--train-word-embeddings', action='store_true',
                    help='also train the 250k-word vocabulary table (needs ~3x the memory; rarely helps with small data)')
    ap.add_argument('--min-train-rows', type=int, default=100, help='refuse to train on less (use 0 for a smoke test)')
    a = ap.parse_args()

    if sm.load_model_metadata(a.base_model):
        print('Warning: --base-model is already a trained EduConnect model. Retraining from the original '
              f'({sm.DEFAULT_MODEL}) with all your data is usually better.')
    model_id = a.model_id or f"educonnect-{os.path.basename(a.base_model.rstrip('/')).replace('multilingual-', '')}-" \
                             f"{datetime.now().strftime('%Y%m%d')}"
    out = a.out or os.path.join(common.BACKEND, 'models', model_id)
    qp, pp = common.model_prefixes(a.base_model)
    train_rows, train_data = load_pairs(a.train, qp, pp)
    dev_rows, _ = load_pairs(a.dev, qp, pp)
    if len(train_rows) < max(1, a.min_train_rows):
        sys.exit(f'Only {len(train_rows)} training pairs in {a.train}. Build more data first (TRAINING_GUIDE.md step 2), '
                 f'or pass --min-train-rows 0 for a smoke test.')

    ST, Trainer, Args, losses, BatchSamplers, IRE = _st_imports()
    from datasets import Dataset
    import torch
    random.seed(a.seed)
    torch.manual_seed(a.seed)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    print(f'Loading {a.base_model} on {device} ...')
    model = ST(a.base_model, device=device)
    model.max_seq_length = a.max_seq_length

    if not a.train_word_embeddings:
        frozen = freeze_word_embeddings(model)
        total = sum(p.numel() for p in model.parameters())
        print(f'Vocabulary table frozen ({frozen / 1e6:.0f}M of {total / 1e6:.0f}M weights): less memory, and the '
              f'multilingual vocabulary (French, Kreol) is protected from small-data drift.')
    evaluator = ir_evaluator(dev_rows, qp, pp, IRE)
    print('Measuring the original model ...')
    dev_before = _dev_summary(evaluator, model)
    before = labelled_eval(_InMemoryEmbedder(model, qp, pp), a.base_model)

    args = Args(output_dir=os.path.join(out, '_checkpoints'), num_train_epochs=a.epochs,
                per_device_train_batch_size=a.batch_size, learning_rate=a.learning_rate, **_warmup_args(0.1),
                batch_sampler=BatchSamplers.NO_DUPLICATES, seed=a.seed, fp16=False, use_cpu=(device == 'cpu'),
                eval_strategy='epoch' if evaluator else 'no', save_strategy='no', logging_steps=10, report_to=[])
    trainer = Trainer(model=model, args=args, train_dataset=Dataset.from_list(train_data),
                      loss=losses.MultipleNegativesRankingLoss(model), evaluator=evaluator)
    t0 = time.time()
    trainer.train()
    minutes = round((time.time() - t0) / 60, 1)

    print('Measuring the trained model ...')
    dev_after = _dev_summary(evaluator, model)
    after = labelled_eval(_InMemoryEmbedder(model, qp, pp), model_id)
    decision, reasons = verdict(before, after, dev_before, dev_after)

    model.save(out)
    d = after['distribution']
    meta = {
        'model_id': model_id[:120], 'base_model': a.base_model, 'query_prefix': qp, 'passage_prefix': pp,
        'sim_floor': d['suggested_floor'], 'sim_ceil': d['suggested_ceil'],
        'recommended_weight': after['recommended']['weight'] if after.get('recommended') else None,
        'trained_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'train_rows': len(train_rows), 'dev_rows': len(dev_rows), 'train_sha256': common.file_sha256(a.train),
        'frozen_word_embeddings': not a.train_word_embeddings, 'epochs': a.epochs, 'learning_rate': a.learning_rate, 'batch_size': a.batch_size, 'seed': a.seed,
        'training_minutes': minutes, 'verdict': decision,
        'dev_before': dev_before, 'dev_after': dev_after,
        'labelled_before': before['per_language'], 'labelled_after': after['per_language'],
    }
    with open(os.path.join(out, sm.METADATA_FILE), 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=2)
    import shutil
    shutil.rmtree(os.path.join(out, '_checkpoints'), ignore_errors=True)

    lines = [f'# {model_id}', '', f'**Verdict: {decision}**', ''] + [f'- {r}' for r in reasons] + [
        '', f"Trained from `{a.base_model}` on {len(train_rows)} pairs ({len(dev_rows)} held out), "
            f"{a.epochs} epochs, lr {a.learning_rate}, batch {a.batch_size}, {minutes} min.", '',
        '| | Original | Trained |', '|---|---|---|']
    for lang in ('en', 'fr', 'mfe'):
        for m in ('mrr', 'recall5', 'ndcg5'):
            lines.append(f"| {lang} {m} | {before['per_language'][lang][m]} | {after['per_language'][lang][m]} |")
    lines += [f"| EN-FR agreement | {before['cross_language']['en_vs_fr']} | {after['cross_language']['en_vs_fr']} |",
              f"| EN-Kreol agreement | {before['cross_language']['en_vs_mfe']} | {after['cross_language']['en_vs_mfe']} |",
              '', f"Settings for this model: SEMANTIC_MODEL={out}  (floor {meta['sim_floor']} / ceiling {meta['sim_ceil']} "
                  f"are read from {sm.METADATA_FILE}); suggested SEMANTIC_WEIGHT={meta['recommended_weight']}.", '',
              'Top 5 per scenario with the trained model (tutor_profile id, * = suits the learner type):', '',
              '| Scenario | Original ranking | Hybrid (trained) | Relevant in top 5 |', '|---|---|---|---|']
    for c in after['comparison']:
        lines.append(f"| {c['scenario']} | {c['baseline']} | {c['hybrid']} | {c['relevant_in_top5'][0]} -> {c['relevant_in_top5'][1]} |")
    lines += ['', 'Note: the labelled set is small and was labelled by hand; treat it as a sanity check. '
                  'The real test is the A/B comparison on /api/admin/matching/evaluation.']
    with open(os.path.join(out, 'training_report.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    print('\n'.join(['', '=' * 70, decision] + reasons + [f'Saved to {out}', 'Full report: ' +
                     os.path.join(out, 'training_report.md'), '=' * 70]))


if __name__ == '__main__':
    main()