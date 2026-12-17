# The SiFly loop: the measurements (controller design, plan `2026-12-17-controller-node.md`)

Design: `docs/superpowers/specs/2026-12-16-controller-node-design.md`. Plan:
`docs/superpowers/plans/2026-12-17-controller-node.md`. HS branch `controller-node`, base `main`
c1be2406. FS2 (fcs-sandbox2) branch `hs3-contract`, base `ros-sim` e19fdcbf, in the worktree
`~/claude-scratch/2026-12-17/controller/fcs-sandbox2` (ruling CR1 of the plan). Nothing is pushed.

## 1. The zenoh check (design 5.2, plan Task 1)

Date: 2026-12-17. One zenoh router of HS. The FS2 environment `ros` and the HS environment `ros`
send messages to each other through that router.

### 1.1 The versions of each side

Commands: `pixi list --locked -e ros zenoh` in the FS2 worktree and `pixi list -e ros zenoh` in
the HS worktree.

| Package | HS (lock of c1be2406) | FS2 (lock of 0af76908) |
|---|---|---|
| `ros2-rmw-zenoh-cpp` | 0.10.6 (np2py314h1179416_35) | 0.10.5 (np2py314h19ba983_25) |
| `ros2-zenoh-cpp-vendor` | 0.10.6 | 0.10.5 |
| `ros-lyrical-rmw-zenoh-cpp` | 0.10.6 (hb0f4dca_35) | 0.10.5 (hb0f4dca_25) |
| `libzenohc` | 1.10.2 | 1.9.0 |
| `zenoh-rust-abi` | 1.10.2.1.97.1 | 1.9.0.1.93.1 |

Before FS2 0af76908, the FS2 `pixi.toml` did not name `ros-lyrical-rmw-zenoh-cpp`. The lock of
e19fdcbf has `ros2-rmw-zenoh-cpp` 0.10.5 only as a dependency of `ros2-rmw-implementation`
3.1.6. FS2 0af76908 adds `ros-lyrical-rmw-zenoh-cpp = "==0.10.5"` to `[dependencies]` (design
5.2). `pixi lock` (pixi 0.81.0) then adds one package to the lock, the metapackage
`ros-lyrical-rmw-zenoh-cpp` 0.10.5 hb0f4dca_25 (2 KiB, it depends on
`ros2-rmw-zenoh-cpp ==0.10.5`), in the environments `default` and `ros`. The lock diff also has
two lines that pixi wrote again, with no change of version, build or sha256:

- `cppcheck`: purl `pkg:pypi/cppcheck?source=compressed-mapping` to
  `pkg:pypi/cppcheck-htmlreport?source=hash-mapping`;
- `pytest-rerunfailures`: purl `?source=compressed-mapping` to `?source=hash-mapping`.

casadi (3.8.1), numpy (2.5.3), `acados_template` and `fcs_poc_pycontrol` are not in the diff
(`pixi list --locked -e ros` after the install of the new lock).

### 1.2 The method

Script: `~/claude-scratch/2026-12-17/controller/zenoh/zenoh_check.py` (not in the repository).
Command, from `~/claude-scratch/2026-12-17/controller/zenoh/`:
`systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 python3 zenoh_check.py run2`.
The logs of each process and `result.json` are in `run1/` and `run2/` of that folder.

1. The router: `pixi run -e ros ros2 run rmw_zenoh_cpp rmw_zenohd` in the HS worktree, with
   `ZENOH_CONFIG_OVERRIDE='listen/endpoints=["tcp/127.0.0.1:<port>"]'` (the form of the fixture
   `zenoh_router` of `ros/tests/conftest.py`). The port is a free port that the system gives
   (run 1: 43933; run 2: 59869), not 7447.
2. Each other process: `RMW_IMPLEMENTATION=rmw_zenoh_cpp`, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`,
   `ZENOH_CONFIG_OVERRIDE='connect/endpoints=["tcp/127.0.0.1:<port>"]'`. HS processes start with
   `pixi run -e ros`, FS2 processes with `pixi run --locked -e ros`.
3. Each case: first `ros2 topic echo --no-daemon --csv --field <field> <QoS> <topic> <type>` on
   the side that receives. Then `ros2 topic pub -r <rate> -t 100 -w 1 --max-wait-time-secs 60
   --keep-alive 2 <QoS> <topic> <type> <values>` on the side that sends. QoS of the two:
   reliable, volatile, keep last, depth 10. `-w 1`: the pub waits for one matching subscription
   before its first message, so the time of discovery drops no message.
4. After the first message, `ros2 topic info -v --no-daemon <topic>` runs one time in each
   environment and gives the type hash of each endpoint.
5. When the pub stops, the script waits 2 s and stops the echo (SIGINT). The count is the number
   of echo lines equal to the value that was sent.

| Case | Topic | Type | From, to | Rate | Values |
|---|---|---|---|---|---|
| 1 | `/zenoh_check/fs2_to_hs` | `std_msgs/msg/String` | FS2 to HS | 10 Hz | `{data: 'from fs2'}` |
| 2 | `/zenoh_check/hs_to_fs2` | `std_msgs/msg/String` | HS to FS2 | 10 Hz | `{data: 'from hs'}` |
| 3 | `/fcs/mpc/state` | `product_interfaces/msg/MpcState` | HS to FS2 | 20 Hz | `{n_x: 19, t_ns: 1}` |
| 4 | `/fcs/mpc/setpoint` | `product_interfaces/msg/MpcSetpoint` | FS2 to HS | 20 Hz | `{state_seq: 7, status: 0, n_u: 4, t_ns: 2}` |

The values of cases 3 and 4 are fill values of the test, not values of a model.

`product_interfaces` comes from the firmware folder
`/home/denis/chGit/fcs-poc-software-workspace/fcs-poc-software/interfaces/product_interfaces` on
both sides: HS `pixi run -e ros build-ros`, FS2 `pixi run --locked -e ros build-ros` (FS2
0af76908: the base path `$FCS_INTERFACES_SRC`, design 5.3 item 9).

### 1.3 The results

Pass rule of design 5.2: 100 of 100 messages in each direction, the same type hash, no error line
of the router.

| Case | Run 1: sent, received | Run 2: sent, received | First message after the start of the pub (run 1, run 2) |
|---|---|---|---|
| 1 String FS2 to HS | 100, 100 | 100, 100 | 1.3 s, 1.3 s |
| 2 String HS to FS2 | 100, 100 | 100, 100 | 1.4 s, 1.3 s |
| 3 MpcState HS to FS2 | 100, 100 | 100, 100 | 1.3 s, 1.4 s |
| 4 MpcSetpoint FS2 to HS | 100, 100 | 100, 100 | 1.3 s, 1.3 s |

Run 1 used the FS2 lock of e19fdcbf; run 2 used the lock of 0af76908 (after `pixi install
--locked -e ros`). Each `ros2 topic pub` stopped with exit code 0.

The type hashes. In each case and each run, `ros2 topic info -v` in HS and in FS2 shows the same
hash for the PUBLISHER endpoint (the environment that sends) and the SUBSCRIPTION endpoint (the
environment that receives):

| Type | Type hash (both sides) |
|---|---|
| `std_msgs/msg/String` | `RIHS01_df668c740482bbd48fb39d76a70dfd4bd59db1288021743503259e948f6b1a18` |
| `product_interfaces/msg/MpcState` | `RIHS01_5758d1a9611d7ea888da4fbc150dfca5e60d65c567283946274c3880fbbb8bd1` |
| `product_interfaces/msg/MpcSetpoint` | `RIHS01_bffd8dc73bf9294ba55019e102ffbddff4ffa9529e2b551163f6b2cefbfcf74d` |

The router log (each run) has no line with `ERROR`, `error` or `panick`. It has these lines:

- two `WARN` lines of `zenoh_config`: `routing.router.peers_failover_brokering` is deprecated,
  and `routing.peer.mode` and `routing.peer.linkstate` are deprecated (the default configuration
  of rmw_zenoh). Each client process of HS and of FS2 writes the same two lines;
- the `INFO` lines of the start and of the close of the session, and `[ros2run]: Received
  signal:  Terminated` at the stop;
- run 1 only, after the stop: `reentrant call inside <_io.BufferedWriter name='<stdout>'>`. It
  comes from the Python wrapper `ros2 run` when it receives SIGTERM, after the four cases.

Result: 100 of 100 in each of the four cases in each run, the same type hash on the two sides,
no error line of the router. This is the pass rule of design 5.2. Fallback 1 of design 5.2 was
not used.

What the count does not show: the 100 messages of a case are all equal, so the count shows 100
arrivals. It does not show the order or a duplicate.
