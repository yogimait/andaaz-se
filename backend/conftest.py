import os

# Must run before main/config are imported by any test module.
os.environ.setdefault("USE_STUBS", "true")
os.environ.setdefault("STUB_STAGE_DELAY_SECONDS", "0")
