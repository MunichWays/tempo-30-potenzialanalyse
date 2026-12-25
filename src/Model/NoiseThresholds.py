from dataclasses import dataclass


# Levels in dB(A) from which a residential building counts as loud, unless a
# region defines its own (``noise_thresholds:`` in its YAML). 65 / 55 are the
# usual trigger values of the noise action planning. Note: the guide values of
# the Lärmschutz-Richtlinien-StV refer to assessment levels (RLS-19) at
# residential buildings, not to Lden / Lnight.
DEFAULT_BASE_DB = (("lden", 65.0), ("lnight", 55.0))


@dataclass(frozen=True)
class NoiseThresholds:
    """
    Noise levels in dB(A) per indicator, as (indicator, level) pairs.

    * ``base``: from this level a residential building counts as loud and
      justifies noise potential for its segment (e.g. the Grundanhaltswert of
      a noise action plan).
    * ``priority``: optional higher level that marks a building as
      prioritised (e.g. the Anhaltswert zur Priorisierung). It does not change
      the potential.
    """
    base: tuple[tuple[str, float], ...] = DEFAULT_BASE_DB
    priority: tuple[tuple[str, float], ...] | None = None

    @property
    def base_db(self) -> dict[str, float]:
        return dict(self.base)

    @property
    def priority_db(self) -> dict[str, float] | None:
        return dict(self.priority) if self.priority is not None else None


DEFAULT_NOISE_THRESHOLDS = NoiseThresholds()
