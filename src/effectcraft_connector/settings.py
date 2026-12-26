"""Settings of this machine, each with an environment override."""

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    effectcraft_cli: Path = field(
        default_factory=lambda: Path(
            os.getenv("EFFECTCRAFT_CLI") or r"C:\Program Files\ArtCraft\EffectCraft\effectcraft-cli.exe"
        )
    )
