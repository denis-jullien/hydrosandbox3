import numpy as np
import pytest

import hydrosandbox as hs
from hydrosandbox.case.laws import law_values


def test_laws_give_their_values():
    t = np.array([0.0, 0.5, 1.0, 1.5])
    np.testing.assert_allclose(law_values(hs.Hold(2.0), t), 2.0)
    np.testing.assert_allclose(law_values(hs.Step(0.0, 1.0, at_s=1.0), t), [0, 0, 1, 1])
    np.testing.assert_allclose(law_values(hs.Sine(1.0, 2.0, frequency_hz=0.5), t), [1, 3, 1, -1], atol=1e-12)
    np.testing.assert_allclose(law_values(hs.Samples((0.0, 1.0), (0.0, 4.0)), t), [0, 2, 4, 4])
    np.testing.assert_allclose(law_values(3.0, t), 3.0)


def test_a_case_converts_to_a_document_and_back_with_the_same_identity():
    p = hs.reference_boat()
    case = hs.Prescribed({hs.flight.surge: 6.0, hs.flight.heave: hs.Sine(0.0, 0.1, frequency_hz=2.0)},
                         {p.thing("flap_port", hs.Flap).angle: hs.Step(0.0, 0.05, at_s=0.1)}, duration_s=0.5)
    doc = hs.to_document(case)
    again = hs.from_document(doc)
    assert hs.identity(hs.to_document(again)) == hs.identity(doc)
    # The brief wrote doc["kind"]: the documents of stage 1 name their record with "type".
    assert doc["type"] == "Prescribed"
    assert again == case


def test_attitude_and_height_are_refused_with_the_reason():
    # Plan ruling P5: the reason names the keyword pose= of a captive case.
    with pytest.raises(hs.InvalidDefinition,
                       match="Height and attitude are not motion keys: give them with the keyword "
                             "pose=") as error:
        hs.Captive({hs.flight.surge: 6.0, hs.flight.pitch: 0.02, hs.flight.height: 0.3})
    assert "stage" not in str(error.value)
    assert error.value.data["keys"] == ["pitch", "height"]


# Added: the other records and refusals of the case layer.


def test_a_captive_case_and_a_gust_convert_to_a_document_and_back():
    p = hs.reference_boat()
    captive = hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2}, {p.thing("rake", hs.Joint).angle: 0.05})
    gust = hs.SineGust(amplitude_ms=(0.0, 0.0, -0.1), wavelength_m=2.0)
    prescribed = hs.Prescribed({hs.flight.surge: hs.Samples((0.0, 1.0), (5.0, 6.0))},
                               duration_s=0.1, gust=gust)
    for case in (captive, prescribed):
        again = hs.from_document(hs.to_document(case))
        assert again == case and hs.identity(hs.to_document(again)) == hs.identity(hs.to_document(case))


def test_the_identity_of_a_case_does_not_depend_on_the_key_order():
    a = hs.Captive({hs.flight.surge: 6.0, hs.flight.heave: 0.2})
    b = hs.Captive({hs.flight.heave: 0.2, hs.flight.surge: 6.0})
    assert a == b and hs.identity(hs.to_document(a)) == hs.identity(hs.to_document(b))


def test_a_quantity_that_is_not_a_body_velocity_is_refused_with_the_others_in_one_error():
    with pytest.raises(hs.InvalidDefinition, match="body velocities") as error:
        hs.Prescribed({hs.flight.surge: 6.0, hs.flight.speed: 6.0, hs.flight.roll: 0.1}, duration_s=0.1)
    assert error.value.data["keys"] == ["speed", "roll"]
    assert "test_cases.py" in str(error.value)  # the declaration site


def test_a_text_key_of_a_motion_is_refused_with_the_handle_to_give():
    with pytest.raises(hs.InvalidDefinition) as error:
        hs.Captive({"surge": 6.0, "heve": 0.1})  # pyright: ignore[reportArgumentType]
    message = error.value.message
    assert "A motion key is a handle of hs.flight, not a text" in message
    assert "give hs.flight.surge, not 'surge'" in message and "give hs.flight.heave, not 'heve'" in message
    assert error.value.data["nearest"] == ["surge", "heave"] and "test_cases.py" in message


def test_a_captive_case_needs_a_forward_speed():
    with pytest.raises(hs.InvalidDefinition, match="surge > 0"):
        hs.Captive({hs.flight.heave: 0.2})
    with pytest.raises(hs.InvalidDefinition, match="surge > 0"):
        hs.Captive({hs.flight.surge: -1.0})


def test_a_gust_with_a_zero_rate_law_is_accepted():
    gust = hs.SineGust(amplitude_ms=(0.0, 0.0, -0.1), wavelength_m=2.0)
    hs.Prescribed({hs.flight.surge: 6.0, hs.flight.pitch_rate: hs.Hold(0.0)}, duration_s=0.1, gust=gust)


def test_laws_refuse_wrong_values():
    with pytest.raises(hs.InvalidDefinition, match="increase"):
        hs.Samples((0.0, 0.0), (1.0, 2.0))
    with pytest.raises(hs.InvalidDefinition, match="items"):
        hs.Samples((0.0, 1.0), (1.0,))
    with pytest.raises(hs.InvalidDefinition, match="frequency_hz"):
        hs.Sine(0.0, 1.0, frequency_hz=0.0)
    with pytest.raises(hs.InvalidDefinition, match="duration_s"):
        hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.0)
    with pytest.raises(hs.InvalidDefinition, match="wavelength_m"):
        hs.SineGust(amplitude_ms=(0.0, 0.0, 0.1), wavelength_m=-1.0)


def test_the_document_of_a_result_has_the_groups():
    """Design 19.46, D6: the document of a result has the texts (`health`) and the document of
    each group of its health lines (`health_lines`: the worst line with `first`, `last` and
    `count`), in the order of the texts. A march of the lone wing of the tests with test lines:
    a step condition at the steps 1 and 2 (the worst at step 2), a run line, a build note with an
    infinite number (`"inf"` in the document: strict JSON, ruling H15)."""
    import dataclasses
    import json
    import math

    from helpers import lone_wing

    from hydrosandbox.health import Kind, at_step, build_notes

    craft, mesh = lone_wing(8)
    sim = hs.build(craft, mesh, dataclasses.replace(mesh.solve, engine="reference"))
    out = sim.prescribed(hs.Prescribed({hs.flight.surge: 6.0}, duration_s=0.015))
    assert out.time_s is not None and len(out.time_s) == 4
    step = Kind("a_test_step")
    run = Kind("a_test_run").line("a test of a run", subject=("wing",))
    (note,) = build_notes((Kind("a_test_note").line("a test of a build", number=math.inf),))
    lines = (*at_step((step.line("a test of a step, 0.1", subject=("wing", "2"), number=0.1),), 1),
             *at_step((step.line("a test of a step, 0.3", subject=("wing", "2"), number=0.3),), 2))
    result = dataclasses.replace(out, health_lines=(note, *lines, run))
    document = json.loads(json.dumps(result.document(), allow_nan=False))
    assert document["health"] == list(result.health) == [
        "a test of a run", "steps 1 to 2, worst at step 2: a test of a step, 0.3",
        "a test of a build"]
    common = {"fault": False, "start_state": False}
    assert document["health_lines"] == [
        {**common, "kind": "a_test_run", "text": "a test of a run", "subject": ["wing"],
         "number": None, "origin": "run", "step": None, "first": None, "last": None,
         "count": 1},
        {**common, "kind": "a_test_step", "text": "a test of a step, 0.3",
         "subject": ["wing", "2"], "number": 0.3, "origin": "step", "step": 2, "first": 1,
         "last": 2, "count": 2},
        {**common, "kind": "a_test_note", "text": "a test of a build", "subject": [],
         "number": "inf", "origin": "build", "step": None, "first": None, "last": None,
         "count": 1},
    ]
    # A text in place of a record is a fault of the code (review of task 4, Minor 2).
    with pytest.raises(TypeError, match="is a HealthLine"):
        dataclasses.replace(out, health_lines=("a text",))
