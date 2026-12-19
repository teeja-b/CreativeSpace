Training data lives here and is NOT committed to git (it may contain student text).

raw/          one CSV per source (feedback.csv, synthetic.csv, manual.csv ...), raw-pair format (common.py)
train.csv     built by build_dataset.py
dev.csv       built by build_dataset.py (held out, never trained on)
