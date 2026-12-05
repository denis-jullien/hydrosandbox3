"""The sources of a picture: the rows of SOURCES and the `source` messages of the job `sources`
(the curves of a `.foil` file, the place and the axes of each outside file). A `Maker` in the
test process on a copy of the MiniPOC (one maker for the file, the two reference reads
skipped) and on a copy of the small craft."""

import math
import shutil
from pathlib import Path

import numpy as np
import pytest
from hydrosandbox_studio import sources
from hydrosandbox_studio.maker import Maker
from hydrosandbox_studio.sources import SOLID_NOTE, SOURCE_STATIONS
from hydrosandbox_studio.testing import SMALL, copied

import hydrosandbox as hs

MINIPOC = Path(__file__).resolve().parents[3] / "vessels" / "minipoc" / "minipoc.py"
FRONT, AFT = "assets/front_251017_v4.foil", "assets/aft_251017_v5_5cm.foil"
STEP, STL = "assets/minipoc_surfaces_and_points.stp", "assets/MINIPOC_2m_cut.stl"
READS = ["reference minipoc_surfaces_and_points", "reference MINIPOC_2m_cut"]


class Run:
    """A maker on a craft file and the messages of its pictures."""

    def __init__(self, craft_file):
        self.file = craft_file
        self.sent = []
        self.maker = Maker(craft_file, hs.Store(),
                           lambda header, frames: self.sent.append((header, frames)))

    def picture(self, number, **options):
        self.sent.clear()
        self.maker.picture(number, cause="file", **options)
        return list(self.sent)


def of_type(messages, kind):
    return [(header, frames) for header, frames in messages if header["type"] == kind]


def jobs(messages):
    """The last state of each job of `messages`, by name."""
    return {header["name"]: header["state"] for header, _ in of_type(messages, "job")}


def arrays_of(header, frames):
    """The arrays of a message by name, from its frames."""
    found = {}
    for entry, frame in zip(header["arrays"], frames, strict=True):
        dtype = {"f4": "<f4", "u4": "<u4"}[entry["dtype"]]
        found[entry["name"]] = np.frombuffer(frame, dtype=dtype).reshape(entry["shape"])
    return found


@pytest.fixture(scope="module")
def minipoc(tmp_path_factory):
    """The maker on a copy of the MiniPOC, the messages of its first picture and the craft of
    that picture (loaded one time here: a test that changes the params file of the copy does
    not change it)."""
    run = Run(copied(MINIPOC, tmp_path_factory.mktemp("minipoc")))
    return run, run.picture(1, skip=READS), hs.load(run.file)


def source_of(messages, file):
    found = [(header, frames) for header, frames in of_type(messages, "source")
             if header["file"] == file]
    assert len(found) == 1, file
    return found[0]


def test_sources_has_a_row_for_each_outside_file_with_its_eye_and_its_mark(minipoc):
    run, messages, loaded = minipoc
    tree = of_type(messages, "tree")[0][0]["nodes"]
    sources = next(node for node in tree if node["id"] == "s/sources")["children"]
    outside = hs.outside_files(loaded.craft)
    assert [node["id"] for node in sources] == [
        f"files/{each.path.relative_to(run.file.parent).as_posix()}" for each in outside]
    assert [node["id"] for node in sources] == [f"files/{name}" for name in (FRONT, AFT, STEP,
                                                                             STL)]
    front, aft, step, stl = sources
    assert front["built"] and aft["built"]
    assert front["shows"] == ["front_foil", "front_strut_port", "front_strut_stbd"]
    assert aft["shows"] == ["elevator_stbd", "rudder_stbd", "elevator_port", "rudder_port"]
    assert not step["built"] and not stl["built"]
    assert step["shows"] == ["references.minipoc_surfaces_and_points"]
    assert stl["shows"] == ["references.MINIPOC_2m_cut"]
    # the job `sources` comes after the reference jobs and sends one source for each file
    names = [header["name"] for header, _ in of_type(messages, "job")]
    assert list(dict.fromkeys(names)) == ["mesh", *READS, "sources"]
    assert jobs(messages)["sources"] == "done"
    assert [header["file"] for header, _ in of_type(messages, "source")] == [
        FRONT, AFT, STEP, STL]
    assert messages[-1][0]["state"] == "complete"
    # the thing of a file has its placement
    things = of_type(messages, "craft")[0][0]["things"]
    rows = {row["label"]: row["text"] for row in things[f"files.{FRONT}"]["rows"]}
    assert rows["placement"] == ("origin (0.86759, -0.372125, -0.04861) m, body axes; axes of "
                                 "the file forward +x, starboard -y, down -z; unit m")
    aft_rows = [row["label"] for row in things[f"files.{AFT}"]["rows"]]
    assert aft_rows.count("placement 1") == 1 and aft_rows.count("placement 2") == 1


def test_the_source_of_a_foil_file_has_the_curves_of_its_parts(minipoc):
    run, messages, loaded = minipoc
    header, frames = source_of(messages, FRONT)
    path = run.file.parent / FRONT
    parts = {part.name: part for part in loaded.craft.lifting_parts()}
    assert header["kind"] == "foil_file"
    assert header["parts"] == ["front_foil", "front_strut_port", "front_strut_stbd"]
    assert header["references"] == [] and header["unit"] == "m" and header["note"] is None
    assert header["origin_m"] == pytest.approx([0.86759, -0.372125, -0.04861])
    assert header["axes"] == [[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]]
    elements = header["elements"]
    assert [each["name"] for each in elements] == list(
        hs.FoilFile(path, at_m=(0, 0, 0)).elements)
    used = [each for each in elements if each["part"] is not None]
    assert len(used) == 6
    for each in used:
        assert each["count"] == SOURCE_STATIONS == 33
        assert each["name"] in [e.name for e in parts[each["part"]].shape.elements]
    assert [each["first"] for each in used] == [33 * k for k in range(6)]
    arrays = arrays_of(header, frames)
    for name in ("span_m", "chord_m", "sweep_m", "twist_deg", "section"):
        assert arrays[name].shape == (33 * len(used),), name
    # the stations of an element: 33 equal steps inside its range
    wing = next(each for each in used if each["name"] == "WingIBPort")
    shape = parts["front_foil"].shape
    element = next(e for e in shape.elements if e.name == "WingIBPort")
    width = element.eta_to - element.eta_from
    etas = np.linspace(element.eta_from + 1e-6 * width, element.eta_to - 1e-6 * width, 33)
    for k in (0, 16, 32):
        row = wing["first"] + k
        station = shape.station(float(etas[k]))
        assert arrays["chord_m"][row] == np.float32(station.chord_m)
        assert arrays["span_m"][row] == np.float32(etas[k] * shape.length_m)
        assert arrays["twist_deg"][row] == np.float32(math.degrees(station.twist_rad))
        assert arrays["sweep_m"][row] == np.float32(station.le_m[0] - 0.86759)
    for each in used:
        span = arrays["span_m"][each["first"]:each["first"] + each["count"]]
        assert np.all(np.diff(span) > 0), each["name"]
    sections = header["sections"]
    names = [each["name"] for each in sections]
    assert len(set(names)) == len(names) > 0
    assert arrays["section"].max() < len(sections)
    assert arrays["section"][wing["first"]] == names.index(
        shape.airfoil(float(etas[0])).name)
    # the points of a section: its upper points, then its lower points
    airfoil = shape.airfoil(float(etas[0]))
    first = sections[names.index(airfoil.name)]
    points = arrays["section_points"][first["first"]:first["first"] + first["count"]]
    assert points.shape == (len(airfoil.upper) + len(airfoil.lower), 2)
    assert np.array_equal(points, np.asarray([*airfoil.upper, *airfoil.lower], dtype="<f4"))
    assert first["first"] + first["count"] <= arrays["section_points"].shape[0]
    # the server says where the lower side starts: the page does not find it from the x order
    assert first["upper"] == len(airfoil.upper)
    assert all(each["upper"] < each["count"] for each in sections)


def test_each_file_of_the_craft_names_the_digest_of_its_source(minipoc):
    _, messages, _ = minipoc
    craft = of_type(messages, "craft")[0][0]
    made = {header["file"]: header["digest"] for header, _ in of_type(messages, "source")}
    assert {each["shown"]: each["source"] for each in craft["files"]} == made
    assert len(set(made.values())) == 4


def test_the_element_names_come_from_the_read_of_the_load(tmp_path):
    # a save of the file after the load: the names are of the bytes of the load
    file = copied(MINIPOC, tmp_path)
    craft = hs.load(file).craft
    outside = next(each for each in hs.outside_files(craft) if each.path.name == Path(FRONT).name)
    names = hs.FoilFile(outside.path, at_m=(0, 0, 0)).elements
    outside.path.write_text("not a .foil file")
    header, _ = sources.source_message(outside, craft, file.parent)
    assert list(dict.fromkeys(each["name"] for each in header["elements"])) == list(names)


def test_the_aft_file_is_placed_two_times(minipoc):
    _, messages, _ = minipoc
    header, _ = source_of(messages, AFT)
    # each element is used by a part of each place: one entry for each element and part
    assert [(each["name"], each["part"]) for each in header["elements"]] == [
        ("AftStrut", "rudder_stbd"), ("AftStrut", "rudder_port"),
        ("AftElevatorStbd", "elevator_stbd"), ("AftElevatorStbd", "elevator_port"),
        ("AftElevatorPort", "elevator_stbd"), ("AftElevatorPort", "elevator_port")]
    assert header["origin_m"] == pytest.approx([0.084641, 0.381541, -0.066301])
    assert "placed 2 times" in header["note"]


def test_the_source_of_a_reference_has_its_place_and_no_curve(minipoc):
    _, messages, _ = minipoc
    step, frames = source_of(messages, STEP)
    assert step["kind"] == "reference" and step["unit"] == "mm"
    assert step["references"] == ["minipoc_surfaces_and_points"] and step["parts"] == []
    assert step["elements"] == [] and step["sections"] == [] and step["arrays"] == []
    assert frames == []
    # the origin of the file is 0.135 m above the origin of the craft file (z down in body)
    assert step["origin_m"] == pytest.approx([0.0, 0.0, -0.135])
    assert step["axes"] == [[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]]
    stl, _ = source_of(messages, STL)
    assert stl["origin_m"] == [0.0, 0.0, 0.0] and stl["unit"] == "m"


def test_a_source_is_sent_again_only_when_its_digest_changes(minipoc):
    run, messages, _ = minipoc
    digests = {header["file"]: header["digest"] for header, _ in of_type(messages, "source")}
    mass = run.picture(2, skip=READS, write=[{"name": "mass_kg", "value": 60.0, "set": None}])
    assert of_type(mass, "source") == [] and "sources" not in jobs(mass)
    assert mass[-1][0]["state"] == "complete"
    incidence = run.picture(3, skip=READS,
                            write=[{"name": "incidence_deg", "value": 3.0, "set": None}])
    sent = [header for header, _ in of_type(incidence, "source")]
    assert [header["file"] for header in sent] == [FRONT]
    assert sent[0]["digest"] != digests[FRONT]
    job = [header for header, _ in of_type(incidence, "job") if header["name"] == "sources"]
    assert job[0]["things"] == [f"files.{FRONT}"] and job[-1]["state"] == "done"
    # the craft of the picture names the new digest before the job sends it
    files = {each["shown"]: each["source"] for each in of_type(incidence, "craft")[0][0]["files"]}
    assert files[FRONT] == sent[0]["digest"] and files[AFT] == digests[AFT]


def test_a_solid_file_says_that_the_whole_file_is_not_drawn(tmp_path, monkeypatch):
    run = Run(copied(SMALL, tmp_path))
    step = run.file.with_name("wing.step")
    step.write_text("not a STEP file: the parts are typed")
    real = hs.outside_files

    def outside_files(craft):
        return (hs.OutsideFile(step.resolve(), "0" * 64, "solid_file", ("wing", "strut"), ()),
                *real(craft))

    monkeypatch.setattr(hs, "outside_files", outside_files)
    messages = run.picture(1)
    header, frames = source_of(messages, "wing.step")
    assert header["kind"] == "solid_file" and header["parts"] == ["wing", "strut"]
    assert header["note"] == SOLID_NOTE
    assert "the whole file is not drawn" in header["note"]
    assert header["elements"] == [] and frames == []


def files_of(messages):
    """The digest of the source of each file of the `craft` of `messages`, by shown path."""
    return {each["shown"]: each["source"] for each in of_type(messages, "craft")[0][0]["files"]}


def test_a_stopped_or_failed_source_is_not_made_again_until_its_digest_changes(tmp_path,
                                                                               monkeypatch):
    run = Run(copied(SMALL, tmp_path))
    first = run.picture(1, skip=["sources"])
    assert jobs(first)["sources"] == "stopped"
    # the job sends the stopped form of each file that it did not make
    [(stopped, frames)] = of_type(first, "source")
    assert stopped == {"type": "source", "file": "hull.stl", "digest": files_of(first)["hull.stl"],
                       "error": {"kind": "Stopped", "message": stopped["error"]["message"]}}
    assert frames == [] and "stopped" in stopped["error"]["message"]
    assert first[-1][0]["state"] == "complete"
    # the same files: the stop lasts, also with no skip
    again = run.picture(2)
    assert "sources" not in jobs(again) and of_type(again, "source") == []
    # a new place of the reference: a new digest, the source is made
    text = run.file.read_text().replace('hs.Reference("hull.stl", measure=False)',
                                        'hs.Reference("hull.stl", hs.Placement((0.1, 0, 0)), '
                                        'measure=False)')
    run.file.write_text(text)
    moved = run.picture(3)
    assert jobs(moved)["sources"] == "done"
    assert [header["origin_m"] for header, _ in of_type(moved, "source")] == [[0.1, 0.0, 0.0]]
    # a source that fails: the job fails, the failed form has the kind and the words of the
    # error, and the same digest is not made again

    def broken(*args, **options):
        raise hs.InvalidDefinition("a test fault of a source")

    monkeypatch.setattr("hydrosandbox_studio.sources.source_message", broken)
    run.file.write_text(text.replace("(0.1, 0, 0)", "(0.2, 0, 0)"))
    failed = run.picture(4)
    job = [header for header, _ in of_type(failed, "job") if header["name"] == "sources"][-1]
    assert job["state"] == "failed" and "a test fault of a source" in job["message"]
    assert [header for header, _ in of_type(failed, "source")] == [
        {"type": "source", "file": "hull.stl", "digest": files_of(failed)["hull.stl"],
         "error": {"kind": "InvalidDefinition", "message": "a test fault of a source"}}]
    assert "sources" not in jobs(run.picture(5))


def test_a_stop_after_a_change_back_makes_the_source_of_the_first_digest_again(tmp_path):
    # the digest goes back to the one that was sent: the page holds the stopped form of the
    # other digest, so the source is made again
    run = Run(copied(SMALL, tmp_path))
    text = run.file.read_text()
    first = run.picture(1)
    moved = text.replace('hs.Reference("hull.stl", measure=False)',
                         'hs.Reference("hull.stl", hs.Placement((0.1, 0, 0)), measure=False)')
    run.file.write_text(moved)
    stopped = run.picture(2, skip=["sources"])
    assert [header["error"]["kind"] for header, _ in of_type(stopped, "source")] == ["Stopped"]
    run.file.write_text(text)
    back = run.picture(3)
    assert jobs(back)["sources"] == "done"
    assert [header["digest"] for header, _ in of_type(back, "source")] == [
        files_of(first)["hull.stl"]]


def test_a_failure_in_one_file_sends_the_source_of_the_other_and_the_failed_form(tmp_path,
                                                                               monkeypatch):
    craft = copied(SMALL, tmp_path)
    shutil.copy(craft.with_name("hull.stl"), craft.with_name("hull2.stl"))
    craft.write_text(craft.read_text().replace(
        'references=[hs.Reference("hull.stl", measure=False)]',
        'references=[hs.Reference("hull.stl", measure=False), '
        'hs.Reference("hull2.stl", measure=False)]'))
    real = sources.source_message

    def broken(outside, *args, **options):
        if outside.path.name == "hull2.stl":
            raise ValueError("a test fault of one file")
        return real(outside, *args, **options)

    monkeypatch.setattr("hydrosandbox_studio.sources.source_message", broken)
    run = Run(craft)
    messages = run.picture(1)
    made = [header for header, _ in of_type(messages, "source")]
    assert [(header["file"], "error" in header) for header in made] == [
        ("hull.stl", False), ("hull2.stl", True)]
    assert made[1]["digest"] == files_of(messages)["hull2.stl"]
    assert made[1]["error"]["kind"] == "InternalError"
    assert "a test fault of one file" in made[1]["error"]["message"]
    assert jobs(messages)["sources"] == "failed"
    assert messages[-1][0]["state"] == "complete"


def test_a_stop_of_a_waiting_sources_job_lasts_when_a_newer_picture_comes_first(tmp_path):
    run = Run(copied(SMALL, tmp_path))

    def newer(wait_s):
        # the person stops `sources` while the read runs, then a save comes
        made = {header["name"]: header for header, _ in of_type(run.sent, "job")}
        if made.get("reference hull", {}).get("state") != "done":
            return False
        run.maker.skip(made["sources"]["id"])
        return True

    first = run.picture(1, newer=newer)
    job = [header for header, _ in of_type(first, "job") if header["name"] == "sources"][-1]
    assert job["state"] == "stopped" and job["message"] == "the job was stopped"
    assert [header["error"]["kind"] for header, _ in of_type(first, "source")] == ["Stopped"]
    again = run.picture(2)
    assert "sources" not in jobs(again) and of_type(again, "source") == []
