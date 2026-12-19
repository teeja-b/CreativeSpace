# Training EduConnect's matching model: step-by-step guide

This guide explains how to teach the matching model (`intfloat/multilingual-e5-base`) how *your* students and tutors describe learning, especially in Kreol Morisien.

All the code is already in the project. You don't need to write anything, only collect data and run commands.

**Nothing here changes the live app until step 6, when you point the app at the trained model yourself. You can undo that with one setting.**

---

## What training does, and when it's worth it

The app compares "how the student says they learn" with "how the tutor says they teach". Training shows the model many examples of descriptions that belong together ("I get lost easily" ↔ "I break every topic into small steps") and ones that don't. It also teaches it that Kreol and English sentences with the same meaning should land in the same place.

Train when you have **at least 500, ideally 1,000+ example pairs**, including **native-checked Kreol**. With less data the model just memorises the examples.

| Data source | Available | Quality |
|---|---|---|
| A. Real feedback from students | after you turn it on and build the feedback question (weeks–months) | best |
| B. Made-up examples written by Groq | today, about 10 minutes | good for English/French, Kreol needs checking |
| C. Kreol ↔ English pairs written by native speakers | as soon as someone writes them | the most valuable for Kreol |
| D. Your own hand-written examples | anytime | good |

**Realistic first run:** B + C. Later runs add A.

---

## 1. One-time setup (on your own computer, not the server)

Requirements: **8 GB RAM** (training uses about 4 GB), about **4 GB free disk** (libraries + model + trained copy). A GPU isn't needed.

Windows, in the `backend` folder:

```bat
cd C:\dev\educonnect-project\educonnect\backend
python -m venv .venv-train
.venv-train\Scripts\activate
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
pip install -r requirements-training.txt
```

Check it works (this downloads the model, about 1.1 GB, the first time):

```bat
python scripts\evaluate_semantic.py --models intfloat/multilingual-e5-base --out baseline_eval.md
```

Keep `baseline_eval.md`. It shows the original model's scores, which you'll compare against later.

**Add to your project's `.gitignore`** (training data can contain student text, and trained models are about 1 GB):

```
backend/models/
backend/scripts/semantic_training/data/raw/
backend/scripts/semantic_training/data/*.csv
backend/scripts/semantic_training/data/dataset_report.json
backend/scripts/semantic_training/kreol_pairs.csv
```

---

## 2. Collect data

All sources go into `backend/scripts/semantic_training/data/raw/` as CSV files. Kreol native pairs go in `kreol_pairs.csv`.

### A. Real student feedback (start this early, it takes time to build up)

**2A-1. Switch on collection** in the server's environment:

```
SEMANTIC_COLLECT_TRAINING_TEXT=true
SEMANTIC_TRAINING_TEXT_RETENTION_DAYS=30
```

With this on, when a student searches, the app keeps *how they said they learn* (links, emails and phone numbers removed) next to that list of results.
- It's **erased after 30 days** unless the student agrees to its use for training.
- Support needs (ADHD etc.), names and contact details are never kept.

**2A-2. Add the feedback question to the app.** The server side is ready, but the app doesn't ask yet. A good moment is after a completed lesson. The app sends:

```json
POST /api/match/feedback
{
  "tutor_id": 42,
  "recommendation_id": 1234,          // from response.matching.recommendation_id when the list was shown
  "consent": true,                    // checkbox 1: "Use my answers to improve recommendations"
  "training_consent": true,           // checkbox 2 (separate, optional): "You may also use how I described my
                                      //   learning to train the matching AI"
  "approach_matched": true,           // "Did this tutor's way of teaching suit you?"
  "suitable": true,
  "satisfaction": 5,                  // 1-5
  "would_book_again": true
}
```

The two checkboxes must be **separate and unticked by default**. Only rows with `training_consent: true` are ever used for training. Mention this use in your privacy policy.

**2A-3. Export** (the script only *reads* the database):

```bat
python scripts\semantic_training\export_feedback_pairs.py
```

It reads `DATABASE_URL` from `backend\.env` and writes `data\raw\feedback.csv`.
- "Suits" = `approach_matched` yes, or 4–5 stars with no complaint.
- "Doesn't suit" = `approach_matched` no, marked unsuitable, or 1–2 stars.

### B. Made-up examples from Groq

Preview the prompts first (no Groq calls are made):

```bat
python scripts\semantic_training\generate_synthetic_pairs.py --dry-run
```

Then generate:

```bat
python scripts\semantic_training\generate_synthetic_pairs.py --per-lang 20
```

- It uses your existing Groq settings from `.env` and makes about 70 calls (14 teaching approaches × 5). Takes about 5–10 minutes.
- For each approach it writes tutor descriptions (English and French) and student sentences (English, French, Kreol + English meaning).
- Result: `data\raw\synthetic.csv`, roughly 1,000 rows, about half of them Kreol (needing review, see below).
- Run it again with `--seed 8 --out data\raw\synthetic2.csv` for more variety.

**Kreol rows are marked `reviewed=no` and left out of training until a native speaker checks them** (Groq's Kreol is often wrong or too French). Open the CSV in Excel, read every row with `lang = mfe`, then:
- if correct: change `reviewed` to `yes`
- if nearly right: fix the Kreol, then change `reviewed` to `yes`
- if wrong: delete the row

Save as **"CSV UTF-8"** so accents and special characters survive.

### C. Kreol ↔ English pairs from native speakers (most important for Kreol)

```bat
copy scripts\semantic_training\kreol_pairs_template.csv scripts\semantic_training\kreol_pairs.csv
```

Fill one row per sentence:

| kreol | english | concept | reviewed_by |
|---|---|---|---|
| Mo bizin enn profeser pasian ki explik mwa dousman. | I need a patient teacher who explains to me slowly. | patient_step_by_step | Asha |

- Write the way students actually type: short forms, mixed French/English words, no capital letters, typos. That's what the app receives.
- `concept` is one of: `visual, auditory, hands_on, reading_writing, patient_step_by_step, exam_focused, real_world, structured, discussion, independent_practice, encouraging, challenge_fast, short_focused_sessions, language_support` (or leave empty).
- `reviewed_by` must be filled (a name or initials), or the row is ignored.
- The five example rows in the template were written by a non-native speaker. Check them like everything else.
- Target: 200–500 rows, spread over all approaches.

### D. Your own examples (optional)

Create `data\raw\manual.csv` with this header and one pair per row:

```
anchor,positive,negative,concept,lang,source,group,reviewed
"I need lots of past papers before my SC exams","I focus on past papers and exam timing","I like relaxed lessons with real-life stories",exam_focused,en,manual,manual1,yes
```

`negative` can be empty. Rows with the same `group` are kept together in the split.

---

## 3. Build the dataset

```bat
python scripts\semantic_training\build_dataset.py
```

What it does:
- merges every source
- removes contact details, duplicates and very short texts
- **leaves out unreviewed Kreol**
- **removes anything too close to the test sentences** (so the test stays fair)
- sets aside about 15% as a held-out **dev** set that is never trained on
- adds a "doesn't suit" example to each pair

Read the printed report:
- `train_rows`: aim for 500+.
- `dev_rows`: must not be 0.
- `train_by_lang`: you want a real number of `mfe` rows, otherwise training won't help Kreol.
- `dropped`: why rows were removed. Lots of `kreol_not_reviewed` means reviewing is still to do.

Real feedback about tutors that appear in the hand-labelled test set goes to dev, not training, so the test stays honest. Once you have hundreds of real pairs, add `--train-on-eval-tutors` to use them for training too, and rely on the dev set and the live comparison (step 6) instead.

---

## 4. Train

```bat
python scripts\semantic_training\train_semantic.py --model-id educonnect-e5-v1
```

It always starts from the **original** model. In order, it:
1. measures the original on the dev set and the labelled test set
2. trains (default 2 passes, learning rate 2e-5, batch 16; the large vocabulary table is kept frozen, which saves memory and protects French/Kreol)
3. measures again
4. saves everything to `backend\models\educonnect-e5-v1\`

Time: roughly 200–600 pairs a minute per pass, depending on the laptop. 1,000 pairs × 2 passes is typically **5–15 minutes**, plus 1–2 minutes of measuring.

At the end it prints a verdict:
- **USE**: better on the held-out dev set, better somewhere on the labelled set, and no language worse by more than 0.03.
- **DO NOT USE YET**: keep the original model and collect more or better data.

Options:

| Option | When |
|---|---|
| `--epochs 3` | lots of data (2,000+) and the verdict was close |
| `--batch-size 8` | out-of-memory error |
| `--learning-rate 1e-5` | results got worse in one language |
| `--train-word-embeddings` | almost never; needs about 3× the memory |

---

## 5. Check the result yourself

Open `backend\models\educonnect-e5-v1\training_report.md`. It shows:
- the verdict
- original vs trained scores in English / French / Kreol
- how well languages agree with each other
- the **top 5 tutors in the 8 test scenarios** with the trained model, including the "patient maths learner" case

Optionally, compare side by side with the step 1 baseline:

```bat
python scripts\evaluate_semantic.py --models intfloat/multilingual-e5-base models\educonnect-e5-v1 --out compare.md
```

Also try a few real searches by hand on a **local** copy of the backend (step 6 settings, but on your computer), in all three languages.

---

## 6. Use it in the app

1. **Copy the model folder to the server.** Don't commit it to git (about 1 GB).
   - Cloud Run / Docker: copy it into the image, e.g. `COPY models/educonnect-e5-v1 /app/models/educonnect-e5-v1`.
   - A normal server: copy the folder over.
2. **Set:**
   ```
   SEMANTIC_MODEL=/app/models/educonnect-e5-v1
   ```
   The similarity floor and ceiling are read from `educonnect_model.json` inside the folder. **Remove** any `SEMANTIC_SIM_FLOOR` / `SEMANTIC_SIM_CEIL` lines, because they would override them. `SEMANTIC_WEIGHT` stays as it is. The report suggests a value; change it only if you agree with the numbers.
3. **Restart.** The server re-creates every tutor's vector for the new model by itself. To force it immediately, call `POST /api/admin/matching/precompute` as admin.
4. **Watch:**
   - `GET /api/admin/matching/semantic-status` should show the new `model_id`.
   - Note the numbers on `GET /api/admin/matching/evaluation` for the month before and after the switch: booking conversion, "approach matched" rate, satisfaction. With `SEMANTIC_AB_BASELINE_SHARE=0.2`, 20% of students keep the original ranking (no semantic step) as a fixed reference.

**To roll back:** set `SEMANTIC_MODEL=intfloat/multilingual-e5-base` (or delete the line) and restart. The old vectors are still stored, so nothing needs recomputing.

---

## 7. Retraining later

Every few months, or after a few hundred new feedback answers:
1. Export feedback again (step 2A-3). Keep your Groq and Kreol files.
2. Build (step 3), then train **from the original model** with a new id, e.g. `--model-id educonnect-e5-v2`.
3. Compare v2's report with v1's. Switch only if it's better.

Rules:
- Never train automatically, and never change weights automatically.
- Always keep a held-out dev set.
- Always keep the previous model folder until the new one has proven itself.

---

## Troubleshooting

| Message | Fix |
|---|---|
| `Only N training pairs` | Collect more data, or for a test run add `--min-train-rows 0` (don't deploy that model) |
| Out of memory / computer freezes | `--batch-size 8`, close other programs |
| `Groq is not configured` | Check the `AI_*` lines in `backend\.env` |
| Many rows dropped as `kreol_not_reviewed` | Review Kreol rows (step 2B) or fill `reviewed_by` (2C) |
| `dev set is empty` | Add more data, ideally more groups (different tutors / descriptions) |
| Verdict DO NOT USE | Normal with little data. Look at which language got worse and add data for it |
| `Could not read feedback` | Run `migration_semantic_matching.sql` in Supabase; check `DATABASE_URL` |

## Privacy checklist

- [ ] Collection (`SEMANTIC_COLLECT_TRAINING_TEXT`) is only switched on once the privacy policy mentions it.
- [ ] The training checkbox is separate from the feedback checkbox and unticked by default.
- [ ] Exported CSVs and `kreol_pairs.csv` stay on your computer, not in git and not shared.
- [ ] Delete old exported CSVs after training.
- [ ] Deleting a student account deletes their recommendation history, feedback and stored text (database cascade on Supabase/PostgreSQL). Already-exported CSVs and trained models are not affected, so delete old exports after each training.

## Files

| File | What it does |
|---|---|
| `common.py` | CSV format and the 14 teaching approaches |
| `export_feedback_pairs.py` | Real feedback → pairs (read-only) |
| `generate_synthetic_pairs.py` | Groq-written examples |
| `kreol_pairs_template.csv` | Template for native-speaker pairs |
| `build_dataset.py` | Clean, check, split → `data/train.csv`, `data/dev.csv` |
| `train_semantic.py` | Train, measure, save, verdict |
| `../evaluate_semantic.py` | The labelled test (also works on a trained folder) |
| `../../tests/test_semantic_training.py` | Tests for all of the above (`SEMANTIC_TRAINING_SMOKE=1` runs a real mini-training) |
