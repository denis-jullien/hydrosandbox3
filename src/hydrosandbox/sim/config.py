"""The configuration of a simulator: the time step, the wake model and the water density."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from hydrosandbox._checks import check_positive, check_real, check_type, refused
from hydrosandbox._site import caller_site
from hydrosandbox.definition.section_table import SETTINGS, SectionTable, same_hinge
from hydrosandbox.solver.reference.kernels import WAKE_CORE
from hydrosandbox.solver.reference.step import (
    TE_FRACTION_RANGE,
    check_free_wake,
    check_wake_core,
)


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
      100 lattice spans in its place. A march cuts its last wake row at this length: the wake
      ends exactly at `wake_length_m` on its nearest line (design 19.33; the place of the cut
      inside a row, the nearest line and the one fraction for the row have no source).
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
    - `free_wake_m`: the free wake of design 19.31. In a march, after the loads of each step, a
      free wake node moves by `dt * v`, with `v` the velocity at the node that the bound rings,
      the wake rings and the patch triangles induce (`katz1991` §13.12, "each vortex must move
      with the local stream velocity"). The limit is the x of the aftmost trailing-edge node of
      the lifting parts minus `free_wake_m` (design 19.31, rule 3). A node moves by `weight *
      dt * v`: the weight is 0 at and behind the limit, 1 two wake rows or more ahead of it, and
      linear between (design 19.31, amendment 2; the ramp has no source).
      The values: 0 (the default), a length in m, `math.inf` (each node is free), or
      None (no node moves: the wake of design 19.25). With 0 the wake of a front part is free
      up to the trailing edge of the aftmost part, so an aft foil gets the full effect of the
      sheet that sinks ahead of it (record item 15 of stage 2a, the GPU engine, a settled
      march at 6 m/s: the elevator Fz of the reference boat is 72.991 N with 0, 72.821 N with
      0.4, 72.794 N with `math.inf` and 75.77 N with None). A limit on the free length has a
      source (`godo2023` §2.5.2, `willis2006` §5.2.3); the place of the limit at the aftmost
      trailing edge has no source. With 0 a node moves only when it is ahead of the
      aftmost trailing-edge node of the craft (one x for the whole craft): in forward motion
      a craft with each trailing-edge node at one body x has no free node, but the inner span
      of a swept wing alone has free nodes. When its trailing edge is at one body x, the wake of
      the aftmost part does not move.
      On a step with `nu[0] <= 0` no node is free, with
      each value (rule 9 of design 19.31, amendment 1; no source: a fall back to the wake of
      design 19.25). Limit: after a reverse that leaves wake nodes ahead of the aftmost
      trailing edge, the first forward steps have free nodes, also on a lone wing (1.611 N of
      229 N after 10 steps at -1 m/s; 87.644 N after 3 steps at -6 m/s, on each engine).
      Reverse is not valid with either wake; a rule here has no source. A document with no
      `free_wake_m` reads as None (the behaviour when it was written); `identity` leaves the
      field out when it is None and writes it for each other value, 0 also, so the default
      configuration has its own identity. A captive case keeps a straight wake for each value.
      A value that is not None, a number of 0 or more, or `math.inf` is refused.
    """

    # 0.2: the lower end of the range of `katz1991` §13.12, chosen from the Wagner case of stage
    # 2a (2-D stand-in, 8 rings; bisplinghoff1955 eq. 5-369): at U t / c = 0.5 the lift is
    # 4.76 % above the Wagner function with 0.2, 7.09 % with 0.25 and 9.07 % with 0.3. The trend
    # of these three values suggests a smaller difference below 0.2, but no run below 0.2 exists
    # and a value below 0.2 is outside the source.
    te_fraction: float = 0.2
    wake_length_m: float | None = None
    wake_core: float = WAKE_CORE
    free_wake_m: float | None = 0.0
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
        object.__setattr__(self, "free_wake_m", check_free_wake(owner, self.free_wake_m, site))


@dataclass(frozen=True)
class Viscous:
    """The viscous record of a configuration: the section tables and the fluid (design 19.36).

    - `tables`: the section tables (`SectionTable`). Two tables may not have one `section` and
      one `hinge_x_over_c`. The simulator takes, for each strip, the tables of the sections
      around it when it is built.
    - `transition`: the setting that the simulator reads: `"tripped"` (the default; the
      transition is forced at `trip_x_over_c` on the two sides) or `"free"` (`n_crit` of the
      table).
    - `viscosity_m2s`: the kinematic viscosity of the water, 1.189e-6 m2/s (design 19.36). The
      Reynolds number of a strip is `U c / viscosity_m2s`.

    The document of a `Viscous` has the setting, the viscosity and, for each table, its keys and
    its `digest` and no array: a table is a file, and the digest tells which one was used.
    """

    tables: tuple[SectionTable, ...]
    transition: Literal["tripped", "free"] = "tripped"
    viscosity_m2s: float = 1.189e-6
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, "Viscous"
        items = tuple(self.tables) if isinstance(self.tables, list | tuple) else None
        if items is None or not all(isinstance(item, SectionTable) for item in items):
            raise refused(
                owner, "tables must be a tuple of SectionTable", site, field="tables"
            )
        for number, item in enumerate(items):
            for earlier in items[:number]:
                if earlier.section == item.section and same_hinge(
                    earlier.hinge_x_over_c, item.hinge_x_over_c
                ):
                    raise refused(
                        owner,
                        f"two tables ({earlier.name!r} and {item.name!r}) have one section and "
                        f"one hinge: section {item.section}, hinge {item.hinge_x_over_c}",
                        site,
                        field="tables",
                        section=item.section,
                    )
        object.__setattr__(self, "tables", items)
        if not isinstance(self.transition, str) or self.transition not in SETTINGS:
            raise refused(
                owner,
                f"transition={self.transition!r} is not a setting; give one of {SETTINGS}",
                site,
                field="transition",
                value=self.transition,
            )
        viscosity = check_positive(owner, "viscosity_m2s", self.viscosity_m2s, site)
        object.__setattr__(self, "viscosity_m2s", viscosity)


@dataclass(frozen=True)
class Config:
    """The configuration of a simulator.

    - `dt_s`: the time step; equal to the `dt_s` of the mesh plan (the plan sets the ring chord
      for it).
    - `model`: the wake model.
    - `density_kgm3`: the water density. It moves to the sea record when the sea arrives
      (stage 5).
    - `viscous`: the section tables and the fluid (`Viscous`), or None: no viscous drag. With
      None the document and the identity of the configuration are those of a configuration
      before this field.
    """

    dt_s: float
    model: Lattice = Lattice(declared_at="the default of Config.model")
    density_kgm3: float = 1025.0
    viscous: Viscous | None = None
    declared_at: str = field(default_factory=caller_site, compare=False, repr=False)

    def __post_init__(self) -> None:
        site, owner = self.declared_at, "Config"
        object.__setattr__(self, "dt_s", check_positive(owner, "dt_s", self.dt_s, site))
        check_type(owner, "model", self.model, Lattice, site)
        density = check_positive(owner, "density_kgm3", self.density_kgm3, site)
        object.__setattr__(self, "density_kgm3", density)
        if self.viscous is not None:
            check_type(owner, "viscous", self.viscous, Viscous, site)
