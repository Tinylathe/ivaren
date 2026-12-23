import os
from pathlib import Path

# Tests never read the real user's settings: point the per-user config layer at a fixture.
os.environ["IVAREN_USER_CONFIG"] = str(Path(__file__).parent / "fixtures" / "user_config.toml")
