# tests/solver/device/test_precond.py
import numpy as np
import pytest
import warp as wp

from hydrosandbox.solver.device.precond import launch_block_inverse, make_block_inverse

RING_BLOCK = np.array([0, 1, 0, 2, 0, 1, 0, 1, 0, 0, 1, 0])
R = len(RING_BLOCK)
BLOCKS = 3
BAND = 1e-5


def matrix_of(seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return (4.0 * np.eye(R) + 0.5 * rng.standard_normal((R, R))).astype(np.float32)


def expected_of(matrix: np.ndarray) -> np.ndarray:
    """The fp64 inverse of each own block, zero outside."""
    result = np.zeros((R, R))
    for g in range(BLOCKS):
        rings = np.flatnonzero(RING_BLOCK == g)
        result[np.ix_(rings, rings)] = np.linalg.inv(matrix[np.ix_(rings, rings)].astype(float))
    return result


def block_mask(block: int) -> np.ndarray:
    rings = np.flatnonzero(RING_BLOCK == block)
    mask = np.zeros((R, R), dtype=bool)
    mask[np.ix_(rings, rings)] = True
    return mask


def relative(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(a - b) / np.linalg.norm(b))


def run(gpu, matrix, dry=None, made_dry=None, force=0):
    """One launch; returns (slots, M after, made_dry after). M is filled with 7.0 before."""
    arrays = make_block_inverse(RING_BLOCK, BLOCKS, gpu)
    dry = np.zeros(R, dtype=np.int32) if dry is None else dry
    if made_dry is not None:
        arrays.made_dry.assign(made_dry.astype(np.int32))
    arrays.force.fill_(force)
    m = wp.array(matrix, dtype=wp.float32, device=gpu)
    dry_d = wp.array(dry, dtype=wp.int32, device=gpu)
    pre = wp.array(np.full((R, R), 7.0, dtype=np.float32), dtype=wp.float32, device=gpu)
    out = wp.zeros(BLOCKS, dtype=wp.float32, device=gpu)
    launch_block_inverse(arrays, m, dry_d, pre, out, 0, gpu)
    wp.synchronize()
    return out.numpy(), pre.numpy(), arrays.made_dry.numpy()


def outside_is_seven(after: np.ndarray, blocks: tuple[int, ...]) -> bool:
    mask = np.zeros((R, R), dtype=bool)
    for g in blocks:
        mask |= block_mask(g)
    return bool(np.all(after[~mask] == 7.0))


@pytest.mark.gpu
def test_force_makes_each_block(gpu):
    a = matrix_of()
    dry = np.zeros(R, dtype=np.int32)
    slots, after, _ = run(gpu, a, dry=dry, made_dry=dry, force=1)
    assert slots.tolist() == [1.0, 1.0, 1.0]
    expected = expected_of(a)
    mask = block_mask(0) | block_mask(1) | block_mask(2)
    assert relative(after[mask], expected[mask]) < BAND
    assert outside_is_seven(after, (0, 1, 2))


@pytest.mark.gpu
def test_no_trigger_writes_nothing(gpu):
    a = matrix_of()
    dry = np.zeros(R, dtype=np.int32)
    slots, after, made = run(gpu, a, dry=dry, made_dry=dry, force=0)
    assert slots.tolist() == [0.0, 0.0, 0.0]
    assert after.tobytes() == np.full((R, R), 7.0, dtype=np.float32).tobytes()
    assert made.tobytes() == dry.tobytes()


@pytest.mark.gpu
def test_a_dry_change_of_one_ring_makes_each_block(gpu):
    # A ring that goes dry or wet also changes the matrix of the parts beside it (the POC crash of
    # 2027-01-01: 5 steps ran again when only the block of the ring was made, 0 with each block).
    a = matrix_of()
    dry = np.zeros(R, dtype=np.int32)
    made_dry = dry.copy()
    made_dry[1] = 1  # ring 1 is in block 1
    slots, after, made = run(gpu, a, dry=dry, made_dry=made_dry)
    assert slots.tolist() == [1.0, 1.0, 1.0]
    expected = expected_of(a)
    mask = block_mask(0) | block_mask(1) | block_mask(2)
    assert relative(after[mask], expected[mask]) < BAND
    assert outside_is_seven(after, (0, 1, 2))
    assert made.tobytes() == dry.tobytes()


@pytest.mark.gpu
def test_made_dry_of_minus_one_makes_the_block(gpu):
    a = matrix_of()
    slots, after, _ = run(gpu, a, force=0)
    assert slots.tolist() == [1.0, 1.0, 1.0]
    mask = block_mask(0) | block_mask(1) | block_mask(2)
    assert relative(after[mask], expected_of(a)[mask]) < BAND


@pytest.mark.gpu
@pytest.mark.parametrize("fault", ["zero_row", "nan", "inf"])
def test_a_block_that_cannot_be_inverted_is_the_identity(gpu, fault):
    a = matrix_of()
    row = int(np.flatnonzero(RING_BLOCK == 0)[1])
    if fault == "zero_row":
        a[row, :] = 0.0
    elif fault == "nan":
        a[row, row] = np.nan
    else:
        a[row, row] = np.inf
    slots, after, _ = run(gpu, a, force=1)
    assert slots[0] == 2.0
    assert slots[1] == 1.0 and slots[2] == 1.0
    rings = np.flatnonzero(RING_BLOCK == 0)
    identity = np.eye(len(rings), dtype=np.float32)
    assert after[np.ix_(rings, rings)].tobytes() == identity.tobytes()
    good = a.copy()
    good[np.ix_(rings, rings)] = np.eye(len(rings))
    expected = expected_of(good)
    for g in (1, 2):
        assert relative(after[block_mask(g)], expected[block_mask(g)]) < BAND
    assert np.all(np.isfinite(after))


@pytest.mark.gpu
def test_a_row_pivot_is_used(gpu):
    a = matrix_of()
    rings = np.flatnonzero(RING_BLOCK == 0)
    a[rings[0], rings[0]] = 0.0
    block = a[np.ix_(rings, rings)].astype(float)
    assert np.linalg.cond(block) < 1e3  # not singular
    slots, after, _ = run(gpu, a, force=1)
    assert slots[0] == 1.0
    expected = expected_of(a)
    assert relative(after[block_mask(0)], expected[block_mask(0)]) < BAND


@pytest.mark.gpu
def test_a_large_block_with_many_swaps_is_the_inverse(gpu):
    """The size of the largest POC block, with a pivot row other than the own row in most columns."""
    group = np.repeat([0, 1], [204, 80])
    a = np.random.default_rng(3).standard_normal((284, 284)).astype(np.float32)
    arrays = make_block_inverse(group, 2, gpu)
    pre = wp.zeros((284, 284), dtype=wp.float32, device=gpu)
    out = wp.zeros(2, dtype=wp.float32, device=gpu)
    launch_block_inverse(arrays, wp.array(a, dtype=wp.float32, device=gpu),
                         wp.zeros(284, dtype=wp.int32, device=gpu), pre, out, 0, gpu)
    assert out.numpy().tolist() == [1.0, 1.0]
    for rings in (slice(0, 204), slice(204, 284)):
        block = a[rings, rings].astype(float)
        assert np.linalg.cond(block) < 1e4
        assert relative(pre.numpy()[rings, rings], np.linalg.inv(block)) < 1e-3


@pytest.mark.gpu
def test_the_launch_refuses_a_wrong_shape_and_a_cpu_device(gpu):
    arrays = make_block_inverse(RING_BLOCK, BLOCKS, gpu)
    good = wp.zeros((R, R), dtype=wp.float32, device=gpu)
    dry = wp.zeros(R, dtype=wp.int32, device=gpu)
    out = wp.zeros(BLOCKS, dtype=wp.float32, device=gpu)
    wide = wp.zeros((R, R + 1), dtype=wp.float32, device=gpu)
    with pytest.raises(ValueError):
        launch_block_inverse(arrays, wide, dry, good, out, 0, gpu)
    long_dry = wp.zeros(R + 1, dtype=wp.int32, device=gpu)
    with pytest.raises(ValueError):
        launch_block_inverse(arrays, good, long_dry, good, out, 0, gpu)
    short = wp.zeros(BLOCKS - 1, dtype=wp.float32, device=gpu)
    with pytest.raises(ValueError):
        launch_block_inverse(arrays, good, dry, good, short, 1, gpu)
    with pytest.raises(ValueError):
        launch_block_inverse(arrays, good, dry, wide, out, 0, gpu)
    cpu_arrays = make_block_inverse(RING_BLOCK, BLOCKS, "cpu")
    with pytest.raises(ValueError):
        launch_block_inverse(
            cpu_arrays,
            wp.zeros((R, R), dtype=wp.float32, device="cpu"),
            wp.zeros(R, dtype=wp.int32, device="cpu"),
            wp.zeros((R, R), dtype=wp.float32, device="cpu"),
            wp.zeros(BLOCKS, dtype=wp.float32, device="cpu"),
            0,
            "cpu",
        )
