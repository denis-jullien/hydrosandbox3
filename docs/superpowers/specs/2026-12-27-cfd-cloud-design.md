# CFD on a rented machine: `cfd.Cloud`

Status: approved by Denis on 2026-12-27. Plan: `docs/superpowers/plans/2026-12-27-cfd-cloud.md`. First run at Google: 2026-12-27 (section 11).
Supplier: Google Cloud (Denis, 2026-12-27: "we'll use google cloud, got the 300$"). The first version of this file had Verda.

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

**Not in this work:** cavitation, 3-D, a case on more than one core, more than one machine for one task, the class for Verda (section 3.1), a studio
page, an automatic choice between `Local` and `Cloud`.

## 2. Approaches

| | For | Against |
|---|---|---|
| **A. The Python client of Google Compute Engine + ssh + rsync (chosen)** | Small: rent, copy, run, copy back, delete. Google itself deletes the machine at a time that we give | Google only |
| B. SkyPilot | Many suppliers, automatic stop | A large dependency for one supplier and one machine at a time |
| C. ssh to a machine that Denis rents by hand | No supplier code | A forgotten machine costs credit until a person sees it |

Verda has a lower price, but no automatic delete, and Denis has the credit at Google. **Verda stays
possible** (Denis, 2026-12-27): section 3.1.

## 3. The parts

| Part | Task |
|---|---|
| `Cloud(max_cost, cores=None, spot=True, supplier="google")` | The resource, a frozen value as `Local`. `max_cost` has no default |
| `Machine` (interface: rent, address, price, delete, list) | All that is special to a supplier. One real one, `GoogleMachine`, and one for the tests |
| `Host` (interface: run, send, fetch) | ssh and rsync to an address. A second one for the tests |
| `python -m hydrosandbox_cfd run <work>` | New command: runs the task of a folder with `Local`. The rented machine runs this, so the solver code has one path |
| `python -m hydrosandbox_cfd cloud list`, `cloud delete` | Shows and deletes machines, disks and keys with our name prefix `hs-cfd-` |

The work folder keeps its form. `task.json` gets the kind `cloud`. A new file `cloud.json` holds the machine name, the zone, the price and the
times. `attach(work)` thus finds a cloud task again and `wait()` goes on with the cases that have no result.

The limit of 12 cases in `Local` is a rule for this computer. It becomes "the physical cores of the machine", which is 12 here (`lscpu`: a T2D has one thread for each core).

### 3.1 Verda stays possible

A second supplier is one new class behind `Machine` and one name for `supplier`. The task, the copy, the run and the rules of the money do
not change. For this, `Machine` holds the points where the two are different:

| Point | Google | Verda |
|---|---|---|
| Deletes itself at a time that we give | Yes | **No.** `Machine` says so, and the text before the rent then says: "when this computer goes off, the machine costs money until the balance is zero" |
| A spot machine that is taken back | Deleted with its disk | Its disk stays and costs money, if the request does not say "delete permanently" |
| Limit of the account | Quota of cores, credit of the trial | Prepaid balance |
| Login | `gcloud` login | A client id and a secret in `~/.config/hydrosandbox/` |
| Cores for one case | 1 or 2 vCPU, by the type | 2 vCPU |

- No name of Google is in `Cloud`, `Task`, `Host`, `task.json` or `cloud.json`. `cloud.json` keeps the name of the supplier.
- The rules are tested with two false suppliers: one that deletes itself and one that does not.
- The class for Verda is **not** built now. It cannot be tested without an account there.

## 4. One run

1. Read the finished cases from the work folder. Only the others go to the machine.
2. Read the spot prices (Cloud Billing Catalog API) and the quota of cores of the project. Take the lowest estimate of the total cost with
   one physical core for each case, inside the quota. The estimate uses 1.4 h for one case, until the task has its own finished cases.
   Candidates: the T2D type, where 1 vCPU is one physical core, and types with 2 threads for each core (C4D, N2D: 2 vCPU for each case).
3. Print the machine, the time, the estimate and `max_cost`. Refuse when the estimate is above `max_cost`.
4. Rent it with a new ssh key for this task only, with no service account, with a boot disk that goes with the machine, and with **a
   maximum run time and the end action DELETE**. The maximum run time is `max_cost` divided by the price for one hour. Google thus deletes
   the machine at the cost limit also when this computer is off. A spot machine that Google takes back is deleted too.
5. Send `src/hydrosandbox`, `cfd`, `pixi.toml`, `pixi.lock`, `pyproject.toml` and the task folder. Nothing else leaves this computer.
   `pixi install --frozen -e cfd` then gives the same OpenFOAM build as here.
6. Start `run` as a service of the machine, so a lost connection does not stop it.
7. Each minute, copy back the finished cases. A case counts when its `result.json` reads and its key is right, as today.
8. At the end, after an error, on Ctrl-C, or when the cost reaches `max_cost`: copy back what is finished, delete the machine, its disk
   and its key. Then ask Google for its list to see that they are gone. If not, print the id and the command that deletes it, and end
   with an error.

**A spot machine that is taken away** (Google can take it back at any time): the finished cases are here, the cases that ran are lost. The task
rents again, 3 times at most, inside the same `max_cost`. After that it stops and says so.

## 5. Money and keys

- On the trial account Google sends no bill: at the end of the credit or after 90 days it stops all, and 30 days later it deletes all. So
  **the account stays a trial account**. After a change to a paid account the credit stays, but all above the credit is billed.
- A budget at Google only sends a mail. It does not stop the cost. The limit is the maximum run time of section 4.
- **When this computer goes off,** the machine works on until its maximum run time, then Google deletes it. The results that were not
  copied back are lost. The cost stays below `max_cost`.
- Each command of the CFD package first looks for our machines that no task uses, and prints them.
- The code deletes only what has the prefix `hs-cfd-` and the name in `cloud.json`, or what Denis names in `cloud delete`.
- Denis logs in with `gcloud auth application-default login`. The login file stays in `~/.config/gcloud`. It is never in the repository, a
  log, the work folder or the machine.
- No test and no agent rents a machine with no "yes" of Denis for that run.

## 6. Tests

| Test | Money |
|---|---|
| The rules with a false supplier: refusal above `max_cost`, delete after an error, after Ctrl-C and at the cost limit, a machine taken away, a delete that fails, a crash between "rent" and "write the name" (found by the prefix) | None |
| The full path in a clean Ubuntu container on this computer: send, install, run the coarse NACA 0009 case, copy back, delete | None |
| First run at Google: 4 stored cases on 4 physical cores, `max_cost=1` | Below 1 $ of the credit |

**When is that run good?** The four cases (NACA 0009 and the POC section, steady) have a stored result. The spread from one
run to the next is known: 1.4 % on `ch_f` when a case sheds vortices, 0.05 to 0.4 % in a steady limit cycle. The run is good when each
difference is inside the value of its class. A larger difference is a finding: no table is made on a rented machine before it is
explained. The run also gives the time for one case, thus the real cost of one case.

## 7. Dependency

`google-cloud-compute` (Apache-2.0, 1.59.0, it states Python 3.14) and `google-cloud-sdk` for the login, in the `cfd` environment only, from
conda-forge. ssh and rsync are on this computer.

## 8. My calls, for Denis to check

| Call | Cost if wrong |
|---|---|
| One physical core for each case | If two cases on one core are better value, up to 2 times too much. The first run at Google can measure it |
| The environment is installed again on each machine (about 4 GB) | Some minutes of rent for each task. An image of our own is a later step |
| `max_cost` stops the task also when a case is near its end | The work of the cases that run is lost |
| Spot by default | On a day with many losses, a task takes longer. `spot=False` is there |

## 9. Two open facts, and what Denis does

1. **How many cores the trial account gives at the same time is not known.** The pages read do not give the number, and a trial account
   cannot ask for more. With 8 cores Google is slower than this computer (12), and the table of 1752 points takes about 12 days there. The
   quota page of the project shows the number, with no cost. A paid account can ask for more and keeps the credit.
2. **It is not sure that the credit pays for spot machines.** The spot page excludes the "Free Tier credits", which are not the 300 $. The
   billing page shows it after the first run. If the credit does not pay for them, `spot=False` is the setting on the trial account.

Denis: make a project, switch on the APIs Compute Engine and Cloud Billing, read the quota "CPUs (all regions)", and log in with the command of section 5
when the code is ready for its first run.

## 10. What the build changed

- **tar through ssh** in place of rsync, and the program pixi of this computer is sent (rulings in the plan).
- **A case is trimmed on the machine after its copy** (up to 95 MB for one case, 1752 cases do not go on the disk). The copy here has the
  result, the views and the logs, not the fields of the solver.
- **The longest time of a machine** is 5 times the estimate, 12 h or more, and never more than `max_cost` permits. Before, one case with
  `max_cost=5` could leave a machine for 11 days.
- **The disk and the address** are in the price as 0.015 $ for one hour. This is a choice, not read from Google.
- **No answer of the machine is not a lost machine.** The code asks Google first. A machine that is in the list has 30 min to answer.
- **One `wait` for one folder.** A second one is refused.
- **A machine of another project** (`cloud.json` keeps the project) stops the task with a text, in place of a second rent.
- **A second API** is necessary for the price list: "Cloud Billing".
- **Tasks for the login:** `pixi run -e cfd cloud-project <project>`, then `pixi run -e cfd cloud-login`.
- `cloud offers` is new: it reads prices and quotas and rents nothing.

## 11. The first run at Google (2026-12-27)

Eight stored cases of 2026-12-07 on one `t2d-standard-8` spot machine in europe-southwest1-b, with `max_cost=1.0` (Denis: yes for this one run).

- **The results are equal** to the stored ones in each printed digit: lift, drag and hinge moment, four steady cases and four URANS cases.
- **Speed:** 1.4 to 2.8 times faster for one core than here, 2.1 times for the sum. The stored runs had 12 cases at the same time on this
  computer. The cores have the same generation (Zen 3), so the memory and the cache are the probable reason; this is not measured.
- **Time and cost:** 52 min in all, 1.6 min for the installation. 0.85 h at 0.0734 $ is about 0.06 $, from the clock and the price list, not from a bill.
- **After the run** `cloud list` shows no machine and no disk.
- The texts of the price list and of the quotas read correctly. The quota "CPUs (all regions)" of the project is 12 vCPU, so 8 cores is the
  largest T2D machine.
- The spot machine was not taken back, so a replacement in the real cloud is not proved.
- The MiniPOC table (1752 points) at this speed: about 1100 core-hours, 6 days on 8 cores, about 10 $ on spot machines.

Not known: if the credit of the trial pays for spot machines (the billing page shows it later).

## 12. Sources

Read on 2026-12-27, documentation of Google Cloud: free trial; limit of the run time of a VM; spot VMs; machine types; budgets; network
prices; login for local work. PyPI page of `google-cloud-compute`. The official page of the spot prices was too large to read: a third-party
list gives about 0.015 $ for one vCPU-hour of a C4D. The code reads the price from Google.
