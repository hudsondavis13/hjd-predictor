import os

# Keep the API from training the props models in a background thread during tests.
os.environ.setdefault("HJD_WARMUP", "0")
