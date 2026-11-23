"""The configuration of a simulator: the time step, the wake model and the water density."""

from __future__ import annotations

from dataclasses import dataclass, field

from hydrosandbox._checks import check_positive, check_real, check_type, refused
from hydrosandbox._site import caller_site
from hydrosandbox.solver.reference.kernels import WAKE_CORE
from hydrosandbox.solver.reference.march import TE_FRACTION_RANGE, check_wake_core


@dataclass(frozen=True)
class Lattice:
    """The ring wake of `katz1991` §13.12.

    - `te_fraction`: the part of the path of the trailing edge in one step at which the aft
      corners of the trailing-edge rings are put, inside 0.2 to 0.3, on the node line (design
      19.23 rule D): the size is `katz1991` §13.12, the direction has no source.
    - `wake_length_m`: the length of the wake of a march behind each trailing edge, or None:
      the distance along body x from the foremost to the aftmost trailing edge of the lifting
      parts (at zero joint angles), plus 2 times the largest span of the lattice of a lifting
      part. So the wake of each part reaches 2 lattice spans behind the last surface (design
      9.3: "a resolved wake of 1.5 to 2 spans behind the last surface"; `alvarez2024a` §IV.A:
      the lift converged after about two span-distances). A free tip width makes a lattice
      shorter than its part, so this is less than 2 spans of the part: 1.94 on the reference
      boat (lattice 0.776 m, part 0.8 m), 1.78 for a part of four strips, 1.60 for two strips
      and 1.33 for one strip (two free tips at 0.25). A captive case uses a straight wake of
      100 lattice spans in its place.
    - `wake_core`: `delta_v` of `walree1999` §5.2, one setting for the wake core and the
      junction core. The wake core (design 19.15): the core diameter of a wake segment over the
      size of its wake element; the wake segments have a solid-body core at the collocation
      points of the other lifting parts (the control points of the source) and at the middles
      of their bound segments (the loads; a choice of this design with no source, design
      19.16). The junction core (design 19.17, rule C; no source, the reference is the flat T
      of design 19.17): at the middles of the chordwise bound segments only (the loads; design
      19.19, decision 1, no source), a bound segment of another lifting part has the same core
      law, with the smaller radius of the two segments (`kernels.bound_core`); the circulation
      does not change. Default 1.0, the practical value of the source (`kernels.WAKE_CORE`);
      the source also says: "For a larger delta_v value the induced velocity reduces too
      much". 0 gives neither core; a value below 0 is refused. No upper limit is set.
    """

    # 0.2: the lower end of the range of `katz1991` §13.12, chosen from the Wagner case of stage
    # 2a (2-D stand-in, 8 rings; bisplinghoff1955 eq. 5-369): at U t / c = 0.5 the lift is
    # 4.76 % above the Wagner function with 0.2, 7.09 % with 0.25 and 9.07 % with 0.3. The trend
    # of these three values suggests a smaller difference below 0.2, but no run below 0.2 exists
    # and a value below 0.2 is outside the source.
    te_fraction: float = 0.2
    wake_length_m: float | None = None
    wake_core: float = WAKE_CORE
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, "Lattice"
        fraction = check_real(owner, "te_fraction", self.te_fraction, site)
        low, high = TE_FRACTION_RANGE
        if not low <= fraction <= high:
            raise refused(
                owner,
                f"te_fraction={fraction:g} is outside the range of `katz1991` §13.12 ({low:g} to "
                f"{high:g})",
                site,
                field="te_fraction",
                value=fraction,
            )
        object.__setattr__(self, "te_fraction", fraction)
        if self.wake_length_m is not None:
            length = check_positive(owner, "wake_length_m", self.wake_length_m, site)
            object.__setattr__(self, "wake_length_m", length)
        object.__setattr__(self, "wake_core", check_wake_core(owner, self.wake_core, site))


@dataclass(frozen=True)
class Config:
    """The configuration of a simulator.

    - `dt_s`: the time step; equal to the `dt_s` of the mesh plan (the plan sets the ring chord
      for it).
    - `model`: the wake model.
    - `density_kgm3`: the water density. It moves to the sea record when the sea arrives
      (stage 5).
    """

    dt_s: float
    model: Lattice = Lattice(declared_at="the default of Config.model")
    density_kgm3: float = 1025.0
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, "Config"
        object.__setattr__(self, "dt_s", check_positive(owner, "dt_s", self.dt_s, site))
        check_type(owner, "model", self.model, Lattice, site)
        density = check_positive(owner, "density_kgm3", self.density_kgm3, site)
        object.__setattr__(self, "density_kgm3", density)
