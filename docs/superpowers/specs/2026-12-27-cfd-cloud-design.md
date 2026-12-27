# CFD on a rented machine: `cfd.Cloud`

Status: proposal, 2026-12-27. No code is changed, no account exists and no machine is rented. It waits for Denis.

## 1. Goal

The same CFD task runs on this computer or on a rented machine, and only the resource changes (Denis, 2026-11-19: "run localy or
remotly cases for cost optimising"). The shape is that of the Inductiva client (section 5.8 of the CFD design of 2026-12-06):

```python
task = cfd.submit(cases, on=cfd.Local(cores=12), work=folder)
task = cfd.submit(cases, on=cfd.Cloud(max_cost=5.0), work=folder)
task.wait(); task.results()     # the same for the two
```

Why now: the 46 runs of 2026-12-07 took 63 core-hours, thus about 1.4 h for one case on one core. The flap table of the MiniPOC
(1752 points) is then about 2400 core-hours: 8 days on 12 cores. Cavitating flow is the next use and costs more for one point.

**Not in this work:** cavitation, 3-D, a case on more than one core, more than one machine for one task, a second supplier, a studio
page, an automatic choice between `Local` and `Cloud`.

## 2. Approaches

| | For | Against |
|---|---|---|
| **A. The Python client of Verda + ssh + rsync (chosen)** | Small: rent, copy, run, copy back, delete. We hold the rule that deletes the machine | We write the rule that deletes the machine |
| B. SkyPilot | Many suppliers | On Verda its source lists as not supported: automatic stop, automatic delete, a controller for managed jobs, container images. A large dependency for the part that is left |
| C. ssh to a machine that Denis rents by hand | No supplier code | A forgotten machine costs money until a person sees it |

Supplier: Verda (Denis, 2026-12-27). Spot price in the SkyPilot catalog: 0.0048 $ for one vCPU-hour, thus about 0.01 $ for one
core-hour with 2 vCPU for each core. The code reads the present price from Verda and never uses this number.

## 3. The parts

| Part | Task |
|---|---|
| `Cloud(max_cost, cores=None, spot=True)` | The resource, a frozen value as `Local`. `max_cost` has no default |
| `Machine` (interface: rent, address, price, delete, list) | All that is special to a supplier. One real one, `VerdaMachine`, and one for the tests |
| `Host` (interface: run, send, fetch) | ssh and rsync to an address. A second one for the tests |
| `python -m hydrosandbox_cfd run <work>` | New command: runs the task of a folder with `Local`. The rented machine runs this, so the solver code has one path |
| `python -m hydrosandbox_cfd cloud list`, `cloud delete` | Shows and deletes machines, disks and keys with our name prefix `hs-cfd-` |

The work folder keeps its form. `task.json` gets the kind `cloud`. A new file `cloud.json` holds the machine id, the price and the
times. `attach(work)` thus finds a cloud task again and `wait()` goes on with the cases that have no result.

The limit of 12 cases in `Local` is a rule for this computer. It becomes "half of the threads of the machine", which is 12 here.

## 4. One run

1. Read the finished cases from the work folder. Only the others go to the machine.
2. Ask Verda for the CPU types that are free now, and their prices. Take the lowest estimate of the total cost with one physical core
   for each case (2 vCPU). The estimate uses 1.4 h for one case, until the task has its own finished cases.
3. Print the machine, the estimate, `max_cost` and the balance. Refuse when the estimate is above `max_cost` or the balance.
4. Rent it with a new ssh key for this task only. Its disk has the setting "delete permanently" when the spot machine is taken away:
   the default of Verda keeps the disk and its cost.
5. Send `src/hydrosandbox`, `cfd`, `pixi.toml`, `pixi.lock`, `pyproject.toml` and the task folder. Nothing else leaves this computer.
   `pixi install --frozen -e cfd` then gives the same OpenFOAM build as here.
6. Start `run` as a service of the machine, so a lost connection does not stop it.
7. Each minute, copy back the finished cases. A case counts when its `result.json` reads and its key is right, as today.
8. At the end, after an error, on Ctrl-C, or when the cost reaches `max_cost`: copy back what is finished, delete the machine, its disk
   and its key. Then ask Verda for its list to see that they are gone. If not, print the id and the command that deletes it, and end
   with an error.

**A spot machine that is taken away** (Verda gives no warning): the finished cases are here, the cases that ran are lost. The task
rents again, 3 times at most, inside the same `max_cost`. After that it stops and says so.

## 5. Money and keys

- Verda is prepaid: the balance is the last limit. Automatic top-up stays off. At zero, Verda ends the machines and deletes the disks.
- A machine that is only shut down still costs money. So the code deletes; it never shuts down.
- **Limit: when this computer goes off, the machine stays rented** until this computer is back, or until the balance is zero. The machine
  could delete itself only with a key of the account on it. This design puts no such key there.
- Each command of the CFD package first looks for our machines that no task uses, and prints them.
- The code deletes only what has the prefix `hs-cfd-` and the id in `cloud.json`, or what Denis names in `cloud delete`.
- The account key is in `~/.config/hydrosandbox/verda.toml`, mode 600, written by Denis. It is never in the repository, a log, the work
  folder or the machine.
- No test and no agent rents a machine with no "yes" of Denis for that run.

## 6. Tests

| Test | Money |
|---|---|
| The rules with a false supplier: refusal above `max_cost`, delete after an error, after Ctrl-C and at the cost limit, a machine taken away, a delete that fails, a crash between "rent" and "write the id" (found by the prefix) | None |
| The full path in a clean Ubuntu container on this computer: send, install, run the coarse NACA 0009 case, copy back, delete | None |
| First paid run: 4 stored cases on 8 vCPU | Below 0.50 $ (list price: 0.04 $ for one hour) |

**When is the paid run good?** The four cases (NACA 0009 and the POC section, steady) have a stored result. The spread from one
run to the next is known: 1.4 % on `ch_f` when a case sheds vortices, 0.05 to 0.4 % in a steady limit cycle. The run is good when each
difference is inside the value of its class. A larger difference is a finding: no table is made on a rented machine before it is
explained. The run also gives the time for one case, thus the real cost of one case.

## 7. Dependency

`verda` (Apache-2.0, 1.25.0 of 2026-10-23), in the `cfd` environment only. It brings `requests` and `dataclasses_json`. ssh and rsync are
on this computer.

## 8. My calls, for Denis to check

| Call | Cost if wrong |
|---|---|
| One physical core for each case (2 vCPU) | If two cases on one core are better value, up to 2 times too much. The first paid run can measure it |
| The environment is installed again on each machine (about 4 GB) | Some minutes of rent for each task. An image of our own is a later step |
| `max_cost` stops the task also when a case is near its end | The work of the cases that run is lost |
| Spot by default | On a day with many losses, a task takes longer. `spot=False` is there |

## 9. What Denis does, and when

Nothing now. Before the first paid run: make the account at Verda, load a small balance (10 to 20 $), keep automatic top-up off, make an
API key and write it in the file of section 5.

## 10. Sources

Read on 2026-12-27: source of the Verda client at 64cd6ed (`instances`, `instance_types`, `balance`, `ssh_keys`); `sky/clouds/verda.py` and
the `verda` catalog of SkyPilot; the Verda pages on billing, on delete and on spot machines. Not known: how often a large machine is free
at the spot price, the speed of a core for our cases, the time of a loss of a spot machine.
