"""Generate a Hopsan model (.hmf) of one POC flap actuator circuit.

Stage (a/b): supply, D636 stand-in (Hydraulic43Valve with 2nd-order spool), two 4 m hoses, pilot-operated
lock checks at the cylinder (pilot from an ideal source for now), cylinder, equivalent mass, hinge load,
pressure sensors at valve ports and at chambers, position loop (P, + optional dynamic pressure feedback).

Coordinates: e = rod extension in m (0 .. stroke), read at the mass. Flap angle (deg) = 15 - e/2.4434e-3
(sheet: retract (pull) increases flap angle, 58.2 mm for -9..+15 deg, lever 140 mm).
Numbers are placeholders from the initial sizing sheet; see README.md.
"""
import math
import sys

import hlib
from xml.sax.saxutils import quoteattr

RHO = 870.0
DEG = 0.14 * math.pi / 180          # m of rod per degree of flap (lever 140 mm)

DEFAULT = dict(
    name="flap_a",
    ps=250e5,                 # supply pressure, Pa (sheet: DeltaP 250 bar, relief 350)
    pt=2e5,                   # return pressure, Pa
    # valve: D636 stand-in, 20 l/min at 35 bar per land at full opening
    q_nom=20 / 60000, dp_land=35e5, xv_max=0.5e-3, d_spool=0.01,
    lap=-3.3e-6,              # >0 overlap, <0 underlap (m); -3.3 um ~ 0.5 l/min null leakage at Ps/2
    w_valve=2 * math.pi * 100, z_valve=0.7,
    # hoses
    d_hose=9.5e-3, l_hose=4.0, beta_hose=0.8e9, eta_w=0.03,   # 4 m: Denis 2026-12-04 (strut 2.87 m + hull + wing)
    # flexible end hoses (Denis 2026-12-14: rigid tube, "probably flexible at extremities"): one at the valve end
    # and one at the cylinder end of each line, each l_flex long, joined to the main line by a fitting
    # (laminar orifice kc_fit, ~0.3 bar at 20 l/min). l_flex = 0: no end hoses.
    l_flex=0.0, d_flex=6.3e-3, beta_flex=0.5e9, kc_fit=1e-8,
    flex_cyl=True,            # False: end hose at the valve end only (schematic P1: hose 1/4in at the manifold, tube to the cylinder)
    # lock checks
    ks_check=6e-7, phi_check=3.5, pf_check=2e5, p_pilot=250e5,
    # cylinder (sheet option G: bore 69.85, rod 25.4); options H/I in CYL_OPTIONS
    bore=69.85e-3, rod=25.4e-3, stroke=58.2e-3, v_dead=15e-6, beta_oil=1.2e9, bp=2000.0, c_leak=1e-14,
    # load
    m_eq=50.0, f_load=0.0, t_load=0.6,
    # controller
    t_delay=0.0,              # M7 loop latency (sampling + SSI + valve command), s
    f_s=0.0,                  # M7 loop rate, Hz: sample-and-hold on the valve command (0: continuous)
    kp=0.0713, kpf=3e-12,     # Kv ~25 1/s with valve-port DPF: ~6 dB below onset (Kv ~50 at 4 m hoses)
    w_dpf=2 * math.pi * 2, dpf_src="V",     # DPF high-pass; from valve-port (V) or chamber (C) pressures
    e0=15 * 0.14 * math.pi / 180,   # rod extension at 0 deg flap
    step_deg=1.0, t_step=0.3,
    ts=1e-5, t_stop=1.0, nlog=20000,
)


CYL_OPTIONS = {"G": dict(bore=69.85e-3, rod=25.4e-3), "H": dict(bore=76e-3, rod=19.05e-3),
               "I": dict(bore=80e-3, rod=56e-3)}     # sheet "Hydrau Actuator Characteristics", cols G-I


def f_spool(p):
    """Spool circumference fraction so that q_nom flows at dp_land per land at full opening."""
    area = p["q_nom"] / (0.67 * math.sqrt(2 * p["dp_land"] / RHO))
    return area / (math.pi * p["d_spool"] * p["xv_max"])


class Model:
    """Components with GUI poses (centre, flip, rotation), routed connectors and text boxes."""

    def __init__(self, name):
        self.name, self.comps, self.conns, self.boxes = name, [], [], []
        self.pos = {}

    def add(self, typ, name, x, y, flipped=False, rot=0, **par):
        self.comps.append((typ, name, x, y, flipped, rot, par))
        self.pos[name] = (typ, x, y, flipped, rot)
        return name

    def port_xy(self, comp, port):
        """Scene position of a port, as HopsanGUI places it (pose = icon centre, flip in x, then rotate)."""
        typ, x, y, fl, rot = self.pos[comp]
        info = hlib.index()[typ]
        px, py, _ = info["ports"][port]
        dx, dy = px * info["w"] - info["w"] / 2, py * info["h"] - info["h"] / 2
        if fl:
            dx = -dx
        a = math.radians(rot)
        return (x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a))

    def con(self, a, pa, b, pb, via=(), signal=False):
        """Connector from a.pa to b.pb through waypoints; via items are (x, y), ('x', value) or ('y', value)."""
        self.conns.append((a, pa, b, pb, list(via), signal))

    def box(self, x, y, w, h, text, size=11, border=True, color="#1f3a68", style="dashline"):
        self.boxes.append((x, y, w, h, text, size, border, color, style))

    def route(self, a, pa, b, pb, via):
        p0, p1 = self.port_xy(a, pa), self.port_xy(b, pb)
        pts = [p0]
        for v in via:
            cx, cy = pts[-1]
            if v[0] == "x":
                pts.append((v[1], cy))
            elif v[0] == "y":
                pts.append((cx, v[1]))
            else:
                pts.append(v)
        # close orthogonally: last waypoint -> end port
        cx, cy = pts[-1]
        if abs(cx - p1[0]) > 1e-6 and abs(cy - p1[1]) > 1e-6:
            pts.append((p1[0], cy))
        pts.append(p1)
        out = [pts[0]]
        for q in pts[1:]:
            if abs(q[0] - out[-1][0]) > 1e-6 or abs(q[1] - out[-1][1]) > 1e-6:
                out.append(q)
        return out

    def xml(self, p):
        o = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<hopsanmodelfile hmfversion="0.4" hopsanguiversion="2.24.4" hopsancoreversion="2.24.4">',
             '  <requirements/>',
             '  <info><author>generated by gen_flap.py</author>'
             f'<description>{getattr(self, "description", "POC flap actuator concept, placeholder numbers. Confidential.")}</description></info>',
             f'  <system typename="Subsystem" name={quoteattr(self.name)}>',
             f'    <simulationtime stop="{p["t_stop"]}" timestep="{p["ts"]}" start="0" inherit_timestep="true"/>',
             f'    <simulationlogsettings numsamples="{p["nlog"]}" starttime="0"/>',
             '    <parameters/>', '    <aliases/>',
             '    <hopsangui><pose x="0" y="0" flipped="false" a="0"/><viewport x="2720" y="2330" zoom="0.9"/>'
             '<graphics type="iso"/></hopsangui>',
             '    <objects>']
        for typ, name, x, y, fl, rot, par in self.comps:
            o.append(f'      <component typename="{typ}" name="{name}">')
            o.append('        <parameters>')
            for k, v in par.items():
                if isinstance(v, str):
                    o.append(f'          <parameter value={quoteattr(v)} type="string" name="{k}"/>')
                else:
                    o.append(f'          <parameter value="{v!r}" type="double" name="{k}"/>')
            o.append('        </parameters>')
            o.append(f'        <hopsangui><pose x="{x:.2f}" y="{y:.2f}" flipped="{str(fl).lower()}" a="{rot}"/>'
                     '<nametext position="0" visible="1"/></hopsangui>')
            o.append('      </component>')
        for x, y, w, h, text, size, border, color, style in self.boxes:
            o.append('      <textboxwidget><hopsangui>'
                     f'<pose x="{x:.1f}" y="{y:.1f}"/>'
                     f'<textobject reflow="0" fontcolor="{color}" text={quoteattr(text)} '
                     f'font="Calibri,{size},-1,5,50,0,0,0,0,0"/>'
                     f'<size width="{w:.1f}" height="{h:.1f}"/>'
                     f'<line width="2" visible="{int(border)}" style="{style}" color="{color}"/>'
                     '</hopsangui></textboxwidget>')
        o.append('    </objects>')
        o.append('    <connections>')
        for a, pa, b, pb, via, sig in self.conns:
            pts = self.route(a, pa, b, pb, via)
            coords = "".join(f'<coordinate x="{x:.4f}" y="{y:.4f}"/>' for x, y in pts)
            geoms = "".join("<geometry>%s</geometry>" % ("vertical" if abs(q[1] - r[1]) < 1e-6 else
                                                         "horizontal" if abs(q[0] - r[0]) < 1e-6 else "diagonal")
                            for r, q in zip(pts, pts[1:]))
            o.append(f'      <connect startcomponent="{a}" startport="{pa}" endcomponent="{b}" endport="{pb}">'
                     f'<hopsangui><coordinates>{coords}</coordinates><geometries>{geoms}</geometries>'
                     f'<style>{"dashed" if sig else "solid"}</style></hopsangui></connect>')
        o += ['    </connections>', '  </system>', '</hopsanmodelfile>', '']
        return "\n".join(o)


# component names (shown in HopsanGUI); run_flap.py reads results by these names
N = dict(supply="Supply_250bar", ret="Return_tank", valve="D636_valve", pVA="p_valve_A", pVB="p_valve_B",
         hoseA="Hose_A_4m", hoseB="Hose_B_4m", pilA="Pilot_A", pilB="Pilot_B", lockA="Lock_A", lockB="Lock_B",
         pCA="p_chamber_A", pCB="p_chamber_B", cyl="Flap_cylinder", mass="Flap_inertia", load="Hinge_moment",
         load_cmd="Hinge_moment_cmd", rm5="RM5_position", ref="Flap_cmd", err="Pos_error", kp="Kp", cmd="Valve_cmd",
         dp="dp_valve", hp="DPF_highpass", kpf="Kpf", delay="Loop_delay", zoh="M7_sample_hold")


def build(**kw):
    p = dict(DEFAULT, **kw)
    m = Model(p["name"])
    A1 = math.pi * p["bore"] ** 2 / 4
    A2 = A1 - math.pi * p["rod"] ** 2 / 4
    x3_0 = -p["e0"]                  # cylinder P3 coordinate: 0 retracted, -stroke extended
    yA, yB = 2200.0, 2300.0          # hydraulic line A (cap side) and B (rod side)

    # ---------------- HULL: supply, servo valve, valve-port pressure sensors
    m.add("HydraulicPressureSourceC", N["supply"], 2260, 2490, **{"p#Value": p["ps"]})
    m.add("HydraulicTankC", N["ret"], 2370, 2490, p=p["pt"])
    m.add("Hydraulic43Valve", N["valve"], 2300, 2400, **{
        "C_q#Value": 0.67, "rho#Value": RHO, "d#Value": p["d_spool"],
        **{f"f_{s}#Value": f_spool(p) for s in ("pa", "pb", "at", "bt")},
        **{f"x_{s}#Value": p["lap"] for s in ("pa", "pb", "at", "bt")},
        "x_vmax#Value": p["xv_max"], "omega_h": p["w_valve"], "delta_h": p["z_valve"]})
    m.con(N["supply"], "P1", N["valve"], "PP", via=[("y", 2455)])
    m.con(N["ret"], "P1", N["valve"], "PT", via=[("y", 2455)])
    # ---------------- STRUT: hoses (main line, optional flexible end hoses + fittings)
    def line(name, x, y, l, d, beta):
        m.add("HydraulicHose", name, x, y + 4.72, **{
            "rho#Value": RHO, "eta#Value": 0.03, "d#Value": d, "l#Value": l,
            "beta_e": beta, "eta_w": p["eta_w"],
            "P1#Pressure": p["ps"] / 2, "P2#Pressure": p["ps"] / 2})
    for side, port, y in (("A", "PA", yA), ("B", "PB", yB)):
        hose = N["hose" + side]
        line(hose, 2760, y, p["l_hose"], p["d_hose"], p["beta_hose"])
        if p["l_flex"] > 0:
            f1, f2 = f"Flex_{side}_valve", f"Flex_{side}_cyl"
            o1, o2 = f"Fitting_{side}_valve", f"Fitting_{side}_cyl"
            line(f1, 2600, y, p["l_flex"], p["d_flex"], p["beta_flex"])
            m.add("HydraulicLaminarOrifice", o1, 2680, y, **{"Kc#Value": p["kc_fit"]})
            m.con(N["valve"], port, f1, "P1", via=[("y", y)])
            m.con(f1, "P2", o1, "P1"); m.con(o1, "P2", hose, "P1")
            if p["flex_cyl"]:
                line(f2, 2900, y, p["l_flex"], p["d_flex"], p["beta_flex"])
                m.add("HydraulicLaminarOrifice", o2, 2840, y, **{"Kc#Value": p["kc_fit"]})
                m.con(hose, "P2", o2, "P1"); m.con(o2, "P2", f2, "P1")
        else:
            m.con(N["valve"], port, hose, "P1", via=[("y", y)])
    m.add("HydraulicPressureSensor", N["pVA"], 2450, 2240, rot=180)
    m.add("HydraulicPressureSensor", N["pVB"], 2500, 2340, rot=180)
    m.con(N["pVA"], "P1", N["valve"], "PA", via=[("y", yA), ("x", m.port_xy(N["valve"], "PA")[0])])
    m.con(N["pVB"], "P1", N["valve"], "PB", via=[("y", yB), ("x", m.port_xy(N["valve"], "PB")[0])])
    # ---------------- FOIL: lock checks (flow hose -> cylinder free, reverse needs pilot), cylinder, flap
    for side, y, py in (("A", yA, 2140), ("B", yB, 2245)):
        lock, pil = N["lock" + side], N["pil" + side]
        m.add("HydraulicPilotControlledCheckValve", lock, 3000, y - 5, flipped=True, **{
            "phi#Value": p["phi_check"], "p_f#Value": p["pf_check"], "K_s": p["ks_check"]})
        m.con(f"Flex_{side}_cyl" if p["l_flex"] > 0 and p["flex_cyl"] else N["hose" + side], "P2", lock, "P1")
        m.add("HydraulicPressureSourceC", pil, 2940, py, rot=180, **{"p#Value": p["p_pilot"]})
        m.con(pil, "P1", lock, "P_PILOT", via=[("y", y - 15)])
    m.add("HydraulicCylinderC", N["cyl"], 3200, 2080, **{
        "A_1#Value": A1, "A_2#Value": A2, "s_l#Value": p["stroke"], "V_1#Value": p["v_dead"],
        "V_2#Value": p["v_dead"], "B_p#Value": p["bp"], "Beta_e#Value": p["beta_oil"],
        "c_leak#Value": p["c_leak"], "P3#Position": x3_0,
        "P1#Pressure": p["ps"] / 2, "P2#Pressure": p["ps"] / 2})
    m.con(N["cyl"], "P1", N["lockA"], "P2", via=[("y", yA)])
    m.con(N["cyl"], "P2", N["lockB"], "P2", via=[("y", yB)])
    m.add("HydraulicPressureSensor", N["pCA"], 3080, 2240, rot=180)
    m.add("HydraulicPressureSensor", N["pCB"], 3110, 2340, rot=180)
    m.con(N["pCA"], "P1", N["lockA"], "P2", via=[("y", yA)])
    m.con(N["pCB"], "P1", N["lockB"], "P2", via=[("y", yB)])
    m.add("MechanicTranslationalMass", N["mass"], 3330, 2080, **{
        "m": p["m_eq"], "B#Value": 0.0, "k#Value": 0.0, "x_min#Value": -1.0, "x_max#Value": 1.0})
    m.con(N["cyl"], "P3", N["mass"], "P1")
    m.add("MechanicForceTransformer", N["load"], 3430, 2080, flipped=True, **{"P1#Position": -x3_0})
    m.add("SignalStep", N["load_cmd"], 3490, 2150, flipped=True,
          **{"y_0#Value": 0.0, "y_A#Value": p["f_load"], "t_step#Value": p["t_load"]})
    m.con(N["load_cmd"], "out", N["load"], "F", via=[("x", 3470), ("y", 2080)], signal=True)
    m.con(N["load"], "P1", N["mass"], "P2")
    m.add("MechanicPositionSensor", N["rm5"], 3362.5, 2010)
    m.con(N["rm5"], "P1", N["mass"], "P2")
    # ---------------- HULL: M7 position loop  xv = Kp (r - x) - Kpf HP(pA - pB)
    m.add("SignalStep", N["ref"], 1920, 2700, **{"y_0#Value": p["e0"], "y_A#Value": -p["step_deg"] * DEG,
                                                  "t_step#Value": p["t_step"]})
    m.add("SignalSubtract", N["err"], 1990, 2700)
    m.add("SignalGain", N["kp"], 2055, 2700, **{"k#Value": p["kp"]})
    m.add("SignalSubtract", N["cmd"], 2120, 2700)
    m.con(N["ref"], "out", N["err"], "in1", signal=True)
    m.con(N["rm5"], "out", N["err"], "in2", via=[("y", 1950), ("x", 1990)], signal=True)
    m.con(N["err"], "out", N["kp"], "in", signal=True)
    m.con(N["kp"], "out", N["cmd"], "in1", signal=True)
    m.add("SignalSubtract", N["dp"], 2500, 2560)
    m.add("SignalHP1Filter", N["hp"], 2430, 2640, flipped=True, omega=p["w_dpf"])
    m.add("SignalGain", N["kpf"], 2330, 2640, flipped=True, **{"k#Value": p["kpf"]})
    srcA, srcB = (N["pVA"], N["pVB"]) if p["dpf_src"] == "V" else (N["pCA"], N["pCB"])
    if p["dpf_src"] == "V":
        m.con(srcA, "out", N["dp"], "in1", via=[("y", 2560)], signal=True)
        m.con(srcB, "out", N["dp"], "in2", signal=True)
    else:
        m.con(srcA, "out", N["dp"], "in1", via=[("y", 2420), ("x", 2460), ("y", 2560)], signal=True)
        m.con(srcB, "out", N["dp"], "in2", via=[("y", 2410), ("x", 2500)], signal=True)
    m.con(N["dp"], "out", N["hp"], "in", via=[("x", 2530), ("y", 2640)], signal=True)
    m.con(N["hp"], "out", N["kpf"], "in", signal=True)
    m.con(N["kpf"], "out", N["cmd"], "in2", via=[("x", 2120)], signal=True)
    src = N["cmd"]
    if p["f_s"] > 0:     # M7 sampled loop: the command is computed and held once per period
        m.add("SignalSampleAndHold", N["zoh"], 2160, 2600, rot=270, **{"f_s#Value": p["f_s"]})
        m.con(N["cmd"], "out", N["zoh"], "in", via=[("x", 2160)], signal=True)
        src = N["zoh"]
    if p["t_delay"] > 0:
        m.add("SignalTimeDelay", N["delay"], 2160, 2520, rot=270, deltat=p["t_delay"])
        m.con(src, "out", N["delay"], "in", via=[("x", 2160)], signal=True)
        m.con(N["delay"], "out", N["valve"], "in", via=[("y", 2410)], signal=True)
    else:
        m.con(src, "out", N["valve"], "in", via=[("x", 2160), ("y", 2410)], signal=True)

    # ---------------- zones, title, legend
    L = p["l_hose"]
    m.box(1880, 1820, 1680, 40, "POC flap actuator, one side: Hopsan concept model (placeholder values, "
          "CONFIDENTIAL). Generated by gen_flap.py", size=14, border=False)
    m.box(1880, 1900, 740, 900, "HULL (dry): supply, D636 servo valve, valve-port pressure sensors, M7 controller")
    m.box(2620, 1900, 280, 520, f"STRUT: 2 x {L:g} m hoses\n(+ pilot line, RM5 cable)")
    m.box(2900, 1900, 660, 520, "FOIL (underwater): lock valves, flap cylinder, RM5, flap")
    m.box(1900, 2525, 680, 255, "M7 flap position loop:  xv = Kp (r - x) - Kpf HP(pA - pB)", size=10,
          color="#7a3d00", style="dotline")
    kv = p["kp"] * 0.67 * f_spool(p) * math.pi * p["d_spool"] * math.sqrt((p["ps"] - p["pt"]) / RHO) / ((A1 + A2) / 2)
    legend = "\n".join([
        "LEGEND   solid = hydraulic / mechanical, dashed = signal",
        f"Supply_250bar, Return_tank: ideal supply {p['ps']/1e5:.0f} bar / return {p['pt']/1e5:.0f} bar "
        "(stand-in for pump + accumulator)",
        f"D636_valve: Moog D636 stand-in, {p['q_nom']*60000:.0f} l/min at {p['dp_land']/1e5:.0f} bar/land, "
        f"lap {p['lap']*1e6:+.1f} um, spool {p['w_valve']/2/math.pi:.0f} Hz",
        "p_valve_A/B: pressure at valve ports A/B (used for dynamic pressure feedback, DPF)",
        f"Hose_A/B: {L:g} m, ID {p['d_hose']*1e3:.1f} mm, beta {p['beta_hose']/1e9:.1f} GPa",
        "Lock_A/B: pilot-operated checks at the cylinder; Pilot_A/B = ideal pilot pressure (held open);",
        "      stage b replaces them with the hull pilot solenoid + pilot line",
        "p_chamber_A/B: optional chamber pressures (diagnostics)",
        f"Flap_cylinder: bore {p['bore']*1e3:.2f} / rod {p['rod']*1e3:.2f} mm, stroke {p['stroke']*1e3:.1f} mm "
        "(sheet option G); A = cap side",
        f"Flap_inertia: {p['m_eq']:.0f} kg equivalent at the rod (placeholder); lever 140 mm = 2.44 mm/deg",
        "Hinge_moment(_cmd): hinge moment as rod force, + = retract = + flap angle",
        "RM5_position: rod position; flap deg = 15 - x / 2.44 mm",
        f"M7 loop: Kv {kv:.0f} 1/s, Kpf {p['kpf']:.0e} m/Pa, HP {p['w_dpf']/2/math.pi:.0f} Hz"
        + (f", delay {p['t_delay']*1e3:.1f} ms" if p["t_delay"] > 0 else ", no delay modelled"),
    ])
    m.box(2640, 2440, 920, 250, legend, size=9, border=True, color="#333333", style="solidline")
    return m.xml(p), p


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "models/flap_a.hmf"
    xml, p = build()
    open(out, "w").write(xml)
    print("wrote", out, "f_spool=%.3f" % f_spool(p))
