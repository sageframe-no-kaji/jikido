"""Settings read from the environment once, at startup."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Where the dataset lives and the secrets that guard writes."""

    data_dir: Path
    push_token: str | None
    edit_password: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        """Build settings from JIKIDO_* variables; an empty secret counts as unset."""
        return cls(
            data_dir=Path(os.environ.get("JIKIDO_DATA_DIR", "data")),
            push_token=os.environ.get("JIKIDO_PUSH_TOKEN") or None,
            edit_password=os.environ.get("JIKIDO_EDIT_PASSWORD") or None,
        )
