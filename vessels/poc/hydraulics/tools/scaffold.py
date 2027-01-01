"""Generator of the POC hydraulic model sheets (rev 1 2026-12-15; rev 2 2026-12-15: layout cleanup + design-review sizing).
The .hmf files in ../models are the reference. `--check` reports layout overlaps without writing; `--force` overwrites the
sheets, including any edit made in HopsanGUI since (port such edits here first, or stop regenerating).

Sheets (models/):
  supply.hmf          powerpack: motor + AP1V pump, relief, HP filter, accumulator, trunk, piston tank, return filter, cooler
  flap_actuator.hmf   one flap: check valve, branch P line, D636 valve + M7 loop, 1/4in hose + strut tube, cylinder, load
  rake_actuator.hmf   one rake: valve on the cylinder (short tube)
  yaw_actuator.hmf    one yaw actuator: as the rake, with a lock valve at each port of the cylinder and a return restrictor
  poc_replay.hmf      top: supply + 6 actuator instances + P/T junctions, inputs from inputs/replay/<act>.csv
  poc_fmu.hmf         top: same, inputs/outputs as FMU interface blocks (export with tools/export_fmu.py)
The actuator sheets are external subsystems; an instance can override any sheet parameter. Top-sheet parameters
(p_set) are passed down by the instance overrides. Values without a source are PLACEHOLDERS. CONFIDENTIAL: keep local.
"""
import math, os, sys
from xml.sax.saxutils import quoteattr, escape
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hlib
import layout
from gen_flap import Model

MODELS = os.path.join(HERE, "..", "models")
hlib.index()["HydraulicPressureControlledPump"]["ports"]["omega_p"] = (0.0, 0.2, 180.0)      # an input with no port on the icon of the library
SUB_ICON = (160.0, 120.0)


class Expr(str):
    """A parameter value that Hopsan evaluates (NumHop): system parameter names, + - * / ^, pi, sqrt()."""


def _val(v):
    return v if isinstance(v, Expr) else repr(float(v)) if not isinstance(v, str) else v


class Sheet(Model):
    """gen_flap.Model + sheet parameters, container ports and external-subsystem instances."""

    def __init__(self, name, description):
        super().__init__(name)
        self.description, self.params, self.sysports, self.subs = description, [], [], {}
        self.appearance_ports = {}          # port name -> (x, y, a) on this sheet's icon when used as a subsystem
        self.icon = SUB_ICON
        self.label_below = set()            # components whose name label HopsanGUI draws under the icon
        self.side_label = {}                # component -> (x, y): name hidden on the icon, written in a text box there

    def param(self, name, value, unit="", desc=""):
        self.params.append((name, value, unit, desc))

    def sysport(self, name, x, y, icon_xy, face=None):
        self.sysports.append((name, x, y))
        self.face = getattr(self, "face", {}); self.face[name] = face
        self.pos[name] = ("__port", x, y, False, 0)
        self.appearance_ports[name] = icon_xy

    def sub(self, name, sheet, x, y, overrides=None):
        self.subs[name] = (sheet, x, y, overrides or {})
        self.pos[name] = ("__sub", x, y, False, 0)

    def port_xy(self, comp, port):
        typ, x, y, _, _ = self.pos[comp]
        if typ == "__port":
            return (x, y)
        if typ == "__sub":
            sheet = self.subs[comp][0]
            px, py, _ = sheet.appearance_ports[port]
            W, H = sheet.icon
            return (x - W / 2 + px * W, y - H / 2 + py * H)
        return super().port_xy(comp, port)

    def route_via(self, a, pa, b, pb, via):
        return Model.route(self, a, pa, b, pb, via)

    def routed(self):
        """Connector polylines, routed in order (hydraulic first, then signals) around icons and labels."""
        if getattr(self, "_routes", None) is None:
            r = layout.Router(self)
            order = sorted(range(len(self.conns)), key=lambda i: self.conns[i][5])
            pts = {i: r.route(*self.conns[i][:5]) for i in order}
            self._routes = [(c[0], c[1], c[2], c[3], pts[i]) for i, c in enumerate(self.conns)]
        return self._routes

    def _appearance(self, indent):
        ports = "".join(f'<port name="{n}" x="{px}" y="{py}" a="{a}" autoplaced="false" enabled="true"/>'
                        for n, (px, py, a) in self.appearance_ports.items())
        return (f'{indent}<hopsanobjectappearance version="0.3"><modelobject displayname="{self.name}" typename="Subsystem">'
                f'<icons><icon type="user" path="icons/{self.name}.svg" scale="1" iconrotation="ON"/>'
                f'<icon type="iso" path="icons/{self.name}.svg" scale="1" iconrotation="ON"/>'
                f'<icon type="defaultmissing" path="subsystemDefault.svg"/></icons><ports>{ports}</ports>'
                '</modelobject></hopsanobjectappearance>')

    def xml(self, p):
        o = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<hopsanmodelfile hmfversion="0.4" hopsanguiversion="2.24.4" hopsancoreversion="2.24.4">',
             '  <requirements/>',
             f'  <info><author>scaffold.py (one-time), then edited in HopsanGUI</author>'
             f'<description>{escape(self.description)}</description></info>',
             f'  <system typename="Subsystem" name={quoteattr(self.name)}>',
             f'    <simulationtime stop="{p["t_stop"]}" timestep="{p["ts"]}" start="0" inherit_timestep="true"/>',
             f'    <simulationlogsettings numsamples="{p["nlog"]}" starttime="0"/>',
             '    <parameters>']
        for n, v, u, d in self.params:
            o.append(f'      <parameter name="{n}" value={quoteattr(_val(v))} type="double" unit={quoteattr(u)} '
                     f'description={quoteattr(d)}/>')
        o += ['    </parameters>', '    <aliases/>',
              '    <hopsangui><pose x="0" y="0" flipped="false" a="0"/><viewport x="2600" y="2300" zoom="0.8"/>'
              '<graphics type="iso"/>', self._appearance("      "), '    </hopsangui>', '    <objects>']
        for typ, name, x, y, fl, rot, par in self.comps:
            o.append(f'      <component typename="{typ}" name="{name}">')
            o.append('        <parameters>')
            for k, v in par.items():
                if isinstance(v, str) and not isinstance(v, Expr):
                    o.append(f'          <parameter value={quoteattr(v)} type="string" name="{k}"/>')
                else:
                    o.append(f'          <parameter value={quoteattr(_val(v))} type="double" name="{k}"/>')
            o.append('        </parameters>')
            o.append(f'        <hopsangui><pose x="{x:.2f}" y="{y:.2f}" flipped="{str(fl).lower()}" a="{rot}"/>'
                     f'<nametext position="{int(name in self.label_below)}" visible="{int(name not in self.side_label)}"/></hopsangui>')
            o.append('      </component>')
        for name, (sheet, x, y, ov) in self.subs.items():
            o.append(f'      <system typename="Subsystem" name="{name}" external_path="{sheet.name}.hmf">')
            o.append('        <parameters>' + "".join(
                f'<parameter name="{k}" value={quoteattr(_val(v))} type="double"/>' for k, v in ov.items()) + '</parameters>')
            o.append(f'        <hopsangui><pose x="{x:.2f}" y="{y:.2f}" flipped="false" a="0"/>'
                     '<nametext position="0" visible="1"/>')
            o.append(sheet._appearance("          ").replace(f'displayname="{sheet.name}"', f'displayname="{name}"'))
            o.append('        </hopsangui>')
            o.append('      </system>')
        for name, x, y in self.sysports:
            o.append(f'      <systemport typename="HopsanGUIContainerPort" name="{name}"><hopsangui>'
                     f'<pose x="{x:.2f}" y="{y:.2f}" flipped="false" a="0"/><nametext position="{int(name in self.label_below)}" visible="1"/>'
                     '</hopsangui></systemport>')
        for x, y, w, h, text, size, border, color, style in self.boxes + [
                (lx, ly, 8 + 6 * len(n), 18, n, 9, False, "#000000", "solidline") for n, (lx, ly) in self.side_label.items()]:
            o.append('      <textboxwidget><hopsangui>'
                     f'<pose x="{x:.1f}" y="{y:.1f}"/>'
                     f'<textobject reflow="0" fontcolor="{color}" text={quoteattr(text)} '
                     f'font="Calibri,{size},-1,5,50,0,0,0,0,0"/>'
                     f'<size width="{w:.1f}" height="{h:.1f}"/>'
                     f'<line width="2" visible="{int(border)}" style="{style}" color="{color}"/>'
                     '</hopsangui></textboxwidget>')
        o += ['    </objects>', '    <connections>']
        for (a, pa, b, pb, via, sig), (_, _, _, _, pts) in zip(self.conns, self.routed()):
            coords = "".join(f'<coordinate x="{x:.4f}" y="{y:.4f}"/>' for x, y in pts)
            geoms = "".join("<geometry>%s</geometry>" % ("vertical" if abs(q[1] - r[1]) < 1e-6 else
                                                         "horizontal" if abs(q[0] - r[0]) < 1e-6 else "diagonal")
                            for r, q in zip(pts, pts[1:]))
            o.append(f'      <connect startcomponent="{a}" startport="{pa}" endcomponent="{b}" endport="{pb}">'
                     f'<hopsangui><coordinates>{coords}</coordinates><geometries>{geoms}</geometries>'
                     f'<style>{"dashed" if sig else "solid"}</style></hopsangui></connect>')
        o += ['    </connections>', '  </system>', '</hopsanmodelfile>', '']
        return "\n".join(o)


def write_icon(sheet, title, subtitle):
    """Sheet icon (SVG) at the size the connector routing assumes; port names drawn at the port positions."""
    W, H = sheet.icon
    t = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
         f'<rect x="1" y="1" width="{W-2}" height="{H-2}" rx="6" fill="#eef3fb" stroke="#1f3a68" stroke-width="2"/>',
         f'<text x="{W/2}" y="{H/2 - 4}" font-size="15" font-weight="bold" text-anchor="middle" font-family="sans-serif">{title}</text>',
         f'<text x="{W/2}" y="{H/2 + 12}" font-size="9" text-anchor="middle" font-family="sans-serif" fill="#555">{subtitle}</text>']
    for n, (px, py, a) in sheet.appearance_ports.items():
        x, y = px * W, py * H
        dx, dy, anc = {0: (-5, 3, "end"), 180: (5, 3, "start"), 90: (0, -5, "middle"), 270: (0, 11, "middle")}[int(a) % 360]
        t.append(f'<text x="{x + dx}" y="{y + dy}" font-size="8" text-anchor="{anc}" font-family="sans-serif">{n}</text>')
    t.append('</svg>')
    os.makedirs(os.path.join(MODELS, "icons"), exist_ok=True)
    open(os.path.join(MODELS, "icons", sheet.name + ".svg"), "w").write("\n".join(t))


def hose(m, name, x, y, l, d, beta, p0, eta="eta_w", rho="rho"):
    m.add("HydraulicHose", name, x, y, **{"rho#Value": Expr(rho), "eta#Value": Expr("eta_oil"), "d#Value": Expr(d),
          "l#Value": Expr(l), "beta_e": Expr(beta), "eta_w": Expr(eta), "P1#Pressure": Expr(p0), "P2#Pressure": Expr(p0)})


# ------------------------------------------------------------------------------------------------ supply sheet
def supply_sheet():
    m = Sheet("supply", "POC powerpack and supply (schematic P1 2026-06-12). Placeholder values. CONFIDENTIAL.")
    m.icon = (820.0, 140.0)
    P = m.param
    P("p_set", 250e5, "Pa", "pump compensator setting (Denis 2026-12-15: 250 bar operating, sized for 350)")
    P("p_relief", 280e5, "Pa", "relief cracking pressure; top sheet sets p_set + 30 bar (Hydac DB4E-01X-630P, 30 l/min, direct poppet; "
      "return back-pressure adds to the setting)")
    P("omega", 6000 * 2 * math.pi / 60, "rad/s", "motor speed, constant: speed-controlled GVM142-075 (48 V, 19 N.m / 14 kW continuous "
      "liquid-cooled, 50 N.m peak) never reaches its torque limit here")
    P("stopped", 1e-6, "-", "speed of the pump after the failure pump off, as a fraction of omega (not 0: the pump block divides by the speed)")
    P("disp", 4.67e-6, "m^3/rev", "pump displacement (P1: AP1V-058, 4.67 cc/rev; Parker EDP sheet: AP1V normal pressure 3000 psi, to confirm)")
    P("eta_pump", 0.9, "-", "pump overall efficiency for the shaft torque output (assumption)")
    P("t_up", 0.15, "s", "pump regulator time, min -> max displacement (Hopsan default, placeholder)")
    P("t_down", 0.12, "s", "pump regulator time, max -> min displacement (Hopsan default, placeholder)")
    P("v_pump", 0.2e-3, "m^3", "oil volume pump outlet to filter")
    P("kc_filter", 4.67e-9, "m^3/(s Pa)", "HP filter, laminar ~1 bar at 28 l/min (Ikron HF705 40 um: 1.1 bar at 45 l/min in the catalog example)")
    P("acc_v0", 2.0e-3, "m^3", "accumulator gas volume (placeholder)")
    P("acc_p0", 200e5, "Pa", "accumulator pre-charge (placeholder)")
    P("acc_n", 1.4, "-", "accumulator polytropic exponent")
    P("acc_kca", 1e-8, "m^3/(s Pa)", "accumulator inlet coefficient (Hopsan default)")
    P("trunk_l", 2.0, "m", "pressure trunk length (placeholder)")
    P("trunk_d", 7.0e-3, "m", "pressure trunk inner diameter (3/8in tube)")
    P("tank_v", 7e-3, "m^3", "piston tank volume (P1: Flight HCC piston tank, custom, 7 l)")
    P("tank_sl", 0.2, "m", "piston tank stroke (placeholder)")
    P("tank_p0", 2e5, "Pa", "piston tank pressure when empty (placeholder: what loads the piston is open)")
    P("tank_kappa", 1.0, "-", "piston tank gas exponent (placeholder)")
    P("tank_ml", 2.0, "kg", "piston tank piston mass (placeholder)")
    P("tank_bp", 1000.0, "N s/m", "piston tank piston friction (placeholder)")
    P("tank_fill", 0.5, "-", "piston tank initial fill fraction")
    P("kc_return_filter", 5e-9, "m^3/(s Pa)", "return filter (~0.5 bar at 15 l/min, placeholder)")
    P("kc_cooler", 5e-9, "m^3/(s Pa)", "oil cooler (~0.5 bar at 15 l/min, placeholder)")
    P("rho", 870.0, "kg/m^3", "oil density"); P("eta_oil", 0.03, "Pa s", "oil dynamic viscosity")
    P("eta_w", 0.03, "-", "hose wall damping factor (Hopsan)")
    p_t0 = "tank_p0*(1/(1-tank_fill))^tank_kappa"
    X, Y = 2000.0, 2000.0
    # layout: pressure path left -> right on the top row, return path right -> left on the bottom row,
    # pump between them (outlet up, inlet down), relief and piston tank on the left.
    m.add("HydraulicVolumeMultiPort", "Tank", X + 15, Y + 300, **{"V#Value": 0.5e-3, "Beta_e#Value": 1.0e9, "P1#Pressure": Expr(p_t0)})
    m.add("HydraulicPistonAckumulator", "Piston_tank", X - 100, Y + 250, **{
        "Ap#Value": Expr("tank_v/tank_sl"), "SL#Value": Expr("tank_sl"), "Bp#Value": Expr("tank_bp"), "ML#Value": Expr("tank_ml"),
        "kappa#Value": Expr("tank_kappa"), "p0#Value": Expr("tank_p0"), "xmp#Value": Expr("tank_fill*tank_sl"), "pa#Value": Expr(p_t0)})
    m.con("Piston_tank", "P1", "Tank", "P1")
    m.add("HydraulicPressureSensor", "sens_p_suction", X + 100, Y + 220, rot=90)
    m.add("HydraulicLaminarOrifice", "Return_filter", X + 600, Y + 300, **{"Kc#Value": Expr("kc_return_filter")})
    m.add("HydraulicVolumeMultiPort", "Cooler_node", X + 480, Y + 300, **{"V#Value": 0.2e-3, "Beta_e#Value": 1.0e9, "P1#Pressure": Expr(p_t0)})
    m.add("HydraulicLaminarOrifice", "Oil_cooler", X + 360, Y + 300, **{"Kc#Value": Expr("kc_cooler")})
    m.con("Return_filter", "P2", "Cooler_node", "P1"); m.con("Cooler_node", "P1", "Oil_cooler", "P1")
    m.con("Oil_cooler", "P2", "Tank", "P1")
    m.add("HydraulicPressureControlledPump", "Pump_AP1V", X, Y + 120, **{
        "p_dif#Value": Expr("p_set"), "omega_p#Value": Expr("omega"), "q_max#Value": Expr("disp*125/(2*pi)"),
        "t_p#Value": Expr("t_up"), "t_m#Value": Expr("t_down")})
    # failure "pump off" (input 1; 0 is normal): the speed of the pump goes to about 0 at once. Shaft power and torque then follow the flow.
    m.add("SignalGain", "pump_stop", X - 190, Y - 55, **{"k#Value": Expr("omega*(1-stopped)")})
    m.add("SignalSubtract", "pump_speed", X - 115, Y + 40, **{"in1#Value": Expr("omega")})
    m.con("pump_stop", "out", "pump_speed", "in2", signal=True); m.con("pump_speed", "out", "Pump_AP1V", "omega_p", signal=True)
    m.label_below.add("pump_speed")
    m.sysport("pump_off", X - 300, Y - 55, (0.0, 0.5, 180.0), face=(1, 0)); m.con("pump_off", "pump_off", "pump_stop", "in", signal=True)
    m.con("Tank", "P1", "Pump_AP1V", "P1"); m.con("sens_p_suction", "P1", "Pump_AP1V", "P1")
    m.add("HydraulicVolumeMultiPort", "Pump_outlet", X + 15, Y, **{"V#Value": Expr("v_pump"), "Beta_e#Value": 1.0e9, "P1#Pressure": Expr("p_set")})
    m.con("Pump_AP1V", "P2", "Pump_outlet", "P1")
    m.add("HydraulicPressureReliefValve", "Relief", X - 170, Y + 110, rot=90, **{
        "p_max#Value": Expr("p_relief"), "tao#Value": 0.005, "p_h#Value": 5e5, "q_nom": 30 / 60000})
    m.con("Pump_outlet", "P1", "Relief", "P1"); m.con("Relief", "P2", "Tank", "P1")
    m.add("HydraulicLaminarOrifice", "HP_filter", X + 130, Y, **{"Kc#Value": Expr("kc_filter")})
    m.con("Pump_outlet", "P1", "HP_filter", "P2")
    m.add("HydraulicVolumeMultiPort", "Accumulator", X + 250, Y, **{"V#Value": 0.05e-3, "Beta_e#Value": 1.0e9, "P1#Pressure": Expr("p_set")})
    m.con("HP_filter", "P1", "Accumulator", "P1")
    m.add("HydraulicAckumulator", "Accumulator_gas", X + 250, Y - 110, **{
        "V0#Value": Expr("acc_v0"), "p0#Value": Expr("acc_p0"), "kappa#Value": Expr("acc_n"), "Kca#Value": Expr("acc_kca"),
        "xmp#Value": Expr("1-(acc_p0/p_set)^(1/acc_n)"), "pa#Value": Expr("p_set")})
    m.con("Accumulator_gas", "P1", "Accumulator", "P1")
    m.add("HydraulicLaminarOrifice", "Trunk_in", X + 370, Y, **{"Kc#Value": 1e-7})
    m.con("Accumulator", "P1", "Trunk_in", "P2")
    hose(m, "P_trunk", X + 480, Y + 4.8, "trunk_l", "trunk_d", "1.4e9", "p_set")
    m.con("Trunk_in", "P1", "P_trunk", "P1")
    m.add("HydraulicLaminarOrifice", "Trunk_out", X + 590, Y, **{"Kc#Value": 1e-7})
    m.con("P_trunk", "P2", "Trunk_out", "P2")
    for s_name, (comp, port), (sx, sy) in (("p_pump", ("Relief", "P1"), (-240, 20)), ("p_acc", ("HP_filter", "P1"), (190, -70)),
                                           ("p_junction", ("Trunk_out", "P1"), (670, -70)),
                                           ("p_return", ("Return_filter", "P1"), (700, 230))):
        m.add("HydraulicPressureSensor", "sens_" + s_name, X + sx, Y + sy, rot=270 if s_name == "p_pump" else 90)
        m.con("sens_" + s_name, "P1", comp, port)
    m.add("HydraulicFlowSensor", "sens_q_pump", X + 100, Y + 50, rot=90); m.con("sens_q_pump", "P1", "Pump_AP1V", "P2")
    m.add("HydraulicFlowSensor", "sens_q_relief", X - 320, Y + 210, rot=90); m.con("sens_q_relief", "P1", "Relief", "P2", via=[("x", X - 372), ("y", Y + 108.0)])
    # container ports: hydraulic P (to the pressure junction) and T (from the return junction), signal outputs
    m.sysport("P", X + 780, Y, (1.0, 0.3, 0.0), face=(-1, 0)); m.con("Trunk_out", "P1", "P", "P")
    m.sysport("T", X + 780, Y + 300, (1.0, 0.7, 0.0), face=(-1, 0)); m.con("Return_filter", "P1", "T", "T")
    # shaft power = p q / eta, torque = power / omega (motor and inverter hold the speed; compare with the motor ratings)
    m.add("SignalMultiply", "hyd_power", X - 280, Y - 130)
    m.label_below.update({"hyd_power", "shaft_power_W", "shaft_torque_Nm"})
    m.con("sens_p_pump", "out", "hyd_power", "in1", signal=True); m.con("sens_q_pump", "out", "hyd_power", "in2", signal=True)
    m.add("SignalGain", "shaft_power_W", X - 190, Y - 130, **{"k#Value": Expr("1/eta_pump")})
    m.add("SignalGain", "shaft_torque_Nm", X - 90, Y - 130, **{"k#Value": Expr("1/omega")})
    m.con("hyd_power", "out", "shaft_power_W", "in", signal=True); m.con("shaft_power_W", "out", "shaft_torque_Nm", "in", signal=True)
    outs = [(n, "sens_" + n, "out") for n in ("p_pump", "p_acc", "p_junction", "p_return", "p_suction", "q_pump", "q_relief")] + [
            ("acc_gas_volume", "Accumulator_gas", "Va"), ("tank_piston", "Piston_tank", "xmp"),
            ("shaft_power", "shaft_power_W", "out"), ("shaft_torque", "shaft_torque_Nm", "out")]
    xs = {"q_relief": -380, "p_pump": -200, "tank_piston": -100, "p_suction": 0, "q_pump": 100, "p_acc": 200,
          "acc_gas_volume": 320, "p_junction": 620, "p_return": 720}
    top = {"shaft_power": (X + 60, Y - 175), "shaft_torque": (X + 60, Y - 130)}     # next to the power chain
    for k, (n, comp, port) in enumerate(outs):
        if n in top:
            m.sysport(n, *top[n], ((k + 1) / (len(outs) + 1), 1.0, 90.0), face=(-1, 0))
            m.con(comp, port, n, n, signal=True)
            continue
        m.sysport(n, X + xs[n], Y + 470, ((k + 1) / (len(outs) + 1), 1.0, 90.0),
                  face=(1, 0) if n in ("p_junction", "p_return", "q_relief") else (-1, 0))
        m.con(comp, port, n, n, signal=True)
        m.label_below.add(n)              # connectors arrive from above: keep the name clear of them
    m.side_label.update({"Pump_AP1V": (X + 80, Y + 104), "Accumulator_gas": (X + 272, Y - 130)})
    m.label_below.update({"Tank", "Accumulator"})
    m.box(X - 420, Y - 260, 1280, 800, "SUPPLY: motor (constant speed), AP1V pump (pressure compensated), relief, "
          "HP filter, accumulator, pressure trunk | piston tank, return filter, oil cooler | shaft power and torque", size=10)
    return m


# ------------------------------------------------------------------------------------------------ actuator sheet
def actuator_sheet(kind):
    flap, yaw = kind == "flap", kind == "yaw"
    m = Sheet(f"{kind}_actuator", f"POC {kind} actuator (design review 2026-12-15 sizing, schematic P1 circuit). One sheet for both "
              "sides. Values without a source are placeholders. CONFIDENTIAL.")
    m.icon = (160.0, 200.0)
    P = m.param
    P("ps_design", 250e5, "Pa", "supply pressure used for the valve gain of the loop (top sheet passes p_set; the M7 has no sensor for it)")
    P("pt_design", 4e5, "Pa", "return pressure used for the valve gain of the loop (no sensor)")
    DECK = "design review 2026-12-15"
    BENCH = "bench 2026-12-23, this model only"      # docs/validation/poc_actuator_loop.md
    BENCH_RAKE = "bench 2026-12-24, this model only"      # docs/validation/poc_mpc.md
    # Half of the speed of the kind alone, slower direction (35.7, 11.5 and 44.3 deg/s): the six can hold it together.
    v_max = {"flap": 0.0436, "rake": 0.0983, "yaw": 0.0966}[kind]
    if flap:
        P("bore", 74e-3, "m", f"cylinder bore ({DECK})"); P("rod", 25.4e-3, "m", f"rod diameter ({DECK})")
        P("stroke", 58.2e-3, "m", f"cylinder stroke ({DECK}: 0.14 (sin 15 + sin 9))")
        P("lever", 0.14, "m", f"flap lever ({DECK}); rod = lever (sin 15deg - sin flap)")
        P("e0", 0.14 * math.sin(math.radians(15)), "m", "rod extension at flap 0 deg (rod 0 at +15 deg, retract = + flap)")
        P("q_nom", 20 / 60000, "m^3/s", "valve rated flow at 35 bar per land (D636 size 08, 20 l/min)")
        P("q_leak", 0.6 / 60000, "m^3/s", "valve null leakage at 140 bar (D636 catalog, 20 l/min size)")
        P("kv", 27.0, "1/s", f"position loop gain ({BENCH}: half of 55 1/s, where a 94 Hz cycle starts in a hold of 10 s with an empty chamber)")
        P("kpf", 1e-12, "m/Pa", f"valve-port pressure feedback gain (DPF) ({BENCH}: a 246 Hz cycle starts at 2.75e-12 in a hold of 10 s with an empty chamber)")
        P("m_eq", 50.0, "kg", "flap inertia at the rod (placeholder)")
        P("l_pline", 1.0, "m", "branch pressure line length (placeholder)")
        P("l_hose", 0.5, "m", "1/4in hose at the valve"); P("d_hose", 6.3e-3, "m", "hose inner diameter")
        P("beta_hose", 0.5e9, "Pa", "hose effective bulk modulus")
        P("l_tube", 1.6, "m", f"tube in the strut ({DECK}: valve to cylinder ~2.1 m with the hose)"); P("d_tube", 6.2e-3, "m", "tube inner diameter (3/8in)")
        P("beta_tube", 1.4e9, "Pa", "tube effective bulk modulus")
        segs = [("hose", "l_hose", "d_hose", "beta_hose"), ("tube", "l_tube", "d_tube", "beta_tube")]
    else:
        lev, amin, amax, stroke = (0.25, -35, 35, 287e-3) if yaw else (0.98, -4, 10, 240e-3)
        P("bore", 44e-3, "m", f"cylinder bore ({DECK})"); P("rod", 19e-3, "m", f"rod diameter ({DECK})")
        P("stroke", stroke, "m", f"cylinder stroke ({DECK}: lever (sin {amax} + sin {-amin}))")
        P("lever", lev, "m", f"{kind} lever ({DECK}, {amin}/+{amax} deg); rod = e0 + lever sin(angle), extend = + angle")
        P("e0", lev * math.sin(math.radians(-amin)), "m", f"rod extension at {kind} 0 deg (rod 0 at {amin} deg)")
        P("q_nom", 10 / 60000, "m^3/s", "valve rated flow at 35 bar per land (D636 size 04, 10 l/min; 20 l/min is the option)")
        P("q_leak", 0.3 / 60000, "m^3/s", "valve null leakage at 140 bar (D636 catalog, 10 l/min size)")
        P("kv", 11.0 if yaw else 4.0, "1/s", f"position loop gain ({BENCH if yaw else BENCH_RAKE}: " + ("a 63 Hz cycle starts at 17 1/s in a hold of 80 s with an empty chamber" if yaw else
          "half of 8 1/s, where a 46 Hz cycle starts in a hold of 80 s with an empty chamber; none at 7.5 1/s") + ")")
        P("kpf", 3e-12 if yaw else 1e-12, "m/Pa", f"valve-port pressure feedback gain (DPF) ({BENCH if yaw else BENCH_RAKE}: " + (
          "a 139 Hz cycle starts at 4e-12 in a hold of 80 s with an empty chamber; at 3e-12 there is a cycle at -34 deg, near the end of the travel)" if yaw else
          "a third of 3e-12, where a 160 Hz cycle starts at -3.6 deg in a hold of 80 s, none there at 2.5e-12; at 1e-12 there is no cycle from -4.0 to 10 deg)"))
        P("m_eq", 100.0, "kg", f"{kind} inertia at the rod (placeholder)")
        P("l_pline", 4.0, "m", "branch pressure line length (placeholder)")
        P("l_tube", 0.5, "m", "tube valve -> cylinder"); P("d_tube", 4.5e-3, "m", "tube inner diameter")
        P("beta_tube", 1.4e9, "Pa", "tube effective bulk modulus")
        segs = [("tube", "l_tube", "d_tube", "beta_tube")]
    P("d_pline", 7.0e-3, "m", "branch pressure line inner diameter (3/8in tube)")
    P("d_ret", 9.5e-3, "m", "return line inner diameter"); P("l_ret", 2.0 if flap else 5.0, "m", "return line length (placeholder)")
    P("ks_check", 1.05e-6, "-", "inlet check valve coefficient (~1 bar at 20 l/min)")
    P("kc_fit", 1e-8, "m^3/(s Pa)", "line fitting, laminar")
    if yaw:
        P("d_return", 1.1e-3, "m", "restrictor in the return line: it limits the speed of a yaw whose servo valve is stuck open (choice, bench 2027-01-01)")
        P("phi_lock", 3.5, "-", "pilot ratio of the lock valves (choice: default of the Hopsan library)")
        P("pf_lock", 1e5, "Pa", "spring of the lock valves, as a pressure (default of the Hopsan library)")
        P("w_lock", 300.0, "rad/s", "2nd-order frequency of the lock valves (choice)")
        P("d_lock", 0.01, "m", "lock valve: diameter (model)"); P("x_lock", 1.2e-3, "m", "lock valve: stroke (model, size of the safety valve)")
    else:
        P("d_dump", 1.5e-3 if flap else 1.8e-3, "m", "restrictor of the safe state, from the loaded chamber to the gallery (choice, bench 2027-01-01: "
          + ("flap 0.55 s to -9 deg at the flight load)" if flap else "rake 0.98 s to -4 deg at 4.3 kN m)"))
    P("d_spool", 0.01, "m", "valve spool diameter (model)"); P("xv_max", 0.5e-3, "m", "valve max spool stroke (model)")
    P("dp_land", 35e5, "Pa", "valve rating pressure drop per land")
    # D636 spool fit (tools/fit_valve.py, catalog plots read by eye): dead time -> slew limit -> 2nd order
    P("t_valve", 0.3e-3, "s", "valve dead time (D636 fit)")
    P("r_slew", 150.0, "1/s", "spool slew rate, fraction of full stroke per s (D636 fit: 0-100 % in 6.7 ms + dynamics = 8 ms)")
    P("w_valve", 2 * math.pi * 300, "rad/s", "spool 2nd-order frequency (D636 fit)"); P("z_valve", 0.9, "-", "spool damping (D636 fit)")
    P("w_dpf", 2 * math.pi * 2, "rad/s", "DPF high-pass corner")
    P("t_ref", 0.1, "s", "time constant of the shaped reference (choice: the actuator lag that the lqi controller assumes)")
    P("v_max", v_max, "m/s", f"speed limit of the shaped reference, at the rod ({BENCH}: {math.degrees(v_max / {'flap': 0.14, 'rake': 0.98, 'yaw': 0.25}[kind]):.1f} deg/s, the six can hold it together)")
    P("kff", 1.0, "-", "gain of the speed feedforward (choice: 1 = the full speed of the shaped reference)")
    P("w_load", 2 * math.pi * 20, "rad/s", f"corner of the low-pass of the load estimate, 20 Hz ({BENCH})")
    P("n_min", 0.1, "-", "lower limit of the net force in the valve gain, as a fraction of ps_design A2 (choice; 0.05 to 0.2 give no cycle on the bench)")
    P("f_s", 1000.0, "Hz", "M7 loop rate"); P("t_delay", 0.2e-3, "s", "M7 loop latency")
    P("v_dead", 15e-6, "m^3", "cylinder dead volume per chamber"); P("beta_oil", 1.2e9, "Pa", "oil bulk modulus in the cylinder")
    P("bp", 2000.0, "N s/m", "cylinder viscous friction"); P("c_leak", 1e-14, "m^3/(s Pa)", "cylinder internal leakage")
    P("rho", 870.0, "kg/m^3", "oil density"); P("eta_oil", 0.03, "Pa s", "oil dynamic viscosity")
    P("eta_w", 0.03, "-", "hose wall damping factor (Hopsan)")
    f_spool = Expr("q_nom/(0.67*sqrt(2*dp_land/rho))/(pi*d_spool*xv_max)")
    # Areas (1 = full bore, extends the rod; 2 = rod side) and the speed of the rod at full valve opening for a net
    # force N in newton: v = q_nom sqrt(N / (dp_land (A1^3 + A2^3))) (Watton 2009, eq. 4.61 and 4.66).
    A1, A2 = "(pi/4*bore^2)", "(pi/4*(bore^2-rod^2))"
    speed_per_root_net = Expr(f"q_nom/sqrt(dp_land*({A1}^3+{A2}^3))")
    net_min = Expr(f"n_min*ps_design*{A2}")
    X, Y = 2000.0, 2000.0
    # layout: P row (y+70) and T row (y+180) from the left, valve in the middle (P/T below, A/B above),
    # A row (y-130) and B row (y-80) to the cylinder top right. M7 loop in the band at the bottom: pressure damping (yD),
    # load estimate and full speed for each direction (yR retract, yE extend), position loop (yC).
    yA, yB, yP, yT = Y - 150, Y - 80, Y + 70, Y + 180
    yD, yR, yE, yC = Y + 260, Y + 340, Y + 420, Y + 570
    m.add("HydraulicCheckValve", "check", X - 20, yP, flipped=True, **{"K_s#Value": Expr("ks_check")})
    hose(m, "P_line", X + 80, yP + 4.8, "l_pline", "d_pline", "1.4e9", "ps_design")
    m.con("check", "P2", "P_line", "P1")
    valve = "valve"
    m.add("Hydraulic43Valve", valve, X + 480, Y, **{
        "C_q#Value": 0.67, "rho#Value": Expr("rho"), "d#Value": Expr("d_spool"),
        **{f"f_{s}#Value": f_spool for s in ("pa", "pb", "at", "bt")},
        # null leakage as a small underlap: leak(140 bar) = 2 sqrt(2) q_nom u / xv_max
        **{f"x_{s}#Value": Expr("-xv_max*q_leak/(2*sqrt(2)*q_nom)") for s in ("pa", "pb", "at", "bt")},
        "x_vmax#Value": Expr("xv_max"), "omega_h": Expr("w_valve"), "delta_h": Expr("z_valve")})
    m.con("P_line", "P2", valve, "PP")
    hose(m, "return_line", X + 160, yT + 4.8, "l_ret", "d_ret", "1.4e9", "pt_design")
    m.pos["return_line"] = ("HydraulicHose", X + 160, yT + 4.8, True, 0)
    m.comps[-1] = m.comps[-1][:4] + (True,) + m.comps[-1][5:]
    m.con(valve, "PT", "return_line", "P1")
    if yaw:
        m.add("HydraulicTurbulentOrifice", "return_fit", X + 30, yT, **{
            "A#Value": Expr("pi/4*d_return^2"), "C_q#Value": 0.67, "rho#Value": Expr("rho")})
    else:
        m.add("HydraulicLaminarOrifice", "return_fit", X + 30, yT, **{"Kc#Value": 1e-7})
    m.con("return_line", "P2", "return_fit", "P1")
    m.add("HydraulicFlowSensor", "sens_q_in", X + 250, Y + 25, rot=270)
    m.con("sens_q_in", "P1", valve, "PP", via=[("x", X + 284), ("y", yP)])
    m.add("HydraulicPressureSensor", "sens_p_in", X + 250, Y - 35, rot=270)
    m.con("sens_p_in", "P1", valve, "PP", via=[("x", X + 284), ("y", yP)])
    fits = {}
    for side, port, yl in (("A", "PA", yA), ("B", "PB", yB)):
        prev, pport, x = valve, port, X + 820
        if not yaw and side == ("B" if flap else "A"):      # the chamber that the water loads
            m.add("HydraulicVolumeMultiPort", "v_tap", X + 665, yl, **{"V#Value": 1e-5, "Beta_e#Value": 1.0e9, "P1#Pressure": Expr("ps_design/2")})
            m.add("HydraulicLaminarOrifice", "fit_tap", X + 740, yl, **{"Kc#Value": Expr("kc_fit")})
            m.con(valve, port, "v_tap", "P1"); m.con("v_tap", "P1", "fit_tap", "P2")
            prev, pport = "fit_tap", "P1"
        for seg, l, d, beta in segs:
            h = f"{seg}_{side}"
            hose(m, h, x, yl + 4.8, l, d, beta, "ps_design/2")
            m.con(prev, pport, h, "P1")
            f = f"fit_{seg}_{side}"
            m.add("HydraulicLaminarOrifice", f, x + 90, yl, **{"Kc#Value": Expr("kc_fit")})
            m.con(h, "P2", f, "P2")
            prev, pport, x = f, "P1", x + 180
        fits[side] = prev
    m.add("HydraulicPressureSensor", "p_VA", X + 420, Y - 95, rot=270); m.con("p_VA", "P1", valve, "PA")
    m.add("HydraulicPressureSensor", "p_VB", X + 600, Y - 30, rot=90); m.con("p_VB", "P1", valve, "PB")
    if not yaw:
        # Safe state: the chamber that the water loads empties into the gallery when the gallery has no pressure. In normal
        # flight the gallery has more pressure than the chamber, and the check valve is closed.
        m.add("HydraulicCheckValve", "dump_check", X + 700, Y + 40, flipped=True, **{"K_s#Value": Expr("ks_check")})
        m.add("HydraulicVolumeMultiPort", "v_dump", X + 780, Y + 40, **{"V#Value": 5e-6, "Beta_e#Value": 1.0e9, "P1#Pressure": Expr("ps_design")})
        m.add("HydraulicTurbulentOrifice", "dump_orifice", X + 870, Y + 40, **{
            "A#Value": Expr("pi/4*d_dump^2"), "C_q#Value": 0.67, "rho#Value": Expr("rho")})
        m.con("v_tap", "P1", "dump_check", "P1"); m.con("dump_check", "P2", "v_dump", "P1"); m.con("v_dump", "P1", "dump_orifice", "P2")
        m.sysport("D", X + 960, Y + 40, (0.0, 0.41, 180.0), face=(-1, 0)); m.con("dump_orifice", "P1", "D", "D")
    xc = X + (1340 if yaw else 1020 + 180 * (len(segs) - 1))
    m.add("HydraulicCylinderC", "cylinder", xc, Y - 220, **{
        "A_1#Value": Expr("pi/4*bore^2"), "A_2#Value": Expr("pi/4*(bore^2-rod^2)"), "s_l#Value": Expr("stroke"),
        "V_1#Value": Expr("v_dead"), "V_2#Value": Expr("v_dead"), "B_p#Value": Expr("bp"), "Beta_e#Value": Expr("beta_oil"),
        "c_leak#Value": Expr("c_leak"), "P3#Position": Expr("-e0"),
        "P1#Pressure": Expr("ps_design/2"), "P2#Pressure": Expr("ps_design/2")})
    if yaw:
        # Safe state: a lock valve (pilot-operated check valve) at each port of the cylinder. It is open while the gallery has pressure.
        # It is not vented: the pressure on the side of the servo valve pushes the pilot piston back. So it opens when
        # phi_lock (p_gallery - p_valve) > p_cylinder - p_valve + pf_lock, and a flow to the cylinder is always free (check valve).
        m.add("HydraulicLaminarOrifice", "fit_pilot", X + 750, Y + 130, **{"Kc#Value": Expr("kc_fit")})
        m.add("HydraulicVolumeMultiPort", "v_pilot", X + 850, Y + 130, **{"V#Value": 5e-6, "Beta_e#Value": 1.0e9, "P1#Pressure": Expr("ps_design")})
        m.sysport("D", X + 660, Y + 130, (0.0, 0.41, 180.0), face=(1, 0)); m.con("fit_pilot", "P2", "D", "D"); m.con("fit_pilot", "P1", "v_pilot", "P1")
        m.add("HydraulicPressureSensor", "p_pilot", X + 800, Y + 200, rot=90); m.con("p_pilot", "P1", "fit_pilot", "P1")
        for side, n, yl, out, ys in (("A", "P1", yA, -1, Y + 200), ("B", "P2", Y - 40, 1, Y + 380)):
            # out: the check valve and the sensors are above the lock of A and below the lock of B
            m.add("HydraulicVolumeMultiPort", f"v_lock_{side}", X + 1000, yl, **{"V#Value": 5e-6, "Beta_e#Value": 1.0e9, "P1#Pressure": Expr("ps_design/2")})
            m.add("Hydraulic22Valve", f"lock_{side}", X + 1100, yl, **{
                "C_q#Value": 0.67, "rho#Value": Expr("rho"), "d#Value": Expr("d_lock"), "f#Value": 1.0, "x_vmax#Value": Expr("x_lock"),
                "omega_h": Expr("w_lock"), "delta_h": 1.0})
            m.add("HydraulicCheckValve", f"free_{side}", X + 1100, yl + 75 * out, flipped=True, **{"K_s#Value": Expr("ks_check")})
            m.con(fits[side], "P1", f"v_lock_{side}", "P1"); m.con(f"v_lock_{side}", "P1", f"lock_{side}", "PP"); m.con(f"v_lock_{side}", "P1", f"free_{side}", "P1")
            m.con(f"lock_{side}", "PA", "cylinder", n); m.con(f"free_{side}", "P2", "cylinder", n)
            m.add("HydraulicPressureSensor", f"p_valve_{side}", X + 1030, yl + 130 * out, rot=270); m.con(f"p_valve_{side}", "P1", f"lock_{side}", "PP")
            m.add("HydraulicPressureSensor", f"p_cyl_{side}", X + (1180 if side == "A" else 1260), yl + 130 * out, rot=90); m.con(f"p_cyl_{side}", "P1", f"lock_{side}", "PA")
            m.add("SignalSubtract", f"pilot_net_{side}", X + 980, ys); m.add("SignalSaturation", f"pilot_push_{side}", X + 1060, ys, **{"y_upper#Value": 1e12, "y_lower#Value": 0.0})
            m.add("SignalGain", f"pilot_ratio_{side}", X + 1140, ys, **{"k#Value": Expr("phi_lock")})
            m.add("SignalSubtract", f"holds_{side}", X + 980, ys + 70); m.add("SignalSubtract", f"balance_{side}", X + 1060, ys + 70)
            m.add("SignalSmallerThan", f"opens_{side}", X + 1140, ys + 70, **{"x_limit#Value": Expr("-pf_lock")})
            m.add("SignalGain", f"stroke_{side}", X + 1220, ys + 70, **{"k#Value": Expr("x_lock")})
            for a, b, port in ((f"p_pilot", "pilot_net", "in1"), (f"p_valve_{side}", "pilot_net", "in2"), (f"pilot_net_{side}", "pilot_push", "in"),
                               (f"pilot_push_{side}", "pilot_ratio", "in"), (f"p_cyl_{side}", "holds", "in1"), (f"p_valve_{side}", "holds", "in2"),
                               (f"holds_{side}", "balance", "in1"), (f"pilot_ratio_{side}", "balance", "in2"), (f"balance_{side}", "opens", "in"),
                               (f"opens_{side}", "stroke", "in")):
                m.con(a, "out", f"{b}_{side}", port, signal=True)
            m.con(f"stroke_{side}", "out", f"lock_{side}", "in", signal=True)
            m.label_below.update({f"pilot_net_{side}", f"holds_{side}", f"balance_{side}", "lock_A"})
    else:
        m.con(fits["A"], "P1", "cylinder", "P1"); m.con(fits["B"], "P1", "cylinder", "P2")
    m.add("MechanicTranslationalMass", "inertia", xc + 125, Y - 220, **{
        "m": Expr("m_eq"), "B#Value": 0.0, "k#Value": 0.0, "x_min#Value": -1.0, "x_max#Value": 1.0})
    m.con("cylinder", "P3", "inertia", "P1")
    m.add("MechanicForceTransformer", "load", xc + 230, Y - 220, flipped=True, **{"P1#Position": Expr("e0")})
    m.con("load", "P1", "inertia", "P2")
    m.add("MechanicPositionSensor", "rod_position", xc + 180, Y - 310, rot=90); m.con("rod_position", "P1", "inertia", "P2")
    # M7 loop. ref_travel = ref clipped to the travel of the rod: without it the shaped reference goes on past an end stop,
    # and the rod waits when the reference comes back. Shaped reference:
    # ref_speed = clip((ref_travel - ref_shaped) / t_ref, -v_max, v_max), ref_shaped = its integral
    # from e0 (the start of the rod). ref_delay (one internal step) breaks the algebraic loop of the integral.
    def sig(a, b, port="in", via=()):
        m.con(a, "out", b, port, signal=True, via=via)
    m.add("SignalSaturation", "ref_travel", X - 325, yC, **{"y_upper#Value": Expr("stroke"), "y_lower#Value": 0.0})
    m.add("SignalSubtract", "ref_err", X - 250, yC)
    m.add("SignalGain", "t_ref_gain", X - 180, yC, **{"k#Value": Expr("1/t_ref")})
    m.add("SignalSaturation", "ref_speed", X - 105, yC, **{"y_upper#Value": Expr("v_max"), "y_lower#Value": Expr("-v_max")})
    m.add("SignalIntegrator2", "ref_shaped", X - 20, yC, **{"out#Value": Expr("e0")})
    m.add("SignalUnitDelay", "ref_delay", X - 105, yC - 60, flipped=True)
    sig("ref_travel", "ref_err", "in1"); sig("ref_err", "t_ref_gain"); sig("t_ref_gain", "ref_speed"); sig("ref_speed", "ref_shaped")
    sig("ref_shaped", "ref_delay"); sig("ref_delay", "ref_err", "in2")
    # speed_cmd = kff ref_speed + kv (ref_shaped - x). err: in2 below (flipped and turned)
    m.add("SignalSubtract", "err", X + 50, yC, flipped=True, rot=180)
    m.add("SignalGain", "Kv_gain", X + 115, yC, **{"k#Value": Expr("kv")})
    m.add("SignalGain", "Kff_gain", X + 115, yC - 70, **{"k#Value": Expr("kff")})
    m.add("SignalAdd", "speed_cmd", X + 185, yC)
    sig("ref_shaped", "err", "in1"); sig("err", "Kv_gain"); sig("Kv_gain", "speed_cmd", "in1")
    sig("ref_speed", "Kff_gain"); sig("Kff_gain", "speed_cmd", "in2")
    # Load, + retracts: load_est = LP(pA A1 - pB A2)
    m.add("SignalGain", "force_A", X - 220, yR, **{"k#Value": Expr(A1)})
    m.add("SignalGain", "force_B", X - 200, yD, **{"k#Value": Expr(A2)})
    m.add("SignalSubtract", "force_AB", X - 150, yR)
    m.add("SignalLP1Filter", "load_est", X - 80, yR, omega=Expr("w_load"))
    sig("p_VA", "force_A"); sig("p_VB", "force_B"); sig("force_A", "force_AB", "in1"); sig("force_B", "force_AB", "in2")
    sig("force_AB", "load_est")
    # Full speed for each direction: net force ps A2 - pt A1 + load (retract), ps A1 - pt A2 - load (extend)
    m.add("SignalAdd", "net_ret", X + 10, yR, **{"in1#Value": Expr(f"ps_design*{A2}-pt_design*{A1}")})
    m.add("SignalSubtract", "net_ext", X + 10, yE, **{"in1#Value": Expr(f"ps_design*{A1}-pt_design*{A2}")})
    for d, y in (("ret", yR), ("ext", yE)):
        m.add("SignalSaturation", f"net_{d}_lim", X + 80, y, **{"y_lower#Value": net_min, "y_upper#Value": 1e12})   # no upper limit
        m.add("SignalSqrt", f"root_{d}", X + 145, y)
        m.add("SignalGain", f"v_{d}_full", X + 210, y, **{"k#Value": speed_per_root_net})
        sig("load_est", f"net_{d}", "in2"); sig(f"net_{d}", f"net_{d}_lim"); sig(f"net_{d}_lim", f"root_{d}")
        sig(f"root_{d}", f"v_{d}_full")
    # v_full: in1 (extend) when speed_cmd >= 0, else in2 (retract). Flipped and turned: in2 above in1, route below
    m.add("SignalSmallerThan", "retracts", X + 245, yC - 70, **{"x_limit#Value": 0.0})
    m.add("SignalDualRoute", "v_full", X + 290, (yR + yE) / 2, flipped=True, rot=180)
    sig("speed_cmd", "retracts"); sig("retracts", "v_full", "route")
    sig("v_ext_full", "v_full", "in1"); sig("v_ret_full", "v_full", "in2")
    # xv = xv_max speed_cmd / v_full - kpf HP(pA - pB), sampled, delayed
    m.add("SignalDivide", "opening", X + 345, yC)
    m.add("SignalGain", "xv_gain", X + 405, yC, **{"k#Value": Expr("xv_max")})
    m.add("SignalSubtract", "cmd", X + 470, yC)
    sig("speed_cmd", "opening", "in1"); sig("v_full", "opening", "in2"); sig("opening", "xv_gain"); sig("xv_gain", "cmd", "in1")
    m.add("SignalSubtract", "dp", X + 255, yD)
    m.add("SignalHP1Filter", "dpf_highpass", X + 320, yD, omega=Expr("w_dpf"))
    m.add("SignalGain", "Kpf_gain", X + 390, yD, **{"k#Value": Expr("kpf")})
    sig("dp", "dpf_highpass"); sig("dpf_highpass", "Kpf_gain"); sig("Kpf_gain", "cmd", "in2")
    m.add("SignalSampleAndHold", "M7_hold", X + 540, yC, **{"f_s#Value": Expr("f_s")})
    m.add("SignalTimeDelay", "M7_delay", X + 615, yC, deltat=Expr("t_delay"))
    sig("cmd", "M7_hold"); sig("M7_hold", "M7_delay")
    m.add("SignalTimeDelay", "valve_dead_time", X + 695, yC, deltat=Expr("t_valve"))
    m.add("SignalRateLimiter", "valve_slew", X + 835, yC, **{"c_up#Value": Expr("r_slew*xv_max"), "c_down#Value": Expr("-r_slew*xv_max")})
    sig("M7_delay", "valve_dead_time")
    # Failure "servo valve stuck open" (input +1: P to A, -1: P to B; 0 is normal). The 1 m is far above each command,
    # so the spool goes to its stop at the slew rate and stays there.
    m.add("SignalGain", "stuck_gain", X + 695, yC - 90, **{"k#Value": 1.0})
    m.add("SignalAdd", "stuck_add", X + 760, yC)
    sig("valve_dead_time", "stuck_add", "in1"); sig("stuck_gain", "stuck_add", "in2"); sig("stuck_add", "valve_slew")
    m.label_below.add("stuck_add")
    m.sysport("stuck", X + 620, yC - 90, (0.0, 0.97, 180.0), face=(1, 0)); m.con("stuck", "stuck", "stuck_gain", "in", signal=True)
    sig("valve_slew", valve, via=[("x", X + 880), ("y", yT + 40), ("x", X + 385), ("y", Y + 10)])
    m.con("p_VA", "out", "dp", "in1", signal=True); m.con("p_VB", "out", "dp", "in2", signal=True)
    # container ports
    xo = xc + 330
    m.sysport("P", X - 100, yP, (0.0, 0.12, 180.0), face=(1, 0)); m.con("P", "P", "check", "P1")
    m.sysport("T", X - 100, yT, (0.0, 0.3, 180.0), face=(1, 0)); m.con("return_fit", "P2", "T", "T")
    m.sysport("ref", X - 400, yC, (0.0, 0.62, 180.0), face=(1, 0)); m.con("ref", "ref", "ref_travel", "in", signal=True)
    m.sysport("force", xo, Y - 220, (0.0, 0.85, 180.0), face=(-1, 0)); m.con("force", "force", "load", "F", signal=True)
    m.con("rod_position", "out", "err", "in2", signal=True, via=[("x", xc + 225), ("y", Y - 350), ("x", X - 430), ("y", yC + 45), ("x", X + 50)])
    where_out = {"x": (xo, Y - 310, (-1, 0)), "pB": (xo, Y - 30, (-1, 0)), "p_in": (X - 100, Y - 35, (1, 0)),
                 "q": (X - 100, Y + 25, (1, 0)), "pA": (X - 100, Y - 95, (1, 0))}
    for k, (n, comp) in enumerate((("x", "rod_position"), ("p_in", "sens_p_in"), ("pA", "p_VA"), ("pB", "p_VB"), ("q", "sens_q_in"))):
        ox_, oy_, fc = where_out[n]
        m.sysport(n, ox_, oy_, (1.0, (k + 1) / 6, 0.0), face=fc); m.con(comp, "out", n, n, signal=True)
    m.side_label["valve"] = (X + 405, Y + 27)
    m.label_below.update({"ref_err", "speed_cmd", "opening", "cmd", "dp", "force_AB", "net_ret", "net_ext"})
    where = ("HULL valve -> 1/4in hose -> strut tube -> FOIL cylinder" if flap else
             f"valve on the {kind} cylinder, short tube" + (" (location not known yet)" if kind == "yaw" else ""))
    m.box(X - 455, Y - 400, xo + 495 - X, 1050, f"{kind.upper()} ACTUATOR: {where}. Inputs: ref = rod position "
          "reference (m), force = rod force (N, + retracts). M7 loop: first-order shaped reference, speed feedforward, "
          "valve gain for each direction\n(load from pA and pB), pressure damping; 1 kHz sample and hold, latency t_delay. "
          "Valve: D636 fit (dead time, slew, 2nd order, null leakage).", size=10)
    return m


# ------------------------------------------------------------------------------------------------ top sheets
# (instance, sheet kind, column: 0 port side / 1 starboard side, row)
ACTS = [("flap_P", "flap", 0, 0), ("flap_S", "flap", 1, 0), ("rake_P", "rake", 0, 1), ("rake_S", "rake", 1, 1),
        ("yaw_P", "yaw", 0, 2), ("yaw_S", "yaw", 1, 2)]
OUTS = ("x", "p_in", "pA", "pB", "q")
SUPPLY_OUTS = ("p_pump", "p_acc", "p_junction", "p_return", "p_suction", "q_pump", "q_relief", "acc_gas_volume", "tank_piston",
               "shaft_power", "shaft_torque")


def top_sheet(variant, sup, sheets):
    fmu = variant == "fmu"
    m = Sheet(f"poc_{variant}", "POC flight-control hydraulics (design review 2026-12-15): supply + 2 flaps + 2 rakes + 2 yaw. "
              + ("FMU interface variant." if fmu else "Replay variant: inputs from inputs/replay/<actuator>.csv.")
              + " Placeholder values. CONFIDENTIAL.")
    m.param("p_set", 250e5, "Pa", "system pressure (Denis 2026-12-15: 250 bar operating, sized for 350; review deck: flap circuit 280 bar)")
    X, Y = 2000.0, 2000.0
    COLX, ROWY, PBUS, TBUS = (X + 1000, X + 1680), 420.0, 150.0, 125.0
    rows = max(r for *_, r in ACTS) + 1
    m.sub("Supply", sup, X - 130, Y + 420, {"p_set": Expr("p_set"), "p_relief": Expr("p_set+30e5")})
    SW, SH = sup.icon
    m.add("HydraulicVolumeMultiPort", "P_junction", X + 540, Y + 420 - SH / 2 + 0.3 * SH, **{"V#Value": 0.05e-3, "Beta_e#Value": 1.0e9, "P1#Pressure": Expr("p_set")})
    m.add("HydraulicVolumeMultiPort", "T_junction", X + 540, Y + 420 - SH / 2 + 0.7 * SH + 30, **{"V#Value": 0.05e-3, "Beta_e#Value": 1.0e9, "P1#Pressure": 4e5})
    # Safety valve (3/2, spring): with power the supply feeds the gallery (P_junction), without it the gallery is open to the tank and
    # the supply is closed. safety_on = 1 - the input "safety_open". The water then moves the flaps and the rakes to their less-lift ends.
    yv = Y + 420 - SH / 2 + 0.3 * SH
    m.param("d_safety", 0.01, "m", "safety valve: spool diameter (model)"); m.param("x_safety", 1.2e-3, "m", "safety valve: spool stroke (model; about 3 bar at 40 l/min, choice)")
    m.param("w_safety", 100.0, "rad/s", "safety valve: 2nd-order frequency (choice: about 50 ms to open)")
    m.add("HydraulicVolumeMultiPort", "P_supply", X + 360, yv, **{"V#Value": 0.05e-3, "Beta_e#Value": 1.0e9, "P1#Pressure": Expr("p_set")})
    m.add("Hydraulic32DirectionalValve", "safety_valve", X + 430, yv - 90, **{
        "C_q#Value": 0.67, "rho#Value": 870.0, "d#Value": Expr("d_safety"), "f#Value": 1.0, "x_vmax#Value": Expr("x_safety"),
        "xv#Value": Expr("x_safety"), "omega_h": Expr("w_safety"), "delta_h": 1.0})
    m.add("SignalSubtract", "safety_on", X + 300, yv - 82, **{"in1#Value": 1.0})
    m.con("safety_on", "out", "safety_valve", "in", signal=True)
    m.con("Supply", "P", "P_supply", "P1"); m.con("P_supply", "P1", "safety_valve", "PP"); m.con("safety_valve", "PA", "P_junction", "P1")
    m.con("safety_valve", "PT", "T_junction", "P1"); m.con("Supply", "T", "T_junction", "P1")
    if fmu:
        m.add("SignalInputInterface", "safety_open_in", X + 200, yv - 130); m.con("safety_open_in", "out", "safety_on", "in2", signal=True)
        px, py = m.port_xy("Supply", "pump_off")
        m.add("SignalInputInterface", "pump_off_in", px - 60, py); m.con("pump_off_in", "out", "Supply", "pump_off", signal=True)
    if not fmu:
        yclk = Y + rows * ROWY + 40
        m.add("SignalTime", "Clock", X + 740, yclk)
        m.box(X + 340, yclk + 30, 520, 40, "Replay inputs: ../inputs/replay/<actuator>.csv (t, rod ref m, rod force N)", size=9, border=False)
    for an, kind, col, row in ACTS:
        sh = sheets[kind]
        x, y = COLX[col], Y + row * ROWY
        m.sub(an, sh, x, y, {"ps_design": Expr("p_set")})
        W, H = sh.icon
        (_, pp), (_, tp) = m.port_xy(an, "P"), m.port_xy(an, "T")
        if col == 0:
            m.con("P_junction", "P1", an, "P", via=[("x", X + 620), ("y", pp)])
            m.con("T_junction", "P1", an, "T", via=[("x", X + 660), ("y", tp)])
        else:
            m.con("P_junction", "P1", an, "P", via=[("x", X + 620), ("y", y - H / 2 - PBUS), ("x", x - W / 2 - 40), ("y", pp)])
            m.con("T_junction", "P1", an, "T", via=[("x", X + 660), ("y", y - H / 2 - TBUS), ("x", x - W / 2 - 60), ("y", tp)])
        dx, dy_ = m.port_xy(an, "D")
        if col == 0:
            m.con("P_junction", "P1", an, "D", via=[("x", X + 640), ("y", dy_)])
        else:
            m.con("P_junction", "P1", an, "D", via=[("x", X + 640), ("y", y - H / 2 - PBUS - 25), ("x", x - W / 2 - 20), ("y", dy_)])
        if fmu:
            m.add("SignalInputInterface", f"{an}_stuck_in", x - W / 2 - 110, m.port_xy(an, "stuck")[1])
            m.con(f"{an}_stuck_in", "out", an, "stuck", signal=True)
        for nm, dy in (("ref", 40), ("force", 80)):
            src = f"{an}_{nm}_in"
            px, py = m.port_xy(an, nm)
            bx, by = x - W / 2 - (110 if nm == "ref" else 45), py
            if fmu:
                m.add("SignalInputInterface", src, bx, by)
            else:
                m.add("Signal1DLookupTable", src, bx, by, filename=f"../inputs/replay/{an}.csv",
                      csvsep=",", inid=0.0, outid=1.0 if nm == "ref" else 2.0, numlineskip=1.0)
                m.con("Clock", "out", src, "in", signal=True, via=[("x", x - W / 2 - 150), ("y", by)])
            m.con(src, "out", an, nm, signal=True)
        if fmu:
            for k, n in enumerate(OUTS):
                o = f"out_{an}_{n}"
                px, py = m.port_xy(an, n)
                m.add("SignalOutputInterface", o, x + W / 2 + 60 + 95 * (k % 3), py)
                m.con(an, n, o, "in", signal=True)
    if fmu:
        for k, n in enumerate(SUPPLY_OUTS):
            o = f"out_{n}"
            px, py = m.port_xy("Supply", n)
            m.add("SignalOutputInterface", o, px, py + 60 + 50 * (k % 2), rot=90)
            m.label_below.add(o)
            m.con("Supply", n, o, "in", signal=True)
    return m


def report(sheets):
    """Overlap check of every sheet; returns the number of issues."""
    n = 0
    for s in sheets:
        iss = layout.check(s, s.routed())
        print(f"{s.name}: {len(iss)} layout issue(s)")
        for i in iss:
            print("   ", i)
        n += len(iss)
    return n


if __name__ == "__main__":
    if "--force" not in sys.argv and "--check" not in sys.argv and any(
            os.path.exists(os.path.join(MODELS, f)) for f in os.listdir(MODELS) if f.endswith(".hmf")):
        sys.exit("models/*.hmf exist and are the reference. Use --force to overwrite them (or --check to only check the layout).")
    sup, flap, rake, yaw = supply_sheet(), actuator_sheet("flap"), actuator_sheet("rake"), actuator_sheet("yaw")
    kinds = {"flap": flap, "rake": rake, "yaw": yaw}
    sheets = [sup, flap, rake, yaw, top_sheet("replay", sup, kinds), top_sheet("fmu", sup, kinds)]
    report(sheets)
    if "--check" in sys.argv:
        sys.exit(0)
    write_icon(sup, "SUPPLY", "pump, relief, filters, accumulator, piston tank")
    write_icon(flap, "FLAP", "hull valve / foil cylinder")
    write_icon(rake, "RAKE", "valve on cylinder")
    write_icon(yaw, "YAW", "valve on cylinder")
    for s in sheets:
        open(os.path.join(MODELS, s.name + ".hmf"), "w").write(s.xml(dict(t_stop=10.5, ts=2e-5, nlog=10500)))
        print("wrote", s.name + ".hmf")
