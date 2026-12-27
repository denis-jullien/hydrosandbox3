"""Google Compute Engine behind `Machine` (`hydrosandbox_cfd.cloud`). No other file imports Google.

Login: `pixi run -e cfd cloud-login` (the task runs `gcloud auth application-default login`; the
file stays in `~/.config/gcloud`). The project needs the APIs "Compute Engine" and "Cloud Billing"
(the second one only for the price list).

Read on 2026-12-27 in the documentation of Google and used here: a maximum run time of 30 s to
120 days with the end action DELETE; a spot machine uses the standard quota when the project has
no preemptible quota. **Not in the documentation, and not tried yet:** the texts of the price list
(`_PRICE`), and whether "CPUs (all regions)" counts for a spot machine (here: yes). With another
text in the price list there is no offer, and nothing is rented.
"""

import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

from hydrosandbox_cfd.cloud import PREFIX, CloudError, HostLost, NoOffer, Offer, Rented

FAMILIES = {"t2d": 1, "n2d": 2, "c2d": 2}
"""The machine types that we use and their threads for each physical core."""
IMAGE = "projects/ubuntu-os-cloud/global/images/family/ubuntu-2404-lts-amd64"
DISK_GB = 50
"""The environment has 5.4 GB. A section case has up to 0.1 GB, a cavitating case up to
0.3 GB, and it is trimmed after its copy."""
EXTRA = 0.015
"""Dollars for one hour of the disk and the address, for each machine. Not read from the price list:
50 GB of pd-balanced at about 0.10 $ for 1 GB and one month is 0.007 $, the address 0.0025 to
0.005 $; rounded up. A choice."""
WAIT_S = 300.0
SCOPE = "https://www.googleapis.com/auth/cloud-platform"
SKUS = "https://cloudbilling.googleapis.com/v1/services/6F81-5844-456A/skus"
"""The price list of Compute Engine. Each line is checked for the service name."""
_PRICE = re.compile(r"(?:Spot Preemptible )?(T2D|N2D|C2D) AMD Instance (Core|Ram) running in ",
                    re.IGNORECASE)
_FULL = ("RESOURCE_POOL_EXHAUSTED", "RESOURCE_NOT_ENOUGH", "QUOTA",
         "does not have enough resources", "network tier")

Price = dict[tuple[str, str, bool], dict[str, float]]
"""(family, region, spot) -> the dollars for one hour of 1 vCPU ("core") and 1 GiB ("ram")."""


class GoogleMachine:
    """`clients`: for the tests; an object with `compute`, `project`, `instances`, `disks`,
    `regions`, `projects`, `types` and `skus()`."""

    deletes_itself = True
    user = "hs"

    def __init__(self, clients: Any = None):
        self.at = clients or _login()
        self.project: str = self.at.project
        self.account = f"project {self.project}"

    # ------------------------------------------------------------ what can be rented

    def offers(self, spot: bool) -> list[Offer]:
        with _errors():
            return self._offers(spot)

    def _offers(self, spot: bool) -> list[Offer]:
        prices = read_prices(self.at.skus())
        whole = _free(self.at.projects.get(project=self.project).quotas)
        limit = whole.get("CPUS_ALL_REGIONS", float("inf"))
        free = {r.name: _free(r.quotas) for r in self.at.regions.list(project=self.project)}
        request = {"project": self.project,
                   "filter": f'name eq "({"|".join(FAMILIES)})-standard-[0-9]+"'}
        found = []
        for _, page in self.at.types.aggregated_list(request=request):
            for kind in page.machine_types:
                family = kind.name.split("-")[0]
                region = kind.zone.rsplit("-", 1)[0]
                price = prices.get((family, region, spot), {})
                if price.keys() != {"core", "ram"} or region not in free:
                    continue
                if kind.guest_cpus > min(limit, _family_limit(free[region], family, spot)):
                    continue
                gb = kind.memory_mb / 1024.0
                found.append(Offer(kind.name, kind.zone, kind.guest_cpus // FAMILIES[family], gb,
                                   kind.guest_cpus * price["core"] + gb * price["ram"] + EXTRA,
                                   spot))
        return [o for o in found if o.cores > 0]

    # ------------------------------------------------------------ rent, list, delete

    def rent(self, name: str, offer: Offer, public_key: str, hours: float) -> Rented:
        try:
            self.at.instances.insert(
                project=self.project, zone=offer.zone,
                instance_resource=self.request(name, offer, public_key, hours),
            ).result(timeout=WAIT_S)
        except Exception as exc:
            if any(word.lower() in str(exc).lower() for word in _FULL):
                raise NoOffer(f"{offer.type} in {offer.zone}: {exc}") from exc
            raise CloudError(f"the machine {name} is not made: {exc}") from exc
        try:
            made = self.at.instances.get(project=self.project, zone=offer.zone, instance=name)
        except Exception as exc:
            if getattr(exc, "code", None) == 404:
                raise HostLost(f"{name} was taken back at its start") from exc
            raise CloudError(f"the machine {name} has no address: {exc}") from exc
        return Rented(name, offer.zone, _address(made))

    def request(self, name: str, offer: Offer, public_key: str, hours: float) -> Any:
        """The machine that `rent` asks for."""
        c = self.at.compute
        seconds = min(120 * 86400, max(30, int(hours * 3600)))
        model = "SPOT" if offer.spot else "STANDARD"
        return c.Instance(
            name=name,
            machine_type=f"zones/{offer.zone}/machineTypes/{offer.type}",
            scheduling=c.Scheduling(
                provisioning_model=model, instance_termination_action="DELETE",
                max_run_duration=c.Duration(seconds=seconds), automatic_restart=False,
                on_host_maintenance="TERMINATE" if offer.spot else "MIGRATE"),
            disks=[c.AttachedDisk(
                boot=True, auto_delete=True,
                initialize_params=c.AttachedDiskInitializeParams(
                    disk_name=name, source_image=IMAGE, disk_size_gb=DISK_GB,
                    disk_type=f"zones/{offer.zone}/diskTypes/pd-balanced"))],
            network_interfaces=[c.NetworkInterface(
                network="global/networks/default",
                access_configs=[c.AccessConfig(name="ssh", type_="ONE_TO_ONE_NAT",
                                               network_tier="STANDARD")])],
            metadata=c.Metadata(items=[
                c.Items(key="ssh-keys", value=f"{self.user}:{public_key}"),
                c.Items(key="block-project-ssh-keys", value="TRUE"),
                c.Items(key="enable-oslogin", value="FALSE")]),
            service_accounts=[],
        )

    def listed(self) -> list[Rented]:
        """Our machines, and our disks that have no machine (they have no address)."""
        with _errors():
            return self._listed()

    def _listed(self) -> list[Rented]:
        request = {"project": self.project, "filter": f'name eq "{PREFIX}.*"'}
        found = {}
        for _, page in self.at.disks.aggregated_list(request=request):
            for d in page.disks:
                found[d.name] = Rented(d.name, d.zone.rsplit("/", 1)[-1], "")
        for _, page in self.at.instances.aggregated_list(request=request):
            for i in page.instances:
                found[i.name] = Rented(i.name, i.zone.rsplit("/", 1)[-1], _address(i))
        return list(found.values())

    def delete(self, name: str, zone: str) -> None:
        for client, kind in ((self.at.instances, "instance"), (self.at.disks, "disk")):
            with _errors():
                try:
                    client.delete(project=self.project, zone=zone, **{kind: name}).result(
                        timeout=WAIT_S)
                except Exception as exc:
                    if getattr(exc, "code", None) != 404:
                        raise


@contextmanager
def _errors() -> Iterator[None]:
    """An error of Google, of the login or of the network as a `CloudError` with its text."""
    try:
        yield
    except CloudError:
        raise
    except Exception as exc:
        raise CloudError(f"Google gives an error ({type(exc).__name__}): {exc}") from exc


def _address(instance: Any) -> str:
    for net in instance.network_interfaces:
        for access in net.access_configs:
            if access.nat_i_p:
                return access.nat_i_p
    return ""


def _free(quotas: Iterable[Any]) -> dict[str, float]:
    return {q.metric: q.limit - q.usage for q in quotas}


def _family_limit(free: dict[str, float], family: str, spot: bool) -> float:
    if spot and free.get("PREEMPTIBLE_CPUS", 0.0) > 0.0:
        return free["PREEMPTIBLE_CPUS"]
    return free.get(f"{family.upper()}_CPUS", 0.0)


def read_prices(skus: Iterable[dict[str, Any]]) -> Price:
    prices: Price = {}
    for sku in skus:
        kind = sku["category"]
        hit = _PRICE.match(sku["description"])
        if (hit is None or kind.get("serviceDisplayName") != "Compute Engine"
                or kind["usageType"] not in ("OnDemand", "Preemptible")):
            continue
        rate = sku["pricingInfo"][-1]["pricingExpression"]
        what = hit[2].lower()
        if rate["usageUnit"] != {"core": "h", "ram": "GiBy.h"}[what]:
            continue
        money = rate["tieredRates"][-1]["unitPrice"]
        dollars = int(money.get("units") or 0) + money.get("nanos", 0) / 1e9
        if money["currencyCode"] != "USD" or dollars <= 0.0:
            continue
        for region in sku["serviceRegions"]:
            of = prices.setdefault((hit[1].lower(), region, kind["usageType"] == "Preemptible"), {})
            # Two lines for one price: the higher one, so that an estimate is never too low.
            of[what] = max(dollars, of.get(what, 0.0))
    return prices


def _login() -> Any:
    import google.auth
    from google.auth.exceptions import DefaultCredentialsError
    from google.auth.transport.requests import AuthorizedSession
    from google.cloud import compute_v1 as compute

    try:
        login, project = google.auth.default(scopes=[SCOPE])
    except DefaultCredentialsError as exc:
        raise CloudError("no login at Google: run `pixi run -e cfd cloud-login`") from exc
    project = project or getattr(login, "quota_project_id", None)
    if not project:
        raise CloudError("no project at Google: run `pixi run -e cfd cloud-project <project>`")

    def skus() -> Iterator[dict[str, Any]]:
        session, page = AuthorizedSession(login), ""
        while True:
            answer = session.get(SKUS, params={"currencyCode": "USD", "pageToken": page},
                                 headers={"X-Goog-User-Project": project}, timeout=60)
            if answer.status_code != 200:
                raise CloudError(f"the price list of Google does not read (code "
                                 f"{answer.status_code}; is the Cloud Billing API on in the "
                                 f"project?): {answer.text[:300]}")
            data = answer.json()
            yield from data.get("skus", [])
            page = data.get("nextPageToken", "")
            if not page:
                return

    return SimpleNamespace(
        compute=compute, project=project, skus=skus,
        instances=compute.InstancesClient(credentials=login),
        disks=compute.DisksClient(credentials=login),
        regions=compute.RegionsClient(credentials=login),
        projects=compute.ProjectsClient(credentials=login),
        types=compute.MachineTypesClient(credentials=login))
