"""`GoogleMachine` with false clients: the prices, the quotas, the request, the delete. The types of
the request are the real ones of the Google client. No test here uses the network."""

from types import SimpleNamespace as N
from typing import Any

import pytest
from hydrosandbox_cfd.cloud import CloudError, HostLost, NoOffer, Offer
from hydrosandbox_cfd.google import EXTRA, GoogleMachine, read_prices
from hydrosandbox_cfd.ssh import SshHost, _code, plain

compute = pytest.importorskip("google.cloud.compute_v1")


def sku(text, usage, nanos, unit="h", regions=("us-central1",), service="Compute Engine"):
    return {"description": text, "serviceRegions": list(regions),
            "category": {"serviceDisplayName": service, "usageType": usage},
            "pricingInfo": [{"pricingExpression": {"usageUnit": unit, "tieredRates": [
                {"unitPrice": {"currencyCode": "USD", "units": "0", "nanos": nanos}}]}}]}


SKUS = [
    sku("Spot Preemptible T2D AMD Instance Core running in Americas", "Preemptible", 10_000_000),
    sku("Spot Preemptible T2D AMD Instance Ram running in Americas", "Preemptible", 1_000_000,
        "GiBy.h"),
    sku("T2D AMD Instance Core running in Americas", "OnDemand", 30_000_000),
    sku("T2D AMD Instance Ram running in Americas", "OnDemand", 4_000_000, "GiBy.h"),
    sku("Spot Preemptible N2D AMD Instance Core running in Americas", "Preemptible", 8_000_000),
    sku("Commitment v1: T2D AMD Cpu in Americas for 1 Year", "Commit1Yr", 1),
]


class Gone(Exception):
    code = 404


class Client:
    def __init__(self, items=(), error=None):
        self.items, self.error, self.calls = list(items), error, []

    def get(self, **k):
        if self.error:
            raise self.error
        return self.items[0]

    def list(self, **k):
        return self.items

    def aggregated_list(self, request):
        self.calls.append(request)
        return self.items

    def insert(self, **k):
        self.calls.append(k)
        return N(result=self._result)

    def delete(self, **k):
        self.calls.append(k)
        return N(result=self._result)

    def _result(self, timeout):
        if self.error:
            raise self.error


def quota(metric, limit, usage=0.0):
    return N(metric=metric, limit=limit, usage=usage)


REGION = (quota("T2D_CPUS", 8.0), quota("N2D_CPUS", 8.0))


def google(whole=32.0, region=REGION, **clients):
    types = [N(name=f"t2d-standard-{n}", zone="us-central1-a", guest_cpus=n, memory_mb=4096 * n)
             for n in (1, 4, 8, 16)]
    types.append(N(name="n2d-standard-2", zone="us-central1-a", guest_cpus=2, memory_mb=8192))
    at = {"compute": compute, "project": "p", "skus": lambda: iter(SKUS),
          "projects": Client([N(quotas=[quota("CPUS_ALL_REGIONS", whole)])]),
          "regions": Client([N(name="us-central1", quotas=region)]),
          "types": Client([("zones/us-central1-a", N(machine_types=types))]),
          "instances": Client(), "disks": Client()}
    return GoogleMachine(N(**{**at, **clients}))


def test_the_offers_are_inside_the_quota_and_have_the_price_of_cores_and_memory():
    offers = google().offers(spot=True)
    # n2d has no memory price in the list: no offer, not a price that is too low
    assert [o.type for o in offers] == ["t2d-standard-1", "t2d-standard-4", "t2d-standard-8"]
    assert offers[1].cores == 4
    assert offers[1].price_per_hour == pytest.approx(4 * .010 + 16 * .001 + EXTRA)
    full = google().offers(spot=False)
    assert full[1].price_per_hour == pytest.approx(4 * .030 + 16 * .004 + EXTRA)
    assert not full[1].spot
    assert [o.cores for o in google(whole=4.0).offers(True)] == [1, 4]
    # a preemptible quota replaces the quota of the family
    region = (quota("T2D_CPUS", 8.0), quota("PREEMPTIBLE_CPUS", 16.0, 14.0))
    assert [o.cores for o in google(region=region).offers(True)] == [1]
    assert google(region=()).offers(True) == []


def test_other_lines_of_the_price_list_are_not_read():
    assert set(read_prices(SKUS)) == {("t2d", "us-central1", True), ("t2d", "us-central1", False),
                                      ("n2d", "us-central1", True)}
    assert read_prices([sku("T2D AMD Instance Core running in X", "OnDemand", 5, service="Other"),
                        sku("T2D AMD Instance Core running in X", "OnDemand", 5, unit="mo"),
                        sku("T2D AMD Instance Core running in X", "OnDemand", 0)]) == {}


@pytest.mark.parametrize("spot", [True, False])
def test_the_request_deletes_the_machine_at_the_end_time_and_gives_it_no_account(spot):
    offer = Offer("t2d-standard-4", "us-central1-a", 4, 16.0, 0.056, spot)
    r = google().request("hs-cfd-1", offer, "ssh-ed25519 AAA hs-cfd", hours=2.5)
    assert isinstance(r, compute.Instance)
    assert r.scheduling.provisioning_model == ("SPOT" if spot else "STANDARD")
    assert r.scheduling.instance_termination_action == "DELETE"
    assert r.scheduling.max_run_duration.seconds == 9000
    assert r.scheduling.automatic_restart is False
    assert len(r.service_accounts) == 0
    assert len(r.disks) == 1 and r.disks[0].auto_delete and r.disks[0].boot
    values = {i.key: i.value for i in r.metadata.items}
    assert values["ssh-keys"] == "hs:ssh-ed25519 AAA hs-cfd"
    assert values["block-project-ssh-keys"] == "TRUE"


def test_errors_of_google_are_cloud_errors():
    for name, use in (("types", lambda g: g.offers(True)), ("instances", lambda g: g.listed()),
                      ("instances", lambda g: g.delete("hs-cfd-1", "z"))):
        client = Client(error=RuntimeError("API is off"))
        client.aggregated_list = lambda request: (_ for _ in ()).throw(RuntimeError("API is off"))
        with pytest.raises(CloudError, match="API is off"):
            clients: dict[str, Any] = {name: client}
            use(google(**clients))


def test_a_machine_that_is_taken_before_its_address_is_lost():
    client = Client()
    client.get = lambda **k: (_ for _ in ()).throw(Gone())
    offer = Offer("t2d-standard-4", "us-central1-a", 4, 16.0, 0.056, True)
    with pytest.raises(HostLost):
        google(instances=client).rent("hs-cfd-1", offer, "k", 1.0)


def test_a_full_zone_is_no_offer_and_another_error_stays_an_error():
    offer = Offer("t2d-standard-4", "us-central1-a", 4, 16.0, 0.056, True)
    for text, kind in (("ZONE_RESOURCE_POOL_EXHAUSTED", NoOffer),
                       ("Quota 'CPUS_ALL_REGIONS' exceeded", NoOffer), ("denied", CloudError)):
        with pytest.raises(kind) as caught:
            google(instances=Client(error=RuntimeError(text))).rent("hs-cfd-1", offer, "k", 1.0)
        assert type(caught.value) is kind


def test_the_list_has_the_machines_and_the_disks_with_no_machine():
    net = [N(access_configs=[N(nat_i_p="192.0.2.1")])]
    g = google(
        instances=Client([("z", N(instances=[N(name="hs-cfd-1", zone="a/b/zone-a",
                                               network_interfaces=net)]))]),
        disks=Client([("z", N(disks=[N(name="hs-cfd-1", zone="a/b/zone-a"),
                                     N(name="hs-cfd-2", zone="a/b/zone-b")]))]))
    assert {(m.name, m.zone, m.address) for m in g.listed()} == {
        ("hs-cfd-1", "zone-a", "192.0.2.1"), ("hs-cfd-2", "zone-b", "")}


def test_delete_takes_the_machine_and_its_disk_and_a_missing_one_is_no_error():
    g = google(instances=Client(error=Gone()), disks=Client(error=Gone()))
    g.delete("hs-cfd-1", "zone-a")
    assert g.at.instances.calls[0]["instance"] == g.at.disks.calls[0]["disk"] == "hs-cfd-1"
    with pytest.raises(RuntimeError):
        google(instances=Client(error=RuntimeError("no"))).delete("hs-cfd-1", "zone-a")


def test_the_machine_gets_only_the_code_and_the_task():
    import io
    import tarfile

    with tarfile.open(fileobj=io.BytesIO(_code()), mode="r:gz") as tar:
        members = tar.getmembers()
    tops = {"src/hydrosandbox", "cfd/hydrosandbox_cfd", "cfd/pyproject.toml", "pyproject.toml",
            "pixi.toml", "pixi.lock", "pixi"}
    assert all(any(m.name == t or m.name.startswith(t + "/") for t in tops) for m in members)
    assert {m.uname for m in members} == {""} and not any("__pycache__" in m.name for m in members)


def test_text_of_the_machine_has_no_control_characters():
    assert plain(b"a\x1b[2Jb\nc\td\xff") == "a?[2Jb\nc\td\ufffd"


def test_ssh_reads_no_settings_of_this_user_and_gives_no_agent(tmp_path):
    argv = SshHost("192.0.2.1", "hs", tmp_path / "key").argv
    text = " ".join(argv)
    assert "-F /dev/null" in text and "ForwardAgent=no" in text and "IdentitiesOnly=yes" in text
